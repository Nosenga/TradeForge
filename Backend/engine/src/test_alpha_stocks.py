"""ALPHA prompt 4C on Tesla and Netflix, and the BTC trend rule, on made-up prices."""

import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from alpha import backtest, btc_trend, prices, stocks
from alpha import settings as cfg

DAYS = pd.bdate_range("2020-07-01", "2026-12-11", name="date")
FACTS = {t: {"usual_spread": 0.0004, "swap_per_year": -0.05} for t in stocks.STOCKS}


def fake(seed, drift=0.0010, snap=0.0):
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, 0.015, len(DAYS))
    for i in range(3, len(r)):                       # a planted bounce after two bad days
        if r[i - 1] < 0 and r[i - 2] < 0:
            r[i] += snap
    close = pd.Series(100 * np.cumprod(1 + r), index=DAYS)
    open_ = close.shift().fillna(100.0)
    return pd.DataFrame({"open": open_, "high": np.maximum(open_, close) * 1.002, "low": np.minimum(open_, close) * 0.998, "close": close})


@pytest.fixture(autouse=True)
def no_guard_file(monkeypatch):
    monkeypatch.setattr(backtest, "guard_once", lambda *a: None)
    monkeypatch.setattr(backtest, "require_checked", lambda: None)
    monkeypatch.setattr(prices, "closes", lambda *a: pd.DataFrame({cfg.load().market: fake(99)["close"]}))


def split_chart(ratio, day):
    d = fake(1).assign(spread=0.1)
    d.loc[d.index < day, ["open", "high", "low", "close", "spread"]] *= ratio
    return d


@pytest.mark.parametrize("ticker", stocks.STOCKS)
def test_a_split_is_taken_out_only_when_the_chart_shows_it(ticker):
    (day, ratio), smooth = stocks.SPLITS[ticker][0], fake(1).assign(spread=0.1)
    fixed, notes = stocks.unsplit(ticker, split_chart(ratio, day))
    pd.testing.assert_frame_equal(fixed, smooth)
    assert "taken out" in notes[0]
    same, notes = stocks.unsplit(ticker, smooth)
    pd.testing.assert_frame_equal(same, smooth)
    assert "nothing changed" in notes[0]


def test_costs_take_the_worse_of_the_website_and_mt5():
    cost, swap = stocks.costs({"TSLA": {"usual_spread": 0.0004, "swap_per_year": -0.05}, "NFLX": {"usual_spread": 0.004, "swap_per_year": -0.09}})
    assert cost == pytest.approx({"TSLA": 0.0015, "NFLX": 0.003}) and swap == {"TSLA": -0.0748, "NFLX": -0.09}


def test_a_planted_bounce_passes_and_noise_does_not():
    good = stocks.screen({"TSLA": fake(2, snap=0.012), "NFLX": fake(10, snap=0.012)}, FACTS)
    assert good["fits"] == ["TSLA", "NFLX"] and good["stopped_at"] is None and len(good["neighbors"]) == 10
    assert stocks.locked_test(good, {"TSLA": fake(2, snap=0.012), "NFLX": fake(10, snap=0.012)})["stopped_at"] == "passed"
    with pytest.raises(ValueError):
        stocks.locked_test(good, {})
    bad = stocks.screen({"TSLA": fake(3, drift=0.0004, snap=-0.01), "NFLX": fake(4, drift=0.0004, snap=-0.01)}, FACTS)
    assert bad["stopped_at"] is not None


def test_training_never_sees_the_locked_test():
    a = {"TSLA": fake(1, snap=0.02), "NFLX": fake(2, snap=0.02)}
    b = {t: d.copy() for t, d in a.items()}
    for d in b.values():
        d.loc["2025-01-01":] *= 3
    assert stocks.screen(a, FACTS)["train"].report == stocks.screen(b, FACTS)["train"].report


def test_half_the_slot_stays_in_cash_when_one_stock_is_left_out():
    bars = {t: fake(i, snap=0.02) for i, t in enumerate(stocks.STOCKS, 1)}
    g = stocks.screen(bars, FACTS)["g"]
    both, one = (stocks.together(bars, t, g.train, g).report["total_return"] for t in (["TSLA", "NFLX"], ["TSLA"]))
    alone = stocks.gates.test("TSLA", stocks.FAMILY, bars, g.train, g).report["total_return"]
    other = stocks.gates.test("NFLX", stocks.FAMILY, bars, g.train, g).report["total_return"]
    assert one == pytest.approx(alone / 2) and both == pytest.approx((alone + other) / 2)


def test_download_finds_the_symbol_saves_both_and_says_when_one_is_missing(tmp_path, monkeypatch, capsys):
    info = SimpleNamespace(trade_contract_size=1.0, volume_min=1.0, currency_profit="USD")
    offered = {"#Tesla", "#Netflix"}
    mt5 = SimpleNamespace(symbol_info=lambda n: info if n in offered else None,
                          symbols_get=lambda: [SimpleNamespace(name="NFLX.x", description="Netflix Inc")])
    monkeypatch.setitem(sys.modules, "mt5_executor", SimpleNamespace(ensure_connected=lambda: mt5))
    monkeypatch.setattr(prices, "from_mt5", lambda t, n, s: (fake(1).assign(spread=0.05), -0.0748))
    monkeypatch.setattr(stocks, "FILE", tmp_path / "s.csv")
    monkeypatch.setattr(stocks, "FACTS", tmp_path / "s.json")
    stocks.download()
    assert set(prices.bars(stocks.STOCKS, stocks.FILE)) == {"TSLA", "NFLX"}
    offered.discard("#Netflix")
    with pytest.raises(SystemExit):
        stocks.download()
    assert "NFLX.x" in capsys.readouterr().out


def test_btc_rule_holds_above_its_average_and_never_peeks():
    d = {"BTCUSD": fake(7)}
    close = d["BTCUSD"]["close"]
    plan = btc_trend.trend_hold(d, "BTCUSD", 50)
    assert ((plan["hold"] == "BTCUSD") == (close > close.rolling(50).mean())).all()
    backtest.guard(btc_trend.trend_hold, d, {"ticker": "BTCUSD", "line": 50})
