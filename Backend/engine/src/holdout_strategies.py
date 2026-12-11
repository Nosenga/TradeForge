"""
Held-out test of the strategies with optional filters and exits, on MT5 history.

Run from Backend/engine/src with the MT5 terminal open and logged in (demo):

    python holdout_strategies.py              # the setups that looked promising
    python holdout_strategies.py --all        # every symbol and timeframe (slower)

It places NO orders. How it avoids fooling itself:
  1. Each symbol/timeframe history is split by time: the OLDER 70% is for tuning,
     the NEWEST 30% is held out and never used to choose anything.
  2. On the tuning part, every variant below is tried and the one with the best
     average R (30+ trades) is picked per strategy. If none has 30 trades, the
     plain baseline is kept.
  3. Only then is the picked variant (and the baseline, for comparison) run on the
     held-out 30%. Every combination is reported, good or bad, and small samples
     are flagged.

Variants (ATR stop 2.5 x ATR14, SMC uses its structure stop):
  base             TP 2R
  session          + only enter 07:00-21:00 UTC (London and New York)
  spread           + skip when spread > 10% of ATR14
  be1              + stop to breakeven at +1R
  trail            no TP, stop trails 2.5 x ATR14 behind the best price
  partial_be       close half at +1R and move the stop to breakeven, rest TP 2R
  ses_spr          session + spread
  ses_spr_be1      session + spread + be1
  ses_spr_trail    session + spread + trail
  ses_spr_partial  session + spread + partial_be

Output: ../../../Docs/strategy-holdout.md and strategy-holdout.csv
"""

import argparse
import csv
import math
import os
import sys
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, "..", ".env"))
os.environ["MARKET_DATA_PROVIDER"] = "mt5"

import pandas as pd                       # noqa: E402

import backtest as bt                     # noqa: E402
from compare_strategies import NAMES, live_spread_pips, load   # noqa: E402

DOCS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Docs"))
TUNE_SHARE = 0.70
MIN_TRADES = 30

SES = {"session": "london_ny"}
SPR = {"max_spread_atr": 0.10}
BE1 = {"breakeven_r": 1.0}
TRAIL = {"trail_atr": 2.5, "risk_reward": 0}
PARTIAL = {"partial_r": 1.0, "partial_frac": 0.5, "breakeven_r": 1.0}
VARIANTS = {
    "base": {},
    "session": SES,
    "spread": SPR,
    "be1": BE1,
    "trail": TRAIL,
    "partial_be": PARTIAL,
    "ses_spr": {**SES, **SPR},
    "ses_spr_be1": {**SES, **SPR, **BE1},
    "ses_spr_trail": {**SES, **SPR, **TRAIL},
    "ses_spr_partial": {**SES, **SPR, **PARTIAL},
}
FOCUS = [("XAUUSD", "4h"), ("XAUUSD", "1h"), ("XAUUSD", "15m"), ("XAUUSD", "5m"),
         ("GBPUSD", "4h"), ("EURUSD", "15m"), ("BTCUSD", "5m")]
ALL_SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD"]
ALL_TFS = ["5m", "15m", "1h", "4h"]


def stats(trades):
    rs = [t["r_multiple"] for t in trades]
    n = len(rs)
    if not n:
        return {"n": 0, "win": 0.0, "total_r": 0.0, "avg_r": 0.0, "pf": None, "t": 0.0, "dd": 0.0,
                "buy_r": 0.0, "sell_r": 0.0}
    mean = sum(rs) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0.0
    gain, loss = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    peak = run = dd = 0.0
    for r in rs:
        run += r
        peak = max(peak, run)
        dd = max(dd, peak - run)
    return {"n": n, "win": 100 * sum(r > 0 for r in rs) / n, "total_r": sum(rs), "avg_r": mean,
            "pf": gain / loss if loss else None, "t": mean / (sd / math.sqrt(n)) if sd else 0.0, "dd": dd,
            "buy_r": sum(t["r_multiple"] for t in trades if t["side"] == "BUY"),
            "sell_r": sum(t["r_multiple"] for t in trades if t["side"] == "SELL")}


def sample_flag(n):
    if n < MIN_TRADES:
        return "too few trades"
    if n < 100:
        return "small sample"
    return ""


def run(symbol, sid, tf, df, start, sigs, spread, params):
    kw = {"stop_mode": "ATR", "atr_mult": 2.5, "risk_reward": 2.0, **params}
    r = bt.run_backtest(symbol, sid, tf, start, "2100-01-01", history=df, lot_size=0.01,
                        spread_pips=spread, min_confidence=0.0, precomputed=sigs, **kw)
    return [] if r.get("error") else r["trades"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="every symbol x timeframe, not just the focus list")
    ap.add_argument("--strategies", nargs="+", type=int, default=[5, 6, 7, 8])
    ap.add_argument("--bars", type=int, default=20000)
    args = ap.parse_args()

    combos = [(s, t) for s in ALL_SYMBOLS for t in ALL_TFS] if args.all else FOCUS
    picks, variant_rows, started = [], [], time.time()
    h4_cache, spread_cache = {}, {}
    for symbol, tf in combos:
        try:
            if symbol not in h4_cache:
                h4_cache[symbol] = load(symbol, "4h", args.bars)
                live = live_spread_pips(symbol)
                spread_cache[symbol] = max(bt.DEFAULT_SPREAD_PIPS.get(symbol, 2.0), live or 0)
            h4 = h4_cache[symbol]
            df = h4 if tf == "4h" else load(symbol, tf, args.bars)
        except Exception as e:
            print(f"!! {symbol} {tf}: {e}")
            continue
        spread = spread_cache[symbol]
        split_ts = df.index[int(len(df) * TUNE_SHARE)]
        tune_df = df[df.index < split_ts]
        move = 100 * (df["close"].iloc[-1] / df.loc[split_ts:, "open"].iloc[0] - 1)
        for sid in args.strategies:
            t0 = time.time()
            sigs = bt.signals_by_time(sid, df, symbol, tf, htf_history=h4)
            tune, test = {}, {}
            for name, params in VARIANTS.items():
                tune[name] = stats(run(symbol, sid, tf, tune_df, tune_df.index[0], sigs, spread, params))
                test[name] = stats(run(symbol, sid, tf, df, split_ts, sigs, spread, params))
                variant_rows.append({"symbol": symbol, "timeframe": tf, "strategy": NAMES[sid], "variant": name,
                                     "tune_trades": tune[name]["n"], "tune_avg_r": round(tune[name]["avg_r"], 3),
                                     "test_trades": test[name]["n"], "test_avg_r": round(test[name]["avg_r"], 3),
                                     "test_total_r": round(test[name]["total_r"], 1)})
            eligible = [v for v in VARIANTS if tune[v]["n"] >= MIN_TRADES]
            chosen = max(eligible, key=lambda v: tune[v]["avg_r"]) if eligible else "base"
            p, b = test[chosen], test["base"]
            picks.append({
                "symbol": symbol, "timeframe": tf, "strategy": NAMES[sid], "strategy_id": sid,
                "tune_from": str(tune_df.index[0].date()), "test_from": str(split_ts.date()),
                "test_to": str(df.index[-1].date()), "market_move_pct": round(move, 1),
                "spread_pips": round(spread, 1), "picked": chosen,
                "tune_trades": tune[chosen]["n"], "tune_avg_r": round(tune[chosen]["avg_r"], 3),
                "test_trades": p["n"], "test_win_pct": round(p["win"], 1),
                "test_pf_r": round(p["pf"], 2) if p["pf"] else "",
                "test_total_r": round(p["total_r"], 1), "test_avg_r": round(p["avg_r"], 3),
                "test_t": round(p["t"], 2), "test_dd_r": round(p["dd"], 1),
                "test_buy_r": round(p["buy_r"], 1), "test_sell_r": round(p["sell_r"], 1),
                "base_test_trades": b["n"], "base_test_avg_r": round(b["avg_r"], 3),
                "base_test_total_r": round(b["total_r"], 1),
                "flag": sample_flag(p["n"]),
            })
            x = picks[-1]
            print(f"{symbol:7} {tf:4} {NAMES[sid]:14} picked {chosen:16} tune {x['tune_avg_r']:+.3f}R/{x['tune_trades']:4}  "
                  f"TEST {x['test_avg_r']:+.3f}R x {x['test_trades']:4} = {x['test_total_r']:+7.1f}R  "
                  f"(base {x['base_test_avg_r']:+.3f})  {x['flag']}  ({time.time() - t0:.0f}s)")
    if not picks:
        print("No results. Is MT5 open and logged in?")
        sys.exit(1)
    write_report(picks, variant_rows, args, time.time() - started)


def _table(rows, cols):
    out = "| " + " | ".join(h for h, _ in cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        out += "| " + " | ".join(str(f(r)) for _, f in cols) + " |\n"
    return out


def write_report(picks, variant_rows, args, seconds):
    os.makedirs(DOCS, exist_ok=True)
    for name, rows in (("strategy-holdout.csv", picks), ("strategy-holdout-variants.csv", variant_rows)):
        with open(os.path.join(DOCS, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    n_tests = len(picks)
    tot_p = sum(p["test_total_r"] for p in picks)
    tot_b = sum(p["base_test_total_r"] for p in picks)
    tr_p = sum(p["test_trades"] for p in picks)
    tr_b = sum(p["base_test_trades"] for p in picks)
    solid = [p for p in picks if p["test_trades"] >= MIN_TRADES and p["test_avg_r"] > 0 and p["tune_avg_r"] > 0]
    strong = [p for p in solid if p["test_t"] >= 2]

    by_var = {}
    for r in variant_rows:
        v = by_var.setdefault(r["variant"], {"tn": 0, "tr": 0.0, "sn": 0, "sr": 0.0, "pos": 0, "runs": 0})
        v["tn"] += r["tune_trades"]
        v["tr"] += r["tune_avg_r"] * r["tune_trades"]
        v["sn"] += r["test_trades"]
        v["sr"] += r["test_total_r"]
        v["runs"] += 1
        v["pos"] += r["test_total_r"] > 0

    cols = [("Strategy", lambda p: p["strategy"]), ("Symbol", lambda p: p["symbol"]), ("TF", lambda p: p["timeframe"]),
            ("Picked on tuning", lambda p: p["picked"]), ("Tuning avg R", lambda p: p["tune_avg_r"]),
            ("Test period", lambda p: f"{p['test_from']} to {p['test_to']}"),
            ("Test trades", lambda p: p["test_trades"]), ("Win %", lambda p: p["test_win_pct"]),
            ("PF (R)", lambda p: p["test_pf_r"] or "-"), ("Test total R", lambda p: p["test_total_r"]),
            ("Test avg R", lambda p: p["test_avg_r"]), ("t", lambda p: p["test_t"]),
            ("Max DD (R)", lambda p: p["test_dd_r"]), ("Buy R / Sell R", lambda p: f"{p['test_buy_r']} / {p['test_sell_r']}"),
            ("Baseline test avg R", lambda p: p["base_test_avg_r"]), ("Market move %", lambda p: p["market_move_pct"]),
            ("Note", lambda p: p["flag"])]

    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    with open(os.path.join(DOCS, "strategy-holdout.md"), "w", encoding="utf-8") as f:
        f.write(f"# Held-out strategy test on MT5 history\n\nGenerated {now} by `holdout_strategies.py` in "
                f"{seconds / 60:.1f} min. No orders were placed.\n\n")
        f.write(f"Method: each history is split by time. Variants are chosen on the older {int(TUNE_SHARE * 100)}% "
                f"(tuning) and judged only on the newest {100 - int(TUNE_SHARE * 100)}% (test), which played no part "
                f"in the choice. ATR stop 2.5 x ATR14, entry at the next candle's open, spread charged, stop first if a "
                f"candle touches several levels, no commission or swap. Results in R (multiples of the amount risked).\n\n")
        f.write(f"How to read it: **t** is average R divided by its standard error. Around 2 or more is unlikely to be "
                f"pure luck for ONE test, but {n_tests} combinations were tested here, so about "
                f"{max(1, round(n_tests * 0.025))} could reach t 2 by chance alone. Under {MIN_TRADES} trades means "
                f"nothing; under 100 is a weak sign. **Market move %** is the price change over the test period: "
                f"trend strategies on a market that rose strongly mostly made money from buys (see Buy R / Sell R).\n\n")
        f.write("## Summary\n\n")
        f.write(f"- Picked variants on the held-out data: {tr_p} trades, **{tot_p:+.1f}R** "
                f"({tot_p / max(tr_p, 1):+.3f}R per trade)\n")
        f.write(f"- Plain baseline on the same data: {tr_b} trades, **{tot_b:+.1f}R** ({tot_b / max(tr_b, 1):+.3f}R per trade)\n")
        f.write(f"- Combinations positive in both tuning and test with {MIN_TRADES}+ test trades: "
                f"**{len(solid)} of {n_tests}**, of which {len(strong)} have t >= 2\n\n")
        f.write("## Does each filter or exit help? (all combinations, no picking)\n\n")
        f.write(_table(sorted(by_var.items(), key=lambda kv: list(VARIANTS).index(kv[0])), [
            ("Variant", lambda kv: kv[0]),
            ("Tuning avg R", lambda kv: f"{kv[1]['tr'] / max(kv[1]['tn'], 1):+.3f}"),
            ("Test trades", lambda kv: kv[1]["sn"]),
            ("Test avg R", lambda kv: f"{kv[1]['sr'] / max(kv[1]['sn'], 1):+.3f}"),
            ("Test total R", lambda kv: f"{kv[1]['sr']:+.1f}"),
            ("Runs positive on test", lambda kv: f"{kv[1]['pos']} of {kv[1]['runs']}"),
        ]))
        f.write(f"\n## Held up out of sample ({MIN_TRADES}+ test trades, positive in tuning and test)\n\n")
        f.write(_table(sorted(solid, key=lambda p: p["test_t"], reverse=True), cols) if solid
                else "None.\n")
        f.write("\n## Every combination (picked variant on the held-out test)\n\n")
        f.write(_table(sorted(picks, key=lambda p: (p["symbol"], p["timeframe"], p["strategy_id"])), cols))
        f.write("\nFull per-variant numbers: `Docs/strategy-holdout-variants.csv`.\n")
    print(f"\nReport: {os.path.join(DOCS, 'strategy-holdout.md')}")


if __name__ == "__main__":
    main()
