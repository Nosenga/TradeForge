"""
How an asset moves: the measurements and the three labels every later prompt uses.

All functions take a full close series (warm-up included) and a window (start, end).
Days after the window's end are cut off first, so they can't affect a result.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from pro_strategies import rsi

LINE = 200
MARKET_BARS = 252
EVERY_DAY_BARS = 365


@dataclass(frozen=True)
class Minimums:
    """Fewest events a label needs. The quarterly re-pick uses smaller ones."""
    keeps_going: int = 6
    snaps_back: int = 12


def line(close: pd.Series, length: int = LINE) -> pd.Series:
    return close.rolling(length).mean()


def above_line(close: pd.Series, length: int = LINE) -> pd.Series:
    return close > line(close, length)


def trend_days(close: pd.Series) -> pd.Series:
    """'up' or 'down' from the PREVIOUS close and line; NaN before there is a line."""
    ln = line(close).shift(1)
    up = close.shift(1) > ln
    return pd.Series(np.where(ln.isna(), None, np.where(up, "up", "down")), index=close.index)


def wild_days(close: pd.Series, bars: int) -> pd.Series:
    """1.0 wild, 0.0 calm, NaN while there isn't a year of volatility to compare with."""
    vol = close.pct_change().rolling(20).std() * np.sqrt(bars)
    middle = vol.shift(1).rolling(252).median()
    return (vol > middle).astype(float).where(middle.notna())


def event_edge(close: pd.Series, events: pd.Series, horizon: int, start, end) -> tuple:
    """(average return over the next `horizon` bars minus the average of all such returns, count).

    An event fewer than `horizon` bars after the last one kept is skipped, and every
    return has to start and end inside the window.
    """
    close = close.loc[:end]
    later = (close.shift(-horizon) / close - 1).loc[start:]
    hit = events.reindex(later.index).fillna(False).to_numpy(dtype=bool)
    valid = later.notna().to_numpy()
    kept, last = [], -horizon
    for i in np.flatnonzero(hit & valid):
        if i - last >= horizon:
            kept.append(i)
            last = i
    if not kept:
        return None, 0
    return float(later.iloc[kept].mean() - later.mean()), len(kept)


def new_highs(close: pd.Series) -> pd.Series:
    return (close >= close.rolling(50).max()) & above_line(close)


def quick_drops(close: pd.Series, above: bool = True) -> pd.Series:
    side = above_line(close) if above else close <= line(close)
    return (rsi(close, 2) < 10) & side


def on_market_days(close: pd.Series, market: pd.Series) -> pd.Series:
    """Close as last known on each market day, so weekends fold into the next market day."""
    return close.reindex(close.index.union(market.index)).ffill().reindex(market.index)


def annualized(returns: pd.Series, bars: int):
    return float(returns.mean() * bars) if len(returns) else None


def profile(close: pd.Series, market: pd.Series, start, end, bars: int = MARKET_BARS,
            swap_per_year: float = 0.0, cash_return: float = 0.0,
            minimums: Minimums = Minimums()) -> dict:
    """Every measurement of one ticker inside the window, plus its labels.

    swap_per_year: what holding it long costs (negative) or pays, as a fraction of its price.
    """
    close, market = close.loc[:end], market.loc[:end]
    ret = close.pct_change()
    r = ret.loc[start:].dropna()
    equity = (1 + r).cumprod()
    peak = np.maximum(equity.cummax(), 1.0)
    trend = trend_days(close).loc[r.index]
    wild = wild_days(close, bars).loc[r.index]
    move = r.abs()

    mret = market.pct_change().loc[start:]
    mdown = trend_days(market).loc[mret.index] == "down"
    lined = on_market_days(close, market).pct_change(fill_method=None).loc[start:]
    both = pd.concat([lined, mret], axis=1).dropna()

    keep, keep_n = event_edge(close, new_highs(close), 20, start, end)
    snap, snap_n = event_edge(close, quick_drops(close), 5, start, end)
    below, below_n = event_edge(close, quick_drops(close, above=False), 5, start, end)
    up, down = annualized(r[trend == "up"], bars), annualized(r[trend == "down"], bars)
    falls = annualized(lined[mdown].dropna(), MARKET_BARS)
    falls_net = None if falls is None else falls + swap_per_year
    corr = float(both.iloc[:, 0].corr(both.iloc[:, 1]))

    labels = []
    if keep is not None and keep > 0 and keep_n >= minimums.keeps_going:
        labels.append("KEEPS GOING")
    if snap is not None and snap > 0 and snap_n >= minimums.snaps_back:
        labels.append("SNAPS BACK")
    if falls_net is not None and falls_net > cash_return and corr < 0.5:
        labels.append("HOLDS UP")
    known = trend.notna()
    return {
        "bars": len(r),
        "line_from": trend.first_valid_index(),
        "return_per_year": float(equity.iloc[-1] ** (bars / len(r)) - 1),
        "volatility": float(r.std() * np.sqrt(bars)),
        "max_drawdown": float((equity / peak - 1).min()),
        "uptrend_share": float((trend[known] == "up").mean()) if known.any() else None,
        "trend_gap": None if up is None or down is None else up - down,
        "keeps_going": keep, "keeps_going_events": keep_n,
        "snaps_back": snap, "snaps_back_events": snap_n,
        "snaps_back_below": below, "snaps_back_below_events": below_n,
        "correlation": corr,
        "market_falls": falls, "market_falls_after_swap": falls_net,
        "swap_per_year": swap_per_year,
        "calm_move": float(move[wild == 0].mean()), "wild_move": float(move[wild == 1].mean()),
        "labels": labels,
    }
