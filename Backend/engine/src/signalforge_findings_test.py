"""
Held-out check of three SignalForge findings on TradeForge's own backtester.

Run from Backend/engine/src (no MT5 needed, places NO orders):

    python signalforge_findings_test.py
    python signalforge_findings_test.py --data "C:/path/to/research_data/mt5"

Data: the MT5 history SignalForge already downloaded (UTC open times, bid OHLC and the
spread MT5 recorded for every candle, in price). Reading those CSVs means MT5 is not
touched at all. H4 gold before 2017-10-11 is really daily candles in MT5, so it is dropped.

Findings checked, live bot settings (ATR stop 2.5 x ATR14, TP 2R, skip when spread >
10% of ATR14, 0.01 lots):
  1. Scale-out exit on XAUUSD 4h EMA Pullback: close half at 1R, stop to entry, rest to 2R.
  2. News guard: no entries from 30 min before to 60 min after high-impact USD news.
     There is no free historical ForexFactory calendar on this machine, so two proxies
     bracket it: "NFP" (first Friday 08:30 New York, the biggest gold mover) and "broad"
     (every weekday 08:30 New York plus Wednesday 14:00 New York, far more than the real
     high-impact list). Neither is the real calendar; read them as a range.
  3. XAUUSD 15m Auto with the recorded spread per candle (never below the 34-pip floor)
     and at 1.5x the floor.

Same honesty rules as holdout_strategies.py: older 70% / newest 30% by time, nothing is
picked on the newest 30%, every row is shown.

Output: ../../../Docs/signalforge-findings.md
"""

import argparse
import math
import os
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("MARKET_DATA_PROVIDER", "mt5")

import pandas as pd                       # noqa: E402

import backtest as bt                     # noqa: E402
import news_guard                         # noqa: E402

DEFAULT_DATA = os.path.normpath(os.path.join(HERE, "..", "..", "..", "..", "lazy-trader-hub", "backend",
                                             "research_data", "mt5"))
DOCS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "Docs"))
TRUE_H4_FROM = "2017-10-11"
TUNE_SHARE = 0.70
FLOOR_PIPS = 34.0                         # $0.34, the spread floor used everywhere for gold
LIVE = {"stop_mode": "ATR", "atr_mult": 2.5, "risk_reward": 2.0, "max_spread_atr": 0.10}
SCALE_OUT = {"partial_r": 1.0, "partial_frac": 0.5, "breakeven_r": 1.0}
NAMES = {6: "EMA Pullback", 8: "Auto (regime)", 5: "EMA Trend"}


def load_csv(folder, symbol, tf):
    name = {"15m": "15min"}.get(tf, tf)
    df = pd.read_csv(os.path.join(folder, f"{symbol}_{name}.csv"), parse_dates=["time"])
    df = df.rename(columns={"time": "timestamp"}).set_index("timestamp").sort_index()
    df = df[~df.index.duplicated()]
    df["volume"] = 0.0
    if tf == "4h":
        df = df[df.index >= TRUE_H4_FROM]
    return df


# ---------------------------------------------------------------- news proxies
def _ny_to_utc(days, hh, mm):
    local = pd.DatetimeIndex([pd.Timestamp(d) + pd.Timedelta(hours=hh, minutes=mm) for d in days])
    return local.tz_localize("America/New_York", nonexistent="shift_forward", ambiguous=False) \
                .tz_convert("UTC").tz_localize(None)


def news_proxy(kind, start, end):
    days = pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize(), freq="D")
    if kind == "nfp":
        first_fri = [d for d in days if d.weekday() == 4 and d.day <= 7]
        return _ny_to_utc(first_fri, 8, 30)
    weekdays = [d for d in days if d.weekday() < 5]
    weds = [d for d in days if d.weekday() == 2]
    return _ny_to_utc(weekdays, 8, 30).append(_ny_to_utc(weds, 14, 0)).sort_values()


def skipper(event_times):
    ev = pd.DatetimeIndex(event_times).sort_values()
    before = pd.Timedelta(minutes=news_guard.before_minutes())
    after = pd.Timedelta(minutes=news_guard.after_minutes())

    def skip(ts):
        k = ev.searchsorted(ts - after)
        return k < len(ev) and ev[k] <= ts + before
    return skip


# ---------------------------------------------------------------- stats
def stats(trades):
    rs = [t["r_multiple"] for t in trades]
    n = len(rs)
    if not n:
        return {"n": 0, "win": 0.0, "avg": 0.0, "total": 0.0, "t": 0.0, "dd": 0.0}
    mean = sum(rs) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0.0
    peak = run = dd = 0.0
    for r in rs:
        run += r
        peak = max(peak, run)
        dd = max(dd, peak - run)
    return {"n": n, "win": 100 * sum(r > 0.05 for r in rs) / n, "avg": mean, "total": sum(rs),
            "t": mean / (sd / math.sqrt(n)) if sd else 0.0, "dd": dd}


def run(symbol, sid, tf, df, start, sigs, spread_pips, extra):
    kw = {**LIVE, **extra}
    r = bt.run_backtest(symbol, sid, tf, start, "2100-01-01", history=df, lot_size=0.01,
                        spread_pips=spread_pips, min_confidence=0.0, precomputed=sigs, **kw)
    if r.get("error"):
        raise RuntimeError(r["error"])
    return r["trades"], r["signals_skipped"]


def study(folder, symbol, tf, sid, variants):
    h4 = load_csv(folder, symbol, "4h")
    df = h4 if tf == "4h" else load_csv(folder, symbol, tf)
    split = df.index[int(len(df) * TUNE_SHARE)]
    tune_df = df[df.index < split]
    sigs = bt.signals_by_time(sid, df, symbol, tf, htf_history=h4)
    real = df["spread"]
    nfp = skipper(news_proxy("nfp", df.index[0], df.index[-1]))
    broad = skipper(news_proxy("broad", df.index[0], df.index[-1]))
    ctx = {"real": real, "nfp": nfp, "broad": broad}
    rows = []
    for name, build in variants.items():
        spread_pips, extra = build(ctx)
        a, _ = run(symbol, sid, tf, tune_df, tune_df.index[0], sigs, spread_pips, extra)
        b, skipped = run(symbol, sid, tf, df, split, sigs, spread_pips, extra)
        rows.append({"variant": name, "tune": stats(a), "test": stats(b), "skipped": skipped})
        x = rows[-1]
        print(f"{symbol} {tf} {NAMES[sid]:13} {name:34} tune {x['tune']['avg']:+.3f}R x{x['tune']['n']:4}  "
              f"test {x['test']['avg']:+.3f}R x{x['test']['n']:4} win {x['test']['win']:.0f}% t {x['test']['t']:.2f}")
    return {"symbol": symbol, "tf": tf, "sid": sid, "from": df.index[0], "split": split, "to": df.index[-1],
            "median_spread_pips": real.median() / bt.pip_size(symbol), "rows": rows}


V4H = {
    "Current exit (TP 2R)": lambda c: (FLOOR_PIPS, {}),
    "Scale-out (half at 1R, BE, rest 2R)": lambda c: (FLOOR_PIPS, SCALE_OUT),
    "Current exit, recorded spread": lambda c: (FLOOR_PIPS, {"spread_series": c["real"]}),
    "Scale-out, recorded spread": lambda c: (FLOOR_PIPS, {**SCALE_OUT, "spread_series": c["real"]}),
    "Current exit + news guard (NFP proxy)": lambda c: (FLOOR_PIPS, {"skip_entry": c["nfp"]}),
    "Current exit + news guard (broad proxy)": lambda c: (FLOOR_PIPS, {"skip_entry": c["broad"]}),
}
V15 = {
    "Flat 34-pip spread (old test)": lambda c: (FLOOR_PIPS, {}),
    "Recorded spread per candle": lambda c: (FLOOR_PIPS, {"spread_series": c["real"]}),
    "Spread x1.5 (51 pips)": lambda c: (FLOOR_PIPS * 1.5, {}),
    "Recorded spread + news (NFP proxy)": lambda c: (FLOOR_PIPS, {"spread_series": c["real"], "skip_entry": c["nfp"]}),
    "Recorded spread + news (broad proxy)": lambda c: (FLOOR_PIPS, {"spread_series": c["real"], "skip_entry": c["broad"]}),
    "Recorded spread, no spread filter": lambda c: (FLOOR_PIPS, {"spread_series": c["real"], "max_spread_atr": None}),
}


def table(res):
    out = (f"Data {res['from'].date()} to {res['to'].date()}; older 70% to {res['split'].date()}, newest 30% after. "
           f"Median recorded spread {res['median_spread_pips']:.0f} pips (floor {FLOOR_PIPS:.0f}).\n\n"
           "| Variant | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | Total R | t | Max DD R | "
           "Entries skipped (spread / news) |\n|---|---|---|---|---|---|---|---|---|\n")
    for r in res["rows"]:
        a, b, s = r["tune"], r["test"], r["skipped"]
        out += (f"| {r['variant']} | {a['n']} / {a['avg']:+.3f} | {b['n']} | {b['win']:.1f} | {b['avg']:+.3f} | "
                f"{b['total']:+.1f} | {b['t']:.2f} | {b['dd']:.1f} | {s['spread']} / {s['news']} |\n")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=DEFAULT_DATA)
    args = ap.parse_args()
    results = [
        study(args.data, "XAUUSD", "4h", 6, V4H),
        study(args.data, "XAUUSD", "4h", 8, V4H),
        study(args.data, "XAUUSD", "15m", 8, V15),
    ]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    os.makedirs(DOCS, exist_ok=True)
    path = os.path.join(DOCS, "signalforge-findings.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# SignalForge findings on TradeForge's backtester\n\nGenerated {now} by "
                f"`signalforge_findings_test.py`. No orders, MT5 not touched (reads SignalForge's saved MT5 "
                f"history). Live bot settings: ATR stop 2.5 x ATR14, TP 2R, skip when spread > 10% of ATR14. "
                f"Win = R above +0.05 (a break-even exit is not a win). Nothing below was picked on the newest "
                f"30%.\n\nNews proxies: NFP = first Friday 08:30 New York; broad = every weekday 08:30 New York "
                f"plus Wednesday 14:00 New York. Window {news_guard.before_minutes()} min before to "
                f"{news_guard.after_minutes()} min after.\n\n")
        for res in results:
            f.write(f"## {res['symbol']} {res['tf']} {NAMES[res['sid']]}\n\n{table(res)}\n")
    print(f"\nReport: {path}")


if __name__ == "__main__":
    main()
