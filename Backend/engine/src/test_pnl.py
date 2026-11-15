import contextlib
import importlib
import sys
import types

import pytest


class FakeConn:
    def __init__(self):
        self.executed = []
        self.rows = []
        self.one = None
        self.rolled_back = False
        self.transaction_open = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass

    def rollback(self):
        self.rolled_back = True

    def in_transaction(self):
        return self.transaction_open


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        self.conn.executed.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self.conn.rows

    def fetchone(self):
        return self.conn.one

    def close(self):
        pass


@pytest.fixture
def orders_module(monkeypatch):
    conn = FakeConn()
    database = types.ModuleType("database")

    @contextlib.contextmanager
    def db_connection():
        yield conn

    database.db_connection = db_connection

    paper_account = types.ModuleType("paper_account")

    class PaperAccountManager:
        @staticmethod
        def get_or_create(user_id):
            return {"user_id": user_id, "balance": 10000.0}

        @staticmethod
        def update_balance(user_id, pnl):
            return None

    paper_account.PaperAccountManager = PaperAccountManager

    monkeypatch.setitem(sys.modules, "database", database)
    monkeypatch.setitem(sys.modules, "paper_account", paper_account)
    sys.modules.pop("orders", None)
    module = importlib.import_module("orders")
    return module, conn


def test_get_pnl_multiplier_supported_symbols(orders_module):
    orders, _ = orders_module
    assert orders.get_pnl_multiplier("EURUSD") == 100000.0
    assert orders.get_pnl_multiplier("AUDUSD") == 100000.0
    assert orders.get_pnl_multiplier("GBPUSD") == 100000.0
    assert orders.get_pnl_multiplier("USDJPY") == 100000.0
    assert orders.get_pnl_multiplier("USDCAD") == 100000.0
    assert orders.get_pnl_multiplier("XAUUSD") == 100.0
    assert orders.get_pnl_multiplier("BTCUSD") == 1.0


@pytest.mark.parametrize(
    "action, entry, current, lots, symbol, expected",
    [
        ("BUY", 1.1000, 1.1050, 1.0, "EURUSD", 500.00),
        ("SELL", 1.1000, 1.1050, 1.0, "EURUSD", -500.00),
        ("SELL", 1.3500, 1.3450, 1.0, "GBPUSD", 500.00),
        ("BUY", 2000.00, 2010.00, 1.0, "XAUUSD", 1000.00),
        ("SELL", 0.6600, 0.6550, 0.5, "AUDUSD", 250.00),
        ("BUY", 150.00, 151.00, 1.0, "USDJPY", 662.25),
        ("SELL", 1.3500, 1.3450, 1.0, "USDCAD", 371.75),
    ],
)
def test_calc_pnl_matches_contract_rules(orders_module, action, entry, current, lots, symbol, expected):
    orders, _ = orders_module
    exit_price = current if symbol in {"USDJPY", "USDCAD"} else None
    pnl = orders.calc_pnl(action, entry, current, lots, symbol, exit_price=exit_price)
    assert pnl == pytest.approx(expected, abs=0.01)


def test_unsupported_symbol_raises_value_error(orders_module):
    orders, _ = orders_module
    with pytest.raises(ValueError, match="Unsupported symbol for P&L: GBPJPY"):
        orders.calc_pnl("BUY", 150.0, 151.0, 1.0, "GBPJPY")

    with pytest.raises(ValueError, match="exit_price required for USDJPY P&L"):
        orders.calc_pnl("BUY", 150.0, 151.0, 1.0, "USDJPY")


def test_calc_pnl_usdjpy_without_exit_price_raises(orders_module):
    orders, _ = orders_module
    with pytest.raises(ValueError):
        orders.calc_pnl("BUY", 150.0, 151.0, 1.0, "USDJPY")


def test_update_position_returns_false_when_symbol_unsupported(orders_module):
    orders, conn = orders_module
    conn.one = ("BUY", 1.1000, 0.5, "GBPJPY")
    result = orders.OrderManager.update_position("pos-1", 1.1100)
    assert result is False
    assert conn.executed == [
        ("SELECT action, entry_price, lots, symbol FROM positions WHERE position_id = %s", ("pos-1",))
    ]


def test_close_position_returns_false_when_symbol_unsupported(orders_module):
    orders, conn = orders_module
    conn.one = (7, "BUY", 1.1000, 0.5, "GBPJPY")
    result = orders.OrderManager.close_position("pos-1", 1.1100)
    assert result is False
    assert conn.executed == [
        ("SELECT user_id, action, entry_price, lots, symbol FROM positions WHERE position_id = %s", ("pos-1",))
    ]
