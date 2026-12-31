"""
The gates every sleeve has to pass, in order. Prompts 4, 4b and 4c, /backtest and the
quarterly re-pick all use this file; only the settings in Gates change.

screen() uses the training window only. locked_test() opens the test window, and refuses a
sleeve that hasn't passed everything before it.
"""

from dataclasses import dataclass, field

from alpha import backtest, labels, signals

NAMES = ["fits", "profitable", "enough trades", "profit factor", "neighbors", "locked test"]
PASSED = "passed"


@dataclass(frozen=True)
class Family:
    name: str
    signal: object
    label: str
    settings: dict
    neighbors: tuple          # each one changes a single setting


FAMILIES = {
    "dip-buy": Family("dip-buy", signals.dip_buy, "SNAPS BACK",
                      {"rsi_below": 10, "exit_average": 5, "max_days": 10, "stop": 0.08, "line": labels.LINE},
                      ({"rsi_below": 5}, {"rsi_below": 15}, {"exit_average": 3}, {"exit_average": 10})),
    "breakout": Family("breakout", signals.breakout, "KEEPS GOING",
                       {"high": 50, "low": 20, "stop": 0.10, "line": labels.LINE},
                       ({"high": 20}, {"high": 100}, {"low": 10}, {"low": 50})),
}


@dataclass(frozen=True)
class Gates:
    train: tuple
    locked: tuple
    min_trades: dict = field(default_factory=lambda: {"dip-buy": 15, "breakout": 6})
    short_hold: float = 10       # other rules: 15 trades if they hold this many days or less on average, else 6
    min_profit_factor: float = 1.3
    max_drawdown_ratio: float = 2.0
    costs: dict = field(default_factory=dict)       # {ticker: cost per fill} when my settings' cost is too low for it
    swaps: dict = None           # {ticker: overnight rate} when it isn't in instruments.json
    bars_per_year: int = labels.MARKET_BARS

    def enough(self, family: Family, report) -> bool:
        least = self.min_trades.get(family.name)
        if least is None:
            least = 15 if (report["average_days_held"] or 0) <= self.short_hold else 6
        return report["trades"] >= least


def test(ticker, family: Family, bars, window, g: Gates, change=None) -> backtest.Result:
    """One sleeve on its own money. `bars` is {ticker: daily bars}."""
    params = {"ticker": ticker, **family.settings, **(change or {})}
    return backtest.run(family.signal, bars, *window, params, stop=params["stop"], cost=g.costs.get(ticker),
                        swaps=g.swaps, bars_per_year=g.bars_per_year)


def screen(ticker, family: Family, ticker_labels, bars, g: Gates) -> dict:
    """Every gate before the locked test. `stopped_at` is None when all of them passed."""
    bars = {ticker: bars[ticker].loc[:g.train[1]]}
    result = test(ticker, family, bars, g.train, g)
    r = result.report
    row = {"ticker": ticker, "family": family.name, "rule": family, "train": result, "neighbors": None, "locked": None}

    def neighbors_ok():
        row["neighbors"] = [test(ticker, family, bars, g.train, g, n).report["total_return"] for n in family.neighbors]
        return min(row["neighbors"]) > 0

    checks = {
        "fits": lambda: family.label in ticker_labels,
        "profitable": lambda: r["total_return"] > 0,
        "enough trades": lambda: g.enough(family, r),
        # no profit factor means no losing trade
        "profit factor": lambda: r["profit_factor"] is None or r["profit_factor"] >= g.min_profit_factor,
        "neighbors": neighbors_ok,
    }
    row["stopped_at"] = next((name for name, ok in checks.items() if not ok()), None)
    return row


def locked_test(row, bars, g: Gates) -> dict:
    if row["stopped_at"] is not None or row["locked"] is not None:
        raise ValueError(f"{row['ticker']} {row['family']}: the locked test runs once, after every other gate")
    ticker = row["ticker"]
    row["locked"] = test(ticker, row["rule"], {ticker: bars[ticker].loc[:g.locked[1]]}, g.locked, g)
    r = row["locked"].report
    deepest = g.max_drawdown_ratio * row["train"].report["max_drawdown"]
    row["stopped_at"] = PASSED if r["total_return"] > 0 and r["max_drawdown"] >= deepest else "locked test"
    return row


def funnel(rows) -> dict:
    """How many candidates are left after each gate."""
    place = {name: i for i, name in enumerate(NAMES)}
    reached = [place.get(r["stopped_at"], len(NAMES)) for r in rows]
    return {"candidates": len(rows), **{n: sum(p > i for p in reached) for i, n in enumerate(NAMES)}}
