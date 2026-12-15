"""News guard window and backtest hooks (spread per candle, skipped entries). No network."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

import backtest as bt
import news_guard as ng

T0 = datetime(2026, 12, 4, 13, 30, tzinfo=timezone.utc)   # an 08:30 New York release


def test_currencies_skip_metals_and_crypto():
    assert ng.currencies("XAUUSD") == ["USD"]
    assert ng.currencies("BTCUSD") == ["USD"]
    assert ng.currencies("EURUSD") == ["EUR", "USD"]


def test_window_30_before_60_after():
    ev = [T0]
    assert ng.in_window(T0 - timedelta(minutes=31), ev, 30, 60) is None
    assert ng.in_window(T0 - timedelta(minutes=30), ev, 30, 60) == T0
    assert ng.in_window(T0 + timedelta(minutes=60), ev, 30, 60) == T0
    assert ng.in_window(T0 + timedelta(minutes=61), ev, 30, 60) is None


def _cal(tmp_path, events):
    cal = ng.Calendar(cache_file=tmp_path / "c.json")
    cal.events = ng._parse(events)
    cal.fetched_at = T0
    return cal


def test_check_blocks_high_usd_only(tmp_path, monkeypatch):
    monkeypatch.setenv("NEWS_GUARD", "hold")
    cal = _cal(tmp_path, [{"title": "Non-Farm Employment Change", "country": "USD", "impact": "High",
                           "date": "2026-12-04T08:30:00-05:00"},
                          {"title": "German CPI", "country": "EUR", "impact": "High",
                           "date": "2026-12-04T13:00:00+00:00"}])
    r = cal.check("XAUUSD", now=T0 - timedelta(minutes=10))
    assert r["blocked"] and "Non-Farm" in r["reason"] and "in 10 min" in r["reason"]
    assert not cal.check("XAUUSD", now=T0 - timedelta(hours=2))["blocked"]
    assert cal.check("EURUSD", now=datetime(2026, 12, 4, 13, 5, tzinfo=timezone.utc))["blocked"]


def test_check_off_and_unavailable_never_block(tmp_path, monkeypatch):
    cal = _cal(tmp_path, [{"title": "CPI", "country": "USD", "impact": "High", "date": T0.isoformat()}])
    monkeypatch.setenv("NEWS_GUARD", "off")
    assert not cal.check("XAUUSD", now=T0)["blocked"]
    monkeypatch.setenv("NEWS_GUARD", "hold")
    empty = ng.Calendar(cache_file=tmp_path / "none.json")
    monkeypatch.setattr(empty, "_download", lambda: (_ for _ in ()).throw(OSError("offline")))
    r = empty.check("XAUUSD", now=T0)
    assert not r["blocked"] and "unavailable" in r["reason"]


def _trend_df(n=400):
    idx = pd.date_range("2026-01-01", periods=n, freq="4h")
    close = 2000 + np.arange(n) * 2.0
    return pd.DataFrame({"open": close - 1, "high": close + 3, "low": close - 3, "close": close,
                         "volume": 0.0}, index=idx)


def _always_buy(df):
    return {t: {"action": "BUY", "confidence": 1.0, "strategy": "test"} for t in df.index}


def test_skip_entry_counts_news(tmp_path):
    df = _trend_df()
    sigs = _always_buy(df)
    base = bt.run_backtest("XAUUSD", 6, "4h", str(df.index[150].date()), "2100-01-01", history=df,
                           precomputed=sigs, stop_mode="ATR", min_confidence=0)
    none = bt.run_backtest("XAUUSD", 6, "4h", str(df.index[150].date()), "2100-01-01", history=df,
                           precomputed=sigs, stop_mode="ATR", min_confidence=0, skip_entry=lambda ts: True)
    assert base["total_trades"] > 0
    assert none["total_trades"] == 0 and none["signals_skipped"]["news"] > 0


def test_spread_series_raises_cost_but_never_below_flat():
    df = _trend_df()
    sigs = _always_buy(df)
    kw = dict(history=df, precomputed=sigs, stop_mode="ATR", min_confidence=0, spread_pips=30)
    start = str(df.index[150].date())
    flat = bt.run_backtest("XAUUSD", 6, "4h", start, "2100-01-01", **kw)
    tiny = bt.run_backtest("XAUUSD", 6, "4h", start, "2100-01-01",
                           spread_series=pd.Series(0.01, index=df.index), **kw)
    wide = bt.run_backtest("XAUUSD", 6, "4h", start, "2100-01-01",
                           spread_series=pd.Series(2.0, index=df.index), **kw)
    assert tiny["total_r"] == flat["total_r"]          # floor = flat spread
    assert wide["trades"][0]["entry_price"] > flat["trades"][0]["entry_price"]
