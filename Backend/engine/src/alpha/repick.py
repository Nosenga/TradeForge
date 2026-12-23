"""
The quarterly re-pick: choose the sleeves again with only the data available on a date.

    python -m alpha.repick --as-of 2026-09-30

It is the one exception to the training and locked windows. The recent year is the 12 months
ending on the date, and the pick window is the 24 months before that. Prints the roster and saves
it to Alpha/results/repick/<date>.json. It never changes system.yaml.
"""

import argparse
import json

import pandas as pd

from alpha import gates, labels, prices, system
from alpha import settings as cfg

FOLDER = cfg.HOME / "results" / "repick"
MINIMUMS = labels.Minimums(keeps_going=4, snaps_back=8)
MIN_TRADES = {"dip-buy": 10, "breakout": 4}
MOST_SLEEVES, MOST_CORRELATION = 3, 0.6


def windows(day) -> tuple:
    """((pick window), (recent year)) as dates."""
    day = pd.Timestamp(day)
    back = lambda months: day - pd.DateOffset(months=months) + pd.Timedelta(days=1)
    show = lambda d: f"{d:%Y-%m-%d}"
    return (show(back(36)), show(back(12) - pd.Timedelta(days=1))), (show(back(12)), show(day))


def roster(day, bars: dict, s, inst) -> dict:
    """The sleeves the routine picks at the close of `day`. Later rows are cut off first."""
    bars = {t: b.loc[:pd.Timestamp(day)] for t, b in bars.items()}
    pick, recent = windows(day)
    # the prompt asks for no profit factor and no drawdown limit here
    g = gates.Gates(train=pick, locked=recent, min_trades=MIN_TRADES, min_profit_factor=0.0, max_drawdown_ratio=1e9)
    market, rows = bars[s.market]["close"], []
    for t in s.sleeves:
        found = labels.profile(bars[t]["close"], market, *pick, swap_per_year=inst[t]["swap_per_year"], minimums=MINIMUMS)["labels"]
        for f in gates.FAMILIES.values():
            if f.label in found:
                row = gates.screen(t, f, found, bars, g)
                if row["stopped_at"] is None:
                    gates.locked_test(row, bars, g)
                rows.append(row)
    left = [r for r in rows if r["stopped_at"] == gates.PASSED]
    left.sort(key=lambda r: r["locked"].report["return_per_drawdown"] or 0.0, reverse=True)
    daily = lambda r: pd.concat([r[w].equity.pct_change() for w in ("train", "locked")])
    picked = []
    for r in left:
        if len(picked) < MOST_SLEEVES and all(r["ticker"] != p["ticker"] and daily(r).corr(daily(p)) <= MOST_CORRELATION for p in picked):
            picked.append(r)
    stage = lambda r: "recent year" if r["stopped_at"] == "locked test" else r["stopped_at"]
    return {
        "as_of": recent[1], "pick_window": pick, "recent_year": recent,
        "roster": [system.sleeve(r["ticker"], r["family"], r["rule"].settings) for r in picked],
        "candidates": [{"name": f"{r['ticker']} {r['family']}", "result": "picked" if r in picked else
                        "passed, not picked" if r in left else f"stopped at {stage(r)}",
                        "pick_window_return": r["train"].report["total_return"], "pick_window_trades": r["train"].report["trades"],
                        "recent_return": r["locked"].report["total_return"] if r["locked"] else None,
                        "recent_return_per_drawdown": r["locked"].report["return_per_drawdown"] if r["locked"] else None}
                       for r in rows]}


def save(found: dict):
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / f"{found['as_of']}.json").write_text(json.dumps(found, indent=1) + "\n", encoding="utf-8", newline="\n")


def names(found: dict) -> list:
    return [x["name"] for x in found["roster"]]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", required=True, help="a date, like 2026-09-30")
    day = f"{pd.Timestamp(ap.parse_args(argv).as_of):%Y-%m-%d}"
    s = cfg.load()
    tickers = list(dict.fromkeys([s.market, *s.sleeves]))
    bars = prices.live(tickers, day) if day > s.data_end else prices.bars(tickers)
    if bars[s.market].loc[day:day].empty:
        raise SystemExit(f"{day} isn't a finished trading day for {s.market}. Use the last trading day before it.")
    found = roster(day, bars, s, cfg.instruments())
    save(found)
    print(f"Roster as of {day}: {', '.join(names(found)) or 'none'}")
    for c in found["candidates"]:
        print(f"  {c['name']:18} {c['result']}")


if __name__ == "__main__":
    main()
