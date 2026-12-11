import importlib
import sys
import types

import pytest


@pytest.fixture
def scheduler_module(monkeypatch):
    database = types.ModuleType("database")
    database.db_connection = lambda: None
    market_data = types.ModuleType("market_data")
    strategies = types.ModuleType("strategies")
    strategies.analyze_symbol = lambda *args, **kwargs: None

    orders = types.ModuleType("orders")
    orders.OrderManager = type("OrderManager", (), {})
    paper_account = types.ModuleType("paper_account")
    paper_account.PaperAccountManager = type("PaperAccountManager", (), {})
    market_hours = types.ModuleType("market_hours")
    market_hours.MarketHours = type("MarketHours", (), {})

    for name, module in (
        ("database", database),
        ("market_data", market_data),
        ("strategies", strategies),
        ("orders", orders),
        ("paper_account", paper_account),
        ("market_hours", market_hours),
    ):
        monkeypatch.setitem(sys.modules, name, module)

    monkeypatch.delitem(sys.modules, "bot_scheduler", raising=False)
    module = importlib.import_module("bot_scheduler")
    yield module
    sys.modules.pop("bot_scheduler", None)


def test_pip_size_by_symbol(scheduler_module):
    assert scheduler_module.pip_size("XAUUSD") == 0.01
    assert scheduler_module.pip_size("USDJPY") == 0.01
    assert scheduler_module.pip_size("EURUSD") == 0.0001
    assert scheduler_module.pip_size("BTCUSD") == 1.0
    assert scheduler_module.pip_size("xauusd") == 0.01


@pytest.mark.parametrize(
    "action, price, symbol, expected_stop, expected_target",
    [
        ("BUY", 2000.00, "XAUUSD", 1999.50, 2001.00),
        ("SELL", 2000.00, "XAUUSD", 2000.50, 1999.00),
        ("BUY", 1.1000, "EURUSD", 1.0950, 1.1100),
        ("BUY", 150.00, "USDJPY", 149.50, 151.00),
    ],
)
def test_compute_stop_and_target(
    scheduler_module, action, price, symbol, expected_stop, expected_target
):
    stop_loss, take_profit = scheduler_module.compute_stop_and_target(
        action, price, symbol, 50, 100
    )

    assert stop_loss == pytest.approx(expected_stop, abs=0.0001)
    assert take_profit == pytest.approx(expected_target, abs=0.0001)
