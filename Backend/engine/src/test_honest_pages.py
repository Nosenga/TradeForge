"""Strategies page truth (status + held-out R), backtest R stats and recorded
spread, and live MT5 prices with a 1h-close fallback. No network, no MT5."""
import sys
import types
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

import backtest as bt
import market_data
import strategy_catalog as sc

CSV_HEADER = ("symbol,timeframe,strategy,strategy_id,tune_from,test_from,test_to,market_move_pct,"
              "spread_pips,picked,tune_trades,tune_avg_r,test_trades,test_win_pct,test_pf_r,"
              "test_total_r,test_avg_r,test_t,test_dd_r,test_buy_r,test_sell_r,base_test_trades,"
              "base_test_avg_r,base_test_total_r,flag\n")


def _csv(tmp_path, rows):
    p = tmp_path / "holdout.csv"
    p.write_text(CSV_HEADER + "".join(r + "\n" for r in rows), encoding="utf-8")
    return p


# --- Strategies page ---------------------------------------------------------

def test_holdout_held_up_needs_positive_tune_and_test_and_30_trades(tmp_path):
    p = _csv(tmp_path, [
        "XAUUSD,4h,EMA Pullback,6,2018-01-01,2023-09-15,2026-12-11,94.6,30,spread,200,0.058,81,48.1,1.86,36.0,0.444,2.65,5.0,36.0,0.0,81,0.444,36.0,small sample",
        "EURUSD,5m,EMA Pullback,6,2026-09-07,2026-11-12,2026-12-11,-2.5,1.7,session,88,-0.1,40,40.0,1.27,6.4,0.161,0.7,6.0,0,6.4,59,-0.061,-3.6,",
        "GBPUSD,1h,EMA Pullback,6,2026-01-01,2026-09-01,2026-12-11,1,1.5,base,50,0.2,12,50,2,4,0.33,1,1,1,1,12,0.33,4,too few trades",
    ])
    rows = sc.load_holdout(p)[6]
    assert [r["held_up"] for r in rows] == [True, False, False]   # sorted by test avg R
    assert rows[0]["symbol"] == "XAUUSD" and rows[0]["test_avg_r"] == pytest.approx(0.444)


def test_missing_holdout_file_means_not_tested(tmp_path):
    assert sc.load_holdout(tmp_path / "nope.csv") == {}
    out = sc.strategies_for_user([], holdout={})
    assert len(out) == 8
    assert all(s["status"] == "OFF" and not s["is_active"] for s in out)
    assert all(not s["held_out"]["tested"] and s["held_out"]["best"] is None for s in out)


def test_status_comes_from_running_bots_only(tmp_path):
    holdout = sc.load_holdout(_csv(tmp_path, [
        "XAUUSD,4h,EMA Pullback,6,2018-01-01,2023-09-15,2026-12-11,94.6,30,spread,200,0.058,81,48.1,1.86,36.0,0.444,2.65,5.0,36.0,0.0,81,0.444,36.0,",
        "XAUUSD,1h,EMA Trend,5,2018-01-01,2025-12-05,2026-12-11,-11,30,base,200,-0.1,82,29,0.8,-9,-0.11,-1,9,0,0,82,-0.1,-9,",
    ]))
    bots = [
        {"bot_id": 1, "strategy_id": 6, "symbol": "XAUUSD", "timeframe": "4h", "status": "RUNNING",
         "execution_mode": "MT5", "lot_size": 0.01},
        {"bot_id": 2, "strategy_id": 5, "symbol": "XAUUSD", "timeframe": "1h", "status": "RUNNING",
         "execution_mode": "PAPER", "lot_size": 0.01},
        {"bot_id": 3, "strategy_id": 1, "symbol": "EURUSD", "timeframe": "1h", "status": "STOPPED",
         "execution_mode": "PAPER", "lot_size": 0.1},
    ]
    by_id = {s["id"]: s for s in sc.strategies_for_user(bots, holdout=holdout)}
    assert by_id[6]["status"] == "LIVE_DEMO" and by_id[6]["running_bots"][0]["held_up"] is True
    assert by_id[5]["status"] == "PAPER" and by_id[5]["running_bots"][0]["held_up"] is False
    assert by_id[1]["status"] == "OFF" and by_id[1]["running_bots"] == []
    assert by_id[1]["running_bots"] == [] and by_id[1]["held_out"]["tested"] is False
    assert by_id[6]["held_out"]["best"]["test_trades"] == 81


def test_real_holdout_csv_still_parses():
    # the committed Docs/strategy-holdout.csv, when present
    if not sc.HOLDOUT_CSV.exists():
        pytest.skip("no Docs/strategy-holdout.csv")
    data = sc.load_holdout()
    assert set(data) <= {5, 6, 7, 8} and data


# --- Backtest: R stats and recorded spread -----------------------------------

def _trend_df(n=400):
    idx = pd.date_range("2025-01-01", periods=n, freq="4h")
    close = 2000 + np.arange(n) * 2.0
    return pd.DataFrame({"open": close - 1, "high": close + 3, "low": close - 3, "close": close,
                         "volume": 0.0}, index=idx)


def _always_buy(df):
    return {t: {"action": "BUY", "confidence": 1.0, "strategy": "test"} for t in df.index}


def test_r_summary():
    assert bt.r_summary([]) == {"t": None, "max_dd_r": 0.0}
    s = bt.r_summary([2, -1, -1, 2, -1])
    assert s["max_dd_r"] == 2.0
    assert s["t"] == pytest.approx(0.2 / (1.6431676725154984 / 5 ** 0.5), abs=0.01)


def test_backtest_reports_r_curve_and_t():
    df = _trend_df()
    r = bt.run_backtest("XAUUSD", 6, "4h", str(df.index[150].date()), "2100-01-01", history=df,
                        precomputed=_always_buy(df), stop_mode="ATR", min_confidence=0)
    assert r["total_trades"] > 0
    assert len(r["r_curve"]) == r["total_trades"]
    assert r["r_curve"][-1]["r"] == pytest.approx(r["total_r"], abs=0.05)
    assert "t_stat" in r and r["max_drawdown_r"] >= 0


def test_recorded_spread_column_is_used_only_when_asked():
    df = _trend_df()
    df["spread"] = 2.0          # $2 per candle, far above the flat 30-pip ($0.30) gold spread
    kw = dict(history=df, precomputed=_always_buy(df), stop_mode="ATR", min_confidence=0, spread_pips=30)
    start = str(df.index[150].date())
    flat = bt.run_backtest("XAUUSD", 6, "4h", start, "2100-01-01", **kw)
    real = bt.run_backtest("XAUUSD", 6, "4h", start, "2100-01-01", use_recorded_spread=True, **kw)
    assert flat["assumptions"]["spread_from_history"] is False
    assert real["assumptions"]["spread_from_history"] is True
    assert real["trades"][0]["entry_price"] > flat["trades"][0]["entry_price"]


def test_recorded_spread_ignored_without_column():
    df = _trend_df()
    r = bt.run_backtest("XAUUSD", 6, "4h", str(df.index[150].date()), "2100-01-01", history=df,
                        precomputed=_always_buy(df), stop_mode="ATR", min_confidence=0,
                        use_recorded_spread=True)
    assert r["assumptions"]["spread_from_history"] is False


# --- Live prices -------------------------------------------------------------

def test_current_price_falls_back_to_last_1h_close(monkeypatch):
    monkeypatch.setattr(market_data, "get_or_fetch_market_data",
                        lambda s, tf, n: [{"close": 2650.5, "timestamp": "2026-12-15T19:00:00"}])
    assert market_data.live_quote("XAUUSD") is None          # conftest forces twelvedata
    assert market_data.current_price("XAUUSD", "BUY") == (2650.5, "2026-12-15T19:00:00", "last_1h_close")


def test_current_price_uses_mt5_bid_and_ask(monkeypatch):
    monkeypatch.setenv("MARKET_DATA_PROVIDER", "mt5")
    fake = types.ModuleType("mt5_data")
    fake.live_quote = lambda s: {"bid": 2650.0, "ask": 2650.3, "timestamp": "2026-12-15T20:00:00"}
    monkeypatch.setitem(sys.modules, "mt5_data", fake)
    assert market_data.current_price("XAUUSD", "BUY")[0] == 2650.0    # closing a buy sells at bid
    assert market_data.current_price("XAUUSD", "SELL")[0] == 2650.3   # closing a sell buys at ask
    assert market_data.current_price("XAUUSD")[2] == "mt5_tick"


def test_mt5_live_quote_and_spread_column(monkeypatch):
    for name in ["mt5_data", "mt5_executor"]:
        sys.modules.pop(name, None)
    import mt5_executor
    import mt5_data
    monkeypatch.setenv("MT5_SERVER_UTC_OFFSET_HOURS", "2")
    m = types.ModuleType("MetaTrader5")
    m.TIMEFRAME_M5, m.TIMEFRAME_M15, m.TIMEFRAME_H1 = 5, 15, 16385
    m.TIMEFRAME_H4, m.TIMEFRAME_D1, m.TIMEFRAME_W1 = 16388, 16408, 32769
    m.terminal_info = lambda: NS()
    m.initialize = lambda: True
    m.last_error = lambda: (0, "fake")
    m.symbol_info = lambda s: NS(visible=True, point=0.01)
    m.symbol_select = lambda s, on: True
    m.symbol_info_tick = lambda s: NS(time=1_800_007_200, bid=2650.0, ask=2650.25)
    dt = np.dtype([("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"),
                   ("close", "<f8"), ("tick_volume", "<u8"), ("spread", "<i4"), ("real_volume", "<u8")])
    m.copy_rates_from_pos = lambda sym, tf, start, count: np.array(
        [(1_800_000_000 + i * 3600, 1, 2, 0.5, 1.5, 10, 25, 0) for i in range(3)], dtype=dt)
    monkeypatch.setattr(mt5_executor, "_mt5", m)
    try:
        q = mt5_data.live_quote("XAUUSD")
        assert q["bid"] == 2650.0 and q["ask"] == 2650.25
        assert q["timestamp"] == pd.Timestamp(1_800_000_000, unit="s").isoformat()   # server time -2h
        df = mt5_data.fetch_ohlcv("XAUUSD", "1h", 3)
        assert "spread" in df.columns and df["spread"].iloc[0] == pytest.approx(0.25)
    finally:
        for name in ["mt5_data", "mt5_executor"]:
            sys.modules.pop(name, None)


# --- Chart page: TradeForge's own MT5 deals ----------------------------------

def test_trade_history_keeps_only_tradeforge_deals_on_the_symbol(monkeypatch):
    from datetime import datetime, timezone
    for name in ["mt5_data", "mt5_executor"]:
        sys.modules.pop(name, None)
    import mt5_executor
    monkeypatch.setenv("MT5_SERVER_UTC_OFFSET_HOURS", "2")
    m = types.ModuleType("MetaTrader5")
    m.DEAL_TYPE_BUY, m.DEAL_TYPE_SELL, m.DEAL_ENTRY_IN = 0, 1, 0
    t0 = 1_800_000_000 + 2 * 3600          # server time = UTC + 2h
    deals = [
        NS(time=t0, type=0, entry=0, price=2650.0, volume=0.01, profit=0.0, magic=mt5_executor.MAGIC, symbol="XAUUSD", position_id=9),
        NS(time=t0 + 3600, type=1, entry=1, price=2660.0, volume=0.01, profit=10.0, magic=mt5_executor.MAGIC, symbol="XAUUSD", position_id=9),
        NS(time=t0, type=0, entry=0, price=1.1, volume=0.1, profit=0.0, magic=1, symbol="XAUUSD", position_id=8),          # manual trade
        NS(time=t0, type=0, entry=0, price=1.1, volume=0.1, profit=0.0, magic=mt5_executor.MAGIC, symbol="EURUSD", position_id=7),
        NS(time=t0, type=2, entry=0, price=0, volume=0, profit=100.0, magic=0, symbol="", position_id=0),                  # balance
    ]
    m.history_deals_get = lambda a, b: deals
    monkeypatch.setattr(mt5_executor, "_mt5", m)
    monkeypatch.setattr(mt5_executor, "_load", lambda: m)
    try:
        out = mt5_executor.trade_history("XAUUSD", 30, now=datetime(2027, 1, 15, tzinfo=timezone.utc))
        assert [(d["entry"], d["side"], d["profit"]) for d in out] == [("in", "BUY", None), ("out", "SELL", 10.0)]
        assert out[0]["time"] == pd.Timestamp(1_800_000_000, unit="s").isoformat()   # UTC
    finally:
        for name in ["mt5_data", "mt5_executor"]:
            sys.modules.pop(name, None)
