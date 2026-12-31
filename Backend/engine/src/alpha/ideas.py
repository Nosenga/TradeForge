"""
Prompt 4B: ten sleeve ideas of my own, tested with the same gates as the standard sleeves.

Run from Backend/engine/src:  python -m alpha.ideas
The rules were written down and shown before any of them was tested. Every number has a step,
and the neighbors move each number one step down and one step up, one at a time. An idea that
passes moves to alpha/signals.py; the rest stay here as a record of what was tried. Writes
Alpha/results/ideas.csv, Alpha/reports/ideas.md and the 04b_ideas dashboard section.
"""

import html
import runpy

import pandas as pd

from alpha import asset_study, charts, gates, labels, prices
from alpha import settings as cfg
from alpha.gates import Family
from alpha.signals import _trades, low_close, pullback
from alpha.sleeves import card, write_table
from pro_strategies import true_range

SNAP, KEEP = "SNAPS BACK", "KEEPS GOING"


def lower_closes(data, ticker, down_days, max_days, line, stop):
    b = data[ticker]
    c = b["close"]
    down = (c < c.shift()).rolling(down_days).sum() == down_days
    return _trades(b, ticker, down & labels.above_line(c, line), c > c.shift(), stop, max_days)


def below_band(data, ticker, average, width, max_days, line, stop):
    b = data[ticker]
    c = b["close"]
    mid = c.rolling(average).mean()
    return _trades(b, ticker, (c < mid - width * c.rolling(average).std()) & labels.above_line(c, line),
                   c > mid, stop, max_days)


def weak_close(data, ticker, weak, strong, max_days, line, stop):
    b = data[ticker]
    place = (b["close"] - b["low"]) / (b["high"] - b["low"])       # 0 is the day's low, 1 its high
    return _trades(b, ticker, (place < weak) & labels.above_line(b["close"], line), place > strong, stop, max_days)


def sharp_fall(data, ticker, fall, fall_days, exit_average, max_days, line, stop):
    b = data[ticker]
    c = b["close"]
    return _trades(b, ticker, (c / c.shift(fall_days) - 1 <= -fall) & labels.above_line(c, line),
                   c > c.rolling(exit_average).mean(), stop, max_days)


def momentum(data, ticker, days, rise, leave, line, stop):
    b = data[ticker]
    c = b["close"]
    change = c / c.shift(days) - 1
    return _trades(b, ticker, (change > rise) & labels.above_line(c, line), change < leave, stop)


def two_averages(data, ticker, fast, slow, line, stop):
    b = data[ticker]
    c = b["close"]
    quick, steady = c.rolling(fast).mean(), c.rolling(slow).mean()
    return _trades(b, ticker, (quick > steady) & labels.above_line(c, line), quick < steady, stop)


def calm_breakout(data, ticker, high, low, line, stop):
    b = data[ticker]
    c = b["close"]
    calm = labels.wild_days(c, labels.MARKET_BARS) == 0
    return _trades(b, ticker, (c >= c.rolling(high).max()) & calm & labels.above_line(c, line),
                   c <= c.rolling(low).min(), stop)


def channel(data, ticker, average, ranges, line, stop):
    b = data[ticker]
    c = b["close"]
    mid = c.rolling(average).mean()
    daily = pd.Series(true_range(b), index=b.index).rolling(average).mean()
    return _trades(b, ticker, (c > mid + ranges * daily) & labels.above_line(c, line), c < mid, stop)


def idea(ticker, name, label, signal, text, **numbers):
    """numbers: setting=(value, step)."""
    values = {k: v for k, (v, _) in numbers.items()}
    steps = tuple({k: round(v + way * step, 6)} for k, (v, step) in numbers.items() for way in (-1, 1))
    full = (f"Buy {ticker} at the next open after {text.format(**values)} Only buy while the price is above its "
            f"{values['line']}-day line. Keep a stop at the broker {values['stop']:.0%} below the entry price.")
    return ticker, Family(name, signal, label, values, steps), full


LINE = (200, 50)
IDEAS = [
    idea("USA500", "lower closes", SNAP, lower_closes,
         "{down_days} lower closes in a row. Sell at the next open after the first higher close, or the {max_days}th close in the trade.",
         down_days=(3, 1), max_days=(5, 1), line=LINE, stop=(0.08, 0.02)),
    idea("USA100", "below the band", SNAP, below_band,
         "a close more than {width:g} standard deviations below the {average}-day average. Sell at the next open after a close "
         "above that average, or the {max_days}th close in the trade.",
         average=(20, 5), width=(2.0, 0.5), max_days=(10, 2), line=LINE, stop=(0.08, 0.02)),
    idea("USA30", "weak close", SNAP, weak_close,
         "a close in the bottom {weak:.0%} of the day's range. Sell at the next open after a close above {strong:.0%} of the "
         "day's range, or the {max_days}th close in the trade.",
         weak=(0.20, 0.05), strong=(0.80, 0.05), max_days=(5, 1), line=LINE, stop=(0.06, 0.02)),
    idea("GER40", "low close", SNAP, low_close,
         "the lowest close in {low} days. Sell at the next open after the highest close in {high} days, or the {max_days}th close in the trade.",
         low=(10, 2), high=(5, 1), max_days=(10, 2), line=LINE, stop=(0.08, 0.02)),
    idea("XAUUSD", "pullback", SNAP, pullback,
         "a close at least {drop:.0%} under the highest close in {high} days. Sell at the next open after the highest close in "
         "{exit_high} days, or the {max_days}th close in the trade.",
         drop=(0.03, 0.01), high=(20, 5), exit_high=(10, 2), max_days=(20, 5), line=LINE, stop=(0.06, 0.02)),
    idea("XLE", "sharp fall", SNAP, sharp_fall,
         "a fall of at least {fall:.0%} over {fall_days} days. Sell at the next open after a close above the {exit_average}-day "
         "average, or the {max_days}th close in the trade.",
         fall=(0.05, 0.01), fall_days=(5, 1), exit_average=(5, 1), max_days=(10, 2), line=LINE, stop=(0.10, 0.02)),
    idea("XLK", "momentum", KEEP, momentum,
         "a rise of more than {rise:.0%} over {days} days. Sell at the next open after that change drops below {leave:.0%}.",
         days=(60, 10), rise=(0.10, 0.02), leave=(0.0, 0.02), line=LINE, stop=(0.10, 0.02)),
    idea("USDJPY", "two averages", KEEP, two_averages,
         "a close with the {fast}-day average above the {slow}-day average. Sell at the next open after it falls below.",
         fast=(20, 5), slow=(50, 10), line=LINE, stop=(0.05, 0.01)),
    idea("XLY", "calm breakout", KEEP, calm_breakout,
         "the highest close in {high} days on a calm day (20-day volatility under its one-year median). Sell at the next open "
         "after the lowest close in {low} days.",
         high=(20, 5), low=(10, 2), line=LINE, stop=(0.08, 0.02)),
    idea("XLF", "channel", KEEP, channel,
         "a close more than {ranges:g} average daily ranges above the {average}-day average. Sell at the next open after a "
         "close below that average.",
         average=(20, 5), ranges=(2.0, 0.5), line=LINE, stop=(0.08, 0.02)),
]


def find(s=None) -> tuple:
    s = s or cfg.load()
    g = gates.Gates(train=s.train, locked=s.locked)
    names = asset_study.study(s)[0]["labels"]
    data = {t: b.loc[:s.train[1]] for t, b in prices.bars([i[0] for i in IDEAS]).items()}
    rows = [{**gates.screen(t, f, names[t], data, g), "text": text} for t, f, text in IDEAS]
    left = [r for r in rows if r["stopped_at"] is None]
    if left:
        full = prices.bars([r["ticker"] for r in left])
        for r in left:
            gates.locked_test(r, full, g)
    return rows, names


def write_report(rows):
    md = ["# Claude's sleeve ideas", "",
          "Ten rules, written down before testing. Every gate but the locked test uses 2022 to 2024 only.", ""]
    for r in rows:
        md += [f"## {r['ticker']} {r['family']}: " + ("passed" if r["stopped_at"] == gates.PASSED else f"stopped at {r['stopped_at']}"),
               "", r["text"], ""]
        for title, key in (("Training", "train"), ("Locked test", "locked")):
            if r[key]:
                p = r[key].report
                pf = "no losing trades" if p["profit_factor"] is None else f"profit factor {p['profit_factor']:.2f}"
                md.append(f"- {title}: {p['return_per_year']:+.1%} a year, worst drop {-p['max_drawdown']:.1%}, {p['trades']} trades, {pf}")
        if r["neighbors"]:
            md.append(f"- Neighbors: {sum(n > 0 for n in r['neighbors'])} of {len(r['neighbors'])} made money")
        md.append("")
    (cfg.HOME / "reports" / "ideas.md").write_text("\n".join(md), encoding="utf-8", newline="\n")


def write_section(rows, count):
    notes = {"proposed": "written down before testing", "fits": "its ticker has the right label",
             "profitable": "made money in training after all costs",
             "enough trades": "15 for holds of 10 days or less, otherwise 6", "profit factor": "wins at least 1.3 times losses",
             "neighbors": "still makes money with each number one step up or down",
             "locked test": "made money in 2025 and 2026 too"}
    out = ['<section class="panel"><h2>Claude\'s ideas</h2>'
           '<p class="sub">Ideas left after each gate. All gates but the last use 2022 to 2024 only.</p>',
           charts.bars([(n.capitalize(), c, notes[n]) for n, c in count.items()], "Locked test", show=str)]
    body = ""
    for r in rows:
        p = r["train"].report
        stop = "passed" if r["stopped_at"] == gates.PASSED else f"stopped at {r['stopped_at']}"
        body += (f'<tr><td title="{html.escape(r["text"])}">{r["ticker"]} {r["family"]}</td><td>{stop}</td>'
                 f'<td>{p["return_per_year"]:+.1%}</td><td>{p["max_drawdown"]:.1%}</td><td>{p["trades"]}</td></tr>')
    out.append('<p class="sub small">Every idea in training. Hover a name for its exact rule.</p><div class="scroll"><table><thead><tr>'
               "<th>Idea</th><th>Result</th><th>Return per year</th><th>Max drawdown</th><th>Trades</th></tr></thead>"
               f"<tbody>{body}</tbody></table></div></section>")
    good = [r for r in rows if r["stopped_at"] == gates.PASSED]
    out += ['<div class="pair">'] + [card(r, r["text"]) for r in good] + ["</div>"] if good else []
    (cfg.HOME / "dashboard" / "sections" / "04b_ideas.html").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    rows, names = find()
    count = gates.funnel(rows)
    count = {"proposed": count.pop("candidates"), **count}
    write_table(rows, names, "ideas.csv")
    write_report(rows)
    write_section(rows, count)
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    good = [f"{r['ticker']} {r['family']}" for r in rows if r["stopped_at"] == gates.PASSED]
    print(f"FINGERPRINT P4b: proposed={count['proposed']}, passed training={count['neighbors']}, "
          f"passed locked test={count['locked test']}, passed={'; '.join(good) or 'none'}")


if __name__ == "__main__":
    main()
