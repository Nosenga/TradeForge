import contextlib
import importlib
import sys
import types

import pytest


class FakeCursor:
    def __init__(self, pnl):
        self.pnl = pnl
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((" ".join(sql.split()), params))

    def fetchone(self):
        return (self.pnl,)

    def close(self):
        pass


class FakeConn:
    def __init__(self, pnl):
        self.cursor_instance = FakeCursor(pnl)

    def cursor(self):
        return self.cursor_instance


@pytest.fixture
def env(monkeypatch):
    state = types.SimpleNamespace(
        positions=[],
        positions_after=[],
        prices=[],
        price_calls=[],
        update_calls=[],
        close_calls=[],
        close_results=[],
        position_reads=0,
        margin_calls=[],
        equity_calls=[],
        pnl=-50.0,
    )
    conn = FakeConn(state.pnl)

    database = types.ModuleType("database")

    @contextlib.contextmanager
    def db_connection():
        yield conn

    database.db_connection = db_connection

    market_data = types.ModuleType("market_data")

    def get_or_fetch_market_data(symbol, timeframe, limit):
        state.price_calls.append((symbol, timeframe, limit))
        if not state.prices:
            return []
        return state.prices.pop(0)

    market_data.get_or_fetch_market_data = get_or_fetch_market_data

    def current_price(symbol, closing_side=None):
        # no MT5 in these tests: same fallback as market_data.current_price
        data = get_or_fetch_market_data(symbol, "1h", 1)
        if data:
            return float(data[0]["close"]), data[0].get("timestamp"), "last_1h_close"
        return None, None, None

    market_data.current_price = current_price

    orders = types.ModuleType("orders")

    class OrderManager:
        @staticmethod
        def get_positions(user_id):
            state.position_reads += 1
            if state.position_reads == 1:
                return state.positions
            return state.positions_after

        @staticmethod
        def update_position(position_id, current_price):
            state.update_calls.append((position_id, current_price))
            return True

        @staticmethod
        def close_position(position_id, exit_price, reason):
            state.close_calls.append(
                {"position_id": position_id, "exit_price": exit_price, "reason": reason}
            )
            if state.close_results:
                return state.close_results.pop(0)
            return True

        @staticmethod
        def total_used_margin(positions):
            state.margin_calls.append(positions)
            return sum(float(position.get("margin", 0)) for position in positions)

    orders.OrderManager = OrderManager

    strategies = types.ModuleType("strategies")
    strategies.analyze_symbol = lambda *args, **kwargs: None
    paper_account = types.ModuleType("paper_account")

    class PaperAccountManager:
        @staticmethod
        def update_equity(user_id, open_pnl, used_margin):
            state.equity_calls.append((user_id, open_pnl, used_margin))

    paper_account.PaperAccountManager = PaperAccountManager
    market_hours = types.ModuleType("market_hours")
    market_hours.MarketHours = type("MarketHours", (), {})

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
    monkeypatch.setattr(bot_scheduler, "db_connection", db_connection)
    yield types.SimpleNamespace(
        scheduler=bot_scheduler.BotScheduler(),
        bot_scheduler=bot_scheduler,
        state=state,
        conn=conn,
    )
    sys.modules.pop("bot_scheduler", None)


def _position(
    position_id="position-1",
    action="BUY",
    stop_loss=1.0950,
    take_profit=1.1100,
    **overrides,
):
    position = {
        "position_id": position_id,
        "symbol": "EURUSD",
        "action": action,
        "entry_price": 1.1000,
        "stop_loss": stop_loss,
        "take_profit": take_profit,
        "lots": 0.01,
        "pnl": 0.0,
    }
    position.update(overrides)
    return position


def _run_tick(env, positions, prices, positions_after=None, close_results=None):
    env.state.positions = positions
    env.state.positions_after = positions if positions_after is None else positions_after
    env.state.prices = prices
    env.state.close_results = list(close_results or [])
    bot = env.bot_scheduler.TradingBot(1, 7, 1, "EURUSD", "1h", 0.01)
    bot.daily_loss = 0.0
    env.scheduler.log_bot_event = lambda *args, **kwargs: None
    return bot


@pytest.mark.parametrize(
    "action, stop_loss, take_profit, price, expected_reason",
    [
        ("BUY", 1.0950, 1.1100, 1.0940, "SL hit"),
        ("BUY", 1.0950, 1.1100, 1.1110, "TP hit"),
        ("BUY", 1.0950, 1.1100, 1.0950, "SL hit"),
        ("SELL", 1.1050, 1.0900, 1.1060, "SL hit"),
        ("SELL", 1.1050, 1.0900, 1.0890, "TP hit"),
    ],
)
def test_positions_close_when_stop_or_target_is_reached(
    env, action, stop_loss, take_profit, price, expected_reason
):
    position = _position(
        action=action, stop_loss=stop_loss, take_profit=take_profit
    )
    bot = _run_tick(env, [position], [[{"close": price}]], positions_after=[])

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert len(env.state.close_calls) == 1
    assert env.state.close_calls[0]["reason"].startswith(expected_reason)
    assert env.state.close_calls[0]["exit_price"] == price


def test_stop_gap_closes_at_latest_observed_price(env):
    position = _position(stop_loss=1.0950)
    bot = _run_tick(env, [position], [[{"close": 1.0900}]], positions_after=[])

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert env.state.close_calls[0]["exit_price"] == 1.0900
    assert env.state.close_calls[0]["exit_price"] != position["stop_loss"]


def test_price_between_levels_only_updates_position(env):
    position = _position()
    bot = _run_tick(env, [position], [[{"close": 1.1000}]])

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert env.state.close_calls == []
    assert env.state.update_calls == [("position-1", 1.1000)]


@pytest.mark.parametrize(
    "stop_loss, take_profit, price",
    [
        (None, 1.1100, 1.0900),
        (1.0950, None, 1.1200),
        (None, None, 1.1200),
    ],
)
def test_missing_stop_or_target_does_not_close_position(
    env, stop_loss, take_profit, price
):
    position = _position(stop_loss=stop_loss, take_profit=take_profit)
    bot = _run_tick(env, [position], [[{"close": price}]])

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert env.state.close_calls == []


def test_missing_price_data_skips_position_update_and_close(env):
    position = _position()
    bot = _run_tick(env, [position], [[]])

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert env.state.update_calls == []
    assert env.state.close_calls == []


def test_failed_close_does_not_count_as_closed_and_continues_loop(env, capsys):
    first = _position(position_id="failed", stop_loss=1.0950)
    second = _position(position_id="next", stop_loss=1.0900, take_profit=1.1200)
    bot = _run_tick(
        env,
        [first, second],
        [[{"close": 1.0940}], [{"close": 1.1000}]],
        close_results=[False],
    )

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))
    output = capsys.readouterr().out

    assert bot.daily_loss == 0.0
    assert "Closed EURUSD" not in output
    assert "close failed for failed" in output
    assert env.state.update_calls == [("failed", 1.0940), ("next", 1.1000)]


def test_closed_trade_adds_realised_pnl_to_daily_loss(env):
    position = _position(stop_loss=1.0950)
    bot = _run_tick(env, [position], [[{"close": 1.0940}]], positions_after=[])

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert bot.daily_loss == -50.0


def test_equity_updated_once_with_margin_of_positions_left_open(env):
    position = _position(stop_loss=1.0950, take_profit=1.1100)
    positions_after = [
        _position(position_id="remaining", margin=42.5, pnl=3.0)
    ]
    bot = _run_tick(
        env,
        [position],
        [[{"close": 1.1000}]],
        positions_after=positions_after,
    )

    import asyncio

    asyncio.run(env.scheduler._manage_open_positions(bot))

    assert env.state.margin_calls == [positions_after]
    assert env.state.equity_calls == [(7, 3.0, 42.5)]
