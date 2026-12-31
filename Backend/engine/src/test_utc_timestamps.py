from datetime import datetime, timezone
from unittest.mock import Mock

import pandas as pd
import pytest


@pytest.fixture
def market_data_module(monkeypatch):
    import psycopg2.pool

    monkeypatch.setattr(psycopg2.pool, "SimpleConnectionPool", lambda *args, **kwargs: None)

    import market_data

    return market_data


def _row(ts):
    return {
        "timestamp": ts,
        "open": 1.0,
        "high": 1.1,
        "low": 0.9,
        "close": 1.05,
        "volume": 1000.0,
    }


@pytest.mark.parametrize(
    "timeframe, now, latest_ts, expected",
    [
        ("1h", pd.Timestamp("2024-05-01T18:21:00Z"), "2024-05-01T17:00:00Z", True),
        ("1h", pd.Timestamp("2024-05-01T18:21:00Z"), "2024-05-01T16:00:00Z", False),
        ("1h", pd.Timestamp("2024-05-01T18:21:00Z"), "2024-05-02T04:00:00Z", False),
        ("1h", pd.Timestamp("2024-05-01T18:00:30Z"), "2024-05-01T17:00:00Z", True),
        ("15m", pd.Timestamp("2024-05-01T18:21:00Z"), "2024-05-01T18:00:00Z", True),
        ("15m", pd.Timestamp("2024-05-01T18:21:00Z"), "2024-05-01T17:30:00Z", False),
    ],
)
def test_is_data_fresh_hourly_and_15m_rules(market_data_module, timeframe, now, latest_ts, expected):
    assert market_data_module._is_data_fresh([_row(latest_ts)], timeframe, now=now) is expected


def test_get_market_data_keeps_newest_row_first(monkeypatch):
    import database

    older = pd.Timestamp("2024-05-01T17:00:00Z").to_pydatetime()
    newer = pd.Timestamp("2024-05-01T18:00:00Z").to_pydatetime()

    class FakeCursor:
        def __init__(self, rows):
            self.rows = rows

        def execute(self, query, params):
            self.query = query
            self.params = params

        def fetchall(self):
            return self.rows

        def close(self):
            pass

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def cursor(self):
            return FakeCursor([
                (1.0, 1.1, 0.9, 1.05, 1000.0, newer),
                (1.0, 1.1, 0.9, 1.05, 1000.0, older),
            ])

    monkeypatch.setattr(database, "db_connection", lambda read_only=False: FakeConnection())

    rows = database.get_market_data("EURUSD", "1h", limit=2)

    assert [row["timestamp"] for row in rows] == [
        newer.isoformat(),
        older.isoformat(),
    ]


def test_fetch_ohlcv_requests_utc_timezone(monkeypatch, market_data_module):
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "values": [{
            "datetime": "2024-05-01T17:00:00",
            "open": "1.0000",
            "high": "1.1000",
            "low": "0.9000",
            "close": "1.0500",
            "volume": "1000",
        }]
    }

    request_mock = Mock(return_value=response)
    monkeypatch.setattr(market_data_module.requests, "get", request_mock)

    df = market_data_module.fetch_ohlcv("EURUSD", "1h", 3)

    assert request_mock.call_args.kwargs["params"]["timezone"] == "UTC"
    assert df["timestamp"].iloc[0] == pd.Timestamp("2024-05-01 17:00:00")
    assert df["close"].iloc[0] == 1.05


def test_get_or_fetch_market_data_uses_stale_cache_and_skips_fresh_cache(monkeypatch, market_data_module):
    fixed_now = pd.Timestamp("2024-05-01T18:21:00")
    monkeypatch.setattr(market_data_module, "_utc_now", lambda: fixed_now)

    fresh_rows = [_row("2024-05-01T17:00:00Z")]
    stale_rows = [_row("2024-05-01T16:00:00Z")]

    fetch_calls = []

    def fake_fetch(*args, **kwargs):
        fetch_calls.append((args, kwargs))
        return pd.DataFrame({
            "timestamp": [pd.Timestamp("2024-05-01T17:00:00")],
            "open": [1.0],
            "high": [1.1],
            "low": [0.9],
            "close": [1.05],
            "volume": [1000.0],
        })

    monkeypatch.setattr(market_data_module, "_last_fetch_times", {})
    monkeypatch.setattr(market_data_module, "save_market_data", Mock())

    monkeypatch.setattr(market_data_module, "get_market_data", Mock(return_value=stale_rows))
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", fake_fetch)

    result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=1)
    assert len(result) == 1
    assert len(fetch_calls) == 1

    monkeypatch.setattr(market_data_module, "get_market_data", Mock(return_value=fresh_rows))
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", Mock())

    result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=1)
    assert result == fresh_rows
    market_data_module.fetch_ohlcv.assert_not_called()


def test_filter_closed_candles_excludes_open_bars(monkeypatch, market_data_module):
    now = pd.Timestamp("2024-05-01T14:48:00Z")
    rows = [
        _row("2024-05-01T14:00:00Z"),
        _row("2024-05-01T13:00:00Z"),
    ]

    filtered = market_data_module._filter_closed_candles(rows, "1h", now=now)
    assert [row["timestamp"] for row in filtered] == ["2024-05-01T13:00:00Z"]

    rows_15m = [_row("2024-05-01T14:45:00Z"), _row("2024-05-01T14:30:00Z")]
    filtered_15m = market_data_module._filter_closed_candles(rows_15m, "15m", now=now)
    assert [row["timestamp"] for row in filtered_15m] == ["2024-05-01T14:30:00Z"]


def test_weekly_and_daily_freshness_boundaries(monkeypatch, market_data_module):
    assert market_data_module._is_data_fresh([_row("2026-11-09T00:00:00Z")], "1w", now=pd.Timestamp("2026-11-16T12:00:00Z")) is True
    assert market_data_module._is_data_fresh([_row("2024-04-30T00:00:00Z")], "1d", now=pd.Timestamp("2024-05-01T12:00:00Z")) is True


def test_no_fetch_when_only_a_forming_candle_would_be_returned(monkeypatch, market_data_module):
    fixed_now = pd.Timestamp("2024-05-01T18:21:00")
    monkeypatch.setattr(market_data_module, "_utc_now", lambda: fixed_now)
    monkeypatch.setattr(market_data_module, "_last_fetch_times", {})

    rows = [{
        "timestamp": fixed_now.isoformat(),
        "open": 1.0,
        "high": 1.1,
        "low": 0.9,
        "close": 1.05,
        "volume": 1000.0,
    }]
    for i in range(1, 101):
        row_ts = fixed_now - pd.Timedelta(hours=i)
        rows.append({
            "timestamp": row_ts.isoformat(),
            "open": 1.0,
            "high": 1.1,
            "low": 0.9,
            "close": 1.05,
            "volume": 1000.0,
        })

    get_market_data = Mock(return_value=rows)
    fetch_ohlcv = Mock()
    monkeypatch.setattr(market_data_module, "get_market_data", get_market_data)
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", fetch_ohlcv)

    result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=100)

    assert len(result) == 100
    fetch_ohlcv.assert_not_called()


def test_format_symbol_for_api_maps_gold_and_leaves_others_alone(market_data_module):
    format_symbol = market_data_module.format_symbol_for_api

    assert format_symbol("XAUUSD") == "XAU/USD"
    assert format_symbol("xauusd") == "XAU/USD"
    assert format_symbol("EURUSD") == "EUR/USD"
    assert format_symbol("USDJPY") == "USD/JPY"
    assert format_symbol("BTCUSD") == "BTC/USD"
