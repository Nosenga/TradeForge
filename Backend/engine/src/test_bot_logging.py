import asyncio
import contextlib
import importlib
import sys
import types

import pytest


class FakeConn:
    def __init__(self):
        self.executed = []

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        pass


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        self.conn.executed.append((" ".join(sql.split()), params))

    def close(self):
        pass


@pytest.fixture
def scheduler_env(monkeypatch):
    conn = FakeConn()
    order_calls = []

    database = types.ModuleType("database")

    @contextlib.contextmanager
    def db_connection():
        yield conn

    database.db_connection = db_connection

    market_data = types.ModuleType("market_data")
    orders = types.ModuleType("orders")

    class OrderManager:
        def __init__(self, user_id):
            self.user_id = user_id

        @staticmethod
        def get_positions(user_id):
            return []

        def place_order(self, **kwargs):
            order_calls.append(kwargs)
            return object()

    orders.OrderManager = OrderManager

    strategies = types.ModuleType("strategies")
    strategies.analyze_symbol = lambda *args, **kwargs: None

    paper_account = types.ModuleType("paper_account")
    paper_account.PaperAccountManager = type("PaperAccountManager", (), {})

    market_hours = types.ModuleType("market_hours")

    class MarketHours:
        @staticmethod
        def is_symbol_tradable(symbol):
            return True

    market_hours.MarketHours = MarketHours

    for name, module in (
        ("database", database),
        ("market_data", market_data),
        ("orders", orders),
        ("strategies", strategies),
        ("paper_account", paper_account),
        ("market_hours", market_hours),
    ):
        monkeypatch.setitem(sys.modules, name, module)

    monkeypatch.delitem(sys.modules, "bot_scheduler", raising=False)
    bot_scheduler = importlib.import_module("bot_scheduler")
    yield types.SimpleNamespace(
        module=bot_scheduler,
        conn=conn,
        order_calls=order_calls,
    )
    monkeypatch.delitem(sys.modules, "bot_scheduler", raising=False)


def _signal_rows(conn):
    return [
        (sql, params)
        for sql, params in conn.executed
        if sql.startswith("INSERT INTO bot_logs")
        and params[2] == "SIGNAL"
    ]


def test_log_bot_event_with_keyword_details(scheduler_env):
    scheduler_env.module.BotScheduler.log_bot_event(
        1, 7, "SIGNAL", "msg", symbol="EURUSD", details={"a": 1}
    )

    assert scheduler_env.conn.executed == [
        (
            "INSERT INTO bot_logs (bot_id, user_id, log_type, symbol, message, details) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (1, 7, "SIGNAL", "EURUSD", "msg", '{"a": 1}'),
        )
    ]


def test_log_bot_event_accepts_four_positional_arguments(scheduler_env):
    scheduler_env.module.BotScheduler.log_bot_event(1, 7, "INFO", "msg")

    assert scheduler_env.conn.executed[0][1] == (1, 7, "INFO", None, "msg", None)


def test_process_bot_error_signal_does_not_log_signal(scheduler_env, monkeypatch):
    scheduler_env.module.analyze_symbol = lambda *args, **kwargs: {"error": "x"}
    scheduler = scheduler_env.module.BotScheduler()
    bot = scheduler_env.module.TradingBot(1, 7, 1, "EURUSD", "1h", 0.01)

    async def skip_position_management(bot):
        return None

    scheduler._manage_open_positions = skip_position_management
    asyncio.run(scheduler._process_bot(bot))

    assert _signal_rows(scheduler_env.conn) == []


def test_process_bot_actionable_signal_reaches_order_placement(
    scheduler_env, monkeypatch
):
    scheduler_env.module.analyze_symbol = lambda *args, **kwargs: {
        "action": "BUY",
        "confidence": 0.9,
        "price": 1.1,
        "reasons": [],
    }
    scheduler = scheduler_env.module.BotScheduler()
    bot = scheduler_env.module.TradingBot(1, 7, 1, "EURUSD", "1h", 0.01)

    async def skip_position_management(bot):
        return None

    scheduler._manage_open_positions = skip_position_management
    asyncio.run(scheduler._process_bot(bot))

    assert len(scheduler_env.order_calls) == 1
    assert scheduler_env.order_calls[0]["action"] == "BUY"
