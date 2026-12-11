"""
Trend / structure strategies ported from SignalForge, plus an Auto (regime) mode.

  5  EMA Trend     EMA20 crosses EMA50, price on the right side of EMA200, RSI14 agrees
  6  EMA Pullback  trend up (EMA20 > EMA50 > EMA200), bar dips to EMA20 and closes back
                   above it as a bullish candle, RSI14 > 50 (not repeated within 5 bars)
  7  SMC Sweep     liquidity sweep of a swing low/high -> break of structure -> retest of
                   the fair value gap; stop beyond the sweep
  8  Auto (regime) ADX14 >= 25: trend market -> EMA Trend / EMA Pullback
                   ADX14 <= 20: range market -> RSI / Bollinger reversal
                   in between: no trade (regime unclear)

Each strategy is a *scan*: it walks the whole history once, oldest to newest, and
returns {bar index: signal}. Signals only use bars up to and including that index,
so the same scan serves live bots (take the last bar) and backtests (all bars).

Every signal carries `sl_distance` (price distance for the stop loss). With the
bot's stop mode set to ATR, TP = risk_reward x that distance (2R by default).
EMA setups use 2.5 x ATR14 (the SignalForge setting chosen by backtest);
SMC uses its structure stop (0.25 x ATR beyond the sweep, 1-4 x ATR).
"""

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

import numpy as np
import pandas as pd

FAST, SLOW, TREND = 20, 50, 200
RSI_P, ATR_P, ADX_P = 14, 14, 14
EMA_SL_ATR = 2.5
PULLBACK_COOLDOWN = 5
MIN_BARS = TREND + 20

ADX_TREND, ADX_RANGE = 25.0, 20.0

# SMC parameters (same as SignalForge)
SWING_N, SWEEP_EXPIRY, RETEST_EXPIRY = 3, 20, 15
SL_BUFFER_ATR, MIN_SL_ATR, MAX_SL_ATR = 0.25, 1.0, 4.0

NAMES = {5: "EMA Trend", 6: "EMA Pullback", 7: "SMC Sweep", 8: "Auto (regime)"}
PRO_IDS = set(NAMES)


# ------------------------------------------------------------------ indicators

def ema(s: pd.Series, n: int) -> pd.Series:
    """EMA seeded with the SMA of the first n values (MetaTrader/TradingView style)."""
    v = s.to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    if len(v) >= n:
        k = 2 / (n + 1)
        prev = v[:n].mean()
        out[n - 1] = prev
        for i in range(n, len(v)):
            prev = v[i] * k + prev * (1 - k)
            out[i] = prev
    return pd.Series(out, index=s.index)


def _wilder(x: np.ndarray, n: int, start: int) -> np.ndarray:
    out = np.full(len(x), np.nan)
    if len(x) > start + n - 1:
        prev = np.nanmean(x[start:start + n])
        out[start + n - 1] = prev
        for i in range(start + n, len(x)):
            prev = (prev * (n - 1) + x[i]) / n
            out[i] = prev
    return out


def rsi(close: pd.Series, n: int = RSI_P) -> pd.Series:
    c = close.to_numpy(dtype=float)
    d = np.diff(c, prepend=np.nan)
    g, l = _wilder(np.where(d > 0, d, 0.0), n, 1), _wilder(np.where(d < 0, -d, 0.0), n, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = g / l
        out = np.where(l == 0, np.where(g > 0, 100.0, 50.0), 100 - 100 / (1 + rs))
    out[np.isnan(g)] = np.nan
    return pd.Series(out, index=close.index)


def true_range(df: pd.DataFrame) -> np.ndarray:
    h, l, c = (df[k].to_numpy(dtype=float) for k in ("high", "low", "close"))
    pc = np.roll(c, 1)
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    tr[0] = h[0] - l[0]
    return tr


def atr(df: pd.DataFrame, n: int = ATR_P) -> pd.Series:
    return pd.Series(_wilder(true_range(df), n, 1), index=df.index)


def adx(df: pd.DataFrame, n: int = ADX_P) -> pd.Series:
    """Wilder's ADX: trend strength (not direction). >25 trending, <20 ranging."""
    h, l = df["high"].to_numpy(dtype=float), df["low"].to_numpy(dtype=float)
    up, down = np.diff(h, prepend=np.nan), -np.diff(l, prepend=np.nan)
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)
    tr = true_range(df)
    atr_s = _wilder(tr, n, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        pdi = 100 * _wilder(plus_dm, n, 1) / atr_s
        mdi = 100 * _wilder(minus_dm, n, 1) / atr_s
        dx = 100 * abs(pdi - mdi) / (pdi + mdi)
    first = n  # first valid dx index
    return pd.Series(_wilder(np.nan_to_num(dx, nan=0.0), n, first), index=df.index)


# ------------------------------------------------------------------ signals

def _sig(action, name, reason, sl_distance, atr_value, confidence=0.8):
    return {"action": action, "confidence": confidence, "reasons": [reason],
            "strategy": name, "sl_distance": float(sl_distance), "atr": float(atr_value)}


def _ind(df):
    c = df["close"]
    return {"e20": ema(c, FAST).to_numpy(), "e50": ema(c, SLOW).to_numpy(),
            "e200": ema(c, TREND).to_numpy(), "rsi": rsi(c).to_numpy(), "atr": atr(df).to_numpy()}


def scan_ema_trend(df: pd.DataFrame, ind=None) -> Dict[int, dict]:
    ind = ind or _ind(df)
    e20, e50, e200, r, a = ind["e20"], ind["e50"], ind["e200"], ind["rsi"], ind["atr"]
    c = df["close"].to_numpy(dtype=float)
    out = {}
    for i in range(1, len(df)):
        if np.isnan([e20[i - 1], e50[i - 1], e200[i], r[i], a[i]]).any():
            continue
        up = e20[i - 1] <= e50[i - 1] and e20[i] > e50[i]
        dn = e20[i - 1] >= e50[i - 1] and e20[i] < e50[i]
        if up and c[i] > e200[i] and r[i] > 50:
            out[i] = _sig("BUY", NAMES[5], f"EMA20 crossed above EMA50, price above EMA200, RSI {r[i]:.0f}",
                          EMA_SL_ATR * a[i], a[i])
        elif dn and c[i] < e200[i] and r[i] < 50:
            out[i] = _sig("SELL", NAMES[5], f"EMA20 crossed below EMA50, price below EMA200, RSI {r[i]:.0f}",
                          EMA_SL_ATR * a[i], a[i])
    return out


def scan_ema_pullback(df: pd.DataFrame, ind=None) -> Dict[int, dict]:
    ind = ind or _ind(df)
    e20, e50, e200, r, a = ind["e20"], ind["e50"], ind["e200"], ind["rsi"], ind["atr"]
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))

    def raw(i, side):
        if np.isnan([e20[i], e50[i], e200[i], r[i]]).any():
            return False
        if side == "BUY":
            return e20[i] > e50[i] > e200[i] and c[i] > e200[i] and l[i] <= e20[i] < c[i] and c[i] > o[i] and r[i] > 50
        return e20[i] < e50[i] < e200[i] and c[i] < e200[i] and h[i] >= e20[i] > c[i] and c[i] < o[i] and r[i] < 50

    out = {}
    for i in range(1, len(df)):
        if np.isnan(a[i]):
            continue
        for side in ("BUY", "SELL"):
            if raw(i, side) and not any(raw(j, side) for j in range(max(1, i - PULLBACK_COOLDOWN), i)):
                word = "rising" if side == "BUY" else "falling"
                out[i] = _sig(side, NAMES[6], f"Pullback to EMA20 in a {word} trend, RSI {r[i]:.0f}",
                              EMA_SL_ATR * a[i], a[i])
                break
    return out


@dataclass
class _C:
    open: float
    high: float
    low: float
    close: float


def _swings(cs: List[_C], n: int):
    lows, highs = {}, {}
    for k in range(n, len(cs) - n):
        w = cs[k - n:k + n + 1]
        if all(c.low > cs[k].low for c in w if c is not cs[k]):
            lows[k + n] = cs[k].low       # usable once n bars after it have closed
        if all(c.high < cs[k].high for c in w if c is not cs[k]):
            highs[k + n] = cs[k].high
    return lows, highs


def _bull_scan(cs: List[_C], trend, a) -> Dict[int, tuple]:
    lows_at, highs_at = _swings(cs, SWING_N)
    last_low = last_high = None
    state, sig = None, {}
    sweep_i = sweep_low = target = bos_i = zone = None
    for i, c in enumerate(cs):
        ready = not (np.isnan(trend[i]) or np.isnan(a[i]))
        if ready and state == "armed":
            if c.close < zone[0] or c.low < sweep_low or i - bos_i > RETEST_EXPIRY or c.close <= trend[i]:
                state = None
            elif c.low <= zone[1]:
                sl = sweep_low - SL_BUFFER_ATR * a[i]
                dist = max(c.close - sl, MIN_SL_ATR * a[i])
                if dist <= MAX_SL_ATR * a[i]:
                    sig[i] = dist
                state = None
        elif ready and state == "swept":
            if c.close < sweep_low or i - sweep_i > SWEEP_EXPIRY:
                state = None
            elif c.close > target:
                fvg = None
                for k in range(i - 1, sweep_i, -1):
                    if cs[k + 1].low > cs[k - 1].high:
                        fvg = (cs[k - 1].high, cs[k + 1].low)
                        break
                state, bos_i, zone = ("armed", i, fvg) if fvg else (None, None, None)
        if ready and state in (None, "swept") and last_low is not None and last_high is not None:
            deeper = state == "swept" and c.low < sweep_low
            if (state is None or deeper) and c.low < last_low < c.close and c.close > trend[i] and last_high > c.close:
                state, sweep_i, sweep_low = "swept", i, c.low
                target = target if deeper else last_high
        if i in lows_at:
            last_low = lows_at[i]
        if i in highs_at:
            last_high = highs_at[i]
    return sig


def scan_smc(df: pd.DataFrame, ind=None) -> Dict[int, dict]:
    ind = ind or _ind(df)
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    plain = [_C(*v) for v in zip(o, h, l, c)]
    mirror = [_C(-oo, -ll, -hh, -cc) for oo, hh, ll, cc in zip(o, h, l, c)]
    out = {}
    for side, cs, trend in (("BUY", plain, ind["e200"]), ("SELL", mirror, -ind["e200"])):
        for i, dist in _bull_scan(cs, trend, ind["atr"]).items():
            word = "low" if side == "BUY" else "high"
            out[i] = _sig(side, NAMES[7], f"Liquidity sweep of swing {word}, break of structure, "
                                         f"fair value gap retest; stop beyond the sweep", dist, ind["atr"][i])
    return out


def regime_series(df: pd.DataFrame) -> pd.Series:
    """'trend', 'range' or 'unclear' for every bar, from ADX14."""
    x = adx(df).to_numpy()
    lab = np.where(np.isnan(x), "unclear", np.where(x >= ADX_TREND, "trend",
                   np.where(x <= ADX_RANGE, "range", "unclear")))
    return pd.Series(lab, index=df.index)


def scan_auto(df: pd.DataFrame, range_signal: Callable[[pd.DataFrame, int], Optional[dict]],
              ind=None, only_last: bool = False) -> Dict[int, dict]:
    """Trend regime -> EMA trend/pullback; range regime -> RSI/Bollinger (range_signal)."""
    ind = ind or _ind(df)
    reg = regime_series(df).to_numpy()
    adx_v = adx(df).to_numpy()
    trend_sigs = {**scan_ema_pullback(df, ind), **scan_ema_trend(df, ind)}
    out = {}
    idx = [len(df) - 1] if only_last else range(len(df))
    for i in idx:
        if reg[i] == "trend" and i in trend_sigs:
            s = dict(trend_sigs[i])
        elif reg[i] == "range" and not np.isnan(ind["atr"][i]):
            s = range_signal(df, i)
            if not s or s.get("action") not in ("BUY", "SELL"):
                continue
            s = dict(s)
            s.setdefault("sl_distance", EMA_SL_ATR * ind["atr"][i])
            s.setdefault("atr", ind["atr"][i])
        else:
            continue
        s["reasons"] = [f"{reg[i].title()} market (ADX {adx_v[i]:.0f}) → {s['strategy']}"] + list(s.get("reasons", []))
        s["strategy"] = f"{NAMES[8]}: {s['strategy']}"
        out[i] = s
    return out


SCANS = {5: scan_ema_trend, 6: scan_ema_pullback, 7: scan_smc}


def htf_trend_lookup(htf_df: pd.DataFrame, htf_seconds: int):
    """Trend of the last CLOSED higher-timeframe candle at a time: 'up', 'down', 'flat' or None."""
    c = htf_df["close"].to_numpy(dtype=float)
    e50, e200 = ema(htf_df["close"], SLOW).to_numpy(), ema(htf_df["close"], TREND).to_numpy()
    close_times = (htf_df.index + pd.Timedelta(seconds=htf_seconds)).to_numpy()

    def at(t):
        k = int(np.searchsorted(close_times, np.datetime64(pd.Timestamp(t)), side="right")) - 1
        if k < 0 or np.isnan(e200[k]):
            return None
        if c[k] > e200[k] and e50[k] > e200[k]:
            return "up"
        if c[k] < e200[k] and e50[k] < e200[k]:
            return "down"
        return "flat"
    return at


def htf_agrees(sig: dict, trend: Optional[str]) -> bool:
    return trend == ("up" if sig["action"] == "BUY" else "down")
