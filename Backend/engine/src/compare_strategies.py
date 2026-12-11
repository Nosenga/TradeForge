"""
Compare every bot strategy on real MT5 history and write an honest report.

Run from Backend/engine/src with the MT5 terminal open and logged in (demo):

    python compare_strategies.py
    python compare_strategies.py --symbols EURUSD XAUUSD --timeframes 1h 4h --strategies 5 6 7 8

It places NO orders. It only reads candles from MT5 (free) and replays them
through backtest.run_backtest, the same code as POST /api/v1/backtest.

Every run uses the same rules so the numbers compare fairly:
  - ATR stops: 2.5 x ATR14 (SMC: its structure stop), take profit 2R
  - spread charged on every trade: the larger of the live MT5 spread and the
    default in backtest.DEFAULT_SPREAD_PIPS
  - strategies 5-8 on M5/M15/H1 only trade with the H4 trend
Results are in R (1R = the amount risked on a trade), so symbols compare.

The history is split in two halves. A setup that only made money in one half
is probably luck; look for positive R in BOTH halves and 30+ trades.

Output: ../../../Docs/strategy-comparison.md and strategy-comparison.csv
"""

import argparse
import csv
import os
import sys
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, "..", ".env"))
os.environ["MARKET_DATA_PROVIDER"] = "mt5"

import backtest as bt          # noqa: E402
import mt5_executor            # noqa: E402
import pro_strategies as pro   # noqa: E402

NAMES = {1: "RSI 30/70", 2: "MACD Cross", 3: "Bollinger", 4: "SMA 20/50", **pro.NAMES}
DOCS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Docs"))
MIN_TRADES = 30


def live_spread_pips(symbol):
    """Current spread in pips from MT5, or None if it can't be read."""
    try:
        mt5 = mt5_executor.ensure_connected()
        info = mt5.symbol_info(mt5_executor.broker_symbol(symbol))
        if info is None or not info.spread:
            return None
        return info.spread * info.point / bt.pip_size(symbol)
    except Exception:
        return None


def load(symbol, timeframe, bars):
    """Up to `bars` closed candles; asks for fewer if MT5 refuses a big request."""
    last = None
    for n in (bars, 10000, 5000, 2000):
        if n > bars:
            continue
        bt.MAX_MT5_CANDLES = n
        bt._history_cache.pop(f"{symbol}:{timeframe}", None)
        try:
            df = bt.load_history(symbol, timeframe)
            if not df.empty:
                return df
        except RuntimeError as e:
            last = e
    raise RuntimeError(f"No MT5 history for {symbol} {timeframe}: {last}")


def r_stats(trades):
    rs = [t["r_multiple"] for t in trades]
    peak = run = dd = 0.0
    for r in rs:
        run += r
        peak = max(peak, run)
        dd = max(dd, peak - run)
    return sum(rs), dd


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--symbols", nargs="+", default=["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD"])
    ap.add_argument("--timeframes", nargs="+", default=["5m", "15m", "1h", "4h"])
    ap.add_argument("--strategies", nargs="+", type=int, default=[1, 2, 3, 4, 5, 6, 7, 8])
    ap.add_argument("--bars", type=int, default=20000, help="candles per symbol/timeframe (max 20000)")
    ap.add_argument("--atr-mult", type=float, default=2.5)
    ap.add_argument("--rr", type=float, default=2.0)
    args = ap.parse_args()

    rows, started = [], time.time()
    for symbol in args.symbols:
        default_sp = bt.DEFAULT_SPREAD_PIPS.get(symbol, 2.0)
        live_sp = live_spread_pips(symbol)
        spread = max(default_sp, live_sp or 0)
        try:
            h4 = load(symbol, "4h", min(args.bars, 20000))
        except Exception as e:
            print(f"!! {symbol}: {e}")
            continue
        for tf in args.timeframes:
            try:
                df = h4 if tf == "4h" else load(symbol, tf, args.bars)
            except Exception as e:
                print(f"!! {symbol} {tf}: {e}")
                continue
            start, end = df.index[0].strftime("%Y-%m-%d"), df.index[-1].strftime("%Y-%m-%d")
            for sid in args.strategies:
                t0 = time.time()
                r = bt.run_backtest(symbol, sid, tf, start, end, history=df, htf_history=h4,
                                    lot_size=0.01, stop_mode="ATR", atr_mult=args.atr_mult,
                                    risk_reward=args.rr, spread_pips=spread, min_confidence=0.0)
                if r.get("error"):
                    print(f"!! {symbol} {tf} {NAMES[sid]}: {r['error']}")
                    continue
                trades = r["trades"]
                half = len(df) // 2
                mid = df.index[min(half, len(df) - 1)].isoformat()
                first = [t for t in trades if t["entry_time"] < mid]
                second = [t for t in trades if t["entry_time"] >= mid]
                total_r, dd_r = r_stats(trades)
                row = {
                    "strategy_id": sid, "strategy": NAMES[sid], "symbol": symbol, "timeframe": tf,
                    "from": r["data_start"][:10], "to": r["data_end"][:10],
                    "spread_pips": round(spread, 1), "trades": r["total_trades"],
                    "win_pct": round(r["win_rate"], 1),
                    "profit_factor": round(r["profit_factor"], 2) if r["profit_factor"] else "",
                    "total_r": round(total_r, 1), "avg_r": round(r["avg_r"], 3),
                    "r_first_half": round(r_stats(first)[0], 1),
                    "r_second_half": round(r_stats(second)[0], 1),
                    "max_dd_r": round(dd_r, 1),
                }
                rows.append(row)
                print(f"{symbol:7} {tf:4} {NAMES[sid]:14} trades {row['trades']:4}  win {row['win_pct']:5}%  "
                      f"R {row['total_r']:7}  avgR {row['avg_r']:6}  halves {row['r_first_half']}/{row['r_second_half']}"
                      f"  ({time.time() - t0:.0f}s)")
    if not rows:
        print("No results. Is MT5 open and logged in?")
        sys.exit(1)
    write_report(rows, args, time.time() - started)


def write_report(rows, args, seconds):
    os.makedirs(DOCS, exist_ok=True)
    with open(os.path.join(DOCS, "strategy-comparison.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    robust = [r for r in rows if r["trades"] >= MIN_TRADES and r["r_first_half"] > 0 and r["r_second_half"] > 0]
    robust.sort(key=lambda r: r["avg_r"], reverse=True)
    head = ("| Strategy | Symbol | TF | Period | Trades | Win % | PF | Total R | Avg R | R 1st half | R 2nd half | Max DD (R) |\n"
            "|---|---|---|---|---|---|---|---|---|---|---|---|\n")

    def line(r):
        return (f"| {r['strategy']} | {r['symbol']} | {r['timeframe']} | {r['from']} to {r['to']} | {r['trades']} | "
                f"{r['win_pct']} | {r['profit_factor'] or '-'} | {r['total_r']} | {r['avg_r']} | "
                f"{r['r_first_half']} | {r['r_second_half']} | {r['max_dd_r']} |\n")

    by_strategy = {}
    for r in rows:
        s = by_strategy.setdefault(r["strategy"], {"trades": 0, "r": 0.0, "pos": 0, "n": 0})
        s["trades"] += r["trades"]
        s["r"] += r["total_r"]
        s["n"] += 1
        s["pos"] += r["total_r"] > 0

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with open(os.path.join(DOCS, "strategy-comparison.md"), "w", encoding="utf-8") as f:
        f.write(f"# Strategy comparison on MT5 history\n\nGenerated {now} by `compare_strategies.py` "
                f"in {seconds / 60:.1f} min. No orders were placed.\n\n")
        f.write(f"Rules for every run: ATR stop {args.atr_mult} x ATR14 (SMC uses its structure stop), "
                f"take profit {args.rr}R, entry at the next candle's open, spread charged (larger of live MT5 "
                f"and default), stop loss assumed first if a candle touches both, no commission or swap. "
                f"Strategies 5-8 on 5m/15m/1h only trade with the H4 trend.\n\n"
                f"R = multiples of the amount risked. Avg R above 0 means the setup made money after spread. "
                f"Past results do not promise future results, and a backtest is the best case: "
                f"live fills and slippage are usually worse.\n\n")
        f.write("## By strategy (all symbols and timeframes)\n\n| Strategy | Runs | Runs with R > 0 | Trades | Total R | Avg R per trade |\n|---|---|---|---|---|---|\n")
        for name, s in sorted(by_strategy.items(), key=lambda kv: kv[1]["r"] / max(kv[1]["trades"], 1), reverse=True):
            f.write(f"| {name} | {s['n']} | {s['pos']} | {s['trades']} | {s['r']:.1f} | "
                    f"{s['r'] / max(s['trades'], 1):.3f} |\n")
        f.write(f"\n## Held up in both halves ({MIN_TRADES}+ trades, positive R in each half)\n\n")
        f.write(head + "".join(line(r) for r in robust) if robust else "None. No setup was profitable in both halves with enough trades.\n")
        f.write("\n\n## Every run\n\n" + head + "".join(line(r) for r in sorted(
            rows, key=lambda r: (r["symbol"], r["timeframe"], r["strategy_id"]))))
    print(f"\nReport: {os.path.join(DOCS, 'strategy-comparison.md')}")


if __name__ == "__main__":
    main()
