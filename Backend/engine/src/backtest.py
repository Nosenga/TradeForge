"""
Backtesting engine.

Replays history bar by bar through the SAME strategy code the bots trade
(signals.run_strategy), with the same SL/TP pip logic (bot_scheduler) and
the same per-symbol P&L maths (orders.calc_pnl).

Assumptions, kept deliberately simple and on the cautious side:
- A signal is computed on closed bars only and filled at the NEXT bar's open.
  Strategies 1-4 see the last BOT_WINDOW (100) candles at each bar; their
  indicators (RSI14, MACD, BB20, SMA50) need far less than that, so the
  result matches the bots' 500-candle check. Strategies 5-8 are scans over
  the whole history that only use bars up to the signal bar (no look-ahead),
  with the H4 trend filter on M5/M15/H1 exactly like the live bots.
- Stops: PIPS (fixed pips) or ATR (atr_mult x ATR14; SMC uses its structure
  stop), take profit = risk_reward x stop. Results are also given in R
  (multiples of the risk taken), which compares fairly across symbols.
- Spread is charged on every trade: BUY fills at ask (open + spread),
  SELL exits pay the spread on the way out.
- SL/TP are checked against each bar's high and low. If one bar touches
  both, the stop loss is assumed to hit first.
- One position at a time, like a bot (one open position per symbol).
- A position still open at the end is closed at the last close.
No commission, swap or slippage beyond the spread is modelled.
"""

import time
import threading

import pandas as pd

import numpy as np

import pro_strategies as pro
from signals import run_strategy, range_signal
from orders import calc_pnl
from bot_scheduler import pip_size, compute_stop_and_target
from market_data import fetch_ohlcv, data_provider, TIMEFRAME_SECONDS, _filter_closed_candles

BOT_WINDOW = 100          # candles per signal check, same as the bots
MAX_API_CANDLES = 5000    # Twelve Data free tier max outputsize (1 credit)
MAX_MT5_CANDLES = 20000   # MT5 terminal history is free; keep requests reasonable
CACHE_SECONDS = 30 * 60   # reuse fetched history for 30 min (saves credits)

# Typical retail spreads in pips. Override per request with spread_pips.
DEFAULT_SPREAD_PIPS = {
    "EURUSD": 1.0,
    "GBPUSD": 1.5,
    "AUDUSD": 1.5,
    "USDJPY": 1.5,
    "USDCAD": 2.0,
    "XAUUSD": 30.0,   # 30 x 0.01 = $0.30
    "BTCUSD": 30.0,   # 30 x $1 = $30
}

_history_cache = {}
_cache_lock = threading.Lock()


def load_history(symbol: str, timeframe: str) -> pd.DataFrame:
    """Up to MAX_API_CANDLES closed candles, oldest first, cached in memory.

    History is not written to the database: thousands of row-by-row
    inserts would be slow and eat into the free Supabase storage.
    """
    key = f"{symbol}:{timeframe}"
    with _cache_lock:
        hit = _history_cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1].copy()

    count = MAX_MT5_CANDLES if data_provider() == "mt5" else MAX_API_CANDLES
    df = fetch_ohlcv(symbol, timeframe, count)  # Twelve Data calls go through the global limiter
    rows = df.to_dict("records")
    rows = _filter_closed_candles(rows, timeframe)
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df = df.sort_values("timestamp").drop_duplicates("timestamp").set_index("timestamp")

    with _cache_lock:
        _history_cache[key] = (time.time(), df)
    return df.copy()


def _close_trade(trade, exit_price, exit_time, reason, symbol, lot_size):
    pnl = calc_pnl(trade["side"], trade["entry_price"], exit_price, lot_size,
                   symbol, exit_price=exit_price)
    sign = 1 if trade["side"] == "BUY" else -1
    trade.update({
        "action": "CLOSE",
        "exit_time": exit_time.isoformat(),
        "exit_price": exit_price,
        "exit_reason": reason,
        "pnl": round(pnl, 2),
        # result in units of the risk taken (spread included)
        "r_multiple": round(sign * (exit_price - trade["entry_price"]) / trade["risk_distance"], 3),
    })
    return pnl


HTF_FILTERED = ("5m", "15m", "1h")


def _pro_signals(strategy_id, df, symbol, timeframe, htf_history=None):
    """All signals of a scan strategy over the history, H4-filtered on M5/M15/H1."""
    ind = pro._ind(df)
    if strategy_id == 8:
        sigs = pro.scan_auto(df, range_signal, ind=ind)
    else:
        sigs = pro.SCANS[strategy_id](df, ind)
    if timeframe in HTF_FILTERED and sigs:
        htf = htf_history if htf_history is not None else load_history(symbol, "4h")
        trend_at = pro.htf_trend_lookup(htf, 4 * 3600)
        bar = pd.Timedelta(seconds=TIMEFRAME_SECONDS[timeframe])
        sigs = {j: s for j, s in sigs.items() if pro.htf_agrees(s, trend_at(df.index[j] + bar))}
    return sigs


def run_backtest(symbol, strategy_id, timeframe, start_date, end_date,
                 initial_balance=10000.0, lot_size=0.1,
                 stop_loss_pips=50, take_profit_pips=100,
                 min_confidence=0.6, spread_pips=None, history=None,
                 stop_mode="PIPS", atr_mult=2.5, risk_reward=2.0, htf_history=None):
    """Run a backtest. `history`/`htf_history` let tests pass DataFrames instead of calling the API."""
    symbol = symbol.upper()
    stop_mode = (stop_mode or "PIPS").upper()
    if timeframe not in TIMEFRAME_SECONDS:
        return {"error": f"Unsupported timeframe {timeframe}"}
    try:
        calc_pnl("BUY", 1.0, 1.0, 1.0, symbol, exit_price=1.0)
    except ValueError as e:
        return {"error": str(e)}

    df = history if history is not None else load_history(symbol, timeframe)
    if df is None or df.empty:
        return {"error": "No market data returned for backtesting"}

    is_pro = strategy_id in pro.PRO_IDS
    warmup = pro.MIN_BARS if is_pro else BOT_WINDOW
    start = pd.to_datetime(start_date)
    end = pd.to_datetime(end_date) + pd.Timedelta(days=1)  # include the end day
    first_in_range = df.index.searchsorted(start)
    # keep warm-up bars before the start so indicators are ready
    df = df.iloc[max(0, first_in_range - warmup):]
    df = df[df.index < end]
    test_start = max(df.index.searchsorted(start), warmup)

    if len(df) - test_start < 20:
        return {"error": "Not enough data in that date range. Try a more recent range "
                         "(history is limited to the most recent candles available)."}

    pip = pip_size(symbol)
    spread = (DEFAULT_SPREAD_PIPS.get(symbol, 2.0) if spread_pips is None else float(spread_pips)) * pip
    atr_values = pro.atr(df).to_numpy()

    if is_pro:
        pro_sigs = _pro_signals(strategy_id, df, symbol, timeframe, htf_history)
        signal_at = lambda j: pro_sigs.get(j)  # noqa: E731
    else:
        def signal_at(j):
            return run_strategy(strategy_id, df.iloc[j - BOT_WINDOW + 1:j + 1])

    balance = float(initial_balance)
    trades = []
    equity_curve = []
    open_trade = None
    skipped_low_conf = 0

    for i in range(test_start, len(df)):
        bar = df.iloc[i]
        ts = df.index[i]

        # 1) Enter at this bar's open if the previous closed bar gave a signal
        if open_trade is None:
            sig = signal_at(i - 1) or {}
            action = sig.get("action")
            if action in ("BUY", "SELL"):
                if sig.get("confidence", 0) < min_confidence:
                    skipped_low_conf += 1
                else:
                    entry = bar["open"] + spread if action == "BUY" else bar["open"]
                    sl_dist = None
                    if stop_mode == "ATR":
                        if strategy_id == 7 and sig.get("sl_distance"):
                            sl_dist = float(sig["sl_distance"])
                        elif not np.isnan(atr_values[i - 1]):
                            sl_dist = atr_mult * atr_values[i - 1]
                    if sl_dist:
                        sign = 1 if action == "BUY" else -1
                        sl, tp = entry - sign * sl_dist, entry + sign * risk_reward * sl_dist
                    else:
                        sl, tp = compute_stop_and_target(action, entry, symbol,
                                                         stop_loss_pips, take_profit_pips)
                    open_trade = {
                        "action": action, "side": action,
                        "strategy": sig.get("strategy"),
                        "entry_time": ts.isoformat(), "entry_price": entry,
                        "stop_loss": sl, "take_profit": tp,
                        "risk_distance": abs(entry - sl),
                        "exit_time": None, "exit_price": None, "pnl": None,
                    }
                    trades.append(open_trade)

        # 2) Check SL/TP on this bar's range (stop loss first if both touched)
        if open_trade is not None:
            sl, tp = open_trade["stop_loss"], open_trade["take_profit"]
            if open_trade["side"] == "BUY":       # exits at bid
                hit_sl, hit_tp = bar["low"] <= sl, bar["high"] >= tp
            else:                                 # exits at ask = bid + spread
                hit_sl, hit_tp = bar["high"] + spread >= sl, bar["low"] + spread <= tp
            if hit_sl or hit_tp:
                price, reason = (sl, "stop_loss") if hit_sl else (tp, "take_profit")
                balance += _close_trade(open_trade, price, ts, reason, symbol, lot_size)
                open_trade["balance"] = round(balance, 2)
                open_trade = None

        # 3) Mark to market at the close
        equity = balance
        if open_trade is not None:
            mark = bar["close"] if open_trade["side"] == "BUY" else bar["close"] + spread
            equity += calc_pnl(open_trade["side"], open_trade["entry_price"], mark,
                               lot_size, symbol, exit_price=mark)
        equity_curve.append({"timestamp": ts.isoformat(), "balance": round(equity, 2)})

    if open_trade is not None:
        last = df.iloc[-1]
        price = last["close"] if open_trade["side"] == "BUY" else last["close"] + spread
        balance += _close_trade(open_trade, price, df.index[-1], "end_of_test", symbol, lot_size)
        open_trade["balance"] = round(balance, 2)
        equity_curve[-1]["balance"] = round(balance, 2)

    closed = [t for t in trades if t["action"] == "CLOSE"]
    wins = [t for t in closed if t["pnl"] > 0]
    losses = [t for t in closed if t["pnl"] <= 0]
    total_profit = sum(t["pnl"] for t in wins)
    total_loss = abs(sum(t["pnl"] for t in losses))
    # None = undefined (no losing trades); the UI shows a dash
    profit_factor = (total_profit / total_loss) if total_loss > 0 else None
    total_r = sum(t["r_multiple"] for t in closed)

    peak, max_dd = float(initial_balance), 0.0
    for point in equity_curve:
        peak = max(peak, point["balance"])
        if peak > 0:
            max_dd = max(max_dd, (peak - point["balance"]) / peak * 100)

    return {
        "strategy_id": strategy_id,
        "symbol": symbol,
        "timeframe": timeframe,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "data_start": df.index[test_start].isoformat(),
        "data_end": df.index[-1].isoformat(),
        "bars_tested": len(df) - test_start,
        "initial_balance": float(initial_balance),
        "final_balance": round(balance, 2),
        "total_return": (balance - initial_balance) / initial_balance * 100,
        "total_trades": len(closed),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "win_rate": (len(wins) / len(closed) * 100) if closed else 0.0,
        "profit_factor": profit_factor,
        "total_r": round(total_r, 2),
        "avg_r": round(total_r / len(closed), 3) if closed else 0.0,
        "max_drawdown": max_dd,
        "total_profit": round(total_profit, 2),
        "total_loss": round(total_loss, 2),
        "signals_below_confidence": skipped_low_conf,
        "assumptions": {
            "lot_size": lot_size,
            "stop_mode": stop_mode,
            "stop_loss_pips": stop_loss_pips,
            "take_profit_pips": take_profit_pips,
            "atr_mult": atr_mult,
            "risk_reward": risk_reward,
            "spread_pips": spread / pip,
            "min_confidence": min_confidence,
            "fill": "next bar open; SL before TP if both hit in one bar; no commission or swap",
        },
        "trades": closed,
        "equity_curve": equity_curve,
    }
