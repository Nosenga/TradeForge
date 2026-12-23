"""
Research prices: Alpha/data/prices.csv (date, ticker, open, high, low, close, spread).

Run from Backend/engine/src with MT5 open:
    python -m alpha.prices                    download the study tickers the file doesn't have
    python -m alpha.prices --add US100.F      download one more HFM index without adding it to the study
    python -m alpha.prices --saved FOLDER     fill it from SignalForge's saved H4 files instead

Read-only for MetaTrader: it asks for candles and swap rates and never sends an order.
Tickers already in the file are never downloaded again, so results don't change.
"""

import argparse
import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from alpha import settings as cfg

COLUMNS = ["date", "ticker", "open", "high", "low", "close", "spread"]
JUMP = 0.20
LIVE = cfg.HOME / "data" / "live_prices.csv"


def load(path=None) -> pd.DataFrame:
    path = Path(path or cfg.PRICES)
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    return pd.read_csv(path, parse_dates=["date"])


def closes(until: str, path=None) -> dict:
    """{ticker: close series} up to and including `until`; later rows are dropped on loading."""
    df = load(path)
    df = df[df["date"] <= pd.Timestamp(until)]
    return {t: g.set_index("date")["close"].sort_index() for t, g in df.groupby("ticker")}


def bars(tickers, path=None) -> dict:
    """{ticker: open/high/low/close by day} for the backtester. CASH has no bars."""
    df = load(path)
    out = {t: df[df["ticker"] == t].set_index("date")[["open", "high", "low", "close"]].sort_index()
           for t in dict.fromkeys(tickers) if t != cfg.CASH}
    empty = [t for t, d in out.items() if d.empty]
    if empty:
        raise ValueError(f"no prices for {' '.join(empty)}. Run: python -m alpha.prices")
    return out


def h4_to_daily(h4: pd.DataFrame) -> pd.DataFrame:
    """UTC H4 candles -> HFM server days (New York time + 7 hours), same as MT5's own D1."""
    t = h4["time"].dt.tz_localize("UTC").dt.tz_convert("America/New_York").dt.tz_localize(None)
    day = (t + pd.Timedelta(hours=7)).dt.normalize()
    return h4.groupby(day).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                               close=("close", "last"), spread=("spread", "median")).rename_axis("date")


def clean(daily: pd.DataFrame, s: cfg.Settings, every_day: bool) -> pd.DataFrame:
    daily = daily.loc[s.data_start:s.data_end]
    return daily if every_day else daily[daily.index.dayofweek < 5]


def report(ticker: str, d: pd.DataFrame, every_day: bool) -> str:
    want = pd.date_range(d.index[0], d.index[-1], freq="D" if every_day else "B")
    missing = want.difference(d.index)
    gap = d.index.to_series().diff().max().days
    line = (f"{ticker:9} {len(d):5} rows  {d.index[0].date()} to {d.index[-1].date()}  "
            f"{len(missing)} weekdays without a bar (holidays included), longest gap {gap} days")
    jumps = d["close"].pct_change().abs()
    for day in jumps[jumps > JUMP].index:
        line += f"\n          CHECK: {jumps[day]:.0%} move on {day.date()} (split or real?)"
    return line


def save(new: dict, path=None):
    """Add tickers to the file. Rows already there are kept as they are."""
    path = Path(path or cfg.PRICES)
    old = load(path)
    have = set(old["ticker"])
    parts = [old] if len(old) else []
    parts += [d.reset_index().assign(ticker=t)[COLUMNS] for t, d in new.items() if t not in have]
    if parts:
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.concat(parts).to_csv(path, index=False, date_format="%Y-%m-%d", float_format="%.10g")


def from_saved(ticker: str, folder: Path) -> pd.DataFrame:
    for f in (folder / "mt5" / f"{ticker}_4h.csv", folder / "mt5_scan" / f"{ticker}_4h.csv"):
        if f.exists():
            return h4_to_daily(pd.read_csv(f, parse_dates=["time"]))
    raise RuntimeError("not in the saved files")


def swap_per_year(info, price: float) -> float:
    """What HFM adds (+) or takes (-) for holding long for a year, as a fraction of today's price.

    Kept as a fraction because HFM moves the nightly amount as the price moves.
    """
    v, mode = info.swap_long, info.swap_mode
    if mode == 1:                                     # points
        night = v * info.point
    elif mode in (5, 6):                              # percent a year
        night = v / 100 / 360 * price
    elif mode == 4 and info.trade_tick_value:         # account currency per lot
        night = v * info.trade_tick_size / info.trade_tick_value
    elif mode in (2, 3, 4):                           # instrument currency per lot
        night = v / (info.trade_contract_size or 1)
    else:
        night = 0.0
    return round(night * 365 / price, 5)


def from_mt5(ticker: str, broker: str, s: cfg.Settings):
    import mt5_executor
    mt5 = mt5_executor.ensure_connected()
    if not mt5.symbol_select(broker, True):
        raise RuntimeError(f"HFM does not offer {broker} on this account")
    start = datetime.fromisoformat(s.data_start)
    end = datetime.fromisoformat(s.data_end) + timedelta(days=1)
    rates = mt5.copy_rates_range(broker, mt5.TIMEFRAME_D1, start, end)
    if rates is None or not len(rates):
        raise RuntimeError(f"no daily candles from MT5: {mt5.last_error()}")
    info, tick = mt5.symbol_info(broker), mt5.symbol_info_tick(broker)
    d = pd.DataFrame(rates)
    d["date"] = pd.to_datetime(d["time"], unit="s").dt.normalize()   # D1 is stamped in server days
    d["spread"] = d["spread"] * info.point
    return (d.set_index("date")[["open", "high", "low", "close", "spread"]],
            swap_per_year(info, tick.bid if tick and tick.bid else float(d["close"].iloc[-1])))


def live(tickers, until: str) -> dict:
    """Bars from the data start through `until`, fresh from MT5 and saved to Alpha/data/live_prices.csv."""
    s, inst = replace(cfg.load(), data_end=until), cfg.instruments()
    # HFM's day is New York time + 7 hours; a day that hasn't closed yet is left out
    today = (pd.Timestamp.now("America/New_York").tz_localize(None) + pd.Timedelta(hours=7)).normalize()
    parts = []
    for t in tickers:
        d = clean(from_mt5(t, inst[t]["broker"], s)[0], s, inst[t]["type"] == "crypto")
        parts.append(d[d.index < today].reset_index().assign(ticker=t)[COLUMNS])
    pd.concat(parts).to_csv(LIVE, index=False, date_format="%Y-%m-%d", float_format="%.10g")
    return bars(tickers, LIVE)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--saved", type=Path, help="SignalForge's backend/research_data folder")
    ap.add_argument("--add", nargs="+", default=[], help="extra HFM index symbols, outside the study")
    args = ap.parse_args(argv)
    s, inst = cfg.load(), cfg.instruments()
    for t in args.add:
        inst.setdefault(t, {"broker": t, "type": "stock indices", "swap_per_year": None})
    have = set(load()["ticker"])
    new, failed = {}, []
    for t in args.add or s.study:
        if t in have:
            continue
        meta = inst[t]
        try:
            if args.saved:
                raw = from_saved(t, args.saved)
            else:
                raw, meta["swap_per_year"] = from_mt5(t, meta["broker"], s)
            d = clean(raw, s, meta["type"] == "crypto")
            if d.empty:
                raise RuntimeError("no candles inside the dates in my settings")
        except (RuntimeError, ImportError) as e:
            failed.append(f"{t}: {e}")
            continue
        new[t] = d
        print(report(t, d, meta["type"] == "crypto"))
        if not args.saved:
            print(f"          overnight charge or credit for holding: {meta['swap_per_year']:+.2%} a year")
    save(new)
    if new and not args.saved:
        cfg.INSTRUMENTS.write_text(json.dumps(inst, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"\n{len(have)} tickers were already saved, {len(new)} added, {len(failed)} missing")
    for f in failed:
        print("  missing", f)


if __name__ == "__main__":
    main()
