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


def _stale_cached_rows():
    timestamp = (datetime.now(timezone.utc) - timedelta(hours=3)).isoformat()
    return [{
        "timestamp": timestamp,
        "open": 1.0,
        "high": 1.01,
        "low": 0.99,
        "close": 1.005,
        "volume": 1000.0,
    }]


def _fetched_frame():
    return pd.DataFrame({
        "timestamp": [pd.Timestamp("2025-01-01T00:00:00")],
        "open": [1.0],
        "high": [1.01],
        "low": [0.99],
        "close": [1.005],
        "volume": [1000.0],
    })


def test_stale_data_is_served_during_cooldown_then_refetched(monkeypatch, market_data_module):

    stale_rows = _stale_cached_rows()
    monkeypatch.setattr(market_data_module, "_last_fetch_times", {})
    get_market_data = Mock(return_value=stale_rows)
    fetch_ohlcv = Mock(return_value=_fetched_frame())
    monkeypatch.setattr(market_data_module, "get_market_data", get_market_data)
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", fetch_ohlcv)
    monkeypatch.setattr(market_data_module, "save_market_data", Mock())

    now = iter((2000.0, 2010.0, 2010.0, 2000.0 + market_data_module.COOLDOWN_SECONDS + 1))
    monkeypatch.setattr(market_data_module.time, "time", lambda: next(now))

    first_result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=1)
    second_result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=1)
    third_result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=1)

    assert len(first_result) == 1
    assert second_result == stale_rows
    assert len(third_result) == 1
    assert fetch_ohlcv.call_count == 2
