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
    m.TIMEFRAME_M5 = 5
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


@pytest.fixture
def mdmod(monkeypatch):
    import contextlib
    database = types.ModuleType("database")
    database.db_connection = contextlib.nullcontext
    database.get_market_data = lambda *a, **k: []
    database.insert_market_data = lambda *a, **k: 0
    monkeypatch.setitem(sys.modules, "database", database)
    sys.modules.pop("market_data", None)
    import market_data
    monkeypatch.setattr(market_data, "_last_fetch_times", {})
    yield market_data
    sys.modules.pop("market_data", None)


def _rows(stamps):
    return [{"timestamp": pd.Timestamp(s).isoformat(), "open": 1.0, "high": 1.0, "low": 1.0,
             "close": 1.0, "volume": 0.0} for s in stamps]


def test_gap_detection(mdmod):
    weekend = _rows(["2026-12-07 00:00", "2026-12-04 21:00"])           # Fri -> Mon
    hole = _rows(["2026-12-10 19:00", "2026-11-19 14:00"])              # 3 weeks missing
    assert not mdmod._has_gap(weekend, "1h")
    assert mdmod._has_gap(hole, "1h")


def test_backfill_reaches_back_to_oldest_cached_candle(mdmod, monkeypatch):
    rows = _rows(["2026-12-10 19:00", "2026-11-19 14:00"])
    now = pd.Timestamp("2026-12-10 20:30")
    assert mdmod._backfill_size(rows, "1h", 2, now=now) == 2          # twelvedata: unchanged
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "mt5")
    n = mdmod._backfill_size(rows, "1h", 2, now=now)
    assert n >= (now - pd.Timestamp("2026-11-19 14:00")).total_seconds() // 3600
    assert mdmod._backfill_size([], "1h", 2, now=now) == 200          # small asks still fetch a window


def test_mt5_refetch_fills_gap_and_saves_everything(mdmod, monkeypatch):
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "mt5")
    now = pd.Timestamp.now(tz="UTC").tz_localize(None).floor("h")
    cached = _rows([now - pd.Timedelta(hours=1), now - pd.Timedelta(days=21)])
    monkeypatch.setattr(mdmod, "get_market_data", lambda *a, **k: cached)
    asked, saved = [], []

    def fetch(symbol, tf, n):
        asked.append(n)
        stamps = [now - pd.Timedelta(hours=i) for i in range(n)]          # includes the forming bar
        return pd.DataFrame({"timestamp": stamps, "open": 1.1, "high": 1.1, "low": 1.1,
                             "close": 1.1, "volume": 0.0})

    monkeypatch.setattr(mdmod, "fetch_ohlcv", fetch)
    monkeypatch.setattr(mdmod, "save_market_data", lambda s, tf, df: saved.append(len(df)))
    out = mdmod.get_or_fetch_market_data("EURUSD", "1h", 2)
    assert asked[0] >= 21 * 24                       # reached back over the hole
    assert saved[0] == asked[0] - 1                  # all closed candles saved, not just 2
    assert len(out) == 2
