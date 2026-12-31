"""
Every rule the ALPHA system trades. The backtest and the bot both import from here.

A signal is a function of (data, **settings). `data` is {ticker: daily bars}. It returns a
DataFrame with one row per day, decided at that day's close and traded at the next open:
    hold   the ticker to be in, or CASH
    trade  optional id of the trade. When it changes, the old trade is sold and a new one
           bought, even in the same ticker. Without it, a trade lasts while `hold` is the same.
"""

import numpy as np
import pandas as pd

from alpha import labels
from alpha import settings as cfg
from pro_strategies import ema, rsi


def trend_switch(data: dict, engine: str, safe: str, line: int = labels.LINE,
                 average: str = "simple", fast: int = None) -> pd.DataFrame:
    """The core: the engine while it closes above its line, otherwise the safe asset.

    average: "simple" or "exponential" line. fast: compare this shorter average with the
    line instead of the close (50 with line 200 is the 50/200 crossing).
    """
    close = data[engine]["close"]
    slow = ema(close, line) if average == "exponential" else labels.line(close, line)
    price = labels.line(close, fast) if fast else close
    return pd.DataFrame({"hold": np.where(price > slow, engine, safe)}, index=close.index)


def _trades(bars: pd.DataFrame, ticker: str, buy, sell, stop: float, max_days: int = None) -> pd.DataFrame:
    """One trade at a time: in at the open after a buy close, out at the open after a sell close,
    after `max_days` closes in the trade, or on the day the broker's stop is hit."""
    opens, lows = bars["open"].tolist(), bars["low"].tolist()
    buy, sell = buy.tolist(), sell.tolist()
    hold, ids, first = [], [], None                # first: the bar the open trade was bought on
    for i in range(len(bars)):
        sold = False
        if first is not None:
            if lows[i] <= opens[first] * (1 - stop):
                first = None
            elif sell[i] or (max_days and i - first + 1 >= max_days):
                first, sold = None, True
        if first is None and buy[i] and not sold:
            first = i + 1
        hold.append(cfg.CASH if first is None else ticker)
        ids.append(-1 if first is None else first)
    return pd.DataFrame({"hold": hold, "trade": ids}, index=bars.index)


def trend_hold(data: dict, ticker: str, line: int = 50, stop: float = None) -> pd.DataFrame:
    """Hold the ticker while it closes above its average, and cash otherwise. The average is the exit, so it has no stop."""
    plan = trend_switch(data, ticker, cfg.CASH, line)
    inside = plan["hold"] != cfg.CASH
    first = inside & ~inside.shift(fill_value=False)
    bought = pd.Series(np.arange(1, len(plan) + 1), index=plan.index).where(first).ffill()      # the bar it was bought on
    plan["trade"] = bought.where(inside, -1).astype(int)
    return plan


def dip_buy(data: dict, ticker: str, rsi_below: float = 10, exit_average: int = 5, max_days: int = 10,
            stop: float = 0.08, line: int = labels.LINE) -> pd.DataFrame:
    """For tickers that snap back: buy a quick drop above the line, sell the bounce."""
    b = data[ticker]
    close = b["close"]
    return _trades(b, ticker, (rsi(close, 2) < rsi_below) & labels.above_line(close, line),
                   close > close.rolling(exit_average).mean(), stop, max_days)


def breakout(data: dict, ticker: str, high: int = 50, low: int = 20, stop: float = 0.10,
             line: int = labels.LINE) -> pd.DataFrame:
    """For tickers that keep going: buy a new high above the line, sell a new low or a close below the line."""
    b = data[ticker]
    close = b["close"]
    return _trades(b, ticker, (close >= close.rolling(high).max()) & labels.above_line(close, line),
                   (close <= close.rolling(low).min()) | (close < labels.line(close, line)), stop)


def low_close(data: dict, ticker: str, low: int = 10, high: int = 5, max_days: int = 10,
              stop: float = 0.08, line: int = labels.LINE) -> pd.DataFrame:
    """For tickers that snap back: buy the lowest close in `low` days, sell the highest close in `high` days."""
    b = data[ticker]
    c = b["close"]
    return _trades(b, ticker, (c <= c.rolling(low).min()) & labels.above_line(c, line),
                   c >= c.rolling(high).max(), stop, max_days)


def pullback(data: dict, ticker: str, drop: float = 0.03, high: int = 20, exit_high: int = 10,
             max_days: int = 20, stop: float = 0.06, line: int = labels.LINE) -> pd.DataFrame:
    """For tickers that snap back: buy a close `drop` under its recent high, sell the next short high."""
    b = data[ticker]
    c = b["close"]
    return _trades(b, ticker, (c <= c.rolling(high).max() * (1 - drop)) & labels.above_line(c, line),
                   c >= c.rolling(exit_high).max(), stop, max_days)


def fear_jump(data: dict, engine: str, safe: str, line: int = labels.LINE, hold: str = cfg.CASH,
              days: int = 5, lookback: int = 365) -> pd.DataFrame:
    """The core with a market filter: when the VIX turns high, hold `hold` for `days` days.

    High is above the median of the `lookback` calendar days before. `data["VIX"]` holds one value
    per date, and each value counts from the first trading day after its date.
    """
    plan = trend_switch({t: b for t, b in data.items() if t != "VIX"}, engine, safe, line)
    vix = data["VIX"]["vix"]
    high = vix > vix.rolling(f"{lookback}D", closed="left").median()
    turned = high.index[high & ~high.shift(fill_value=False)]
    known = plan.index.searchsorted(turned, side="right")
    jump = pd.Series(0, index=plan.index)
    jump.iloc[known[known < len(plan)]] = 1
    plan["filter"] = jump.rolling(days, min_periods=1).max() > 0
    plan.loc[plan["filter"], "hold"] = hold
    return plan


def called_core(data: dict, engine: str, safe: str, line: int = labels.LINE, filter: dict = None) -> pd.DataFrame:
    """The core with an AI's saved calls on top. `data["CALLS"]` has one row per statement: action, days.

    A call for a statement released on day d is traded at the next open and lasts its number of days.
    A newer call ends an older one, and hold changes nothing. The market filter comes first: while
    it is on, the core stays in what the filter says.
    """
    bars = {t: b for t, b in data.items() if t != "CALLS"}
    plan = fear_jump(bars, engine, safe, line, **filter) if filter else trend_switch(bars, engine, safe, line)
    calls = data["CALLS"]
    said = [None] * len(plan)
    for day, action, days in zip(calls.index, calls["action"], calls["days"]):
        i = plan.index.searchsorted(day, side="right") - 1        # the last close known on the day of the statement
        if i >= 0:
            said[i:] = [action if k < days else None for k in range(len(plan) - i)]
    plan["call"] = pd.Series(said, index=plan.index, dtype=object).fillna("")
    use = (plan["call"] != "") & (~plan["filter"] if filter else True)
    plan.loc[use, "hold"] = plan["call"][use]
    return plan


def live_call(calls: list, days, session):
    """The saved AI call that covers the core on `session`, or None. For the bot.

    calls: dicts with saved_at (New York time), action and days. days: the trading days so far.
    A call covers the sessions from the first open after it was saved, for its number of days.
    A newer call replaces an older one, and a hold changes nothing. HFM's session for a date opens
    at 18:00 New York time the evening before.
    """
    session = pd.Timestamp(session)
    days = [d for d in pd.DatetimeIndex(days) if d < session] + [session]
    opens = pd.DatetimeIndex(days) - pd.Timedelta(hours=6)
    active = None
    for c in sorted(calls, key=lambda c: new_york(c["saved_at"])):
        first = opens.searchsorted(new_york(c["saved_at"]), side="right")
        if first < len(days):
            active = c if c["action"] != "hold" and len(days) - 1 < first + c["days"] else None
    return active


def new_york(time) -> pd.Timestamp:
    """A saved time as New York clock time, whether or not it was written with its offset."""
    t = pd.Timestamp(time)
    return t.tz_convert("America/New_York").tz_localize(None) if t.tzinfo else t
