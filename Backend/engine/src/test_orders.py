"""
Offline unit tests for the restored OrderManager methods.

database, paper_account and market_data are replaced with in-memory stubs for
the duration of each test only. orders is re-imported against those stubs and
removed from sys.modules afterwards, so other test modules (for example the
integration tests that import the real database module) are not affected.
"""
import contextlib
import importlib
import sys
import types

import pytest


class FakeConn:
    def __init__(self):
        self.executed = []     # list of (normalised_sql, params)
        self.attempted = []    # statements attempted, including failures
        self.fail_on = []      # substrings; execute() raises if one matches
        self.rows = []         # returned by fetchall()
        self.one = None        # returned by fetchone()
        self.committed = False
        self.rolled_back = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        self.conn.attempted.append((" ".join(sql.split()), params))
        for needle in self.conn.fail_on:
            if needle in sql:
                raise RuntimeError(f"forced failure: {needle}")
        self.conn.executed.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self.conn.rows

    def fetchone(self):
        return self.conn.one

    def close(self):
        pass


@pytest.fixture
def env(monkeypatch):
    conn = FakeConn()

    database = types.ModuleType("database")

    @contextlib.contextmanager
    def db_connection(read_only=False):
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

    market_data = types.ModuleType("market_data")
    market_data.price_rows = [{"close": 1.1}]
    market_data.get_or_fetch_market_data = lambda symbol, tf, limit: market_data.price_rows

    monkeypatch.setitem(sys.modules, "database", database)
    monkeypatch.setitem(sys.modules, "paper_account", paper_account)
    monkeypatch.setitem(sys.modules, "market_data", market_data)
    sys.modules.pop("orders", None)

    orders = importlib.import_module("orders")
    yield types.SimpleNamespace(orders=orders, conn=conn, market_data=market_data)

    sys.modules.pop("orders", None)


def _sql(conn):
    return [sql for sql, _ in conn.executed]


# ---- models -------------------------------------------------------------

def test_order_and_position_models_have_expected_fields(env):
    order = env.orders.Order(7, "EURUSD", "BUY", 0.5)
    assert order.status == "PENDING"
    assert order.filled_price is None
    assert order.order_id

    position = env.orders.Position("o1", 7, "EURUSD", "BUY", 0.5, 1.1)
    assert position.status == "OPEN"
    assert position.current_price == 1.1
    assert position.pnl == 0.0


def test_manager_starts_with_empty_caches(env):
    mgr = env.orders.OrderManager(7)
    assert mgr.orders == {}
    assert mgr.positions == {}
    assert mgr.balance == 10000.0


# ---- get_orders ---------------------------------------------------------

def _order_row(order_id="o1"):
    return (order_id, 7, "EURUSD", "BUY", 0.5, "MARKET", 1.1, 1.09, 1.12,
            "FILLED", "2026-11-13T10:00:00", None, 1.1)


def test_get_orders_maps_rows_to_dicts(env):
    env.conn.rows = [_order_row()]
    result = env.orders.OrderManager.get_orders(7)
    assert len(result) == 1
    assert result[0]["order_id"] == "o1"
    assert result[0]["symbol"] == "EURUSD"
    assert result[0]["status"] == "FILLED"
    assert result[0]["filled_price"] == 1.1


def test_get_orders_without_status_filters_by_user_only(env):
    env.orders.OrderManager.get_orders(7)
    sql, params = env.conn.executed[-1]
    assert "AND status" not in sql
    assert params == [7]


def test_get_orders_with_status_adds_filter(env):
    env.orders.OrderManager.get_orders(7, "FILLED")
    sql, params = env.conn.executed[-1]
    assert "AND status = %s" in sql
    assert params == [7, "FILLED"]


# ---- save_position / update_order_status -------------------------------

def _position(env):
    return env.orders.Position("o1", 7, "EURUSD", "BUY", 0.5, 1.1)


def test_save_position_returns_true_on_success(env):
    assert env.orders.OrderManager.save_position(_position(env)) is True
    assert env.conn.committed is True


def test_save_position_returns_false_and_rolls_back_on_error(env):
    env.conn.fail_on = ["INSERT INTO positions"]
    assert env.orders.OrderManager.save_position(_position(env)) is False
    assert env.conn.rolled_back is True


def test_update_order_status_returns_true_on_success(env):
    ok = env.orders.OrderManager.update_order_status("o1", "FILLED", "t", 1.1)
    assert ok is True


def test_update_order_status_returns_false_on_error(env):
    env.conn.fail_on = ["UPDATE orders"]
    ok = env.orders.OrderManager.update_order_status("o1", "FILLED", "t", 1.1)
    assert ok is False
    assert env.conn.rolled_back is True


# ---- place_order --------------------------------------------------------

def test_place_order_market_fills_and_opens_position(env):
    mgr = env.orders.OrderManager(7)
    order = mgr.place_order("EURUSD", "BUY", 0.5, stop_loss=1.09, take_profit=1.12)

    assert order is not None
    assert order.status == "FILLED"
    assert order.entry_price == 1.1
    assert order.filled_price == 1.1
    assert order.user_id == 7
    assert order.order_id in mgr.orders

    sql = _sql(env.conn)
    assert any(s.startswith("INSERT INTO orders") for s in sql)
    assert any(s.startswith("UPDATE orders") for s in sql)
    assert any(s.startswith("INSERT INTO positions") for s in sql)
    assert len(mgr.positions) == 1


def test_place_order_limit_stays_pending_and_opens_no_position(env):
    mgr = env.orders.OrderManager(7)
    order = mgr.place_order("EURUSD", "SELL", 0.5, order_type="LIMIT")

    assert order.status == "PENDING"
    assert order.entry_price is None
    assert mgr.positions == {}
    assert not any(s.startswith("INSERT INTO positions") for s in _sql(env.conn))


def test_place_order_returns_none_when_no_price(env):
    env.market_data.price_rows = []
    mgr = env.orders.OrderManager(7)
    assert mgr.place_order("EURUSD", "BUY", 0.5) is None
    assert _sql(env.conn) == []


def test_place_order_returns_none_when_save_order_fails(env):
    env.conn.fail_on = ["INSERT INTO orders"]
    mgr = env.orders.OrderManager(7)
    order = mgr.place_order("EURUSD", "BUY", 0.5)

    assert order is None
    assert env.conn.rolled_back is True
    sql = _sql(env.conn)
    assert not any(s.startswith("INSERT INTO positions") for s in sql)
    assert not any("UPDATE orders" in s for s in sql)
    assert mgr.orders == {}
    assert mgr.positions == {}


def test_place_order_rejects_order_when_save_position_fails(env):
    env.conn.fail_on = ["INSERT INTO positions"]
    mgr = env.orders.OrderManager(7)
    result = mgr.place_order("EURUSD", "BUY", 0.5)

    assert result is None
    sql = _sql(env.conn)
    assert any(s.startswith("INSERT INTO positions") for s, _ in env.conn.attempted)
    assert not any(s.startswith("INSERT INTO positions") for s in sql)
    assert env.conn.rolled_back is True
    assert any(
        statement.startswith("UPDATE orders") and "REJECTED" in params
        for statement, params in env.conn.executed
    )
    assert mgr.positions == {}
    assert mgr.orders == {}