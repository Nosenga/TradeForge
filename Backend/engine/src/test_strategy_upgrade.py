"""Tests for the strategy upgrade: ported SignalForge strategies (5-7), Auto regime (8),
ATR stops, H4 trend filter, R multiples and the 5m timeframe. All offline."""
import numpy as np
import pandas as pd
import pytest

import backtest as bt
import pro_strategies as pro
from bot_scheduler import stop_distances
from market_data import TIMEFRAME_SECONDS
from signals import STRATEGY_MAP, range_signal


def make_history(n=1500, seed=7, freq="1h", start="2026-01-05", base=1.10):
    """Random walk with alternating trending and ranging stretches."""
    rng = np.random.default_rng(seed)
    drift = np.zeros(n)
    for k in range(0, n, 250):
        drift[k:k + 250] = rng.choice([0.0004, -0.0004, 0.0, 0.0])
    steps = drift + rng.normal(0, 0.0012, n)
    close = base * np.exp(np.cumsum(steps))
    open_ = np.r_[close[0], close[:-1]]
    spread = np.abs(rng.normal(0, 0.0008, n)) * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    idx = pd.date_range(start, periods=n, freq=freq, tz=None)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": 100}, index=idx)


def flipped(df, k=3.0):
    """Mirror image of the chart: every up move becomes a down move."""
    return pd.DataFrame({"open": k - df["open"], "high": k - df["low"],
                         "low": k - df["high"], "close": k - df["close"],
                         "volume": df["volume"]}, index=df.index)


@pytest.fixture(scope="module")
def hist():
    return make_history()


# ------------------------------------------------------------------ indicators

def test_indicators_on_simple_series():
    idx = pd.date_range("2026-01-01", periods=60, freq="1h")
    flat = pd.DataFrame({"open": 1.0, "high": 1.01, "low": 0.99, "close": 1.0}, index=idx)
    assert pro.ema(flat["close"], 20).iloc[-1] == pytest.approx(1.0)
    assert pro.atr(flat).iloc[-1] == pytest.approx(0.02)

    rising = np.linspace(1.0, 1.6, 60)
    up = pd.DataFrame({"open": rising - 0.002, "high": rising + 0.003,
                       "low": rising - 0.004, "close": rising}, index=idx)
    assert pro.adx(up).iloc[-1] > 25                      # strong trend
    assert pro.rsi(up["close"]).iloc[-1] > 70
    assert pro.regime_series(up).iloc[-1] == "trend"

    zig = np.where(np.arange(60) % 2 == 0, 1.0, 1.01)
    chop = pd.DataFrame({"open": zig[::-1], "high": zig + 0.005, "low": zig - 0.005,
                         "close": zig}, index=idx)
    assert pro.adx(chop).iloc[-1] < 20                    # no trend
    assert pro.regime_series(chop).iloc[-1] == "range"


# ------------------------------------------------------------------ scans

@pytest.mark.parametrize("sid", [5, 6, 7])
def test_scans_find_setups_and_mirror(hist, sid):
    sigs = pro.SCANS[sid](hist)
    assert sigs, f"strategy {sid} found no setups in 1500 bars"
    mirror = pro.SCANS[sid](flipped(hist))
    buys = {i for i, s in sigs.items() if s["action"] == "BUY"}
    sells = {i for i, s in sigs.items() if s["action"] == "SELL"}
    assert buys == {i for i, s in mirror.items() if s["action"] == "SELL"}
    assert sells == {i for i, s in mirror.items() if s["action"] == "BUY"}
    for s in sigs.values():
        assert s["sl_distance"] > 0 and s["atr"] > 0 and s["strategy"] == pro.NAMES[sid]


@pytest.mark.parametrize("sid", [5, 6, 7, 8])
def test_scans_never_look_ahead(hist, sid):
    """The signal at bar k must be the same whether or not later bars exist."""
    def scan(df):
        return pro.scan_auto(df, range_signal) if sid == 8 else pro.SCANS[sid](df)
    full = scan(hist)
    checks = sorted(full)[:6] + [400, 777, 1100]
    for k in checks:
        part = scan(hist.iloc[:k + 1])
        assert part.get(k) == full.get(k), f"bar {k}"


def test_ema_trend_rules(hist):
    ind = pro._ind(hist)
    c = hist["close"].to_numpy()
    for i, s in pro.scan_ema_trend(hist).items():
        if s["action"] == "BUY":
            assert ind["e20"][i] > ind["e50"][i] and c[i] > ind["e200"][i] and ind["rsi"][i] > 50
        else:
            assert ind["e20"][i] < ind["e50"][i] and c[i] < ind["e200"][i] and ind["rsi"][i] < 50
        assert s["sl_distance"] == pytest.approx(2.5 * ind["atr"][i])


def test_smc_stop_is_bounded_by_atr(hist):
    a = pro.atr(hist).to_numpy()
    for i, s in pro.scan_smc(hist).items():
        assert 1.0 * a[i] - 1e-12 <= s["sl_distance"] <= 4.0 * a[i] + 1e-12


def test_auto_follows_regime(hist):
    reg = pro.regime_series(hist).to_numpy()
    sigs = pro.scan_auto(hist, range_signal)
    assert sigs
    for i, s in sigs.items():
        assert reg[i] in ("trend", "range")
        assert s["strategy"].startswith("Auto (regime): ")
        if reg[i] == "trend":
            assert "EMA" in s["strategy"]
        else:
            assert ("RSI" in s["strategy"]) or ("Bollinger" in s["strategy"])
        assert s["sl_distance"] > 0


def test_live_wrappers(hist):
    for sid in (5, 6, 7, 8):
        assert sid in STRATEGY_MAP
        short = STRATEGY_MAP[sid](hist.iloc[:100])
        assert short["action"] == "HOLD" and "220" in short["reasons"][0]
    # the live result on the last bar equals the scan's signal there
    sigs = pro.scan_ema_pullback(hist)
    k = sorted(sigs)[-1]
    assert STRATEGY_MAP[6](hist.iloc[:k + 1]) == sigs[k]


# ------------------------------------------------------------------ H4 trend filter

def test_htf_lookup_uses_last_closed_candle():
    idx = pd.date_range("2026-01-01", periods=260, freq="4h")
    close = np.r_[np.linspace(1.0, 1.5, 250), np.linspace(1.5, 1.0, 10)]
    h4 = pd.DataFrame({"open": close, "high": close + .001, "low": close - .001, "close": close}, index=idx)
    trend_at = pro.htf_trend_lookup(h4, 4 * 3600)
    assert trend_at(idx[0]) is None                          # nothing closed yet
    assert trend_at(idx[249] + pd.Timedelta(hours=4)) == "up"
    # inside candle 250 only candle 249 is closed: still "up"
    assert trend_at(idx[250] + pd.Timedelta(hours=2)) == "up"
    assert pro.htf_agrees({"action": "BUY"}, "up") and not pro.htf_agrees({"action": "SELL"}, "up")
    assert not pro.htf_agrees({"action": "BUY"}, "flat")


# ------------------------------------------------------------------ bot stops

class _Bot:
    def __init__(self, sid, mode="ATR", mult=2.5, rr=2.0):
        self.strategy_id, self.stop_mode, self.atr_mult, self.risk_reward = sid, mode, mult, rr


def test_stop_distances():
    sig = {"atr": 0.002, "sl_distance": 0.0035}
    assert stop_distances(_Bot(5, "PIPS"), sig) is None
    assert stop_distances(_Bot(5), sig) == pytest.approx((0.005, 0.010))
    assert stop_distances(_Bot(1, mult=1.5, rr=3), sig) == pytest.approx((0.003, 0.009))
    assert stop_distances(_Bot(7), sig) == pytest.approx((0.0035, 0.007))   # SMC structure stop
    assert stop_distances(_Bot(5), {"atr": None}) is None                     # falls back to pips


# ------------------------------------------------------------------ backtests

def test_backtest_atr_mode_r_multiples(hist):
    r = bt.run_backtest("EURUSD", 6, "4h", "2026-01-01", "2026-12-31", history=hist,
                        stop_mode="ATR", atr_mult=2.5, risk_reward=2.0, spread_pips=1.0)
    assert "error" not in r and r["total_trades"] > 0
    for t in r["trades"]:
        if t["exit_reason"] == "take_profit":
            assert t["r_multiple"] == pytest.approx(2.0)
        elif t["exit_reason"] == "stop_loss":
            assert t["r_multiple"] == pytest.approx(-1.0)
    assert r["total_r"] == pytest.approx(sum(t["r_multiple"] for t in r["trades"]), abs=0.01)
    assert r["assumptions"]["stop_mode"] == "ATR"


def test_backtest_pro_h1_uses_h4_filter(hist):
    h1 = hist
    h4 = make_history(n=600, seed=3, freq="4h", start="2025-11-01")
    r = bt.run_backtest("EURUSD", 5, "1h", "2026-01-01", "2026-12-31", history=h1,
                        htf_history=h4, stop_mode="ATR")
    assert "error" not in r
    trend_at = pro.htf_trend_lookup(h4, 4 * 3600)
    for t in r["trades"]:
        # signal bar closed one hour before entry; the filter looked at H4 at that time
        assert pro.htf_agrees({"action": t["side"]}, trend_at(pd.Timestamp(t["entry_time"])))


def test_backtest_old_strategies_still_pips(hist):
    r = bt.run_backtest("EURUSD", 1, "1h", "2026-01-01", "2026-12-31", history=hist.iloc[:600])
    assert "error" not in r
    for t in r["trades"]:
        assert t["risk_distance"] == pytest.approx(0.0050, abs=1e-9)


def test_five_minute_timeframe():
    assert TIMEFRAME_SECONDS["5m"] == 300
    h = make_history(n=400, freq="5min", start="2026-03-02")
    r = bt.run_backtest("EURUSD", 3, "5m", "2026-03-02", "2026-03-04", history=h)
    assert "error" not in r
