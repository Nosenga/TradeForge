"""
Do BTC or SOL earn a place as a sleeve? The gates of Prompt 4, with HFM's crypto costs.

Run from Backend/engine/src:  python -m alpha.crypto_study FOLDER
FOLDER is SignalForge's backend/research_data, which holds HFM's saved SOLUSD candles. BTCUSD comes
from Alpha/data/prices.csv. Research only: nothing here changes system.yaml, my settings or the bot.

Fixed before the first run:
- both families of Prompt 4, with the same settings, neighbors and gates, on bars for all 7 days;
- a cost for every buy and sell of 0.06% for BTC and 0.60% for SOL: half of HFM's usual spread in
  2026, plus slippage for BTC. HFM's saved spreads before 2025 are mostly zero, so they can't be used;
- HFM's overnight rates of December 2026: 7.6% a year for BTC, 10% for SOL.
"""

import argparse
import json
from pathlib import Path

from alpha import gates, ideas_log, labels, prices
from alpha import settings as cfg

COSTS = {"BTCUSD": 0.0006, "SOLUSD": 0.0060}
SWAPS = {"BTCUSD": -0.07638, "SOLUSD": -0.10}


def bars(folder: Path, until: str) -> dict:
    s = cfg.load()
    sol = prices.clean(prices.from_saved("SOLUSD", folder), s, every_day=True)
    out = {**prices.bars(["BTCUSD"]), "SOLUSD": sol[["open", "high", "low", "close"]]}
    return {t: b.loc[:until] for t, b in out.items()}


def screen(folder: Path, costs=None) -> tuple:
    """Training window only. (rows, labels, gates)"""
    s = cfg.load()
    g = gates.Gates(train=s.train, locked=s.locked, costs=COSTS if costs is None else costs, swaps=SWAPS,
                    bars_per_year=labels.EVERY_DAY_BARS)
    data, market = bars(folder, s.train[1]), prices.closes(s.train[1])[s.market]
    names = {t: labels.profile(b["close"], market, *s.train, bars=labels.EVERY_DAY_BARS, swap_per_year=SWAPS[t]) for t, b in data.items()}
    return [gates.screen(t, f, names[t]["labels"], data, g) for t in data for f in gates.FAMILIES.values()], names, g


def show(row) -> str:
    r = row["train"].report
    near = f", neighbors {' '.join(f'{x:+.1%}' for x in row['neighbors'])}" if row["neighbors"] else ""
    factor = "no losses" if r["profit_factor"] is None else f"{r['profit_factor']:.2f}"
    return (f"{row['ticker']} {row['family']:9} {r['return_per_year']:+7.1%} a year, worst drop {r['max_drawdown']:.1%}, {r['trades']} trades, "
            f"{r['win_rate'] or 0:.0%} won, profit factor {factor}{near}. Stopped at: {row['stopped_at'] or 'nothing'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--locked", action="store_true", help="also run the locked test, once, for what passed training")
    args = ap.parse_args()
    s = cfg.load()
    rows, names, g = screen(args.folder)
    for t, p in names.items():
        print(f"{t}: {', '.join(p['labels']) or 'no label'} ({json.dumps({k: p[k] for k in ('keeps_going', 'keeps_going_events', 'snaps_back', 'snaps_back_events', 'correlation')}, default=str)})")
    for r in rows:
        print("  " + show(r))
    if not args.locked:
        return
    for r in rows:
        if r["stopped_at"] is None:
            gates.locked_test(r, bars(args.folder, s.data_end), g)
            k = r["locked"].report
            print(f"LOCKED {r['ticker']} {r['family']}: {k['return_per_year']:+.1%} a year, worst drop {k['max_drawdown']:.1%}, {k['trades']} trades: {r['stopped_at']}")
        a, b = r["train"].report, r["locked"].report if r["locked"] else {}
        ideas_log.log("crypto", f"{r['ticker']} {r['family']}", f"Prompt 4's {r['family']} on {r['ticker']} with HFM's crypto costs",
                      r["stopped_at"] == gates.PASSED, r["stopped_at"], train_return_per_drawdown=a["return_per_drawdown"],
                      train_return_per_year=a["return_per_year"], train_max_drawdown=a["max_drawdown"],
                      locked_return_per_year=b.get("return_per_year"), locked_max_drawdown=b.get("max_drawdown"))


if __name__ == "__main__":
    main()
