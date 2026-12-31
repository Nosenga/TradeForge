"""
The ALPHA backtester. It follows "Backtests" in CLAUDE.md:

- a signal from one close is traded at the next open, and every buy and sell pays the cost;
- every night held pays (or earns) HFM's overnight rate;
- the account is all in one ticker or in cash: long only, no leverage, fractional sizes;
- a window starts flat, acts at its first open on the signal from the close before it, and
  values an open trade at its last close;
- a stop fills at the stop price, or at the open if the day opens below it. After a stop
  the account waits in cash for the next trade.
If a held ticker has no bar on a day (its own holiday), its last close is used.

Two safety locks: a signal has to pass the look-ahead guard before its first run, and real
prices are refused until alpha.engine_check has passed for this exact version of the file.
"""

import hashlib
import inspect
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from alpha import settings as cfg

GUARD_DAYS, GUARD_SEED = 30, 7
GUARD_FILE = cfg.HOME / "results" / "guard_passed.json"
CHECK_FILE = cfg.HOME / "results" / "engine_check.json"
SHARED = ("labels.py", "signals.py")


class LookAheadError(ValueError):
    pass


@dataclass
class Result:
    equity: pd.Series
    trades: pd.DataFrame
    report: dict


# ------------------------------------------------------------------ safety locks

def _hash(*texts) -> str:
    return hashlib.sha256("\n".join(texts).encode()).hexdigest()[:16]


def engine_version() -> str:
    """Changes when this file changes (read as text, so Windows line endings don't matter)."""
    return _hash(Path(__file__).read_text(encoding="utf-8"))


def _read(path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def require_checked():
    check = _read(CHECK_FILE)
    if not check.get("passed") or check.get("engine") != engine_version():
        raise RuntimeError("The backtester hasn't passed its fake-data checks since it last changed. "
                           "Run: python -m alpha.engine_check")


def guard(signal, data: dict, params: dict):
    """Raise unless the signal on 30 random days is the same without the days after them."""
    full = signal(data, **params)
    rng = np.random.default_rng(GUARD_SEED)
    for i in np.sort(rng.choice(len(full), size=min(GUARD_DAYS, len(full)), replace=False)):
        day = full.index[i]
        part = signal({t: b.loc[:day] for t, b in data.items()}, **params)
        same = len(part) and part.index[-1] == day and all(
            a == b or (pd.isna(a) and pd.isna(b)) for a, b in zip(part.iloc[-1], full.iloc[i]))
        if not same:
            raise LookAheadError(f"signal uses future data ({signal.__name__}, {day.date()})")


def guard_once(signal, data: dict, params: dict):
    """The guard, skipped for a signal and settings that passed with the same code."""
    here = Path(__file__).parent
    code = _hash(inspect.getsource(signal), *(here.joinpath(f).read_text(encoding="utf-8") for f in SHARED))
    name = f"{signal.__module__}.{signal.__qualname__} {json.dumps(params, sort_keys=True, default=str)}"
    passed = _read(GUARD_FILE)
    if passed.get(name) == code:
        return
    guard(signal, data, params)
    passed[name] = code
    GUARD_FILE.parent.mkdir(parents=True, exist_ok=True)
    GUARD_FILE.write_text(json.dumps(passed, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


# ------------------------------------------------------------------ the backtest

def run(signal, data: dict, start, end, params: dict = None, stop: float = None, cost: float = None,
        swaps: dict = None, start_money: float = None, bars_per_year: int = 252) -> Result:
    """Backtest one signal on real prices between two dates.

    stop: 0.08 means 8% below the entry price. cost and start_money default to my settings,
    swaps ({ticker: share of value a year}) to Alpha/config/instruments.json.
    """
    require_checked()
    params = params or {}
    guard_once(signal, data, params)
    s = cfg.load()
    if swaps is None:
        inst = cfg.instruments()
        swaps = {t: inst[t]["swap_per_year"] for t in data}
    return simulate(signal(data, **params), data, start, end, stop=stop, swaps=swaps,
                    cost=s.cost if cost is None else cost,
                    start_money=start_money or s.start_money, bars_per_year=bars_per_year)


def simulate(plan: pd.DataFrame, data: dict, start, end, cost: float, swaps: dict = None,
             stop: float = None, start_money: float = 100_000.0, bars_per_year: int = 252) -> Result:
    """The day-by-day loop. Use run() for real prices: it adds the safety locks."""
    unknown = [t for t in data if (swaps or {}).get(t, 0.0) is None]
    if unknown:
        raise ValueError(f"no overnight rate for {' '.join(unknown)} in instruments.json")
    days = plan.index
    ids = plan["trade"] if "trade" in plan else (plan["hold"] != plan["hold"].shift()).cumsum()
    hold = plan["hold"].tolist()
    ids = list(zip(hold, ids))
    px = {}
    for t, b in data.items():
        close = b["close"].reindex(b.index.union(days)).ffill()
        before = close.shift(1).reindex(days)
        b = b.reindex(days)
        px[t] = (b["open"].fillna(before).to_numpy(), b["low"].fillna(before).to_numpy(),
                 close.reindex(days).to_numpy())

    first, last = days.searchsorted(pd.Timestamp(start)), days.searchsorted(pd.Timestamp(end), "right") - 1
    if first > last:
        raise ValueError(f"no days between {start} and {end}")
    money, units, pos = float(start_money), 0.0, None
    entered = None                 # the last trade bought, so a stopped one isn't bought again
    trades, equity = [], []

    def close_trade(i, price, why):
        nonlocal money, units, pos
        money = units * price * (1 - cost)
        pos.update(exit_date=days[i], exit=price, reason=why, days=i - pos.pop("i"),
                   profit=money - pos["paid"], ret=money / pos["paid"] - 1)
        trades.append(pos)
        units, pos = 0.0, None

    for i in range(first, last + 1):
        if i > 0:
            want, trade = hold[i - 1], ids[i - 1]
            if pos and trade != entered:
                close_trade(i, px[pos["ticker"]][0][i], "signal")
            if pos is None and want != cfg.CASH and trade != entered:
                price = px[want][0][i]
                if not price > 0:
                    raise ValueError(f"no price for {want} on {days[i].date()}")
                units = money / (price * (1 + cost))
                pos = {"ticker": want, "entry_date": days[i], "entry": price, "paid": money, "i": i}
                money, entered = 0.0, trade
        if pos and stop:
            level = pos["entry"] * (1 - stop)
            opened, low, _ = (x[i] for x in px[pos["ticker"]])
            if low <= level:
                close_trade(i, min(opened, level), "stop")
        value = money
        if pos:
            c = px[pos["ticker"]][2][i]
            value = units * c
            if i < last:           # charged for the nights until the next bar
                nights = (days[i + 1] - days[i]).days
                units *= 1 + (swaps or {}).get(pos["ticker"], 0.0) * nights / 365
        equity.append((value, pos is not None))
    if pos:
        worth = units * px[pos["ticker"]][2][last]
        pos.update(exit_date=days[last], exit=px[pos["ticker"]][2][last], reason="still open",
                   days=last - pos.pop("i") + 1, profit=worth - pos["paid"], ret=worth / pos["paid"] - 1)
        trades.append(pos)
    eq = pd.Series([v for v, _ in equity], index=days[first:last + 1], name="equity")
    table = pd.DataFrame(trades, columns=["ticker", "entry_date", "entry", "exit_date", "exit",
                                          "reason", "days", "paid", "profit", "ret"])
    return Result(eq, table, report(eq, table, start_money, bars_per_year, np.mean([h for _, h in equity])))


def report(equity: pd.Series, trades: pd.DataFrame, start_money: float, bars_per_year: int, in_market) -> dict:
    """The numbers every test shows. A trade still open counts at its last value."""
    growth = float(equity.iloc[-1] / start_money)
    peak = np.maximum(equity.cummax(), start_money)
    per_year = growth ** (bars_per_year / len(equity)) - 1
    drawdown = float((equity / peak - 1).min())
    won, lost = trades[trades["profit"] > 0], trades[trades["profit"] <= 0]
    loss = -float(lost["profit"].sum())

    def mean(x):
        return float(x.mean()) if len(x) else None
    return {
        "total_return": growth - 1, "return_per_year": per_year, "max_drawdown": drawdown,
        "return_per_drawdown": per_year / -drawdown if drawdown else None,
        "trades": len(trades), "win_rate": len(won) / len(trades) if len(trades) else None,
        "average_trade": mean(trades["ret"]), "average_win": mean(won["ret"]), "average_loss": mean(lost["ret"]),
        "profit_factor": float(won["profit"].sum()) / loss if loss else None,
        "average_days_held": mean(trades["days"]), "time_in_market": float(in_market),
    }
