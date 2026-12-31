"""
Backtests the whole account: the core and its sleeves together, as Alpha/config/system.yaml says.

    python -m alpha.account 2022-01-03 2024-12-31

The core is held at 100% of equity. A sleeve trade is `slot` of the equity at its signal's close:
- funding on_top: bought on top of the core with borrowed money, paid back when the trade ends;
- funding inside: the core shrinks to make room and grows back at the next open afterwards.
The core is set back to its share at the open after it drifts more than 5 points at a close, and
at every core switch. Everything else follows alpha/backtest.py: next-open fills, a cost on every
buy and sell, HFM's overnight rate on every position, and stops at the broker.
The core's engine sets the trading days. A ticker with no bar on one of them uses its last close.
"""

import argparse
import json
from dataclasses import dataclass

import pandas as pd

from alpha import backtest, labels, prices, system, vix
from alpha import settings as cfg
from alpha.signals import called_core, fear_jump, trend_switch

DRIFT = 0.05


@dataclass
class Result:
    equity: pd.Series
    trades: pd.DataFrame
    report: dict
    held: pd.DataFrame          # share of equity in each position at every close
    borrowed: pd.Series         # share of equity
    fills: pd.DataFrame         # every buy and sell, also the ones that only set the core back to its share


@dataclass
class Position:
    name: str
    ticker: str
    day: int
    entry: float
    share: float
    level: float = 0.0          # the broker's stop
    units: float = 0.0
    paid: float = 0.0
    got: float = 0.0


def tickers(sys: dict) -> list:
    used = [sys["core"]["engine"], sys["core"]["safe"], *(x["ticker"] for x in active(sys))]
    return [t for t in dict.fromkeys(used) if t != cfg.CASH]


def active(sys: dict) -> list:
    return [x for x in sys.get("sleeves") or [] if x["enabled"]]


def while_picked(plan: pd.DataFrame, name: str, rosters: dict) -> pd.DataFrame:
    """A sleeve's plan, only while it is on the roster. {close it was decided at: names}.

    Dropped: the trade ends. Added: a trade that is already running is left alone, and the
    sleeve waits for its next entry. Kept: nothing changes.
    """
    dates = pd.Series({pd.Timestamp(d): name in names for d, names in rosters.items()}).sort_index()
    on = dates.reindex(plan.index.union(dates.index)).astype(float).ffill().reindex(plan.index).fillna(0) == 1
    ids, began, stale, was = plan["trade"].tolist(), None, None, False
    out = plan.copy()
    hold, trade = plan["hold"].tolist(), list(ids)
    for i, active_now in enumerate(on):
        if i and ids[i] != ids[i - 1]:
            began = i
        if active_now and not was:
            stale = ids[i] if began != i else None
        was = active_now
        if not active_now or (stale is not None and ids[i] == stale):
            hold[i], trade[i] = cfg.CASH, -1
        elif ids[i] != stale:
            stale = None
    out["hold"], out["trade"] = hold, trade
    return out


def guarded(signal, params: dict, data: dict, extra: dict = None) -> pd.DataFrame:
    """A signal's plan, after it has passed the look-ahead guard."""
    d = {params[k]: data[params[k]] for k in ("engine", "safe", "ticker") if params.get(k, cfg.CASH) != cfg.CASH}
    d |= extra or {}
    backtest.guard_once(signal, d, params)
    return signal(d, **params)


def core_plan(sys: dict, data: dict, calls=None, end=None, fear=None) -> pd.DataFrame:
    """What the core wants to hold at every close, with the market filter and any AI calls.

    fear: the VIX values to use instead of the research file, for the bot.
    """
    core, extra = sys["core"], {}
    params = {"engine": core["engine"], "safe": core["safe"], "line": core["line_days"]}
    if sys.get("filter"):
        extra["VIX"] = vix.load(end) if fear is None else fear
    if calls is not None:
        return guarded(called_core, {**params, "filter": sys.get("filter")}, data, {**extra, "CALLS": calls[["action", "days"]].loc[:end]})
    if extra:
        return guarded(fear_jump, {**params, **sys["filter"]}, data, extra)
    return guarded(trend_switch, params, data)


def run(sys: dict = None, start=None, end=None, data: dict = None, rosters: dict = None, calls=None,
        fear=None, **changes) -> Result:
    """Backtest system.yaml (or `sys`), with any top-level setting changed by keyword.

    rosters: {date: sleeve names} when the sleeves change over time. `sys` lists every sleeve ever on it.
    calls: an AI's calls for the core (action and days by statement date).
    fear: the VIX values to use when the research file doesn't reach `end`.
    """
    backtest.require_checked()
    sys = {**(sys or system.load()), **changes}
    s = cfg.load()
    start, end = start or s.train[0], end or s.data_end
    data = {t: b.loc[:end] for t, b in (data or prices.bars(tickers(sys))).items()}
    inst = cfg.instruments()
    swaps = {t: inst[t]["swap_per_year"] for t in tickers(sys)}

    plans = {"core": core_plan(sys, data, calls, end, fear)}
    for x in active(sys):
        plans[x["name"]] = guarded(*system.signal_of(x), data)
        if rosters:
            plans[x["name"]] = while_picked(plans[x["name"]], x["name"], rosters)
    return simulate(sys, plans, data, start, end, swaps, s.start_money)


def simulate(sys, plans, data, start, end, swaps, start_money=100_000.0) -> Result:
    """The day-by-day loop. Use run() for real prices: it adds the safety locks."""
    days = plans["core"].index
    cost, rate, inside = sys["cost_per_fill"], sys["margin_rate"], sys["funding"] == "inside"
    px = {}
    for t, b in data.items():
        close = b["close"].reindex(b.index.union(days)).ffill()
        before, b = close.shift(1).reindex(days), b.reindex(days)
        px[t] = (b["open"].fillna(before).to_numpy(), b["low"].fillna(before).to_numpy(), close.reindex(days).to_numpy())

    def known(series):
        """What was known at each of our closes, also when the ticker had its own holiday."""
        return series.reindex(series.index.union(days)).ffill().reindex(days).tolist()

    sleeves = {}
    for x in active(sys):
        p = plans[x["name"]]
        wild = labels.wild_days(data[x["ticker"]]["close"], labels.MARKET_BARS)
        sleeves[x["name"]] = (x, known(p["hold"]), known(p["trade"]), known(wild))
    core_holds = plans["core"]["hold"].tolist()

    first, last = days.searchsorted(pd.Timestamp(start)), days.searchsorted(pd.Timestamp(end), "right") - 1
    if first > last or first < 1:
        raise ValueError(f"no days between {start} and {end}")
    cash, core, open_ = float(start_money), None, {}
    entered, trades, fills = {}, [], []
    equity, held, borrowed = [], [], []

    def total(k, i):
        return cash + sum(p.units * px[p.ticker][k][i] for p in [core, *open_.values()] if p)

    def buy(p, value, price):
        nonlocal cash
        cash -= value * (1 + cost)
        p.paid += value * (1 + cost)
        p.units += value / price
        fills.append((days[i], p.name, "buy", p.ticker, value / price, price))

    def sell(p, units, price):
        nonlocal cash
        cash += units * price * (1 - cost)
        p.got += units * price * (1 - cost)
        p.units -= units
        fills.append((days[i], p.name, "sell", p.ticker, units, price))

    def record(p, i, price, why):
        trades.append({"name": p.name, "ticker": p.ticker, "entry_date": days[p.day], "entry": p.entry, "exit_date": days[i],
                       "exit": price, "reason": why, "days": i - p.day + (why == "still open"), "share": p.share,
                       "profit": p.got - p.paid, "ret": p.got / p.paid - 1})

    def finish(p, i, price, why):
        sell(p, p.units, price)
        record(p, i, price, why)

    def room():
        return 1 - sum(p.share for p in open_.values()) if inside else 1.0

    core_share = 1.0                      # what the core should be; its real share drifts
    for i in range(first, last + 1):
        yesterday = equity[-1] if equity else float(start_money)
        reset = bool(core) and abs(core.units * px[core.ticker][2][i - 1] / yesterday - core_share) > DRIFT
        buys = []
        for name, (x, hold, ids, wild) in sleeves.items():
            if name in open_ and ids[i - 1] != entered[name]:
                finish(open_.pop(name), i, px[x["ticker"]][0][i], "signal")
            if name not in open_ and hold[i - 1] != cfg.CASH and ids[i - 1] != entered.get(name):
                price = px[x["ticker"]][0][i]
                share = sys["slot"] * (0.5 if sys["size_rule"] and wild[i - 1] == 1 else 1)
                buys.append(Position(name, x["ticker"], i, price, share, level=price * (1 - x["stop"]) if x.get("stop") else 0.0))
                entered[name] = ids[i - 1]
        open_.update({p.name: p for p in buys})
        want = core_holds[i - 1]
        if core and want != core.ticker:
            finish(core, i, px[core.ticker][0][i], "signal")
            core = None
        if core is None and want != cfg.CASH:
            core, reset = Position("core", want, i, px[want][0][i], 1.0), True
        if reset or room() != core_share:
            core_share = room()
            if core:
                price, worth = px[core.ticker][0][i], total(0, i)
                gap = core_share * worth - core.units * price
                if gap > 0:
                    buy(core, gap / (1 + core_share * cost), price)
                else:
                    sell(core, -gap / price, price)
        for p in buys:
            value = p.share * yesterday
            buy(p, min(value, max(cash, 0) / (1 + cost)) if inside else value, p.entry)
        for name, p in list(open_.items()):
            opened, low, _ = (a[i] for a in px[p.ticker])
            if low <= p.level:
                finish(open_.pop(name), i, min(opened, p.level), "stop")
        worth = total(2, i)
        equity.append(worth)
        held.append({f"Core {p.ticker}" if p is core else p.name: p.units * px[p.ticker][2][i] / worth
                     for p in [core, *open_.values()] if p})
        borrowed.append(max(-cash, 0.0) / worth)
        if i < last:
            nights = (days[i + 1] - days[i]).days
            cash -= max(-cash, 0) * rate * nights / 360
            for p in [core, *open_.values()]:
                if p:
                    p.units *= 1 + swaps.get(p.ticker, 0.0) * nights / 365
    for p in [core, *open_.values()]:
        if p:
            price = px[p.ticker][2][last]
            p.got += p.units * price
            record(p, last, price, "still open")

    index = days[first:last + 1]
    eq = pd.Series(equity, index=index, name="equity")
    table = pd.DataFrame(trades, columns=["name", "ticker", "entry_date", "entry", "exit_date", "exit", "reason",
                                          "days", "share", "profit", "ret"])
    shares = pd.DataFrame(held, index=index).fillna(0.0)
    report = backtest.report(eq, table, start_money, labels.MARKET_BARS, float((shares.sum(axis=1) > 0).mean()))
    report["trades_per_year"] = len(table) * labels.MARKET_BARS / len(eq)
    report["most_borrowed"] = max(0.0, *borrowed)
    return Result(eq, table, report, shares, pd.Series(borrowed, index=index),
                  pd.DataFrame(fills, columns=["date", "part", "side", "ticker", "units", "price"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("start", nargs="?")
    ap.add_argument("end", nargs="?")
    ap.add_argument("--funding", choices=["on_top", "inside"])
    args = ap.parse_args()
    r = run(start=args.start, end=args.end, **({"funding": args.funding} if args.funding else {}))
    print(json.dumps(r.report, indent=1))


if __name__ == "__main__":
    main()
