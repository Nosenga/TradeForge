"""
Prompt 13: the weekly, monthly and quarterly reviews. They read and report. They never change a rule.

    python -m alpha.review      write every report that's due. After the bot's first run it needs MT5

- Weekly, on every run: Alpha/reports/weekly/<date>.md
- Monthly, on the first run in a new month, if the bot was live in the last one: Alpha/reports/monthly/<YYYY-MM>.md
- Quarterly, on the first run after a quarter, if the bot was live by its end: Alpha/reports/quarterly/<YYYY>-Q<n>.md

Alpha/reviews/state.json remembers what's done. A part that can't get its data stays due. When the
schedule is on, alpha/tick.py runs this every Saturday. .claude/skills/review/SKILL.md adds what needs
judgment: finding out why something went wrong and fixing the code.
"""

import html
import json

import pandas as pd

from alpha import account, alerts, bot, fed_check, kill, replay, repick, rotate, system
from alpha import settings as cfg

FOLDER = cfg.HOME / "reviews"
REPORTS = cfg.HOME / "reports"
SHORT_MONTH = 10                # live trading days
NOTHING = "The bot hasn't finished a real run yet, so there's nothing to compare."
FOR_LATER = ["## For later", "", "Ideas for the rules go here, to be tested through alpha/gates.py if I choose to. The reviews never change a rule.", ""]


def read_state() -> dict:
    f = FOLDER / "state.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def write_state(state: dict):
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / "state.json").write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8", newline="\n")


def due(today, first, state: dict) -> dict:
    """{"monthly": the month or None, "quarterly": the quarter or None}. `first` is the bot's first finished session."""
    month, quarter = pd.Period(today, "M") - 1, pd.Period(today, "Q") - 1
    late = lambda p, key: first is not None and first <= p.end_time and state.get(key) != name(p)
    return {"monthly": month if late(month, "monthly") else None, "quarterly": quarter if late(quarter, "quarterly") else None}


def name(p: pd.Period) -> str:
    return f"{p.year}-Q{p.quarter}" if p.freqstr.startswith("Q") else str(p)


def next_due(today, first, state: dict) -> dict:
    """In words, when each part comes next."""
    saturday = lambda d: pd.Timestamp(d).normalize() + pd.Timedelta(days=(5 - pd.Timestamp(d).dayofweek) % 7)
    show = lambda d: f"{d:%A %d %B %Y}"
    now = due(today, first, state)
    out = {"weekly": show(saturday(pd.Timestamp(today) + pd.Timedelta(days=1)))}
    for key, freq, word in (("monthly", "M", "month"), ("quarterly", "Q", "quarter")):
        after = saturday(pd.Period(today, freq).end_time.normalize() + pd.Timedelta(days=1))
        out[key] = ("now, it's waiting for data" if now[key] is not None else show(after) if first is not None else
                    f"the first Saturday after the {word} of the bot's first run. If that's still this {word}: {show(after)}")
    return out


# ------------------------------------------------------------------ weekly

def grid(head: list, rows: list) -> list:
    row = lambda r: "| " + " | ".join(str(c) for c in r) + " |"
    return [row(head), row(["---"] * len(head)), *map(row, rows)]


def problems(start, end) -> list:
    """Every alert and every run that didn't finish, between two days on this PC's clock."""
    out, f = [], bot.LOGS / "alerts.log"
    within = lambda t: start <= pd.Timestamp(t).normalize() <= end
    if f.exists():
        out += [x for x in f.read_text(encoding="utf-8").splitlines() if x[:4].isdigit() and within(x[:19])]
    runs = replay.read("runs.csv")
    bad = runs[runs["result"].str.contains("stopped|crashed|failed", na=False)]
    return sorted(out + [f"{r['time']} run for {r['session']}: {r['result']}" for r in bad.to_dict("records") if within(r["time"])])


def fed_lines(start) -> list:
    runs = replay.read("runs.csv")
    used = runs[runs["ai_call"].str.contains(r"saved \S+$", na=False)]["session"].tolist()
    calls = [c for c in fed_check.saved(fed_check.REAL) if pd.Timestamp(c["saved_at"]).tz_localize(None) >= start]
    return [f"- {c['statement_date']}: {fed_check.say(c)}. " + (f"The bot followed it on {', '.join(used)}." if used else "The bot didn't follow it.") for c in calls] or ["- None this week."]


def distances() -> list:
    return [[n, state, f"{fall:.1%}" if fall is not None else "no run yet", f"{line:.1%}" if line else "none", why] for n, state, why, fall, line in kill.statuses()]


def weekly(today, out: dict) -> list:
    """The report's lines. The first three are the message."""
    if not out:
        return [f"Week to {today:%d %b %Y}: {NOTHING}", "Trades: none. Missed runs: none, because the bot isn't switched on.",
                f"Kill lines ready: {', '.join(f'{r[0]} {r[3]}' for r in distances())}.", ""]
    start = today - pd.Timedelta(days=6)
    eq, t = out["equity"]["The bot"].dropna(), out["trades"]
    before = eq[eq.index < start]
    week = eq.iloc[-1] / (before if len(before) else eq).iloc[-1 if len(before) else 0] - 1
    fall = 1 - eq.iloc[-1] / eq.max()
    seen = t["paper_date"].fillna(t["date"])
    t = t[pd.to_datetime(seen) >= start]
    mine, missed = t[t["paper_fill"].notna()], [d for d in out["missed"] if d >= start]
    bad = int((t["group"] == "rules").sum())
    near = max((r for r in kill.statuses() if r[3] is not None and r[4]), key=lambda r: r[3] / r[4], default=None)
    lines = [f"Week to {today:%d %b %Y}: {week:+.1%}, and the account is {fall:.1%} below its high.",
             f"{len(mine)} trades, {bad} gaps without an explanation, {len(missed)} missed runs.",
             f"Closest to its kill line: {near[0]}, at {near[3]:.1%} of {near[4]:.1%}." if near else "No kill line has a live number yet.", "",
             "## Gaps between the bot and the backtest this week", "",
             *grid(["Group", "Gaps", "Effect"], [[replay.GROUPS[g], int((t["group"] == g).sum()), replay.money(t.loc[t["group"] == g, "gap_usd"].sum())] for g in replay.GROUPS]),
             "", "## Trades this week", "",
             *(grid(replay.HEAD, replay.lines(t)) if len(t) else ["None."]), ""]
    found = problems(start, today)
    return [*lines, "## Errors and warnings in the logs", "", *([f"- {x}" for x in found] or ["- None."]), "",
            "## Missed runs", "", *([f"- {d:%a %d %b}" for d in missed] or ["- None."]), "", "## Fed calls", "", *fed_lines(start), "",
            "## Kill lines", "", *grid(["Part", "Status", "Live drawdown", "Line", "Why"], distances()), ""]


# ------------------------------------------------------------------ monthly

def tested(line: dict) -> dict:
    """Trades a month, win rate and average trade in the sleeve's two test windows."""
    s = cfg.load()
    found = kill.repick_file()
    windows = (s.train, s.locked) if kill.passed_the_gates(line) else (found["pick_window"], found["recent_year"])
    runs = [kill.alone(line, w).trades["ret"] for w in windows]
    months = sum((pd.Timestamp(b) - pd.Timestamp(a)).days / 30.44 for a, b in windows)
    both = pd.concat(runs)
    return {"a_month": len(both) / months, "win_rate": (both > 0).mean(), "average": both.mean()}


def monthly(month: pd.Period, runs: pd.DataFrame, broker) -> list:
    live = runs[(runs.index >= month.start_time) & (runs.index <= month.end_time)]
    top = f"{month.start_time:%B %Y}: the bot was live on {len(live)} trading days."
    if len(live) < SHORT_MONTH:
        return [top, f"That's fewer than {SHORT_MONTH}, so there's nothing to judge yet.", "Every sleeve keeps its place.", ""]
    known, sys = (bot.read_state() or {}).get("kill", {}).get("sleeves", {}), system.load()
    states = {n: (s, why, fall, line) for n, s, why, fall, line in kill.statuses()}
    deals, held, rows = broker.deals(runs.index[0]), broker.positions(), []
    for x in sys["sleeves"]:
        since = known.get(x["name"], {}).get("since", f"{runs.index[0]:%Y-%m-%d}")
        mine = kill.trades(x["name"], since, deals, held, broker.spec(x["ticker"]))
        closed = [(r, d) for r, d in mine if d is not None and d <= month.end_time]
        here = [r for r, d in closed if d >= month.start_time]
        months = max((month.end_time - pd.Timestamp(since)).days / 30.44, 1 / 30.44)
        test, state = tested(x), states[x["name"]]
        rets = pd.Series([r for r, _ in closed], dtype=float)
        rows.append([x["name"], state[0], len(here), f"{len(closed) / months:.1f} ({test['a_month']:.1f})",
                     f"{(rets > 0).mean():.0%} ({test['win_rate']:.0%})" if len(rets) else f"none yet ({test['win_rate']:.0%})",
                     f"{rets.mean():+.2%} ({test['average']:+.2%})" if len(rets) else f"none yet ({test['average']:+.2%})",
                     f"{state[2] or 0:.1%} of {state[3]:.1%}" if state[3] else "no line", state[1]])
    count = lambda s: [r[0] for r in rows if r[1] == s]
    look = count("review") + count("out")
    return [top, "Statuses: " + ", ".join(f"{r[0]} {r[1]}" for r in rows) + ".",
            f"Needs a decision: {', '.join(look)}." if look else "No sleeve needs a decision.", "",
            "In brackets: what its tests showed. Rates count from the day the sleeve went live.", "",
            *grid(["Sleeve", "Status", "Trades closed this month", "Trades a month", "Win rate", "Average trade", "Drawdown", "Why"], rows), "",
            "One losing month is never a reason to take a sleeve out.", ""]


# ------------------------------------------------------------------ quarterly

def quarterly(quarter: pd.Period) -> tuple:
    """(lines, commands). Runs the quarterly re-pick, and changes nothing."""
    s, sys, last = cfg.load(), system.load(), f"{quarter.end_time:%Y-%m-%d}"
    tickers = tuple(dict.fromkeys([s.market, *s.sleeves, *account.tickers(sys)]))
    bars = kill.bars_through(tickers, last)
    day = f"{bars[s.market].loc[:last].index[-1]:%Y-%m-%d}"
    if (quarter.end_time.normalize() - pd.Timestamp(day)).days > 6:
        raise RuntimeError(f"prices for {name(quarter)} stop at {day}")
    found = repick.roster(day, bars, s, cfg.instruments())
    repick.save(found)
    now, new = [x["name"] for x in account.active(sys)], repick.names(found)
    out, come = [n for n in now if n not in new], [x for x in found["roster"] if x["name"] not in now]
    windows, commands, md = (found["pick_window"], found["recent_year"]), [], []
    left = list(out)
    for x in come:
        retire = left.pop(0) if left else None
        if retire is None and len(now) >= repick.MOST_SLEEVES:
            break
        seen = rotate.checks(sys, retire, x, windows)
        good = all(ok for _, ok, _ in seen)
        md += [f"### {f'{retire} out, ' if retire else ''}{x['name']} in", "", *(f"- {'OK' if ok else 'Failed'}, {what}: {why}" for what, ok, why in seen), ""]
        if good:
            commands.append("python -m alpha.rotate " + (f'--retire "{retire}" ' if retire else "") + f'--add "{x["name"]}" --yes')
            md += ["It passes. This is the command that would do it:", "", f"    {commands[-1]}", ""]
        else:
            md += ["It doesn't pass, so I don't propose it.", ""]
    md += [f"{n} isn't in the re-pick, and nothing new takes its place. It stays in review." for n in left]
    head = [f"{name(quarter)}: the re-pick chose {', '.join(new) or 'no sleeve'}. The account has {', '.join(now) or 'none'}.",
            f"Proposal: {'; '.join(commands)}" if commands else "Proposal: change nothing.",
            "Nothing changes before you say yes." if commands else "There's nothing for you to do.", ""]
    return [*head, *(["## The changes it looked at", "", *md, ""] if md else [])], commands


# ------------------------------------------------------------------ all of it

def write(folder: str, file: str, title: str, lines: list):
    f = REPORTS / folder / f"{file}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    if f.exists() and "## For later" in f.read_text(encoding="utf-8"):       # keep the ideas when it's written again
        later = f.read_text(encoding="utf-8").split("## For later", 1)[1].strip("\n").split("\n")
        lines = [*lines, "## For later", *later]
    else:
        lines = [*lines, *FOR_LATER]
    f.write_text("\n".join([f"# {title}", "", *lines]).rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    message = f"{title}\n" + "\n".join(lines[:3])
    print(message + f"\n{f}\n")
    wrong = alerts.send(message)
    if wrong:
        print(f"Phone: {wrong}")


def run(today) -> dict:
    """Write every part that's due. Returns {part: "done", "not due" or what went wrong}."""
    from alpha import live_page
    today, state = pd.Timestamp(today).normalize(), read_state()
    runs, result = replay.finished(replay.read("runs.csv")), {}
    first = runs.index[0] if len(runs) else None
    ready, broker = due(today, first, state), None

    def part(key, period, job):
        if period is None:
            result[key] = "not due"
            return
        try:
            job()
            state[key] = period if isinstance(period, str) else name(period)
            write_state(state)
            result[key] = "done"
        except Exception as e:                   # the other parts still run, and this one stays due
            result[key] = f"{type(e).__name__}: {e}"
            bot.alert(f"the {key} review couldn't be made ({type(e).__name__}: {e}). It tries again at the next review")

    def week():
        nonlocal broker
        if first is not None:
            broker = bot.connect()
        out = replay.run(broker) if broker else {}
        replay.write(out)
        state["lines"] = weekly(today, out)[:3]
        write("weekly", f"{today:%Y-%m-%d}", "Weekly review", weekly(today, out))

    def month():
        write("monthly", name(ready["monthly"]), "Monthly review", monthly(ready["monthly"], runs, broker or bot.connect()))

    def quarter():
        broker or bot.connect()
        lines, commands = quarterly(ready["quarterly"])
        write("quarterly", name(ready["quarterly"]), "Quarterly review", lines)
        state["proposal"] = {"quarter": name(ready["quarterly"]), "made": f"{today:%Y-%m-%d}", "commands": commands}

    part("weekly", f"{today:%Y-%m-%d}", week)
    part("monthly", ready["monthly"], month)
    part("quarterly", ready["quarterly"], quarter)
    live_page.refresh()
    return result


# ------------------------------------------------------------------ the dashboard

def approved(proposal: dict) -> str:
    """Whether the changes of the newest proposal were made."""
    if not proposal["commands"]:
        return "nothing to approve"
    f = bot.LOGS / "changes.csv"
    rows = pd.read_csv(f, dtype=str).fillna("") if f.exists() else pd.DataFrame(columns=kill.CHANGES)
    added = set(rows[(rows["change"] == "added") & (rows["time"].str[:10] >= proposal["made"])]["sleeve"])
    done = [any(f'--add "{n}"' in c for n in added) for c in proposal["commands"]]
    return "approved and done" if all(done) else "partly done" if any(done) else "waiting for your yes"


def section(today) -> list:
    from alpha.live_page import table
    state, runs = read_state(), replay.finished(replay.read("runs.csv"))
    after, proposal = next_due(today, runs.index[0] if len(runs) else None, state), state.get("proposal")
    rows = [(k.capitalize(), state.get(k, "never"), after[k]) for k in ("weekly", "monthly", "quarterly")]
    return ['<section class="panel"><h2>Reviews</h2>', *(f'<p class="sub">{html.escape(x)}</p>' for x in state.get("lines", ["No review yet."])),
            table(["Review", "Last one", "Next one"], rows, ""), '<p class="sub small">Every sleeve\'s status</p>',
            table(["Part", "Status", "Live drawdown", "Kill line", "Why"], distances(), "None."),
            '<p class="sub small">The newest quarterly proposal</p>',
            table(["Quarter", "Proposal", "Your answer"], [[proposal["quarter"], "; ".join(proposal["commands"]) or "change nothing", approved(proposal)]] if proposal else [],
                  "None yet."), "</section>"]


def save_page():
    from alpha.overview import save_section
    save_section("13_reviews", section(pd.Timestamp.now().normalize()))


def main():
    today = pd.Timestamp.now().normalize()
    result = run(today)
    runs = replay.finished(replay.read("runs.csv"))
    after = next_due(today, runs.index[0] if len(runs) else None, read_state())
    for key, what in result.items():
        print(f"{key}: {what}. Next: {after[key]}")


if __name__ == "__main__":
    main()
