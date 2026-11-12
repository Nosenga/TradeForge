"""
Tests for 15m timeframe support (task-15m-timeframe spec).

All tests mock the Twelve Data API call -- no real HTTP requests are made.
"""
import pytest
from unittest.mock import patch
from market_data import (
    TWELVEDATA_INTERVAL_MAP,
    TIMEFRAME_SECONDS,
    DEFAULT_CANDLE_LIMITS,
    _is_data_fresh,
    get_or_fetch_market_data,
    get_market_data,
)


# ---------------------------------------------------------------------------
# 1. Interval mapping: 15m -> "15min"
# ---------------------------------------------------------------------------

def test_interval_mapping_15m():
    """15m interval should map to "15min" for Twelve Data API."""
    assert TWELVEDATA_INTERVAL_MAP["15m"] == "15min"


def test_interval_mapping_existing_unchanged():
    """Existing interval mappings must not change."""
    assert TWELVEDATA_INTERVAL_MAP["1h"] == "1h"
    assert TWELVEDATA_INTERVAL_MAP["4h"] == "4h"
    assert TWELVEDATA_INTERVAL_MAP["1d"] == "1day"
    assert TWELVEDATA_INTERVAL_MAP["1w"] == "1week"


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


def test_is_data_fresh_15m_recent():
    """A 15m candle younger than 2 bars (~1800s) is fresh."""
    row = _make_market_data_row(300)  # 5 minutes ago
    assert _is_data_fresh([row], "15m") is True


def test_is_data_fresh_15m_stale():
    """A 15m candle older than 2 bars (~1800s) is stale."""
    row = _make_market_data_row(2000)  # ~33 minutes ago
    assert _is_data_fresh([row], "15m") is False


def test_is_data_fresh_empty_list():
    """Empty data is not fresh."""
    assert _is_data_fresh([], "15m") is False


# ---------------------------------------------------------------------------
# 3. Default candle limit lookup
# ---------------------------------------------------------------------------

def test_default_candle_limits_values():
    """DEFAULT_CANDLE_LIMITS must contain the expected values."""
    assert DEFAULT_CANDLE_LIMITS == {
        "15m": 500,
        "1h": 200,
        "4h": 200,
        "1d": 90,
        "1w": 200,
    }


def test_default_limit_unknown_timeframe_fallback():
    """Unknown timeframe falls back to 100."""
    assert DEFAULT_CANDLE_LIMITS.get("99m", 100) == 100


# ---------------------------------------------------------------------------
# 4. get_or_fetch_market_data uses DEFAULT_CANDLE_LIMITS when limit=None
# ---------------------------------------------------------------------------

@patch("market_data.fetch_ohlcv")
@patch("market_data.get_market_data")
def test_get_or_fetch_uses_default_limit_when_none(mock_get_market_data, mock_fetch_ohlcv):
    """When limit=None and timeframe="15m", default limit 500 should be used."""
    import pandas as pd

    # Simulate empty DB (no cached data) so we go to fetch path
    mock_get_market_data.return_value = []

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
    import market_data
    market_data._last_fetch_times.clear()

    result = get_or_fetch_market_data("EURUSD", "15m")  # no limit passed

    # Verify fetch_ohlcv was called with limit=500 (from DEFAULT_CANDLE_LIMITS)
    # fetch_ohlcv is called positionally: fetch_ohlcv(symbol, timeframe, outputsize)
    mock_fetch_ohlcv.assert_called_once()
    call_args = mock_fetch_ohlcv.call_args
    assert call_args[0][2] == 500, f"Expected outputsize=500, got {call_args}"


@patch("market_data.fetch_ohlcv")
@patch("market_data.get_market_data")
def test_get_or_fetch_uses_explicit_limit(mock_get_market_data, mock_fetch_ohlcv):
    """When an explicit limit is passed, it should be used instead of default."""
    import pandas as pd

    mock_get_market_data.return_value = []
    mock_df = pd.DataFrame({
        "timestamp": [pd.Timestamp("2024-01-01 00:00:00")],
        "open": ["1.0"],
        "high": ["1.01"],
        "low": ["0.99"],
        "close": ["1.005"],
        "volume": ["1000"],
    })
    mock_fetch_ohlcv.return_value = mock_df

    import market_data
    market_data._last_fetch_times.clear()

    result = get_or_fetch_market_data("EURUSD", "1h", limit=50)  # explicit limit=50

    mock_fetch_ohlcv.assert_called_once()
    call_args = mock_fetch_ohlcv.call_args
    assert call_args[0][2] == 50, f"Expected outputsize=50, got {call_args}"
