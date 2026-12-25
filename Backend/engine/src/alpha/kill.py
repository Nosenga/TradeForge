"""
Prompt 12: when a sleeve comes out.

    python -m alpha.kill            show how far every part is from its kill line
    python -m alpha.kill --write    write Alpha/config/kill_rules.yaml again from the test results

The bot runs check() on every run, after it has compared the account and before the signals. A sleeve
that has lost more than its kill line is switched off in system.yaml, its trade is closed in that same
run, and it stays off until I put it back. When the whole account crosses the core's line, the bot
opens no new sleeve trades. The core itself keeps running, and only I change it.

A sleeve's live drawdown is measured like in its tests: on its own money, after HFM's costs.
"""

import argparse
import csv
import html
import json
from functools import lru_cache

import pandas as pd
import yaml

from alpha import account, backtest, ideas_log, labels, prices, system, vix
from alpha import settings as cfg

CONFIG = cfg.HOME / "config"
SLEEVE_TIMES, CORE_TIMES = 2.0, 1.5
CHANGES = ["time", "session", "change", "sleeve", "why", "by", "tests"]
NOTE = """# When a part of the account comes out. The bot reads this on every run, and only I change it.
# A sleeve is switched off when its live drawdown passes `line`, which is {:g} times the worst drawdown in its tests.
# When the account's drawdown passes the core's `line` ({:g} times), the bot opens no new sleeve trades and the core keeps running.
"""


def rules(file: str) -> dict:
    f = CONFIG / file
    return (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}


def lines() -> dict:
    return rules("kill_rules.yaml")


# ------------------------------------------------------------------ where the lines come from

@lru_cache(maxsize=None)
def bars_through(tickers: tuple, until: str) -> dict:
    """Research prices, or fresh ones from MT5 when a quarterly re-pick needs days after them."""
    return prices.live(tickers, until) if until > cfg.load().data_end else prices.bars(tickers)


@lru_cache(maxsize=None)
def fear_through(until: str):
    from alpha.bot import weekday
    return vix.live(f"{weekday(until, -1):%Y-%m-%d}") if until > cfg.load().data_end else None


def every_day(ticker: str) -> bool:
    """Whether it also has prices at weekends, like BTC."""
    return cfg.instruments()[ticker]["type"] == "crypto"


def alone(line: dict, window) -> backtest.Result:
    """One sleeve on its own money."""
    from alpha.crypto_study import COSTS
    signal, params = system.signal_of(line)
    return backtest.run(signal, bars_through((line["ticker"],), window[1]), *window, params, stop=line.get("stop"), cost=COSTS.get(line["ticker"]),
                        bars_per_year=labels.EVERY_DAY_BARS if every_day(line["ticker"]) else labels.MARKET_BARS)


def tested(line: dict) -> dict:
    """The worst drawdown and the trades a year of one sleeve in its own two test windows."""
    s = cfg.load()
    windows, where = (s.train, s.locked), ("training", "locked test")
    if not passed_the_gates(line):
        found = repick_file()
        windows, where = (found["pick_window"], found["recent_year"]), ("pick window", "recent year")
    runs = [alone(line, w).report for w in windows]
    worst = min(range(2), key=lambda i: runs[i]["max_drawdown"])
    years = sum((pd.Timestamp(b) - pd.Timestamp(a)).days / 365.25 for a, b in windows)
    fall = round(-runs[worst]["max_drawdown"], 4)
    return {"tested": fall, "from": where[worst], "line": round(SLEEVE_TIMES * fall, 4), "trades_a_year": round(sum(r["trades"] for r in runs) / years, 1)}


def passed_the_gates(line: dict) -> bool:
    for file in ("sleeves.csv", "ideas.csv"):
        f = cfg.HOME / "results" / file
        t = pd.read_csv(f) if f.exists() else pd.DataFrame(columns=["ticker", "family", "stopped_at"])
        if ((t["ticker"] == line["ticker"]) & (t["family"].str.upper() == line["family"]) & (t["stopped_at"] == "passed")).any():
            return True
    return line["name"] in [x["name"] for _, x in ideas_log.passed()]


def repick_file() -> dict:
    """The newest quarterly re-pick."""
    files = sorted((cfg.HOME / "results" / "repick").glob("*.json"))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else {"as_of": None, "roster": []}


def write(sys: dict):
    s = cfg.load()
    core = {**sys, "sleeves": [], "ai_layer": False}
    falls = {name: account.run(core, *w).report["max_drawdown"] for name, w in (("training", s.train), ("locked test", s.locked))}
    worst = min(falls, key=falls.get)
    fall = round(-falls[worst], 4)
    out = {"core": {"tested": fall, "from": worst, "line": round(CORE_TIMES * fall, 4)}, "sleeves": {x["name"]: tested(x) for x in sys["sleeves"]}}
    (CONFIG / "kill_rules.yaml").write_text(NOTE.format(SLEEVE_TIMES, CORE_TIMES) + yaml.safe_dump(out, sort_keys=False), encoding="utf-8", newline="\n")


# ------------------------------------------------------------------ the check inside the bot's run

def trades(name: str, since, deals: list, held: list, spec) -> list:
    """[(return on its own money, the day it closed or None)], the open trade last."""
    from alpha.broker import magic
    mine, out = {}, []
    for d in deals:
        if d["magic"] == magic(name) and d["date"] >= pd.Timestamp(since):
            mine.setdefault(d["position"], []).append(d)
    now = {p["ticket"]: p["profit"] for p in held}
    for ticket, ds in sorted(mine.items(), key=lambda x: (x[0] in now, x[1][-1]["date"])):
        paid = sum(spec.value(d["lots"], d["price"]) for d in ds if d["side"] == "buy")
        if paid:                                 # else it was opened before `since`
            out.append(((sum(d["result"] for d in ds) + now.get(ticket, 0.0)) / paid, None if ticket in now else ds[-1]["date"]))
    return out


def live(name: str, since, deals: list, held: list, spec, high: float) -> dict:
    """How a sleeve did on its own money since `since`: {worth, high, fall, trades}. 1.0 is what it started with."""
    worth, mine = 1.0, trades(name, since, deals, held, spec)
    for ret, _ in mine:
        worth *= 1 + ret
        high = max(high, worth)
    return {"worth": worth, "high": high, "fall": 1 - worth / high, "trades": len(mine)}


def check(sys: dict, state: dict, equity: float, held: list, broker, session, warn) -> list:
    """Bring state["kill"] up to date and return the sleeves that crossed their line."""
    known, limit = state.setdefault("kill", {"top": equity, "core_crossed": False, "sleeves": {}}), lines()
    known["top"] = max(known["top"], equity)
    known["fall"] = 1 - equity / known["top"]
    crossed = bool(limit) and known["fall"] > limit["core"]["line"]
    if crossed and not known["core_crossed"]:
        warn(f"the account is {known['fall']:.1%} below its high, past the core's kill line of {limit['core']['line']:.1%}. "
             "No new sleeve trades until it's back above that line. The core keeps running, and what happens to it is your decision")
    known["core_crossed"] = crossed
    on = account.active(sys)
    for name in [n for n in known["sleeves"] if n not in {x["name"] for x in on}]:
        if not known["sleeves"][name].get("out"):
            del known["sleeves"][name]           # it was taken out by hand. If it comes back, it starts again
    if not on:
        return []
    day = f"{pd.Timestamp(session):%Y-%m-%d}"
    for x in on:                                 # a sleeve that I switched on again starts again
        if known["sleeves"].get(x["name"], {"out": True}).get("out"):
            known["sleeves"][x["name"]] = {"since": day, "high": 1.0}
    out, deals = [], broker.deals(min(known["sleeves"][x["name"]]["since"] for x in on))
    for x in on:
        mine, line = known["sleeves"][x["name"]], limit.get("sleeves", {}).get(x["name"])
        mine.update(live(x["name"], mine["since"], deals, held, broker.spec(x["ticker"]), mine["high"]))
        if line is None:
            warn(f"{x['name']} has no kill line in kill_rules.yaml. Run python -m alpha.kill --write")
        elif mine["fall"] > line["line"]:
            mine["out"] = day
            out.append(x["name"])
            warn(f"{x['name']} lost {mine['fall']:.1%} from its high, past its kill line of {line['line']:.1%}. It's switched off, and its trade is closed in this run")
    return out


def switch_off(sys: dict, names: list, state: dict, session):
    system.update(sleeves=sys["sleeves"])
    for name in names:
        log("switched off", name, f"live drawdown {state['kill']['sleeves'][name]['fall']:.1%}, past its kill line", "the bot", session, line_text(name))


def line_text(name: str) -> str:
    x = lines()["sleeves"][name]
    return f"worst drop in its tests {x['tested']:.1%} ({x['from']}), kill line {x['line']:.1%}" if "tested" in x else f"kill line {x['line']:.1%}"


def log(change: str, sleeve: str, why: str, by: str, session="", tests=""):
    """tests: the test results behind the change."""
    from alpha import bot
    bot.LOGS.mkdir(parents=True, exist_ok=True)
    bot.add_row("changes.csv", CHANGES, {"time": bot.now(), "session": f"{pd.Timestamp(session):%Y-%m-%d}" if session != "" else "",
                                         "change": change, "sleeve": sleeve, "why": why, "by": by, "tests": tests})


# ------------------------------------------------------------------ keep, watch, review or out

def status(x: dict, known: dict, limit: dict, review: dict, roster: dict, today) -> tuple:
    """(status, why) for one sleeve of system.yaml."""
    mine, line = known.get("sleeves", {}).get(x["name"]), limit.get("sleeves", {}).get(x["name"])
    if not x["enabled"]:
        return "out", f"crossed its kill line on {mine['out']}" if mine and mine.get("out") else "switched off"
    if roster["as_of"] and x["name"] not in [r["name"] for r in roster["roster"]]:
        return "review", f"it isn't in the quarterly re-pick of {roster['as_of']}"
    if not mine or not line or "fall" not in mine:
        return "watch", "no live trades yet"
    months = (pd.Timestamp(today) - pd.Timestamp(mine["since"])).days / 30.44
    if months >= review["trades"]["after_months"]:
        ratio = mine["trades"] / (months / 12) / line["trades_a_year"]
        if not review["trades"]["least"] <= ratio <= review["trades"]["most"]:
            return "review", f"it trades {ratio:.1f} times as often as in its tests"
    if mine["fall"] > review["watch"]["share_of_line"] * line["line"]:
        return "watch", "it's more than halfway to its kill line"
    if mine["trades"] < review["watch"]["fewer_trades_than"]:
        return "watch", f"only {mine['trades']} live trades so far"
    return "keep", "inside every limit"


def statuses(today=None) -> list:
    """[(sleeve, status, why, live drawdown, its line)] and the core last."""
    from alpha import bot
    known, limit, review, sys = (bot.read_state() or {}).get("kill", {}), lines(), rules("review_rules.yaml"), system.load()
    today = today or pd.Timestamp.now().normalize()
    out = [(x["name"], *status(x, known, limit, review, repick_file(), today), known.get("sleeves", {}).get(x["name"], {}).get("fall"),
            limit["sleeves"].get(x["name"], {}).get("line")) for x in sys["sleeves"]]
    state = ("stop", "past its line: no new sleeve trades") if known.get("core_crossed") else ("keep", "only you change the core")
    return [*out, ("Core (the whole account)", *state, known.get("fall"), limit["core"]["line"])]


# ------------------------------------------------------------------ the dashboard

def bar(fall, line) -> str:
    """The live drawdown as a filled part of the way to the kill line."""
    share = min(max((fall or 0) / line, 0), 1) if line else 0
    color = "#ff3d57" if share >= 1 else "#fbbf24" if share > 0.5 else "#3987e5"
    return (f'<div style="position:relative;height:14px;background:#1f1f2e;border-radius:4px"><i style="left:0;width:{share:.1%};background:{color};opacity:1"></i></div>')


def section() -> list:
    from alpha import bot
    from alpha.live_page import table
    f, log_file = cfg.HOME / "results" / "bench.csv", bot.LOGS / "changes.csv"
    rows = [f"<tr><td>{html.escape(n)}</td><td>{bar(fall, line)}</td><td>{f'{fall:.1%}' if fall is not None else 'no run yet'} of {line:.1%}</td>"
            f"<td><strong>{state}</strong>: {html.escape(why)}</td></tr>" for n, state, why, fall, line in statuses() if line]
    bench = pd.read_csv(f).fillna("").to_dict("records") if f.exists() else []
    changes = []
    if log_file.exists():
        with open(log_file, encoding="utf-8", newline="") as x:
            changes = [[r.get(c) or "" for c in CHANGES] for r in csv.DictReader(x)][::-1]
    num = lambda v, form="{:+.1%}": form.format(v) if v != "" else ""
    return ['<section class="panel"><h2>When a sleeve comes out</h2><p class="sub">Live drawdown on the way to its kill line. A full bar means that it\'s out. '
            'The bot checks this on every run.</p>'
            f'<div class="scroll"><table class="bars"><tbody>{"".join(rows)}</tbody></table></div>',
            '<p class="sub small">The bench: sleeves that passed their tests and aren\'t in the account</p>',
            table(["Sleeve", "From", "Return per drawdown", "Second test, a year", "Most alike", "Could it go in now?"],
                  [[r["name"], r["source"], num(r["return_per_drawdown"], "{:.2f}"), num(r["second_return_per_year"]),
                    f"{r['closest']} ({r['closest_correlation']:.2f})" if r["closest"] else "", r["verdict"]] for r in bench], "Empty."),
            '<p class="sub small">Every change to the rules</p>',
            table(["Time", "Session", "Change", "Sleeve", "Why", "By", "Test results"], changes, "None yet."), "</section>"]


def save_page():
    from alpha.overview import save_section
    save_section("12_kill", section())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="work out the lines again from the tests")
    if ap.parse_args().write:
        write(system.load())
    for name, state, why, fall, line in statuses():
        print(f"{name:26} {state:7} {f'{fall:.1%}' if fall is not None else 'no run yet':>10} of {f'{line:.1%}' if line else 'no line'}   {why}")


if __name__ == "__main__":
    main()
