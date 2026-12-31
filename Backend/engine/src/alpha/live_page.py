"""
The dashboard's 08_live, 10_fed, 12_kill and 13_reviews sections, and the "today" panel at the top of the overview.

    python -m alpha.live_page

The bot runs this after every real run. Before the first one, it shows a practice run instead: a
dry run as of the last research day, without MT5.
"""

import html
import json
import re
import runpy

import pandas as pd

from alpha import limits
from alpha import settings as cfg
from alpha.overview import save_section

MARK = re.compile(r"<!-- today -->.*?<!-- /today -->\n?", re.S)


def table(head: list, rows: list, empty: str) -> str:
    if not rows:
        return f'<p class="sub">{empty}</p>'
    cells = lambda tag, row: "".join(f"<{tag}>{html.escape(str(c))}</{tag}>" for c in row)
    return (f'<div class="scroll"><table><thead><tr>{cells("th", head)}</tr></thead><tbody>'
            + "".join(f"<tr>{cells('td', r)}</tr>" for r in rows) + "</tbody></table></div>")


def cash(ticker) -> str:
    return "cash" if ticker == cfg.CASH else ticker


def last_runs(n=30) -> list:
    path = cfg.HOME / "logs" / "runs.csv"
    if not path.exists():
        return []
    d = pd.read_csv(path, dtype=str).fillna("").tail(n).iloc[::-1]
    return [[r["session"], r["time"], r["result"], cash(r["core"]), r["orders"], r["equity"]] for _, r in d.iterrows()]


def snapshot() -> tuple:
    """(what the page shows, True when it's from a real run)."""
    path = cfg.HOME / "logs" / "last_run.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")), True
    from alpha import bot
    return bot.dry_run(cfg.load().data_end, offline=True, say=lambda _: None), False


def holds(d: dict) -> str:
    return ", ".join(f"{p['lots']:g} lots of {p['ticker']}" for p in d["positions"]) or "nothing"


def section(d: dict, real: bool, runs: list) -> list:
    day = f"{pd.Timestamp(d['session']):%A %d %B %Y}"
    note = (f"The run for {day}, on HFM's demo account." if real else
            f"The bot hasn't made a real run yet. This is a practice run for {day}, with {d['equity']:,.0f} {d['currency']} and no positions. Nothing was sent.")
    unit = "Lots" if d["connected"] else "Units"
    does = {"enter": "enters", "exit": "exits", "swap": "exits and enters again", "none": "no change"}
    state = lambda s: f"in a trade, {s['position']['lots']:g} lots, stop at {s['position']['stop']:,.2f}" if s["position"] else "flat"
    out = [f'<section class="panel"><h2>The bot</h2><p class="sub">{note}</p>',
           '<table class="settings"><tbody>',
           f"<tr><td>Core holds</td><td>{html.escape(cash(d['core']))}{', because the market filter is on' if d['filter_on'] else ''}</td></tr>",
           f"<tr><td>AI call</td><td>{html.escape(d['call'])}. The AI layer is {'on' if d['ai_layer'] else 'off'}.</td></tr>"]
    out += [f"<tr><td>{html.escape(n)}</td><td>{html.escape(state(s))}, {does[s['action']]}</td></tr>" for n, s in d["sleeves"].items()]
    out += [f"<tr><td>Alert</td><td>{html.escape(a)}</td></tr>" for a in d["alerts"]]
    from alpha import bot
    out += ['</tbody></table><p class="sub small">Risk limits</p><table class="settings"><tbody>',
            *(f"<tr><td>{a}</td><td>{html.escape(b)}</td></tr>" for a, b in limits.rows(bot.read_state(), limits.pause_line(), limits.tested_fall())),
            '</tbody></table><p class="sub small">Every ticker at its last close</p>',
            table(["Ticker", "Side", "Close", f"{d['line_days']}-day line", "Volatility"],
                  [[r["ticker"], "above" if r["above"] else "below", f"{r['close']:,.2f}", f"{r['line']:,.2f}", "wild" if r["wild"] else "calm"]
                   for r in d["regime"]], "No prices."),
            '<p class="sub small">Target weights</p>',
            table(["Part", "Ticker", "Share of the account"], [[n, t["ticker"], f"{t['share']:.0%}"] for n, t in d["targets"].items()], "All cash."),
            f'<p class="sub small">{"Orders sent at the open" if real else "Orders it would send at the open"}</p>',
            table(["Order", "Part", "Side", unit, f"Value, {d['currency']}"],
                  [[o["id"], o["part"], o["side"], f"{o['lots']:g}", f"{o['value']:,.0f}"] for o in d["orders"]], "None."),
            '<p class="sub small">Positions in the account</p>',
            table(["Ticker", "Ticket", "Lots", "Entry", "Stop", f"Profit, {d['currency']}"],
                  [[p["ticker"], p["ticket"], f"{p['lots']:g}", f"{p['price']:,.2f}", f"{p['stop']:,.2f}" if p["stop"] else "none", f"{p['profit']:,.2f}"]
                   for p in d["positions"]], "None."),
            '</section><section class="panel"><h2>The last 30 runs</h2>',
            table(["Session", "Ran at", "Result", "Core", "Orders", "Equity"], runs, "No runs yet."), "</section>"]
    return out


def today(d: dict, real: bool, runs: list) -> str:
    rows = [("Account", f"{d['equity']:,.0f} {d['currency']}, holding {holds(d)}" if real else "The bot hasn't traded yet"),
            ("Last run", f"{runs[0][0]}: {runs[0][2]}" if runs else "None")]
    return ('<!-- today --><section class="panel"><h2>Today</h2><table class="settings"><tbody>'
            + "".join(f"<tr><td>{a}</td><td>{html.escape(b)}</td></tr>" for a, b in rows) + "</tbody></table></section><!-- /today -->\n")


def refresh():
    d, real = snapshot()
    runs = last_runs()
    save_section("08_live", section(d, real, runs))
    from alpha import fed_check, kill, review
    fed_check.save_page()
    kill.save_page()
    review.save_page()
    top = cfg.HOME / "dashboard" / "sections" / "00_overview.html"
    if top.exists():
        save_section("00_overview", [today(d, real, runs) + MARK.sub("", top.read_text(encoding="utf-8"))])
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")


if __name__ == "__main__":
    refresh()
