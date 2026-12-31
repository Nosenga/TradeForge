"""
Prompt 11: does the bot trade like the backtest? Runs the same rules through the backtest from the
bot's first day, and explains every trade that's different.

    python -m alpha.replay        after a run, with MT5 open

It starts like the bot did: with the same money, the core at its target from the first open, and
every sleeve flat until its next entry signal. Writes Alpha/results/replay.csv, Alpha/reports/replay.md
and the dashboard's 11_replay section. It never trades.

Every gap goes in one group:
- fills: the same trade on the same day, at another price than the open the backtest uses
- timing: a trade on another day, because there was no finished run or an order failed
- data: something only the account saw, like a stop that the daily bars don't reach, or a price that was corrected
  after the run and changes the signal. alpha/seen.py keeps the prices of every run
- rounding: whole lot steps, or the core set back to its share on only one side
- limits: a risk limit changed or stopped the bot's order
- rules: nothing explains it. That's a bug to fix
"""

import html
import json
import re

import pandas as pd

from alpha import account, backtest, bot, charts, seen, system, vix
from alpha import settings as cfg

GROUPS = {"fills": "Fills", "timing": "Timing", "data": "Data", "rounding": "Rounding", "limits": "Limits", "rules": "Rules"}
KEY = ["part", "side", "ticker"]
NEAR = 5                        # sessions
ENOUGH = 10
COLUMNS = ["date", "paper_date", *KEY, "backtest_units", "paper_units", "backtest_fill", "paper_fill", "difference_pct", "gap_usd", "group", "why"]
COLORS = {"The bot": "#3987e5", "The backtest": "#c98500"}


def read(file: str) -> pd.DataFrame:
    path = bot.LOGS / file
    return pd.read_csv(path, dtype=str).fillna("") if path.exists() else pd.DataFrame(columns=bot.RUN_COLUMNS if file == "runs.csv" else bot.ORDER_COLUMNS)


def finished(runs: pd.DataFrame) -> pd.DataFrame:
    """The first run of each session that got through to its orders."""
    d = runs[runs["result"].isin(["ok", "orders failed"])].drop_duplicates("session").copy()
    d["session"], d["at_close"] = pd.to_datetime(d["session"]), d["at_close"].astype(float)
    return d.set_index("session").sort_index()


# ------------------------------------------------------------------ the backtest's side

def rules_log(first) -> list:
    """[(session, rules)] since the first run, oldest first."""
    path = bot.LOGS / "rules.jsonl"
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
    return [(pd.Timestamp(r["session"]), r["rules"]) for r in rows] or [(pd.Timestamp(first), system.load())]


def all_rules(log: list) -> dict:
    """Today's rules, with every sleeve that was ever in them."""
    sleeves = {x["name"]: {**x, "enabled": True} for _, r in log for x in account.active(r)}
    return {**log[-1][1], "sleeves": list(sleeves.values())}


def backtest_like_the_bot(sys: dict, log: list, runs: pd.DataFrame, data: dict, fear, end) -> account.Result:
    backtest.require_checked()
    first = runs.index[0]
    core = account.core_plan({**sys, "ai_layer": False}, data, fear=fear)
    before = lambda session: core.index[core.index < session][-1]
    for session, call in runs["ai_call"].items():
        if re.search(r"saved \S+$", call):       # no remark after it means that the bot followed it
            core.loc[before(session), "hold"] = call.split(" ")[0]
    plans, rosters = {"core": core}, {before(d): {x["name"] for x in account.active(r)} for d, r in log}
    for x in account.active(sys):
        plans[x["name"]] = account.while_picked(account.guarded(*system.signal_of(x), data), x["name"], rosters)
    inst = cfg.instruments()
    return account.simulate(sys, plans, data, first, end, {t: inst[t]["swap_per_year"] for t in data}, runs["at_close"].iloc[0])


# ------------------------------------------------------------------ the bot's side

def paper_fills(orders: pd.DataFrame, deals: list, parts: list, units: dict) -> tuple:
    """(the bot's fills, notes). The prices and sizes are HFM's own. `units`: units in one lot."""
    from alpha.broker import magic
    names, left, rows, notes = {magic(p): p for p in parts}, list(deals), [], []
    for o in orders[orders["result"] == "filled"].to_dict("records"):
        t = int(float(o["ticket"]))
        mine = [d for d in left if d["side"] == o["side"] and (d["order"] == t or (o["side"] == "buy" and d["position"] == t))]
        left = [d for d in left if d not in mine]
        lots = sum(d["lots"] for d in mine) or float(o["lots"])
        price = sum(d["lots"] * d["price"] for d in mine) / lots if mine else float(o["fill"])
        rows.append((pd.Timestamp(o["session"]), o["part"], o["side"], o["ticker"], lots * units[o["ticker"]], price, "limits" if o["limit"] else "", o["limit"]))
        if not mine:
            notes.append(f"HFM's history has no deal for order {t} of {o['session']}, so its price comes from the bot's log")
    for d in left:
        why = "its stop filled at HFM" if d["stop"] else "HFM has this deal, but the bot's log doesn't"
        rows.append((d["date"], names.get(d["magic"], "unknown"), d["side"], d["ticker"], d["lots"] * units.get(d["ticker"], 1.0), d["price"], "data" if d["stop"] else "", why))
    return pd.DataFrame(rows, columns=["date", *KEY, "units", "price", "group", "why"]), notes


def by_day(d: pd.DataFrame) -> pd.DataFrame:
    """One line for each part, side, ticker and day. The core can sell several positions at once."""
    if d.empty:
        return d
    d = d.assign(value=d["units"] * d["price"])
    more = {c: (c, "max") for c in ("group", "why", "stopped") if c in d}
    out = d.groupby(["date", *KEY], sort=True).agg(units=("units", "sum"), value=("value", "sum"), **more).reset_index()
    return out.assign(price=out["value"] / out["units"])


# ------------------------------------------------------------------ side by side

def compare(bt: pd.DataFrame, paper: pd.DataFrame, orders: pd.DataFrame, runs: pd.DataFrame, days, last: dict, held: dict, cost: float,
            changed=lambda row, day, traded: None) -> pd.DataFrame:
    """One row for each trade. gap_usd is what the difference has made on the account up to the last close.

    last: the last close of each ticker. held: {day: ticker the backtest's core holds after that open}.
    changed: whether corrected prices explain that the bot traded, or didn't, on a day. See price_changes().
    """
    bt, paper = by_day(bt), by_day(paper)
    place = {d: i for i, d in enumerate(days)}
    pairs, free = [], list(paper.index)
    for same_day in (True, False):               # the exact matches first, then the nearest ones
        for i in [i for i in bt.index if i not in {a for a, _ in pairs}]:
            b = bt.loc[i]
            near = [j for j in free if all(paper.loc[j, k] == b[k] for k in KEY)]
            away = lambda j: abs(place.get(paper.loc[j, "date"], 10 ** 6) - place[b["date"]])
            near = [j for j in near if away(j) <= (0 if same_day else NEAR)]
            if near:
                j = min(near, key=away)
                free.remove(j)
                pairs.append((i, j))
    pairs += [(i, None) for i in bt.index if i not in {a for a, _ in pairs}] + [(None, j) for j in free]
    when = lambda p: bt.loc[p[0], "date"] if p[0] is not None else paper.loc[p[1], "date"]
    rows, cause = [], {}                         # cause: why a part last went its own way
    for i, j in sorted(pairs, key=lambda p: (when(p), p[0] is None)):
        b, p = (bt.loc[i] if i is not None else None), (paper.loc[j] if j is not None else None)
        one = b if b is not None else p
        sign, now = (1 if one["side"] == "buy" else -1), last[one["ticker"]]
        worth = lambda x: 0.0 if x is None else sign * x["units"] * (now - x["price"])
        paid = 0.0 if b is None else cost * b["units"] * b["price"]
        row = {"date": b["date"] if b is not None else None, "paper_date": p["date"] if p is not None else None, **{k: one[k] for k in KEY},
               "backtest_units": b["units"] if b is not None else None, "paper_units": p["units"] if p is not None else None,
               "backtest_fill": b["price"] if b is not None else None, "paper_fill": p["price"] if p is not None else None}
        gap = worth(p) - worth(b) + paid
        if b is not None and p is not None:
            row["difference_pct"] = (p["price"] / b["price"] - 1) * 100
            if b["date"] == p["date"]:
                size = sign * (p["units"] - b["units"]) * (now - b["price"])
                rows.append({**row, "gap_usd": gap - size, "group": "fills",
                             "why": "the stop filled at HFM's price" if p["group"] == "data" else "filled after the open, at HFM's price"})
                if abs(p["units"] / b["units"] - 1) > 1e-6:
                    limited = p["group"] == "limits"
                    rows.append({**{k: row[k] for k in ("date", "paper_date", *KEY)}, "gap_usd": size, "group": "limits" if limited else "rounding",
                                 "why": f"a risk limit changed the size ({p['why']})" if limited else "whole lots, and another account size"})
                cause.pop(one["part"], None)
                continue
            stop = b["stopped"] or p["group"] == "data"
            group, why = (("data", "a stop filled on only one side, and the other sold on another day") if stop else delayed(b, orders, runs)
                          or changed(b, b["date"], False) or changed(p, p["date"], True) or cause.get(one["part"]) or ("rules", "the bot ran on both days, but traded on another one"))
            cause.pop(one["part"], None)         # from here on, both hold the same again
        else:
            group, why = explain(b, p, orders, runs, held) or changed(one, one["date"], p is not None) or cause.get(one["part"]) or (
                "rules", "only the backtest traded" if p is None else "only the bot traded")
            cause[one["part"]] = (group, why)
        rows.append({**row, "gap_usd": gap, "group": group, "why": why})
    return pd.DataFrame(rows, columns=COLUMNS)


def delayed(b, orders: pd.DataFrame, runs: pd.DataFrame):
    """Why the bot didn't trade on the backtest's day, or None."""
    if b["date"] not in runs.index:
        return "timing", f"there was no finished run on {b['date']:%d %b}"
    mine = orders[(pd.to_datetime(orders["session"]) == b["date"]) & (orders[KEY] == [b[k] for k in KEY]).all(axis=1)]
    for result, group, text in (("blocked", "limits", "a risk limit stopped the order"), ("failed", "timing", "the order failed")):
        x = mine[mine["result"] == result]
        if len(x):
            return group, f"{text} on {b['date']:%d %b} ({x['limit' if group == 'limits' else 'why'].iloc[0]})"
    return None


def explain(b, p, orders, runs, held):
    """Why only one side traded, or None."""
    if p is not None:
        if p["group"]:
            return p["group"], f"a risk limit changed it ({p['why']})" if p["group"] == "limits" else p["why"]
        if p["part"] == "core" and held.get(p["date"]) == p["ticker"] and held.get("before", {}).get(p["date"]) == p["ticker"]:
            return "rounding", "only the bot's core had drifted far enough to be set back to its share"
        return ("rules", p["why"]) if p["why"] else None
    if b["stopped"]:
        return "data", "the backtest's stop filled and HFM's didn't"
    found = delayed(b, orders, runs)
    if found:
        return found
    if b["part"] == "core" and held.get(b["date"]) == b["ticker"] and held.get("before", {}).get(b["date"]) == b["ticker"]:
        return "rounding", "only the backtest's core had drifted far enough to be set back to its share"
    return None


def price_changes(sys: dict, data: dict, fear, saved: pd.DataFrame):
    """changed(row, day, traded) for compare(): ("data", why) when the prices that the bot saw on `day` ask for what it did,
    and today's prices ask for the opposite. Anything else stays a rules gap."""
    lines = {x["name"]: x for x in sys["sleeves"]}

    def wants(row, bars, vix_then) -> bool:
        """Whether the last close asks for this trade at the next open."""
        if row["part"] == "core":
            there = account.core_plan({**sys, "ai_layer": False}, bars, fear=vix_then)["hold"].iloc[-1] == row["ticker"]
            return there if row["side"] == "buy" else not there
        signal, params = system.signal_of(lines[row["part"]])
        p = signal({row["ticker"]: bars[row["ticker"]]}, **params)
        there = p["hold"].iloc[-1] != cfg.CASH
        fresh = there and p["trade"].iloc[-1] == len(p)
        return bool(fresh if row["side"] == "buy" else fresh or not there)

    def changed(row, day, traded: bool):
        then = seen.at(saved, day)
        core = [sys["core"]["engine"], sys["core"]["safe"]]
        need = [t for t in core if t != cfg.CASH] if row["part"] == "core" else [row["ticker"]]
        if then is None or not set(need) <= set(then[0]) or (row["part"] != "core" and row["part"] not in lines):
            return None
        # the days that the bot could know: up to its last bar, and the VIX up to the day before that
        bars, old_fear = {t: then[0][t] for t in need}, then[1] if row["part"] == "core" else None
        until = max(b.index[-1] for b in bars.values())
        now, new_fear = {t: data[t].loc[bars[t].index[0]:until] for t in need}, None
        if old_fear is not None and fear is not None:
            new_fear = fear.loc[old_fear.index[0]:until - pd.Timedelta(days=1)]
        found = seen.corrected((bars, old_fear), now, new_fear)
        if not found or wants(row, bars, old_fear) != traded or wants(row, now, new_fear) == traded:
            return None
        more = f", and {len(found) - 1} more" if len(found) > 1 else ""
        return "data", f"a price was corrected after the run ({found[0]}{more})"
    return changed


def core_held(r: account.Result, ticker_before=None) -> dict:
    """{day: the core's ticker at its close, "before": {day: the ticker at the close before}}."""
    now = {d: next((c[5:] for c, v in row.items() if c.startswith("Core ") and v > 0), None) for d, row in r.held.iterrows()}
    return {**now, "before": dict(zip(now, [ticker_before, *now.values()]))}


def paper_equity(runs: pd.DataFrame, days, now: float) -> pd.Series:
    """The account at each close. Every run writes it down for the close before it, and `now` stands for the last one."""
    out = {days[days < d][-1]: v for d, v in runs["at_close"].items()}
    return pd.Series({days[-1]: now, **out}, dtype=float).sort_index()


# ------------------------------------------------------------------ the whole job

def run(broker) -> dict:
    """{} before the first finished run and until its day has closed."""
    runs, orders = finished(read("runs.csv")), read("orders.csv")
    if runs.empty:
        return {}
    from alpha.broker import server_now
    log = rules_log(runs.index[0])
    sys, until = all_rules(log), server_now().normalize() - pd.Timedelta(days=1)
    traded = [t for t in orders.loc[orders["result"] == "filled", "ticker"].unique()]
    data = broker.bars(list(dict.fromkeys([*account.tickers(sys), *traded])), until)
    days = data[sys["core"]["engine"]].index
    end = days[-1]
    if end < runs.index[0]:
        return {}
    fear = vix.live(f"{bot.weekday(end, -1):%Y-%m-%d}") if sys.get("filter") else None
    r = backtest_like_the_bot(sys, log, runs, data, fear, end)
    parts = ["core", *(x["name"] for x in sys["sleeves"])]
    specs, last = {t: broker.spec(t) for t in data}, {t: float(b["close"].iloc[-1]) for t, b in data.items()}
    paper, notes = paper_fills(orders, broker.deals(runs.index[0]), parts, {t: x.per_point for t, x in specs.items()})
    paper = paper[(paper["date"] >= runs.index[0]) & (paper["date"] <= end)]
    stops = {(t["name"], t["exit_date"]) for t in r.trades.to_dict("records") if t["reason"] == "stop"}
    fills = by_day(r.fills)
    fills["stopped"] = [(a, d) in stops and s == "sell" for a, d, s in zip(fills["part"], fills["date"], fills["side"])]
    mine = days[(days >= runs.index[0]) & (days <= end)]
    trades = compare(fills, paper, orders, runs, mine, last, core_held(r), sys["cost_per_fill"],
                     price_changes(sys, data, fear, seen.read()))
    before = days[days < runs.index[0]][-1]
    now = bot.at_close(broker.account()["equity"], broker.positions(), specs, last)
    equity = pd.DataFrame({"The backtest": pd.concat([pd.Series({before: runs["at_close"].iloc[0]}), r.equity]),
                           "The bot": paper_equity(runs, mine.insert(0, before), now)})
    if len({json.dumps({**x, "sleeves": 0}, sort_keys=True) for _, x in log}) > 1:
        notes.append("rules outside the sleeves changed since the first run. The backtest uses today's for the whole time")
    return {"trades": trades, "equity": equity, "days": len(mine), "missed": [d for d in mine if d not in runs.index], "notes": notes}


def summary(out: dict) -> dict:
    t, eq = out["trades"], out["equity"].dropna()
    whole = t[t["backtest_fill"].notna() | t["paper_fill"].notna()]
    gap = eq["The bot"].iloc[-1] - eq["The backtest"].iloc[-1]
    return {"days": out["days"], "trades": len(whole), "matched": int((whole["backtest_fill"].notna() & whole["paper_fill"].notna()).sum()),
            "gap": gap, "gap_pct": gap / eq["The backtest"].iloc[-1] * 100, "until": eq.index[-1], "rules": int((t["group"] == "rules").sum()),
            "groups": {g: (int((t["group"] == g).sum()), float(t.loc[t["group"] == g, "gap_usd"].sum())) for g in GROUPS}}


LEFT_OVER = "HFM's spread is in the bot's prices, and the backtest pays 0.05% of each trade instead, so Fills compares the two. What's left is HFM's overnight charge against the one in the backtest, and any trades since the last close."


def money(v: float) -> str:
    v = round(v)
    return f"{'-' if v < 0 else '+'}${abs(v):,}"


def headline(s: dict) -> list:
    out = [f"{s['days']} trading days, and {s['matched']} of {s['trades']} trades are in both.",
           f"At the close of {s['until']:%d %b %Y} the bot's account was {money(s['gap'])} ({s['gap_pct']:+.2f}%) against the backtest."]
    out.append(f"{s['rules']} gaps have no explanation. That means a bug to fix." if s["rules"] else "Every gap is explained, so the bot followed its rules.")
    return out + ([f"That's fewer than {ENOUGH} trading days, so it says very little yet."] if s["days"] < ENOUGH else [])


def lines(t: pd.DataFrame) -> list:
    date = lambda d: "none" if pd.isna(d) else f"{d:%d %b %Y}"
    num = lambda v, f: "" if pd.isna(v) else format(v, f)
    return [[date(r["date"]), date(r["paper_date"]), r["part"], f"{r['side']} {r['ticker']}", num(r["backtest_fill"], ",.2f"), num(r["paper_fill"], ",.2f"),
             num(r["backtest_units"], ",.2f"), num(r["paper_units"], ",.2f"), num(r["difference_pct"], "+.2f") + ("%" if pd.notna(r["difference_pct"]) else ""),
             money(r["gap_usd"]), GROUPS[r["group"]], r["why"]] for r in t.to_dict("records")]


HEAD = ["Backtest day", "Bot day", "Part", "Trade", "Backtest price", "Bot price", "Backtest units", "Bot units", "Price difference", "Gap", "Group", "Why"]
WAITING = "The bot hasn't finished a real run and the trading day after it yet, so there is nothing to compare."


def write(out: dict):
    from alpha import live_page
    from alpha.overview import save_section
    if not out:
        md, parts = [WAITING], [f'<section class="panel"><h2>The bot against the backtest</h2><p class="sub">{WAITING}</p></section>']
    else:
        s, t, eq = summary(out), out["trades"], out["equity"]
        groups = [[GROUPS[g], n, money(v)] for g, (n, v) in s["groups"].items()]
        known = sum(v for _, v in s["groups"].values())
        notes = [*(f"{x[0].upper()}{x[1:]}." for x in out["notes"]), *([f"No finished run on {', '.join(f'{d:%d %b}' for d in out['missed'])}."] if out["missed"] else [])]
        t.to_csv(cfg.HOME / "results" / "replay.csv", index=False, date_format="%Y-%m-%d", float_format="%.6g", lineterminator="\n")
        row = lambda r: "| " + " | ".join(str(c) for c in r) + " |"
        grid = lambda head, rows: [row(head), row(["---"] * len(head)), *map(row, rows)]
        md = [*headline(s), "", "## Gaps", "", *grid(["Group", "Gaps", "Effect so far"], [*groups, ["Left over", "", money(s["gap"] - known)]]), "", LEFT_OVER, "",
              *([*(f"- {n}" for n in notes), ""] if notes else []), "## Every trade", "", *(grid(HEAD, lines(t)) if len(t) else ["None."]), "",
              "## The account at each close", "", *grid(["Day", *eq], [[f"{d:%Y-%m-%d}", *("" if pd.isna(v) else f"{v:,.2f}" for v in r)] for d, *r in eq.itertuples()])]
        both = eq.dropna()
        parts = ['<section class="panel"><h2>The bot against the backtest</h2>', *(f'<p class="sub">{html.escape(x)}</p>' for x in headline(s)),
                 charts.line_chart({n: both[n] for n in COLORS}, COLORS) if len(both) > 1 else "",
                 '<p class="sub small">What the gaps have made so far</p>', live_page.table(["Group", "Gaps", "Effect"], [*groups, ["Left over", "", money(s["gap"] - known)]], ""),
                 f'<p class="note">{html.escape(LEFT_OVER)} {html.escape(" ".join(notes))}</p>',
                 '<p class="sub small">Every trade</p>', live_page.table(HEAD, lines(t), "None."), "</section>"]
    (cfg.HOME / "reports" / "replay.md").write_text("\n".join(["# The bot against the backtest", "", *md]) + "\n", encoding="utf-8", newline="\n")
    save_section("11_replay", parts)


def main():
    from alpha import live_page
    has_runs = len(finished(read("runs.csv")))
    try:
        out = run(bot.connect()) if has_runs else {}
    except RuntimeError as e:
        raise SystemExit(f"Stopped: {e}")
    write(out)
    live_page.refresh()
    if not out:
        print(WAITING)
        print("FINGERPRINT P11: days=0, trades matched=0 of 0, tracking gap=none yet, rules gaps=0")
        return
    s = summary(out)
    print("\n".join(headline(s)))
    print(f"FINGERPRINT P11: days={s['days']}, trades matched={s['matched']} of {s['trades']}, tracking gap={s['gap_pct']:+.2f}% of equity, rules gaps={s['rules']}")


if __name__ == "__main__":
    main()
