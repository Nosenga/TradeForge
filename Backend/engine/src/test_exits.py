"""Optional backtest filters and exits: breakeven, partial TP, trailing stop,
session and spread filters, plus the held-out report helpers. All offline."""
import pandas as pd
import pytest

import backtest as bt

P = 0.0001


def hist(extra, start="2026-01-05 08:00", n_flat=100):
    """n_flat quiet bars at 1.1000 (range 20 pips), then `extra` (open, high, low, close) bars, then a quiet tail."""
    rows = [(1.1000, 1.1010, 1.0990, 1.1000)] * n_flat + list(extra)
    last = rows[-1][3]
    rows += [(last, last + 0.0002, last - 0.0002, last)] * 20   # quiet tail (backtests need 20+ bars)
    idx = pd.date_range(start, periods=len(rows), freq="1h")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


def run(df, **kw):
    sig = {df.index[99]: {"action": kw.pop("action", "BUY"), "confidence": 1.0, "strategy": "test"}}
    args = dict(history=df, precomputed=sig, spread_pips=0, stop_loss_pips=50,
                take_profit_pips=100, lot_size=0.1, min_confidence=0.0)
    args.update(kw)
    return bt.run_backtest("EURUSD", 1, "1h", str(df.index[0].date()), "2100-01-01", **args)


def test_plain_take_profit_is_2r():
    r = run(hist([(1.1000, 1.1105, 1.0995, 1.1100)]))
    t = r["trades"][0]
    assert t["exit_reason"] == "take_profit" and t["r_multiple"] == pytest.approx(2.0)


def test_breakeven_after_1r():
    df = hist([(1.1000, 1.1055, 1.0995, 1.1040),    # +1R reached, stop moves to entry
               (1.1040, 1.1045, 1.0980, 1.0990)])   # falls back through entry
    t = run(df, breakeven_r=1.0)["trades"][0]
    assert t["exit_reason"] == "breakeven"
    assert t["exit_price"] == pytest.approx(1.1000) and t["r_multiple"] == pytest.approx(0.0)
    # without it the same bars hit nothing and the trade ends at the last close
    assert run(df)["trades"][0]["exit_reason"] == "end_of_test"


def test_breakeven_applies_from_next_bar_only():
    # bar 1 reaches +1R and then trades below entry: the stop has not moved yet, so no exit
    df = hist([(1.1000, 1.1055, 1.0960, 1.0970), (1.0970, 1.0975, 1.0940, 1.0945)])
    t = run(df, breakeven_r=1.0)["trades"][0]
    assert t["exit_time"] == df.index[101].isoformat()
    # bar 2 opens below the breakeven stop: a gap fills at the open, not at the stop
    assert t["exit_reason"] == "breakeven"
    assert t["exit_price"] == pytest.approx(1.0970) and t["r_multiple"] == pytest.approx(-0.6)


def test_gap_through_stop_fills_at_open():
    # bar 2 opens 50 pips below the 1.0950 stop
    df = hist([(1.1000, 1.1010, 1.0990, 1.1000), (1.0900, 1.0910, 1.0890, 1.0900)])
    t = run(df)["trades"][0]
    assert t["exit_reason"] == "stop_loss"
    assert t["exit_price"] == pytest.approx(1.0900) and t["r_multiple"] == pytest.approx(-2.0)


def test_partial_then_take_profit():
    df = hist([(1.1000, 1.1060, 1.0995, 1.1050), (1.1050, 1.1110, 1.1040, 1.1100)])
    r = run(df, partial_r=1.0, partial_frac=0.5)
    t = r["trades"][0]
    assert t["partial_taken"] and t["exit_reason"] == "take_profit"
    assert t["r_multiple"] == pytest.approx(0.5 * 1 + 0.5 * 2)
    assert t["pnl"] == pytest.approx(0.5 * 50 + 0.5 * 100)       # 0.1 lot EURUSD = $1/pip


def test_partial_then_stop():
    df = hist([(1.1000, 1.1060, 1.0995, 1.1050), (1.1050, 1.1055, 1.0940, 1.0945)])
    t = run(df, partial_r=1.0)["trades"][0]
    assert t["exit_reason"] == "stop_loss" and t["r_multiple"] == pytest.approx(0.0)


def test_trailing_stop_locks_profit_without_tp():
    df = hist([(1.1000, 1.1040, 1.0995, 1.1035), (1.1035, 1.1090, 1.1030, 1.1085),
               (1.1085, 1.1150, 1.1080, 1.1140), (1.1140, 1.1145, 1.1000, 1.1010)])
    r = run(df, stop_mode="ATR", atr_mult=2.5, risk_reward=0, trail_atr=2.5)
    t = r["trades"][0]
    assert t["take_profit"] is None
    assert t["exit_reason"] == "trailing_stop"
    assert t["exit_price"] > t["entry_price"] and t["r_multiple"] > 0
    assert t["exit_price"] < 1.1150                          # trails behind the best price


def test_sell_breakeven_mirror():
    df = hist([(1.1000, 1.1005, 1.0945, 1.0960), (1.0960, 1.1020, 1.0955, 1.1015)])
    t = run(df, action="SELL", breakeven_r=1.0)["trades"][0]
    assert t["exit_reason"] == "breakeven" and t["r_multiple"] == pytest.approx(0.0)


def test_session_filter_skips_night_entries():
    df = hist([(1.1000, 1.1105, 1.0995, 1.1100)], start="2026-01-04 23:00")   # entry bar at 03:00 UTC
    assert df.index[100].hour == 3
    r = run(df, session="london_ny")
    assert r["total_trades"] == 0 and r["signals_skipped"]["session"] == 1
    assert run(df, session=None)["total_trades"] == 1
    assert "error" in run(df, session="tokyo")


def test_spread_filter_skips_costly_entries():
    df = hist([(1.1000, 1.1105, 1.0995, 1.1100)])            # ATR about 20 pips
    r = run(df, spread_pips=5, max_spread_atr=0.10)          # 5 > 10% of 20
    assert r["total_trades"] == 0 and r["signals_skipped"]["spread"] == 1
    assert run(df, spread_pips=1, max_spread_atr=0.10)["total_trades"] == 1


def test_holdout_helpers():
    import holdout_strategies as ht
    s = ht.stats([{"r_multiple": 2.0, "side": "BUY"}, {"r_multiple": -1.0, "side": "SELL"},
                  {"r_multiple": 2.0, "side": "BUY"}])
    assert s["n"] == 3 and s["total_r"] == pytest.approx(3.0) and s["pf"] == pytest.approx(4.0)
    assert s["buy_r"] == pytest.approx(4.0) and s["sell_r"] == pytest.approx(-1.0)
    assert s["dd"] == pytest.approx(1.0)
    assert ht.sample_flag(10) == "too few trades" and ht.sample_flag(50) == "small sample"
    assert ht.sample_flag(150) == ""
    assert set(ht.VARIANTS) >= {"base", "session", "spread", "be1", "trail", "partial_be"}


# ------------------------------------------------------------------ live spread filter

def test_live_spread_filter(monkeypatch):
    import bot_scheduler as bs

    class B:
        symbol, max_spread_atr = "XAUUSD", 0.10
    sig = {"atr": 5.0}                                   # gold ATR $5
    assert bs.spread_too_wide(B, sig, spread=0.34) is None
    assert "more than 10% of ATR" in bs.spread_too_wide(B, sig, spread=0.60)
    B.max_spread_atr = None
    assert bs.spread_too_wide(B, sig, spread=99) is None  # filter off
    B.max_spread_atr = 0.10
    assert bs.spread_too_wide(B, {"atr": None}, spread=99) is None
    # MT5 unreadable: falls back to the typical spread (XAUUSD 30 pips = $0.30)
    monkeypatch.setattr(bs, "current_spread", lambda s: None)
    assert bs.spread_too_wide(B, {"atr": 2.0}) is not None      # 0.30 > 0.20
    assert bs.spread_too_wide(B, {"atr": 5.0}) is None          # 0.30 < 0.50


def test_bot_keeps_max_spread_atr():
    import bot_scheduler as bs
    bot = bs.TradingBot(1, 1, 6, "XAUUSD", "4h", 0.01, stop_mode="ATR", max_spread_atr=0.1)
    assert bot.max_spread_atr == pytest.approx(0.1)
    assert bs.TradingBot(2, 1, 6, "XAUUSD", "4h", 0.01).max_spread_atr is None
