"""ALPHA prompt 4: the two sleeve families and the gates."""

import numpy as np
import pandas as pd
import pytest

from alpha import backtest, gates, labels
from alpha import settings as cfg
from alpha.signals import _trades

DAYS = pd.bdate_range("2020-07-01", "2026-12-11")
S = cfg.load()
G = gates.Gates(S.train, S.locked)


def bars(close, low=None):
    close = pd.Series(close, index=DAYS[:len(close)], dtype=float)
    return pd.DataFrame({"open": close.shift(1).fillna(close), "high": close,
                         "low": close if low is None else low, "close": close})


def walk(seed, n=len(DAYS)):
    return 100 * np.cumprod(1 + np.random.default_rng(seed).normal(0.0004, 0.012, n))


def flags(n, *on):
    return pd.Series([i in on for i in range(n)])


def held(plan):
    return [h != cfg.CASH for h in plan["hold"]]


def test_tenth_close_and_no_buy_on_the_selling_close():
    b = bars([100.0] * 20)
    p = _trades(b, "T", flags(20, 2, 12), flags(20), 0.08, 10)
    # signal at close 2, bought at open 3, tenth close in the trade is bar 12, so sold at open 13
    assert held(p) == [2 <= i <= 11 for i in range(20)]


def test_stop_counts_from_the_entry_day_and_allows_a_new_trade():
    b = bars([100.0] * 10)
    b.loc[b.index[3], "low"] = 91.0                      # the entry day itself
    p = _trades(b, "T", flags(10, 2, 3), flags(10), 0.08)
    assert p["trade"].tolist()[2:5] == [3, 4, 4]         # a second trade, with its own id
    r = backtest.simulate(p, {"T": b}, b.index[0], b.index[-1], cost=0.0, stop=0.08)
    assert r.trades["reason"].tolist() == ["stop", "still open"] and r.trades["ret"][0] == pytest.approx(-0.08)


@pytest.mark.parametrize("family", list(gates.FAMILIES))
def test_families_follow_their_rules_and_never_peek(family):
    f, d = gates.FAMILIES[family], {"T": bars(walk(3))}
    plan = f.signal(d, "T", **f.settings)
    c = d["T"]["close"]
    starts = [i for i in range(1, len(c)) if plan["trade"].iloc[i] not in (-1, plan["trade"].iloc[i - 1])]
    assert len(starts) > 5
    for i in starts:
        assert c.iloc[i] > c.iloc[i - 199:i + 1].mean()
        if family == "breakout":
            assert c.iloc[i] == c.iloc[i - 49:i + 1].max()
        else:
            assert labels.rsi(c, 2).iloc[i] < 10
    backtest.guard(f.signal, d, {"ticker": "T", **f.settings})


def fake(total, trades=30, pf=2.0, dd=-0.1):
    r = {"total_return": total, "trades": trades, "profit_factor": pf, "max_drawdown": dd}
    return backtest.Result(None, None, r)


@pytest.fixture
def lab(monkeypatch):
    def use(normal, neighbor=None, locked=None):
        seen = []

        def test(ticker, family, b, window, g, change=None):
            seen.append(b[ticker].index[-1])
            return locked if window == S.locked else (neighbor or normal) if change else normal
        monkeypatch.setattr(gates, "test", test)
        return seen
    return use


def test_a_ticker_can_have_its_own_costs(monkeypatch):
    asked = []
    monkeypatch.setattr(gates.backtest, "run", lambda *a, **k: asked.append(k))
    f = gates.FAMILIES["breakout"]
    for g in (G, gates.Gates(S.train, S.locked, costs={"T": 0.006}, swaps={"T": -0.1}, bars_per_year=365)):
        gates.test("T", f, {}, S.train, g)
    assert [(k["cost"], k["swaps"], k["bars_per_year"]) for k in asked] == [(None, None, 252), (0.006, {"T": -0.1}, 365)]


@pytest.mark.parametrize("label,normal,neighbor,stop", [
    ([], fake(0.1), None, "fits"),
    (["SNAPS BACK"], fake(-0.1), None, "profitable"),
    (["SNAPS BACK"], fake(0.1, trades=14), None, "enough trades"),
    (["SNAPS BACK"], fake(0.1, pf=1.29), None, "profit factor"),
    (["SNAPS BACK"], fake(0.1), fake(0.0), "neighbors"),
    (["SNAPS BACK"], fake(0.1, pf=None), None, None),
])
def test_gates_stop_at_the_first_failure_and_only_see_training(lab, label, normal, neighbor, stop):
    seen = lab(normal, neighbor)
    row = gates.screen("T", gates.FAMILIES["dip-buy"], label, {"T": bars(walk(1))}, G)
    assert row["stopped_at"] == stop and max(seen) <= pd.Timestamp(S.train[1])


@pytest.mark.parametrize("locked,end", [
    (fake(0.05, dd=-0.20), "passed"), (fake(0.05, dd=-0.21), "locked test"), (fake(-0.01), "locked test")])
def test_locked_test_runs_once_and_only_after_the_other_gates(lab, locked, end):
    lab(fake(0.1), locked=locked)
    b = {"T": bars(walk(1))}
    row = gates.locked_test(gates.screen("T", gates.FAMILIES["dip-buy"], ["SNAPS BACK"], b, G), b, G)
    assert row["stopped_at"] == end
    with pytest.raises(ValueError):
        gates.locked_test(row, b, G)
    with pytest.raises(ValueError):
        gates.locked_test(gates.screen("T", gates.FAMILIES["dip-buy"], [], b, G), b, G)


def test_funnel_counts_what_is_left():
    rows = [{"stopped_at": x} for x in ("fits", "fits", "neighbors", "locked test", "passed")]
    assert list(gates.funnel(rows).values()) == [5, 3, 3, 3, 3, 2, 1]
