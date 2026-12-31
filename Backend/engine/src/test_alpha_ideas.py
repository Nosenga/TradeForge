"""ALPHA prompt 4B: the ideas' neighbors, their rules and the trade minimum."""

import numpy as np
import pandas as pd
import pytest

from alpha import backtest, gates, ideas
from alpha import settings as cfg

DAYS = pd.bdate_range("2020-07-01", periods=1200)


def fake_bars(seed):
    rng = np.random.default_rng(seed)
    close = pd.Series(100 * np.cumprod(1 + rng.normal(0.0006, 0.012, len(DAYS))), index=DAYS)
    open_ = close.shift().fillna(100.0) * (1 + rng.normal(0, 0.002, len(DAYS)))
    return pd.DataFrame({"open": open_, "high": np.maximum(open_, close) * 1.004,
                         "low": np.minimum(open_, close) * 0.996, "close": close})


@pytest.mark.parametrize("ticker,family,text", ideas.IDEAS, ids=lambda x: getattr(x, "name", None))
def test_every_idea_trades_above_its_line_and_never_peeks(ticker, family, text):
    d = {ticker: fake_bars(5)}
    plan = family.signal(d, ticker, **family.settings)
    new = (plan["trade"] != plan["trade"].shift()) & (plan["hold"] != cfg.CASH)
    close = d[ticker]["close"]
    assert new.sum() >= 2 and (close > close.rolling(200).mean())[new].all()
    backtest.guard(family.signal, d, {"ticker": ticker, **family.settings})
    assert "{" not in text


def test_neighbors_move_every_number_both_ways_one_at_a_time():
    for _, f, _ in ideas.IDEAS:
        assert len(f.neighbors) == 2 * len(f.settings)
        for k, v in f.settings.items():
            moved = [n[k] for n in f.neighbors if k in n]
            assert len(moved) == 2 and moved[0] < v < moved[1]
        assert all(len(n) == 1 for n in f.neighbors)


def test_trade_minimum_depends_on_how_long_it_holds():
    g = gates.Gates(("a", "b"), ("c", "d"))
    f = ideas.IDEAS[0][1]
    assert not g.enough(f, {"trades": 14, "average_days_held": 10.0})
    assert g.enough(f, {"trades": 6, "average_days_held": 10.1})
