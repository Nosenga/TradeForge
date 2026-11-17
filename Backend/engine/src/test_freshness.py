from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pandas as pd
import pytest


@pytest.fixture
def market_data_module(monkeypatch):
    import psycopg2.pool

    monkeypatch.setattr(psycopg2.pool, "SimpleConnectionPool", lambda *args, **kwargs: None)

    import market_data

    return market_data


def _cached_rows(age):
    newest = datetime.now(timezone.utc) - age
    older = newest - timedelta(hours=1)
    return [
        {
            "timestamp": newest.isoformat(),
            "open": 1.0,
            "high": 1.01,
            "low": 0.99,
            "close": 1.005,
            "volume": 1000.0,
        },
        {
            "timestamp": older.isoformat(),
            "open": 1.0,
            "high": 1.01,
            "low": 0.99,
            "close": 1.005,
            "volume": 1000.0,
        },
    ]


def _fetched_frame():
    return pd.DataFrame({
        "timestamp": [pd.Timestamp("2025-01-01T00:00:00")],
        "open": [1.0],
        "high": [1.01],
        "low": [0.99],
        "close": [1.005],
        "volume": [1000.0],
    })


def test_fresh_cached_data_is_returned_without_fetch(monkeypatch, market_data_module):

    fixed_now = pd.Timestamp("2025-01-01T12:00:00")
    monkeypatch.setattr(market_data_module, "_utc_now", lambda: fixed_now)
    newest = fixed_now - timedelta(hours=1)
    older = newest - timedelta(hours=1)
    fresh_rows = [
        {"timestamp": newest.isoformat(), "open": 1.0, "high": 1.01, "low": 0.99, "close": 1.005, "volume": 1000.0},
        {"timestamp": older.isoformat(), "open": 1.0, "high": 1.01, "low": 0.99, "close": 1.005, "volume": 1000.0},
    ]
    get_market_data = Mock(return_value=fresh_rows)
    fetch_ohlcv = Mock()
    monkeypatch.setattr(market_data_module, "get_market_data", get_market_data)
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", fetch_ohlcv)

    result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=2)

    assert result == fresh_rows
    fetch_ohlcv.assert_not_called()


def test_stale_cached_data_triggers_fetch(monkeypatch, market_data_module):

    fixed_now = pd.Timestamp("2025-01-01T12:00:00")
    monkeypatch.setattr(market_data_module, "_utc_now", lambda: fixed_now)

    newest = fixed_now - timedelta(hours=3)
    older = newest - timedelta(hours=1)
    stale_rows = [
        {"timestamp": newest.isoformat(), "open": 1.0, "high": 1.01, "low": 0.99, "close": 1.005, "volume": 1000.0},
        {"timestamp": older.isoformat(), "open": 1.0, "high": 1.01, "low": 0.99, "close": 1.005, "volume": 1000.0},
    ]
    get_market_data = Mock(return_value=stale_rows)
    fetch_ohlcv = Mock(return_value=_fetched_frame())
    monkeypatch.setattr(market_data_module, "_last_fetch_times", {})
    monkeypatch.setattr(market_data_module, "get_market_data", get_market_data)
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", fetch_ohlcv)
    monkeypatch.setattr(market_data_module, "save_market_data", Mock())

    result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=2)

    assert len(result) == 1
    fetch_ohlcv.assert_called_once_with("EURUSD", "1h", 2)
