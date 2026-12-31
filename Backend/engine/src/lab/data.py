"""Candles for the lab: M15 history in New York time, with the spread and the slippage HFM really charges.

HFM's server clock is New York + 7 hours all year, so a day trade that is closed before 17:00 New York
never pays the overnight swap. Candles come from the open MT5 terminal when there is one and are merged
into Lab/data/ (git-ignored). Without MT5 the saved files are used, first Lab/data/, then SignalForge's.
"""
import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[4]            # the TradingForgeEnv folder
LAB = Path(os.getenv("LAB_DIR", ROOT / "Lab"))
SEED = Path(os.getenv("LAB_SEED_DIR", ROOT.parent / "signalforge" / "backend" / "research_data"))
# USDJPY is the currency pair: of the 9 tried it had the best lab results among the pairs whose costs were measured.
SYMBOLS = ["XAUUSD", "USA100", "XAGUSD", "BTCUSD", "USDJPY"]
BAR = 15                                              # minutes
MT5_BARS = 50000

# Measured on the HFM demo on 2026-12-18 (ScalpForge/reports/cost_model.json). spread_factor: a candle stores
# its lowest spread, the real one is a little higher. slip: price moved between click and fill.
COSTS = {
    "XAUUSD": {"spread_factor": 1.02, "slip": 0.27},
    "USA100": {"spread_factor": 1.16, "slip": 1.85},
    "XAGUSD": {"spread_factor": 1.188, "slip": 0.006},
    "BTCUSD": {"spread_factor": 1.013, "slip": 7.7},
    "EURUSD": {"spread_factor": 1.029, "slip": 0.000015},
    "GBPUSD": {"spread_factor": 1.148, "slip": 0.000015},
    "USDJPY": {"spread_factor": 1.116, "slip": 0.0015},
}


def _read(path):
    df = pd.read_csv(path)
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df[["time", "open", "high", "low", "close", "spread"]]


def server_to_utc(seconds):
    """HFM server times (epoch-like seconds, New York + 7h) -> UTC timestamps. NaT in the lost clock-change hour."""
    ny = pd.to_datetime(pd.Series(seconds), unit="s") - pd.Timedelta(hours=7)
    return ny.dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")


def from_mt5(symbol, bars=MT5_BARS, forming=False):
    """M15 candles from the terminal, or None when MT5 can't be read. forming=True keeps the open candle."""
    try:
        import mt5_executor
        mt5 = mt5_executor.ensure_connected()
        sym = mt5_executor.broker_symbol(symbol)
        info = mt5.symbol_info(sym)
        if info is None or (not info.visible and not mt5.symbol_select(sym, True)):
            return None
        rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M15, 0 if forming else 1, bars)
        if rates is None or len(rates) == 0:
            return None
    except Exception as e:  # noqa: BLE001  (MT5 closed, not installed...)
        print(f"MT5 not used for {symbol}: {e}")
        return None
    df = pd.DataFrame(rates)
    df = df.assign(time=server_to_utc(df["time"]), spread=df["spread"].astype(float) * float(info.point))
    return df.dropna(subset=["time"])[["time", "open", "high", "low", "close", "spread"]].reset_index(drop=True)


def load_older(symbol, before):
    """Saved H1 candles from before `before`: years the M15 tests never saw. None when there is no file."""
    for folder in ("mt5", "mt5_scan"):
        p = SEED / folder / f"{symbol}_1h.csv"
        if p.exists():
            df = _read(p)
            df = df[df["time"] < before].reset_index(drop=True)
            return df if len(df) > 3000 else None
    return None


def load(symbol, use_mt5=True):
    """M15 candles, oldest first, with column `time` in UTC."""
    own = LAB / "data" / f"{symbol}_15min.csv"
    parts = []
    if own.exists():
        parts.append(_read(own))
    else:
        for folder in ("mt5", "mt5_scan"):
            p = SEED / folder / f"{symbol}_15min.csv"
            if p.exists():
                parts.append(_read(p))
                break
    fresh = from_mt5(symbol) if use_mt5 else None
    if fresh is not None:
        parts.append(fresh)
    if not parts:
        raise FileNotFoundError(f"No M15 candles for {symbol}: open MT5 and run again")
    df = pd.concat(parts).drop_duplicates("time", keep="last").sort_values("time").reset_index(drop=True)
    if fresh is not None:
        own.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(own, index=False)
    return df


class Bars:
    """Numpy view of the candles, grouped into broker days (17:00 to 17:00 New York)."""

    def __init__(self, symbol, df, spread_mult=1.0, costs=None):
        cost = costs or COSTS[symbol]
        self.symbol, self.n = symbol, len(df)
        self.per_hour = max(1, round(3600 / float(df["time"].diff().dt.total_seconds().median())))
        self.time = df["time"]
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        sp = df["spread"].to_numpy(float)
        recent = df["time"] >= df["time"].iloc[-1] - pd.Timedelta(days=365)
        floor = float(np.median(sp[recent.to_numpy()]))
        self.sp = np.maximum(sp, floor) * cost["spread_factor"] * spread_mult
        self.slip = cost["slip"]
        ny = df["time"].dt.tz_convert("America/New_York").dt.tz_localize(None)
        self.m = (ny.dt.hour * 60 + ny.dt.minute).to_numpy()              # New York minute of the day
        self.day = ((ny + pd.Timedelta(hours=7)).astype("datetime64[s]").astype("int64") // 86400).to_numpy()
        self.t = df["time"].astype("datetime64[s, UTC]").astype("int64").to_numpy()
        cut = np.flatnonzero(np.diff(self.day)) + 1
        self.days = [(int(a), int(b)) for a, b in zip(np.r_[0, cut], np.r_[cut, self.n])]
        self.atr = _atr(self.h, self.l, self.c, 14)
        self.ema200 = pd.Series(self.c).ewm(span=200, adjust=False, min_periods=200).mean().to_numpy()

    def at(self, a, b, minute):
        """Index of the first bar in day [a, b) that opens at `minute` New York, else None."""
        k = np.flatnonzero(self.m[a:b] == minute)
        return a + int(k[0]) if len(k) else None

    def last_bar(self, a, b, minute=16 * 60 + 45):
        """Bar at whose open every day trade is closed (16:45 New York, or the day's last bar)."""
        k = self.at(a, b, minute)
        return k if k is not None else b - 1


def _atr(h, l, c, n):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    return pd.Series(tr).ewm(alpha=1 / n, adjust=False, min_periods=n).mean().to_numpy()


def write_json(name, obj):
    LAB.mkdir(parents=True, exist_ok=True)
    tmp = LAB / (name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1), encoding="utf-8")
    for wait in (0.05, 0.1, 0.2, 0.4, None):               # Windows refuses while another program is just reading the file
        try:
            tmp.replace(LAB / name)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def read_json(name, default):
    try:
        return json.loads((LAB / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
