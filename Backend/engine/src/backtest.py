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
  both, the stop loss is assumed to hit first. A bar that opens beyond the
  stop (a gap) fills at its open, which is worse than the stop.
- Optional filters and exits (session, spread/ATR, breakeven, trailing stop,
  partial take profit) are off by default; see run_backtest.
- One position at a time, like a bot (one open position per symbol).
- A position still open at the end is closed at the last close.
No commission, swap or slippage beyond the spread is modelled.
"""

import math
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


def _close_part(trade, frac, exit_price, symbol, lot_size):
    """Close `frac` of the original position at exit_price; returns money P&L."""
    pnl = calc_pnl(trade["side"], trade["entry_price"], exit_price, lot_size * frac,
                   symbol, exit_price=exit_price)
    sign = 1 if trade["side"] == "BUY" else -1
    trade["_r"] += frac * sign * (exit_price - trade["entry_price"]) / trade["risk_distance"]
    trade["_pnl"] += pnl
    trade["_left"] -= frac
    return pnl


def _finish(trade, exit_price, exit_time, reason):
    trade.update({
        "action": "CLOSE",
        "exit_time": exit_time.isoformat(),
        "exit_price": exit_price,
        "exit_reason": reason,
        "pnl": round(trade.pop("_pnl"), 2),
        # result in units of the risk taken (spread and partial closes included)
        "r_multiple": round(trade.pop("_r"), 3),
    })
    for k in ("_left", "_best", "_be", "_initial_sl"):
        trade.pop(k, None)


HTF_FILTERED = ("5m", "15m", "1h")

# Entry sessions in UTC hours [start, end). London 07-16, New York 12-21.
SESSIONS = {"london": (7, 16), "newyork": (12, 21), "london_ny": (7, 21)}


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


def signals_by_time(strategy_id, df, symbol, timeframe, htf_history=None):
    """Every signal over a whole history, keyed by candle time, so many backtests can
    reuse one scan. Strategies 1-4 see the same BOT_WINDOW candles as in run_backtest."""
    if strategy_id in pro.PRO_IDS:
        return {df.index[j]: s for j, s in _pro_signals(strategy_id, df, symbol, timeframe, htf_history).items()}
    out = {}
    for j in range(BOT_WINDOW - 1, len(df)):
        s = run_strategy(strategy_id, df.iloc[j - BOT_WINDOW + 1:j + 1])
        if s.get("action") in ("BUY", "SELL"):
            out[df.index[j]] = s
    return out


def r_summary(rs):
    """t statistic (avg R / standard error) and worst peak-to-trough drop in R."""
    n = len(rs)
    if not n:
        return {"t": None, "max_dd_r": 0.0}
    mean = sum(rs) / n
    sd = math.sqrt(sum((r - mean) ** 2 for r in rs) / (n - 1)) if n > 1 else 0.0
    peak = run = dd = 0.0
    for r in rs:
        run += r
        peak = max(peak, run)
        dd = max(dd, peak - run)
    return {"t": round(mean / (sd / math.sqrt(n)), 2) if sd else None, "max_dd_r": round(dd, 2)}


def run_backtest(symbol, strategy_id, timeframe, start_date, end_date,
                 initial_balance=10000.0, lot_size=0.1,
                 stop_loss_pips=50, take_profit_pips=100,
                 min_confidence=0.6, spread_pips=None, history=None,
                 stop_mode="PIPS", atr_mult=2.5, risk_reward=2.0, htf_history=None,
                 session=None, breakeven_r=None, trail_atr=None,
                 partial_r=None, partial_frac=0.5, max_spread_atr=None,
                 precomputed=None, spread_series=None, skip_entry=None,
                 use_recorded_spread=False):
    """Run a backtest. `history`/`htf_history` let tests pass DataFrames instead of calling the API.

    Optional filters and exits (all off by default):
      session         'london' | 'newyork' | 'london_ny': only enter in those UTC hours
      max_spread_atr  skip entries when spread > this fraction of ATR14 (quiet, costly markets)
      breakeven_r     move the stop to entry once price has gone this many R in profit
      trail_atr       trail the stop this many ATR14 behind the best price since entry
      partial_r       close `partial_frac` of the position at this many R
      risk_reward     0 = no fixed take profit (exit by stop/trailing only)
    `precomputed` = signals_by_time(...) to skip rescanning (strategies 5-8).
    `spread_series` = spread in PRICE units per candle (index = candle time), e.g. MT5's
                    recorded spread; each trade pays the spread of the candle before entry,
                    never less than the flat spread. None = flat spread for every trade.
    `skip_entry`    = callable(entry_time) -> truthy to skip that entry (news windows).
    `use_recorded_spread` = when no spread_series is given, use the history's own
                    `spread` column (MT5 candles carry it) if there is one.
    """
    symbol = symbol.upper()
    stop_mode = (stop_mode or "PIPS").upper()
    if timeframe not in TIMEFRAME_SECONDS:
        return {"error": f"Unsupported timeframe {timeframe}"}
    if session and session not in SESSIONS:
        return {"error": f"Unknown session {session}"}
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
    test_start = int(max(df.index.searchsorted(start), warmup))  # plain int: numpy ints break the JSON reply

    if len(df) - test_start < 20:
        return {"error": "Not enough data in that date range. Try a more recent range "
                         "(history is limited to the most recent candles available)."}

    if spread_series is None and use_recorded_spread and "spread" in df.columns:
        spread_series = df["spread"].astype(float)

    pip = pip_size(symbol)
    spread = (DEFAULT_SPREAD_PIPS.get(symbol, 2.0) if spread_pips is None else float(spread_pips)) * pip
    atr_values = pro.atr(df).to_numpy()
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    times = df.index
    hours = times.hour.to_numpy()
    use_tp = risk_reward is not None and risk_reward > 0

    if precomputed is not None:
        signal_at = lambda j: precomputed.get(times[j])  # noqa: E731
    elif is_pro:
        pro_sigs = _pro_signals(strategy_id, df, symbol, timeframe, htf_history)
        signal_at = lambda j: pro_sigs.get(j)  # noqa: E731
    else:
        def signal_at(j):
            return run_strategy(strategy_id, df.iloc[j - BOT_WINDOW + 1:j + 1])

    balance = float(initial_balance)
    trades = []
    equity_curve = []
    tr = None  # open trade
    skipped = {"confidence": 0, "session": 0, "spread": 0, "news": 0}
    flat_spread = spread
    bar_spread = None
    if spread_series is not None:
        bar_spread = np.maximum(spread_series.reindex(times).ffill().fillna(flat_spread).to_numpy(dtype=float),
                                flat_spread)

    for i in range(test_start, len(df)):
        ts = times[i]

        # 1) Enter at this bar's open if the previous closed bar gave a signal
        if tr is None and bar_spread is not None:
            spread = bar_spread[i - 1]
        if tr is None:
            sig = signal_at(i - 1) or {}
            action = sig.get("action")
            if action in ("BUY", "SELL"):
                a_prev = atr_values[i - 1]
                if sig.get("confidence", 0) < min_confidence:
                    skipped["confidence"] += 1
                elif session and not (SESSIONS[session][0] <= hours[i] < SESSIONS[session][1]):
                    skipped["session"] += 1
                elif max_spread_atr and not np.isnan(a_prev) and spread > max_spread_atr * a_prev:
                    skipped["spread"] += 1
                elif skip_entry is not None and skip_entry(ts):
                    skipped["news"] += 1
                else:
                    sign = 1 if action == "BUY" else -1
                    entry = o[i] + spread if action == "BUY" else o[i]
                    sl_dist = None
                    if stop_mode == "ATR":
                        if strategy_id == 7 and sig.get("sl_distance"):
                            sl_dist = float(sig["sl_distance"])
                        elif not np.isnan(a_prev):
                            sl_dist = atr_mult * a_prev
                    if sl_dist:
                        sl = entry - sign * sl_dist
                        tp = entry + sign * risk_reward * sl_dist if use_tp else None
                    else:
                        sl, tp = compute_stop_and_target(action, entry, symbol,
                                                         stop_loss_pips, take_profit_pips)
                    tr = {
                        "action": action, "side": action,
                        "strategy": sig.get("strategy"),
                        "entry_time": ts.isoformat(), "entry_price": entry,
                        "stop_loss": sl, "take_profit": tp,
                        "risk_distance": abs(entry - sl),
                        "partial_taken": False,
                        "exit_time": None, "exit_price": None, "pnl": None,
                        "_r": 0.0, "_pnl": 0.0, "_left": 1.0, "_best": entry,
                        "_be": False, "_initial_sl": sl,
                    }
                    trades.append(tr)

        # 2) Exits on this bar's range (stop first if several levels are touched)
        if tr is not None:
            buy = tr["side"] == "BUY"
            sign = 1 if buy else -1
            # prices the position exits at: bid for BUY, ask (= bid + spread) for SELL
            lo, hi = (l[i], h[i]) if buy else (l[i] + spread, h[i] + spread)
            adverse, favour = (lo, hi) if buy else (hi, lo)
            d, entry, sl, tp = tr["risk_distance"], tr["entry_price"], tr["stop_loss"], tr["take_profit"]
            done = None
            if sign * (adverse - sl) <= 0:
                reason = "stop_loss"
                if sl != tr["_initial_sl"]:
                    reason = "breakeven" if abs(sl - entry) < 1e-12 else "trailing_stop"
                # a bar that opens beyond the stop (gap) fills at its open, not at the stop
                open_px = o[i] if buy else o[i] + spread
                px = open_px if sign * (open_px - sl) < 0 else sl
                balance += _close_part(tr, tr["_left"], px, symbol, lot_size)
                done = (px, reason)
            else:
                if partial_r and not tr["partial_taken"]:
                    level = entry + sign * partial_r * d
                    if sign * (favour - level) >= 0:
                        balance += _close_part(tr, partial_frac, level, symbol, lot_size)
                        tr["partial_taken"] = True
                if tp is not None and sign * (favour - tp) >= 0:
                    balance += _close_part(tr, tr["_left"], tp, symbol, lot_size)
                    done = (tp, "take_profit")
            if done:
                _finish(tr, done[0], ts, done[1])
                tr["balance"] = round(balance, 2)
                tr = None
            else:
                # 3) manage the stop for the next bar using this bar's best price
                best = max(tr["_best"], favour) if buy else min(tr["_best"], favour)
                tr["_best"] = best
                new_sl = sl
                if breakeven_r and sign * (best - (entry + sign * breakeven_r * d)) >= 0:
                    new_sl = entry if sign * (entry - new_sl) > 0 else new_sl
                if trail_atr and not np.isnan(atr_values[i]):
                    cand = best - sign * trail_atr * atr_values[i]
                    if sign * (cand - new_sl) > 0:
                        new_sl = cand
                tr["stop_loss"] = new_sl

        # 4) Mark to market at the close
        equity = balance
        if tr is not None:
            mark = c[i] if tr["side"] == "BUY" else c[i] + spread
            equity += calc_pnl(tr["side"], tr["entry_price"], mark,
                               lot_size * tr["_left"], symbol, exit_price=mark)
        equity_curve.append({"timestamp": ts.isoformat(), "balance": round(equity, 2)})

    if tr is not None:
        price = c[-1] if tr["side"] == "BUY" else c[-1] + spread
        balance += _close_part(tr, tr["_left"], price, symbol, lot_size)
        _finish(tr, price, times[-1], "end_of_test")
        tr["balance"] = round(balance, 2)
        equity_curve[-1]["balance"] = round(balance, 2)

    closed = [t for t in trades if t["action"] == "CLOSE"]
    wins = [t for t in closed if t["pnl"] > 0]
    losses = [t for t in closed if t["pnl"] <= 0]
    total_profit = sum(t["pnl"] for t in wins)
    total_loss = abs(sum(t["pnl"] for t in losses))
    # None = undefined (no losing trades); the UI shows a dash
    profit_factor = (total_profit / total_loss) if total_loss > 0 else None
    rs = [t["r_multiple"] for t in closed]
    total_r = sum(rs)
    loss_r = -sum(r for r in rs if r < 0)
    r_stats = r_summary(rs)
    r_curve, run_r = [], 0.0
    for t in closed:
        run_r += t["r_multiple"]
        r_curve.append({"timestamp": str(t.get("exit_time") or t.get("entry_time")), "r": round(run_r, 2)})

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
        # profit factor in R (every trade risks the same): what risk-% sizing would see
        "profit_factor_r": (sum(r for r in rs if r > 0) / loss_r) if loss_r > 0 else None,
        "total_r": round(total_r, 2),
        "avg_r": round(total_r / len(closed), 3) if closed else 0.0,
        # t = avg R / its standard error: ~2+ is unlikely to be luck for one test
        "t_stat": r_stats["t"],
        "max_drawdown_r": r_stats["max_dd_r"],
        "r_curve": r_curve,
        "max_drawdown": max_dd,
        "total_profit": round(total_profit, 2),
        "total_loss": round(total_loss, 2),
        "signals_below_confidence": skipped["confidence"],
        "signals_skipped": skipped,
        "assumptions": {
            "lot_size": lot_size,
            "stop_mode": stop_mode,
            "stop_loss_pips": stop_loss_pips,
            "take_profit_pips": take_profit_pips,
            "atr_mult": atr_mult,
            "risk_reward": risk_reward,
            "spread_pips": flat_spread / pip,
            "spread_from_history": spread_series is not None,
            "min_confidence": min_confidence,
            "session": session,
            "max_spread_atr": max_spread_atr,
            "breakeven_r": breakeven_r,
            "trail_atr": trail_atr,
            "partial_r": partial_r,
            "partial_frac": partial_frac if partial_r else None,
            "fill": "next bar open; stop before targets if both hit in one bar; a gap through "
                    "the stop fills at the open; stop moves (breakeven/trailing) apply from the "
                    "next bar; no commission or swap",
        },
        "trades": closed,
        "equity_curve": equity_curve,
    }
