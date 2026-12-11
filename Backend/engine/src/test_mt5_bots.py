"""Bots in MT5 mode: orders go through mt5_executor once per candle; paper mode unchanged."""
import asyncio
import contextlib
import importlib
import sys
import types

import pytest


@pytest.fixture
def bs(monkeypatch):
    database = types.ModuleType("database")

    @contextlib.contextmanager
    def db_connection():
        raise AssertionError("no database in tests")
        yield  # pragma: no cover

    database.db_connection = db_connection
    database.get_market_data = lambda *a, **k: []
    database.insert_market_data = lambda *a, **k: 0
    monkeypatch.setitem(sys.modules, "database", database)
    for name in ["bot_scheduler", "orders", "paper_account", "market_data", "strategies", "signals"]:
        monkeypatch.delitem(sys.modules, name, raising=False)
    mod = importlib.import_module("bot_scheduler")
    yield mod
    sys.modules.pop("bot_scheduler", None)


@pytest.fixture
def setup(bs, monkeypatch):
    sent, logs, managed = [], [], []
    fake_ex = types.ModuleType("mt5_executor")
    fake_ex.connect = lambda: {"trade_mode": "DEMO"}

    def place_order(symbol, action, lots, stop_loss=None, take_profit=None, **kw):
        sent.append({"symbol": symbol, "action": action, "lots": lots, **kw})
        return {"success": True, "ticket": 42, "price": 1.1}

    fake_ex.place_order = place_order
    monkeypatch.setitem(sys.modules, "mt5_executor", fake_ex)

    sched = bs.BotScheduler()
    monkeypatch.setattr(bs.BotScheduler, "log_bot_event",
                        staticmethod(lambda *a, **k: logs.append(a[2])))

    async def manage(bot):
        managed.append(bot.bot_id)

    monkeypatch.setattr(sched, "_manage_open_positions", manage)
    monkeypatch.setattr(bs.MarketHours, "is_symbol_tradable", staticmethod(lambda s: True))
    signal = {"action": "BUY", "confidence": 0.9, "price": 1.1, "timestamp": "2026-12-10T10:00:00"}
    monkeypatch.setattr(bs, "analyze_symbol", lambda *a, **k: dict(signal))
    return types.SimpleNamespace(sched=sched, sent=sent, logs=logs, managed=managed, signal=signal)


def _bot(bs, mode):
    b = bs.TradingBot(bot_id=1, user_id=1, strategy_id=1, symbol="EURUSD", timeframe="1h",
                      lot_size=0.02, stop_loss_pips=40, take_profit_pips=80, execution_mode=mode)
    b.is_running = True
    return b


def test_mt5_bot_sends_one_order_per_candle(bs, setup):
    bot = _bot(bs, "MT5")
    asyncio.run(setup.sched._process_bot(bot))
    asyncio.run(setup.sched._process_bot(bot))          # same candle, next minute
    assert len(setup.sent) == 1
    assert setup.sent[0] == {"symbol": "EURUSD", "action": "BUY", "lots": 0.02,
                             "stop_loss_pips": 40, "take_profit_pips": 80}
    assert "MT5_ORDER" in setup.logs
    assert setup.managed == []                            # no paper position handling

    setup.signal["timestamp"] = "2026-12-10T11:00:00"     # new candle, new signal
    asyncio.run(setup.sched._process_bot(bot))
    assert len(setup.sent) == 2


def test_mt5_refusal_is_logged(bs, setup, monkeypatch):
    sys.modules["mt5_executor"].place_order = lambda *a, **k: {"success": False, "reason": "Live trading is switched off"}
    bot = _bot(bs, "MT5")
    r = setup.sched._execute_mt5(bot, setup.signal, "BUY")
    assert not r["success"]
    assert "MT5_REFUSED" in setup.logs


def test_paper_bot_never_touches_mt5(bs, setup, monkeypatch):
    placed = []

    class OM:
        def __init__(self, uid):
            pass

        @staticmethod
        def get_positions(uid):
            return []

        def place_order(self, **kw):
            placed.append(kw)
            return object()

    monkeypatch.setattr(bs, "OrderManager", OM)
    bot = _bot(bs, "PAPER")
    asyncio.run(setup.sched._process_bot(bot))
    assert setup.sent == [] and len(placed) == 1
    assert setup.managed == [1]


def test_default_mode_is_paper(bs):
    b = bs.TradingBot(bot_id=2, user_id=1, strategy_id=1, symbol="EURUSD", timeframe="1h", lot_size=0.01)
    assert b.execution_mode == "PAPER"


def test_start_scheduler_loads_bots_and_runs_loop(bs, monkeypatch):
    sched = bs.BotScheduler()
    loaded = []
    monkeypatch.setattr(sched, "load_bots_from_db", lambda: loaded.append(True))
    ticks = []

    async def check():
        ticks.append(1)
        sched.running = False          # stop after one pass

    monkeypatch.setattr(sched, "_check_all_bots", check)
    monkeypatch.setattr(sched, "check_interval", 0)

    async def main():
        sched.start_scheduler()        # what the app does on startup
        await sched.task

    asyncio.run(main())
    assert loaded == [True] and ticks == [1]
