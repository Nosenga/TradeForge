"""Offline tests for the Dec 2026 scan fixes: global Twelve Data limiter,
backtester, and bot start/stop ownership. No database or network needed."""
import contextlib
import importlib
import sys
import types

import pandas as pd
import pytest

FRESH = ["backtest", "bot_scheduler", "orders", "paper_account", "market_data",
         "strategies", "signals"]


@pytest.fixture
def mods(monkeypatch):
    """Import the real modules on top of a stub `database` (no Postgres)."""
    database = types.ModuleType("database")

    @contextlib.contextmanager
    def db_connection():
        raise AssertionError("tests must not touch the database")
        yield  # pragma: no cover

    database.db_connection = db_connection
    database.get_market_data = lambda *a, **k: []
    database.insert_market_data = lambda *a, **k: 0
    monkeypatch.setitem(sys.modules, "database", database)
    for name in FRESH:
        monkeypatch.delitem(sys.modules, name, raising=False)
    ns = types.SimpleNamespace(**{n: importlib.import_module(n) for n in FRESH})
    yield ns
    for name in FRESH:
        sys.modules.pop(name, None)


# ---------------------------------------------------------------- limiter

def test_limiter_allows_8_per_minute_then_frees_up(mods):
    lim = mods.market_data.GlobalRateLimiter(per_minute=8, per_day=800)
    t0 = 1_800_000_000.0
    assert all(lim.try_acquire(t0 + i) for i in range(8))
    assert not lim.try_acquire(t0 + 10)
    assert lim.seconds_until_free(t0 + 10) == pytest.approx(50)
    assert lim.try_acquire(t0 + 60.5)  # first call has left the window


def test_limiter_daily_cap_resets_next_utc_day(mods):
    lim = mods.market_data.GlobalRateLimiter(per_minute=100, per_day=3)
    t0 = 1_800_000_000.0
    assert all(lim.try_acquire(t0 + i * 61) for i in range(3))
    assert not lim.try_acquire(t0 + 400)
    assert lim.try_acquire(t0 + 86_400)


def test_fetch_ohlcv_refuses_without_calling_api_when_budget_used(mods, monkeypatch):
    md = mods.market_data
    monkeypatch.setattr(md, "twelve_data_limiter", md.GlobalRateLimiter(per_minute=0, per_day=800))

    def boom(*a, **k):
        raise AssertionError("API must not be called")

    monkeypatch.setattr(md.requests, "get", boom)
    with pytest.raises(md.RateLimitExceeded):
        md.fetch_ohlcv("EURUSD", "1h", 10)


# ---------------------------------------------------------------- backtest

def _history(n=150, price=1.1000, start="2026-01-05 00:00"):
    idx = pd.date_range(start, periods=n, freq="h")
    return pd.DataFrame({"open": price, "high": price, "low": price,
                         "close": price, "volume": 0.0}, index=idx)


def _script(monkeypatch, bt, first_action):
    calls = {"n": 0}

    def fake(strategy_id, window):
        calls["n"] += 1
        assert len(window) == bt.BOT_WINDOW  # same 100-candle window as the bots
        if calls["n"] == 1:
            return {"action": first_action, "confidence": 0.9}
        return {"action": "HOLD", "confidence": 0.0}

    monkeypatch.setattr(bt, "run_strategy", fake)


def _run(bt, df, symbol="EURUSD", **kw):
    return bt.run_backtest(symbol, 1, "1h", "2025-01-01", "2026-12-31",
                           initial_balance=10000, lot_size=0.1,
                           stop_loss_pips=50, take_profit_pips=100,
                           history=df, **kw)


def test_backtest_uses_the_bots_strategy_code(mods):
    assert mods.backtest.run_strategy is mods.signals.run_strategy
    assert mods.strategies.run_strategy is mods.signals.run_strategy


def test_buy_hits_take_profit_on_candle_high_with_spread(mods, monkeypatch):
    bt = mods.backtest
    _script(monkeypatch, bt, "BUY")
    df = _history()
    df.iloc[102, df.columns.get_loc("high")] = 1.1110
    r = _run(bt, df)
    assert r["total_trades"] == 1
    t = r["trades"][0]
    assert t["entry_price"] == pytest.approx(1.1001)  # open + 1 pip spread
    assert t["exit_reason"] == "take_profit"
    assert t["pnl"] == pytest.approx(100.0)
    assert r["final_balance"] == pytest.approx(10100.0)
    assert r["profit_factor"] is None  # no losing trades
    assert r["win_rate"] == 100.0


def test_stop_loss_wins_when_one_candle_hits_both(mods, monkeypatch):
    bt = mods.backtest
    _script(monkeypatch, bt, "BUY")
    df = _history()
    df.iloc[102, df.columns.get_loc("high")] = 1.1200
    df.iloc[102, df.columns.get_loc("low")] = 1.0900
    r = _run(bt, df)
    t = r["trades"][0]
    assert t["exit_reason"] == "stop_loss"
    assert t["pnl"] == pytest.approx(-50.0)
    assert r["max_drawdown"] > 0


def test_sell_pays_spread_on_exit(mods, monkeypatch):
    bt = mods.backtest
    _script(monkeypatch, bt, "SELL")
    df = _history()
    df.iloc[102, df.columns.get_loc("low")] = 1.0899  # ask = 1.0900 = TP
    r = _run(bt, df)
    t = r["trades"][0]
    assert t["entry_price"] == pytest.approx(1.1000)
    assert t["exit_reason"] == "take_profit"
    assert t["pnl"] == pytest.approx(100.0)


def test_gold_uses_gold_pip_and_contract_size(mods, monkeypatch):
    bt = mods.backtest
    _script(monkeypatch, bt, "BUY")
    df = _history(price=2000.0)
    df.iloc[102, df.columns.get_loc("high")] = 2002.0
    r = _run(bt, df, symbol="XAUUSD")
    t = r["trades"][0]
    assert t["entry_price"] == pytest.approx(2000.30)   # 30-pip default spread
    assert t["exit_price"] == pytest.approx(2001.30)    # 100 pips x 0.01
    assert t["pnl"] == pytest.approx(10.0)              # 1.00 x 0.1 lot x 100 oz


def test_open_trade_is_closed_at_end_of_test(mods, monkeypatch):
    bt = mods.backtest
    _script(monkeypatch, bt, "BUY")
    r = _run(bt, _history())
    assert r["trades"][0]["exit_reason"] == "end_of_test"


def test_low_confidence_signals_are_skipped(mods, monkeypatch):
    bt = mods.backtest
    monkeypatch.setattr(bt, "run_strategy", lambda sid, w: {"action": "BUY", "confidence": 0.3})
    r = _run(bt, _history())
    assert r["total_trades"] == 0
    assert r["signals_below_confidence"] > 0


def test_unsupported_symbol_and_short_range_give_errors(mods):
    bt = mods.backtest
    assert "error" in _run(bt, _history(), symbol="NZDUSD")
    assert "error" in _run(bt, _history(n=110))


# ---------------------------------------------------------------- bots

def test_start_and_stop_bot_check_owner(mods, monkeypatch):
    bs = mods.bot_scheduler
    sched = bs.BotScheduler()
    monkeypatch.setattr(sched, "_update_bot_status", lambda *a: None)
    monkeypatch.setattr(sched, "start_scheduler", lambda *a: None, raising=False)
    sched.bots[7] = bs.TradingBot(bot_id=7, user_id=1, strategy_id=1, symbol="EURUSD",
                                  timeframe="1h", lot_size=0.01)

    assert "error" in sched.start_bot(7, user_id=2)
    assert sched.bots[7].is_running is False
    assert sched.start_bot(7, user_id=1)["status"] == "RUNNING"

    assert "error" in sched.stop_bot(7, user_id=2)
    assert sched.bots[7].is_running is True
    assert sched.stop_bot(7, user_id=1)["status"] == "STOPPED"
    assert "error" in sched.start_bot(99, user_id=1)
