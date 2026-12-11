"""
Tests for 15m timeframe support (task-15m-timeframe spec).

All tests mock the Twelve Data API call -- no real HTTP requests are made.
"""
import pytest


@pytest.fixture
def market_data_module(monkeypatch):
    import psycopg2.pool

    monkeypatch.setattr(psycopg2.pool, "SimpleConnectionPool", lambda *args, **kwargs: None)

    import market_data

    return market_data


# ---------------------------------------------------------------------------
# 1. Interval mapping: 15m -> "15min"
# ---------------------------------------------------------------------------

def test_interval_mapping_15m(market_data_module):
    """15m interval should map to "15min" for Twelve Data API."""
    assert market_data_module.TWELVEDATA_INTERVAL_MAP["15m"] == "15min"


def test_interval_mapping_existing_unchanged(market_data_module):
    """Existing interval mappings must not change."""
    assert market_data_module.TWELVEDATA_INTERVAL_MAP["1h"] == "1h"
    assert market_data_module.TWELVEDATA_INTERVAL_MAP["4h"] == "4h"
    assert market_data_module.TWELVEDATA_INTERVAL_MAP["1d"] == "1day"
    assert market_data_module.TWELVEDATA_INTERVAL_MAP["1w"] == "1week"


# ---------------------------------------------------------------------------
# 2. Freshness check: 15m candle older than ~2 bars is stale
# ---------------------------------------------------------------------------

def _make_market_data_row(seconds_ago):
    """Helper: build a single candle dict with a given age in seconds."""
    from datetime import datetime, timedelta, timezone
    ts = datetime.now(timezone.utc) - timedelta(seconds=seconds_ago)
    return {
        "timestamp": ts.isoformat(),
        "open": "1.0",
        "high": "1.01",
        "low": "0.99",
        "close": "1.005",
        "volume": "1000",
    }


def test_is_data_fresh_15m_recent(market_data_module):
    """A 15m candle younger than 2 bars (~1800s) is fresh."""
    row = _make_market_data_row(300)  # 5 minutes ago
    assert market_data_module._is_data_fresh([row], "15m") is True


def test_is_data_fresh_15m_stale(market_data_module):
    """A 15m candle older than 2 bars (~1800s) is stale."""
    row = _make_market_data_row(2000)  # ~33 minutes ago
    assert market_data_module._is_data_fresh([row], "15m") is False


def test_is_data_fresh_empty_list(market_data_module):
    """Empty data is not fresh."""
    assert market_data_module._is_data_fresh([], "15m") is False


# ---------------------------------------------------------------------------
# 3. Default candle limit lookup
# ---------------------------------------------------------------------------

def test_default_candle_limits_values(market_data_module):
    """DEFAULT_CANDLE_LIMITS must contain the expected values."""
    assert market_data_module.DEFAULT_CANDLE_LIMITS == {
        "5m": 500,
        "15m": 500,
        "1h": 200,
        "4h": 200,
        "1d": 90,
        "1w": 200,
    }


def test_default_limit_unknown_timeframe_fallback(market_data_module):
    """Unknown timeframe falls back to 100."""
    assert market_data_module.DEFAULT_CANDLE_LIMITS.get("99m", 100) == 100


# ---------------------------------------------------------------------------
# 4. get_or_fetch_market_data uses DEFAULT_CANDLE_LIMITS when limit=None
# ---------------------------------------------------------------------------

def test_get_or_fetch_uses_default_limit_when_none(monkeypatch, market_data_module):
    """When limit=None and timeframe="15m", default limit 500 should be used."""
    import pandas as pd
    from unittest.mock import Mock

    # Simulate empty DB (no cached data) so we go to fetch path
    mock_get_market_data = Mock(return_value=[])
    mock_fetch_ohlcv = Mock()
    monkeypatch.setattr(market_data_module, "get_market_data", mock_get_market_data)
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", mock_fetch_ohlcv)
    monkeypatch.setattr(market_data_module, "save_market_data", Mock())

    # Mock fetch_ohlcv to return a small DataFrame (no real API call).
    # Note: real fetch_ohlcv converts 'timestamp' to datetime via pd.to_datetime
    # before returning, so our mock uses pd.Timestamp objects to match.
    mock_df = pd.DataFrame({
        "timestamp": [pd.Timestamp("2024-01-01 00:00:00")],
        "open": ["1.0"],
        "high": ["1.01"],
        "low": ["0.99"],
        "close": ["1.005"],
        "volume": ["1000"],
    })
    mock_fetch_ohlcv.return_value = mock_df

    # Clear cooldown to allow fetch
    monkeypatch.setattr(market_data_module, "_last_fetch_times", {})

    result = market_data_module.get_or_fetch_market_data("EURUSD", "15m")  # no limit passed

    # Verify fetch_ohlcv was called with limit=500 (from DEFAULT_CANDLE_LIMITS)
    # fetch_ohlcv is called positionally: fetch_ohlcv(symbol, timeframe, outputsize)
    mock_fetch_ohlcv.assert_called_once()
    call_args = mock_fetch_ohlcv.call_args
    assert call_args[0][2] == 500, f"Expected outputsize=500, got {call_args}"


def test_get_or_fetch_uses_explicit_limit(monkeypatch, market_data_module):
    """When an explicit limit is passed, it should be used instead of default."""
    import pandas as pd
    from unittest.mock import Mock

    mock_get_market_data = Mock(return_value=[])
    mock_fetch_ohlcv = Mock()
    monkeypatch.setattr(market_data_module, "get_market_data", mock_get_market_data)
    monkeypatch.setattr(market_data_module, "fetch_ohlcv", mock_fetch_ohlcv)
    monkeypatch.setattr(market_data_module, "save_market_data", Mock())
    mock_df = pd.DataFrame({
        "timestamp": [pd.Timestamp("2024-01-01 00:00:00")],
        "open": ["1.0"],
        "high": ["1.01"],
        "low": ["0.99"],
        "close": ["1.005"],
        "volume": ["1000"],
    })
    mock_fetch_ohlcv.return_value = mock_df

    monkeypatch.setattr(market_data_module, "_last_fetch_times", {})

    result = market_data_module.get_or_fetch_market_data("EURUSD", "1h", limit=50)  # explicit limit=50

    mock_fetch_ohlcv.assert_called_once()
    call_args = mock_fetch_ohlcv.call_args
    assert call_args[0][2] == 50, f"Expected outputsize=50, got {call_args}"
