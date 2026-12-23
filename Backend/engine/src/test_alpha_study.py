"""ALPHA prompts 0 and 1: settings, research prices and asset labels."""

import numpy as np
import pandas as pd
import pytest

from alpha import labels, prices
from alpha import settings as cfg

DAYS = pd.bdate_range("2020-07-01", "2024-12-31")
START, END = "2022-01-03", "2024-12-31"


def walk(seed=1, drift=0.0003):
    r = np.random.default_rng(seed).normal(drift, 0.01, len(DAYS))
    return pd.Series(100 * np.cumprod(1 + r), index=DAYS)


def test_settings_come_from_claude_md():
    s = cfg.load()
    assert s.train[1] < s.locked[0] and s.locked[1] <= s.data_end
    assert 0 < s.cost < 0.01 and s.start_money > 0
    assert set(s.study) == set(cfg.instruments())
    assert cfg.CASH not in s.sleeves and not set(s.never_traded) & set(s.sleeves)
    assert (cfg.ROOT / "CLAUDE.md").read_bytes() == (cfg.ROOT / "AGENTS.md").read_bytes()


def test_h4_candles_become_server_days():
    # Sunday 22:00 UTC in winter is already Monday on HFM's server
    h4 = pd.DataFrame({"time": pd.to_datetime(["2024-01-07 22:00", "2024-01-08 18:00", "2024-01-08 22:00"]),
                       "open": [1, 2, 3], "high": [5, 6, 7], "low": [0, 1, 2], "close": [2, 3, 4], "spread": [1, 1, 1]})
    d = prices.h4_to_daily(h4)
    assert list(d.index) == [pd.Timestamp("2024-01-08"), pd.Timestamp("2024-01-09")]
    assert d.iloc[0][["open", "high", "low", "close"]].tolist() == [1, 6, 0, 3]


def test_saved_prices_are_never_replaced(tmp_path):
    f = tmp_path / "p.csv"
    day = pd.DatetimeIndex(["2024-01-02"], name="date")
    row = lambda v: pd.DataFrame({c: [v] for c in ("open", "high", "low", "close", "spread")}, index=day)
    prices.save({"A": row(1.0)}, f)
    prices.save({"A": row(9.0), "B": row(2.0)}, f)
    assert prices.load(f).set_index("ticker")["close"].to_dict() == {"A": 1.0, "B": 2.0}


def test_nothing_after_the_window_is_used():
    base, market = walk(1), walk(2)
    changed, changed_m = base.copy(), market.copy()
    changed.loc["2024-01-01":] *= 3
    changed_m.loc["2024-01-01":] *= 0.2
    end = "2023-12-29"
    assert labels.profile(base, market, START, end) == labels.profile(changed, changed_m, START, end)


def test_event_edge_spacing_and_window():
    close = pd.Series(np.arange(100.0, 130.0), index=pd.bdate_range("2024-01-01", periods=30))
    every = pd.Series(True, index=close.index)
    _, n = labels.event_edge(close, every, 5, close.index[0], close.index[-1])
    assert n == 5                       # bars 0, 5, 10, 15, 20; a drop on bar 25+ can't finish 5 bars later
    _, n = labels.event_edge(close, every, 5, close.index[0], close.index[20])
    assert n == 4


def test_planted_bounce_and_trend_are_labelled():
    # quick drops in an uptrend that always recover
    r = np.full(len(DAYS), 0.001)
    for i in range(210, len(DAYS) - 8, 25):
        r[i:i + 2] = -0.02
        r[i + 2:i + 5] = 0.015
    close = pd.Series(100 * np.cumprod(1 + r), index=DAYS)
    p = labels.profile(close, walk(2), START, END)
    assert "SNAPS BACK" in p["labels"] and p["snaps_back_events"] >= 12


def test_holds_up_counts_the_overnight_charge():
    market = walk(3, -0.0005)
    safe = pd.Series(100 * np.cumprod(1 + np.random.default_rng(9).normal(0.0002, 0.0005, len(DAYS))), index=DAYS)
    assert "HOLDS UP" in labels.profile(safe, market, START, END)["labels"]
    assert "HOLDS UP" not in labels.profile(safe, market, START, END, swap_per_year=-0.20)["labels"]


def test_trend_day_uses_the_day_before():
    close = walk(4)
    t = labels.trend_days(close)
    ln = close.rolling(200).mean()
    d = close.index[400]
    y = close.index[399]
    assert t[d] == ("up" if close[y] > ln[y] else "down")
    assert t.iloc[:200].isna().all()


@pytest.mark.parametrize("mode,value,price,want", [
    (1, -8.1, 1.08, -8.1e-5 * 365 / 1.08),      # points
    (3, -10.79, 49000, -10.79 * 365 / 49000),   # money per lot, contract of 1
    (4, -20.0, 100, -1.0 * 365 / 100),          # rand per lot: 20 rand = 1 dollar here
    (5, -7.2, 50000, -0.073),                   # percent a year, on a 360-day year
    (0, 5, 1, 0.0)])
def test_swap_units(mode, value, price, want):
    info = type("I", (), dict(swap_mode=mode, swap_long=value, point=0.00001, trade_contract_size=1,
                              trade_tick_size=0.01, trade_tick_value=0.2))
    assert prices.swap_per_year(info, price) == pytest.approx(want, abs=1e-5)
