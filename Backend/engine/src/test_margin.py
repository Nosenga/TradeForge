import importlib
import sys
import types

import pytest


@pytest.fixture
def orders_module(monkeypatch):
    database = types.ModuleType("database")
    database.db_connection = lambda: None
    paper_account = types.ModuleType("paper_account")
    paper_account.PaperAccountManager = type("PaperAccountManager", (), {})

    monkeypatch.setitem(sys.modules, "database", database)
    monkeypatch.setitem(sys.modules, "paper_account", paper_account)
    monkeypatch.delitem(sys.modules, "orders", raising=False)
    module = importlib.import_module("orders")
    yield module
    sys.modules.pop("orders", None)


@pytest.mark.parametrize(
    "symbol, lots, price, leverage, expected",
    [
        ("EURUSD", 1.0, 1.10, 100, 1100.00),
        ("EURUSD", 0.01, 1.10, 100, 11.00),
        ("XAUUSD", 1.0, 2000, 100, 2000.00),
        ("AUDUSD", 1.0, 0.66, 100, 660.00),
        ("GBPUSD", 1.0, 1.35, 100, 1350.00),
        ("USDJPY", 1.0, 150, 100, 1000.00),
        ("USDCAD", 1.0, 1.35, 100, 1000.00),
        ("BTCUSD", 0.01, 50000, 100, 5.00),
        ("EURUSD", 1.0, 1.10, 50, 2200.00),
    ],
)
def test_calc_margin_by_symbol(
    orders_module, symbol, lots, price, leverage, expected
):
    assert orders_module.calc_margin(
        symbol, lots, price, leverage
    ) == pytest.approx(expected, abs=0.01)


def test_calc_margin_rejects_unsupported_symbol(orders_module):
    with pytest.raises(ValueError, match="Unsupported symbol for margin: GBPJPY"):
        orders_module.calc_margin("GBPJPY", 1.0, 190.0)


def test_total_used_margin_sums_positions_and_falls_back_to_entry_price(
    orders_module,
):
    positions = [
        {"symbol": "EURUSD", "lots": 0.1, "current_price": 1.10},
        {"symbol": "XAUUSD", "lots": 0.01, "current_price": None,
         "entry_price": 2000.0},
    ]

    assert orders_module.OrderManager.total_used_margin(positions) == pytest.approx(
        130.00, abs=0.01
    )


def test_total_used_margin_rejects_position_without_a_price(orders_module):
    positions = [{"symbol": "EURUSD", "lots": 0.1}]

    with pytest.raises(ValueError, match="missing both current_price and entry_price"):
        orders_module.OrderManager.total_used_margin(positions)
