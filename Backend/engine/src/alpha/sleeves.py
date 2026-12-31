"""
Prompt 4: find the sleeves, smaller strategies that fit how their ticker moves.

Run from Backend/engine/src:  python -m alpha.sleeves
Every sleeve ticker is tried with both families. Prices after the training window are only
loaded for the ones that pass every earlier gate. Writes Alpha/results/sleeves.csv,
Alpha/reports/sleeves.md and the 04_sleeves dashboard section.
"""

import html
import runpy

import pandas as pd

from alpha import asset_study, charts, gates, prices
from alpha import settings as cfg
from alpha.core import chained

COLUMNS = ["return_per_year", "max_drawdown", "return_per_drawdown", "total_return", "trades", "win_rate",
           "average_win", "average_loss", "profit_factor", "average_days_held", "time_in_market"]


def find(s=None) -> tuple:
    s = s or cfg.load()
    g = gates.Gates(train=s.train, locked=s.locked)
    names = asset_study.study(s)[0]["labels"]
    training = {t: b.loc[:s.train[1]] for t, b in prices.bars(s.sleeves).items()}
    rows = [gates.screen(t, f, names[t], training, g) for f in gates.FAMILIES.values() for t in s.sleeves]
    left = [r for r in rows if r["stopped_at"] is None]
    if left:
        full = prices.bars([r["ticker"] for r in left])
        for r in left:
            gates.locked_test(r, full, g)
    return rows, names


def rules(ticker, family, settings=None) -> str:
    if family == "trend hold":
        return (f"Hold {ticker} from the next open after a close above its {settings['line']}-day average, and cash from the next open after a close "
                "at or below it. There is no stop.")
    if family not in gates.FAMILIES:
        from alpha import ideas
        return next(text for t, f, text in ideas.IDEAS if (t, f.name) == (ticker, family))
    p = {**gates.FAMILIES[family].settings, **(settings or {})}
    if family == "dip-buy":
        return (f"Buy {ticker} at the next open after a day when its RSI(2) closes below {p['rsi_below']} while the price "
                f"is above its {p['line']}-day line. Sell at the next open after a close above the {p['exit_average']}-day "
                f"average, or after the {p['max_days']}th close in the trade, whichever comes first. "
                f"Keep a stop at the broker {p['stop']:.0%} below the entry price.")
    return (f"Buy {ticker} at the next open after its highest close in {p['high']} days while the price is above its "
            f"{p['line']}-day line. Sell at the next open after its lowest close in {p['low']} days, or after a close "
            f"below the {p['line']}-day line. Keep a stop at the broker {p['stop']:.0%} below the entry price.")


def write_table(rows, names, file="sleeves.csv"):
    out = []
    for r in rows:
        line = {"ticker": r["ticker"], "family": r["family"], "labels": " | ".join(names[r["ticker"]]),
                "stopped_at": r["stopped_at"]}
        for window in ("train", "locked"):
            line |= {f"{window}_{c}": r[window].report[c] if r[window] else None for c in COLUMNS}
        line["worst_neighbor_return"] = min(r["neighbors"]) if r["neighbors"] else None
        out.append(line)
    pd.DataFrame(out).to_csv(cfg.HOME / "results" / file, index=False,
                             float_format="%.6g", encoding="utf-8", lineterminator="\n")


def write_report(rows, count):
    good = [r for r in rows if r["stopped_at"] == gates.PASSED]
    lost = [r for r in rows if r["stopped_at"] == "locked test"]
    md = ["# The sleeves", "", f"{count['candidates']} candidates were tested and {len(good)} passed every gate.", ""]
    for r in good:
        a, b = r["train"].report, r["locked"].report
        md += [f"## {r['ticker']} {r['family']}", "",
               f"{rules(r['ticker'], r['family'])} In training it made {a['return_per_year']:+.1%} a year over "
               f"{a['trades']} trades with a worst drop of {-a['max_drawdown']:.1%}. In the locked test it made "
               f"{b['return_per_year']:+.1%} a year over {b['trades']} trades with a worst drop of {-b['max_drawdown']:.1%}.", ""]
    if lost:
        md += ["## Failed only the locked test", ""] + [
            f"- {r['ticker']} {r['family']}: {r['locked'].report['return_per_year']:+.1%} a year, "
            f"worst drop {-r['locked'].report['max_drawdown']:.1%}" for r in lost] + [""]
    (cfg.HOME / "reports" / "sleeves.md").write_text("\n".join(md), encoding="utf-8", newline="\n")


def card(r, text) -> str:
    show = [("Trades", "trades", "{:d}"), ("Win rate", "win_rate", "{:.0%}"), ("Average win", "average_win", "{:+.1%}"),
            ("Average loss", "average_loss", "{:+.1%}"), ("Profit factor", "profit_factor", "{:.2f}"),
            ("Return per year", "return_per_year", "{:+.1%}"), ("Max drawdown", "max_drawdown", "{:.1%}")]
    cell = lambda w, key, f: "none" if r[w].report[key] is None else f.format(r[w].report[key])
    body = "".join(f"<tr><td>{name}</td><td></td><td>{cell('train', k, f)}</td><td>{cell('locked', k, f)}</td></tr>"
                   for name, k, f in show)
    name = f"{r['ticker']} {r['family']}"
    return (f'<section class="panel"><h2>{html.escape(name)}</h2>'
            f'<p class="rules">{html.escape(text)}</p>'
            f"<table><thead><tr><th></th><th></th><th>Training</th><th>Locked test</th></tr></thead><tbody>{body}</tbody></table>"
            '<p class="sub small">$100,000 on this sleeve alone, after all costs</p>'
            + charts.line_chart({name: chained([r["train"], r["locked"]])}, {name: "#3987e5"},
                                shade=(r["locked"].equity.index[0], "locked test")) + "</section>")


def write_section(rows, count, s):
    g = gates.Gates(s.train, s.locked)
    notes = {"candidates": "every sleeve ticker with both families",
             "fits": "snaps back for a dip-buy, keeps going for a breakout",
             "profitable": "made money in training after all costs",
             "enough trades": f"at least {g.min_trades['dip-buy']} dip-buys or {g.min_trades['breakout']} breakouts",
             "profit factor": f"wins at least {g.min_profit_factor} times losses",
             "neighbors": "still makes money with each setting changed",
             "locked test": "made money in 2025 and 2026 too, without a much deeper drop"}
    good = [r for r in rows if r["stopped_at"] == gates.PASSED]
    out = ['<section class="panel"><h2>How many sleeves survive the gates?</h2>'
           '<p class="sub">Candidates left after each gate. All gates but the last use 2022 to 2024 only.</p>',
           charts.bars([(n.capitalize(), c, notes[n]) for n, c in count.items()], "Locked test", show=str), "</section>"]
    out += ['<div class="pair">'] + [card(r, rules(r["ticker"], r["family"])) for r in good] + ["</div>"] if good else []
    (cfg.HOME / "dashboard" / "sections" / "04_sleeves.html").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    s = cfg.load()
    rows, names = find(s)
    count = gates.funnel(rows)
    write_table(rows, names)
    write_report(rows, count)
    write_section(rows, count, s)
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    good = [f"{r['ticker']} {r['family']}" for r in rows if r["stopped_at"] == gates.PASSED]
    print("FINGERPRINT P4: " + ", ".join(f"{n}={c}" for n, c in count.items()) + f", passed={'; '.join(good) or 'none'}")


if __name__ == "__main__":
    main()
