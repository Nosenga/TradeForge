from unittest.mock import Mock

import pandas as pd
import pytest


@pytest.fixture
def strategies_module(monkeypatch):
    import psycopg2.pool

    monkeypatch.setattr(psycopg2.pool, "SimpleConnectionPool", lambda *args, **kwargs: None)

    import strategies

    return strategies


def test_analyze_symbol_returns_signal_and_latest_candle(monkeypatch, strategies_module):
    timestamps = pd.date_range("2025-01-01", periods=20, freq="h")
    candles = [
        {
            "timestamp": timestamp.isoformat(),
            "open": 1.0 + index / 1000,
            "high": 1.01 + index / 1000,
            "low": 0.99 + index / 1000,
            "close": 1.005 + index / 1000,
            "volume": 1000.0,
        }
        for index, timestamp in enumerate(timestamps)
    ]
    signal = {
        "action": "BUY",
        "confidence": 0.8,
        "reasons": ["Test signal"],
        "strategy": "Test strategy",
    }
    get_market_data = Mock(return_value=candles)
    run_strategy = Mock(return_value=signal)
    monkeypatch.setattr(strategies_module, "get_or_fetch_market_data", get_market_data)
    monkeypatch.setattr(strategies_module, "run_strategy", run_strategy)

    result = strategies_module.analyze_symbol("EURUSD", "1h", 20, strategy_id=2)

    assert result == {
        "symbol": "EURUSD",
        "timestamp": timestamps[-1].isoformat(),
        "price": candles[-1]["close"],
        "action": "BUY",
        "confidence": 0.8,
        "reasons": ["Test signal"],
        "strategy": "Test strategy",
        "strategy_id": 2,
        "sl_distance": None,
        "atr": pytest.approx(0.02),
    }
    get_market_data.assert_called_once_with("EURUSD", "1h", 20)
    assert run_strategy.call_args.args[0] == 2
