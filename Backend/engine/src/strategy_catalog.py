"""
Strategy list for the Strategies page, with the truth about each one:

- status: is one of YOUR bots running it right now (MT5 demo or paper), or is it off?
- held-out results in R from Docs/strategy-holdout.csv (written by
  holdout_strategies.py): tuned on the older 70% of history, judged only on the
  newest 30%. Strategies 1-4 were never part of that test.

No number here is typed in by hand: re-run holdout_strategies.py to refresh it.
"""

import csv
import os
from pathlib import Path

HOLDOUT_CSV = Path(os.getenv("HOLDOUT_CSV", "")) if os.getenv("HOLDOUT_CSV") else \
    Path(__file__).resolve().parents[3] / "Docs" / "strategy-holdout.csv"
MIN_TEST_TRADES = 30

STRATEGIES = [
    {
        "id": 1,
        "name": "RSI Oversold/Overbought",
        "description": "Buy when RSI(14) crosses below 30, sell when it crosses above 70.",
        "timeframe": "1h",
        "indicators": ["RSI(14)"],
    },
    {
        "id": 2,
        "name": "MACD Crossover",
        "description": "Buy when MACD crosses above its signal line, sell when it crosses below.",
        "timeframe": "4h",
        "indicators": ["MACD(12,26,9)"],
    },
    {
        "id": 3,
        "name": "Bollinger Bands Breakout",
        "description": "Buy when price crosses below the lower band, sell when it crosses above the upper band.",
        "timeframe": "1h",
        "indicators": ["BB(20,2)"],
    },
    {
        "id": 4,
        "name": "SMA Crossover (20/50)",
        "description": "Buy when SMA(20) crosses above SMA(50), sell when it crosses below.",
        "timeframe": "1h",
        "indicators": ["SMA(20)", "SMA(50)"],
    },
    {
        "id": 5,
        "name": "EMA Trend",
        "description": "EMA20 crosses EMA50 in the direction of EMA200, with RSI confirming. On M5/M15/H1 it only trades with the H4 trend.",
        "timeframe": "1h",
        "indicators": ["EMA(20/50/200)", "RSI(14)", "ATR(14)", "H4 trend filter"],
    },
    {
        "id": 6,
        "name": "EMA Pullback",
        "description": "In an EMA50/200 trend, buys a dip to EMA20 that closes back above it (mirror for sells). H4 trend filter on M5/M15/H1.",
        "timeframe": "1h",
        "indicators": ["EMA(20/50/200)", "RSI(14)", "ATR(14)", "H4 trend filter"],
    },
    {
        "id": 7,
        "name": "SMC Sweep",
        "description": "Liquidity sweep of a swing low/high, break of structure, then entry on the fair value gap retest. Stop sits beyond the sweep.",
        "timeframe": "1h",
        "indicators": ["Swing points", "BOS", "FVG", "ATR(14)", "H4 trend filter"],
    },
    {
        "id": 8,
        "name": "Auto (regime)",
        "description": "Reads the market with ADX(14): trending (ADX 25+) uses EMA Trend/Pullback, ranging (ADX 20 or less) uses RSI/Bollinger, in between it waits.",
        "timeframe": "1h",
        "indicators": ["ADX(14)", "EMA(20/50/200)", "RSI(14)", "BB(20,2)", "ATR(14)"],
    },
]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_holdout(path=None):
    """Rows of the held-out CSV grouped by strategy_id ({} if the file is missing)."""
    path = Path(path) if path else HOLDOUT_CSV
    if not path.exists():
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sid = int(row["strategy_id"])
            trades = int(_num(row.get("test_trades")) or 0)
            tune, test = _num(row.get("tune_avg_r")), _num(row.get("test_avg_r"))
            out.setdefault(sid, []).append({
                "symbol": row["symbol"],
                "timeframe": row["timeframe"],
                "test_from": row.get("test_from"),
                "test_to": row.get("test_to"),
                "variant": row.get("picked"),
                "test_trades": trades,
                "test_win_pct": _num(row.get("test_win_pct")),
                "test_avg_r": test,
                "test_total_r": _num(row.get("test_total_r")),
                "test_t": _num(row.get("test_t")),
                "test_dd_r": _num(row.get("test_dd_r")),
                "market_move_pct": _num(row.get("market_move_pct")),
                # held up = positive when tuned AND on the unseen newest 30%, with enough trades
                "held_up": bool(trades >= MIN_TEST_TRADES and tune is not None and test is not None
                                and tune > 0 and test > 0),
                "note": row.get("flag") or "",
            })
    for rows in out.values():
        rows.sort(key=lambda r: (r["test_avg_r"] is None, -(r["test_avg_r"] or 0)))
    return out


def strategies_for_user(bots, holdout=None):
    """STRATEGIES plus status (from the user's bots) and held-out results."""
    holdout = load_holdout() if holdout is None else holdout
    result = []
    for s in STRATEGIES:
        sid = s["id"]
        mine = [b for b in bots if b.get("strategy_id") == sid]
        running = [b for b in mine if b.get("status") == "RUNNING"]
        rows = holdout.get(sid, [])
        passed = {(r["symbol"], r["timeframe"]) for r in rows if r["held_up"]}
        live = [{
            "bot_id": b.get("bot_id"),
            "symbol": b.get("symbol"),
            "timeframe": b.get("timeframe"),
            "execution_mode": b.get("execution_mode", "PAPER"),
            "lot_size": b.get("lot_size"),
            # a running bot on a market/timeframe that did NOT hold up out of sample
            "held_up": (b.get("symbol"), b.get("timeframe")) in passed if rows else None,
        } for b in running]
        if any(b["execution_mode"] == "MT5" for b in live):
            status = "LIVE_DEMO"
        elif live:
            status = "PAPER"
        else:
            status = "OFF"
        # best = highest held-out avg R among results that held up; if none did,
        # the highest among those with enough trades (shown as not holding up)
        held = [r for r in rows if r["held_up"]]
        tested = held or [r for r in rows if r["test_trades"] >= MIN_TEST_TRADES]
        best = tested[0] if tested else None
        result.append({
            **s,
            "status": status,
            "is_active": bool(live),
            "running_bots": live,
            "held_out": {
                "tested": bool(rows),
                "combinations": len(rows),
                "held_up": len(passed),
                "best": best,
                "rows": rows,
            },
        })
    return result
