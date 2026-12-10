"""mt5_data + provider switch, against a fake MetaTrader5 module."""
import sys
import types
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

H = 3600
NOW = 1_800_000_000.0  # a fixed "now" (UTC epoch)


def fake_mt5(server_offset_h=2, tick_age=1, n=5, visible=True):
    m = types.ModuleType("MetaTrader5")
    m.TIMEFRAME_M15, m.TIMEFRAME_H1, m.TIMEFRAME_H4, m.TIMEFRAME_D1, m.TIMEFRAME_W1 = 15, 16385, 16388, 16408, 32769
    m.calls = []
    m.terminal_info = lambda: NS()
    m.initialize = lambda: True
    m.last_error = lambda: (0, "fake")
    m.symbol_info = lambda s: NS(visible=visible) if s.startswith("EURUSD") else None
    m.symbol_select = lambda s, on: True
    m.symbol_info_tick = lambda s: NS(time=int(NOW + server_offset_h * H - tick_age))
    first = 1_799_990_000 // H * H + server_offset_h * H  # server-time open of oldest bar

    def copy_rates_from_pos(sym, tf, start, count):
        m.calls.append((sym, tf, start, count))
        dt = np.dtype([("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"),
                       ("close", "<f8"), ("tick_volume", "<u8"), ("spread", "<i4"), ("real_volume", "<u8")])
        rows = [(first + i * H, 1.1 + i / 1000, 1.2, 1.0, 1.1 + i / 1000, 100 + i, 1, 0) for i in range(n)]
        return np.array(rows, dtype=dt)

    m.copy_rates_from_pos = copy_rates_from_pos
    return m, first


@pytest.fixture
def md(monkeypatch):
    for name in ["mt5_data", "mt5_executor"]:
        sys.modules.pop(name, None)
    import mt5_executor
    import mt5_data
    monkeypatch.setattr(mt5_data, "_cached_offset_hours", None)
    monkeypatch.setattr(mt5_data.time, "time", lambda: NOW)
    yield mt5_data, mt5_executor
    for name in ["mt5_data", "mt5_executor"]:
        sys.modules.pop(name, None)


def test_candles_are_newest_first_in_utc(md, monkeypatch):
    mt5_data, ex = md
    fake, first = fake_mt5(server_offset_h=2)
    monkeypatch.setattr(ex, "_mt5", fake)
    df = mt5_data.fetch_ohlcv("EURUSD", "1h", 5)
    assert list(df.columns) == ["timestamp", "open", "high", "low", "close", "volume"]
    assert df["timestamp"].iloc[-1] == pd.Timestamp(first - 2 * H, unit="s")   # oldest, shifted to UTC
    assert df["timestamp"].iloc[0] > df["timestamp"].iloc[1]                   # newest first
    assert df["close"].iloc[0] == pytest.approx(1.104)
    assert fake.calls == [("EURUSD", fake.TIMEFRAME_H1, 0, 5)]


def test_offset_env_override_and_suffix(md, monkeypatch):
    mt5_data, ex = md
    fake, first = fake_mt5(server_offset_h=3)
    monkeypatch.setattr(ex, "_mt5", fake)
    monkeypatch.setenv("MT5_SERVER_UTC_OFFSET_HOURS", "3")
    monkeypatch.setenv("MT5_SYMBOL_SUFFIX", "b")
    df = mt5_data.fetch_ohlcv("eurusd", "4h", 5)
    assert fake.calls[0][:2] == ("EURUSDb", fake.TIMEFRAME_H4)
    assert df["timestamp"].iloc[-1] == pd.Timestamp(first - 3 * H, unit="s")


def test_stale_tick_falls_back_to_last_measured_offset(md, monkeypatch):
    mt5_data, ex = md
    fresh, _ = fake_mt5(server_offset_h=3, tick_age=1)
    assert mt5_data.server_offset_hours(fresh, now=NOW) == 3
    weekend, _ = fake_mt5(server_offset_h=3, tick_age=40 * H + 1234)   # market closed
    assert mt5_data.server_offset_hours(weekend, now=NOW) == 3        # remembered


def test_unknown_symbol_and_timeframe(md, monkeypatch):
    mt5_data, ex = md
    fake, _ = fake_mt5()
    monkeypatch.setattr(ex, "_mt5", fake)
    with pytest.raises(RuntimeError, match="not offered"):
        mt5_data.fetch_ohlcv("XAUUSD", "1h", 5)
    with pytest.raises(ValueError):
        mt5_data.fetch_ohlcv("EURUSD", "2h", 5)


def test_mt5_closed_gives_clear_error(md, monkeypatch):
    mt5_data, ex = md
    fake, _ = fake_mt5()
    fake.terminal_info = lambda: None
    fake.initialize = lambda: False
    monkeypatch.setattr(ex, "_mt5", fake)
    with pytest.raises(RuntimeError, match="Is MetaTrader 5 open"):
        mt5_data.fetch_ohlcv("EURUSD", "1h", 5)


def test_provider_switch(monkeypatch):
    import contextlib
    database = types.ModuleType("database")
    database.db_connection = contextlib.nullcontext
    database.get_market_data = lambda *a, **k: []
    database.insert_market_data = lambda *a, **k: 0
    monkeypatch.setitem(sys.modules, "database", database)
    sys.modules.pop("market_data", None)
    import market_data
    called = []
    fake_mod = types.ModuleType("mt5_data")
    fake_mod.fetch_ohlcv = lambda s, i, n: called.append(("mt5", s, i, n)) or "mt5-df"
    monkeypatch.setitem(sys.modules, "mt5_data", fake_mod)
    monkeypatch.setattr(market_data, "fetch_twelvedata", lambda s, i, n: called.append(("td", s, i, n)) or "td-df")

    assert market_data.fetch_ohlcv("EURUSD", "1h", 10) == "td-df"
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "MT5")
    assert market_data.fetch_ohlcv("EURUSD", "1h", 10) == "mt5-df"
    assert called == [("td", "EURUSD", "1h", 10), ("mt5", "EURUSD", "1h", 10)]
    sys.modules.pop("market_data", None)
