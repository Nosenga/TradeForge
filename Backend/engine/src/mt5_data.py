"""
Market data (candles) from the MT5 terminal, through the free official
MetaTrader5 package. Used when MARKET_DATA_PROVIDER=mt5 in .env.

Returns the same shape as the Twelve Data fetcher so the rest of the app
does not care where candles come from: a DataFrame with timestamp (naive UTC,
candle OPEN time), open, high, low, close, volume, NEWEST FIRST. When the broker
reports a point size it adds `spread` (MT5's recorded spread, in price units),
which backtests use; the database cache ignores it.

Broker time: MT5 stamps candles in the broker's server time (HFM is GMT+2 in
winter, GMT+3 in summer), not UTC. We convert to UTC using
MT5_SERVER_UTC_OFFSET_HOURS if set, otherwise an offset measured from a live
tick (and remembered, so it still works on weekends once measured).

If MT5 is closed this raises RuntimeError; get_or_fetch_market_data catches
that and keeps serving the cached candles from the database.
"""

import os
import time
from typing import Optional

import pandas as pd

import mt5_executor

_cached_offset_hours: Optional[int] = None
DEFAULT_OFFSET_HOURS = 2           # used only until a live tick has been seen
PROBE_SYMBOL = "EURUSD"


def _timeframe(mt5, interval: str):
    table = {
        "5m": mt5.TIMEFRAME_M5,
        "15m": mt5.TIMEFRAME_M15,
        "1h": mt5.TIMEFRAME_H1,
        "4h": mt5.TIMEFRAME_H4,
        "1d": mt5.TIMEFRAME_D1,
        "1w": mt5.TIMEFRAME_W1,
    }
    if interval not in table:
        raise ValueError(f"Unsupported timeframe for MT5: {interval}")
    return table[interval]


def server_offset_hours(mt5, now: Optional[float] = None) -> int:
    """Hours to SUBTRACT from MT5 server time to get UTC."""
    global _cached_offset_hours
    env = os.getenv("MT5_SERVER_UTC_OFFSET_HOURS", "").strip()
    if env:
        return int(env)
    now = time.time() if now is None else now
    tick = mt5.symbol_info_tick(mt5_executor.broker_symbol(PROBE_SYMBOL))
    if tick is not None and getattr(tick, "time", 0):
        diff = tick.time - now                 # = offset - tick age
        hours = round(diff / 3600)
        # trust it only if the tick is fresh (within 2 minutes of a whole hour)
        if abs(diff - hours * 3600) <= 120 and -12 <= hours <= 14:
            _cached_offset_hours = hours
    if _cached_offset_hours is not None:
        return _cached_offset_hours
    return DEFAULT_OFFSET_HOURS


def fetch_ohlcv(symbol: str, interval: str = "1h", outputsize: int = 100) -> pd.DataFrame:
    mt5 = mt5_executor.ensure_connected()
    sym = mt5_executor.broker_symbol(symbol)
    info = mt5.symbol_info(sym)
    if info is None:
        raise RuntimeError(f"{sym} is not offered by this MT5 broker (check MT5_SYMBOL_SUFFIX)")
    if not info.visible and not mt5.symbol_select(sym, True):
        raise RuntimeError(f"Could not add {sym} to Market Watch")

    rates = mt5.copy_rates_from_pos(sym, _timeframe(mt5, interval), 0, int(outputsize))
    if rates is None or len(rates) == 0:
        raise RuntimeError(f"MT5 returned no candles for {sym} {interval}: {mt5.last_error()}")

    df = pd.DataFrame(rates)
    offset = server_offset_hours(mt5)
    df["timestamp"] = pd.to_datetime(df["time"], unit="s") - pd.Timedelta(hours=offset)
    df["volume"] = df["tick_volume"].astype(float) if "tick_volume" in df.columns else 0.0
    cols = ["timestamp", "open", "high", "low", "close", "volume"]
    point = float(getattr(info, "point", 0) or 0)
    if "spread" in df.columns and point > 0:
        # MT5 records each candle's spread in points; keep it in PRICE units so
        # backtests can charge the real spread instead of a flat guess.
        df["spread"] = df["spread"].astype(float) * point
        cols.append("spread")
    df = df[cols].astype({"open": float, "high": float, "low": float, "close": float})
    # MT5 gives oldest first; the app expects newest first (like Twelve Data)
    return df.iloc[::-1].reset_index(drop=True)


def live_quote(symbol: str) -> Optional[dict]:
    """Current bid/ask from MT5, or None if MT5 can't be read or the tick is empty."""
    try:
        mt5 = mt5_executor.ensure_connected()
        tick = mt5.symbol_info_tick(mt5_executor.broker_symbol(symbol))
    except Exception:
        return None
    if tick is None or not getattr(tick, "bid", 0) or not getattr(tick, "ask", 0):
        return None
    ts = pd.Timestamp(int(tick.time), unit="s") - pd.Timedelta(hours=server_offset_hours(mt5))
    return {"bid": float(tick.bid), "ask": float(tick.ask), "timestamp": ts.isoformat()}
