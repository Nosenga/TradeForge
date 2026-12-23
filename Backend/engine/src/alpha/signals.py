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
from pro_strategies import ema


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
