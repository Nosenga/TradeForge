"""ALPHA prompt 5: the core and the sleeves in one account."""

import numpy as np
import pandas as pd
import pytest

from alpha import account, backtest, system
from alpha import settings as cfg

DAYS = pd.bdate_range("2024-01-01", periods=12)
BASE = {"funding": "on_top", "slot": 0.2, "margin_rate": 0.0, "size_rule": False, "cost_per_fill": 0.0,
        "core": {"engine": "E", "safe": "G", "line_days": 200},
        "sleeves": [{"name": "S", "ticker": "T", "enabled": True, "stop": 0.10}]}


def flat(price=100.0, index=DAYS):
    return pd.DataFrame({k: price for k in ("open", "high", "low", "close")}, index=index)


def plan(ticker, on, trade=None):
    hold = [ticker if i in on else cfg.CASH for i in range(len(DAYS))]
    return pd.DataFrame({"hold": hold, "trade": [1 if i in on else -1 for i in range(len(DAYS))]}, index=DAYS)


def go(data=None, sleeve=range(3, 6), core=None, swaps=None, **changes):
    data = data or {"E": flat(), "G": flat(), "T": flat()}
    core = core or pd.DataFrame({"hold": "E"}, index=DAYS)
    return account.simulate({**BASE, **changes}, {"core": core, "S": plan("T", sleeve)}, data,
                            DAYS[1], DAYS[-1], swaps or {}, 100_000.0)


def test_core_alone_matches_the_backtester():
    rng = np.random.default_rng(1)
    data = {}
    for t in ("E", "G"):
        c = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.02, 300)), index=pd.bdate_range("2022-01-03", periods=300))
        data[t] = pd.DataFrame({"open": c.shift().fillna(100) * 1.001, "high": c, "low": c, "close": c})
    core = pd.DataFrame({"hold": np.where(rng.random(300) < 0.5, "E", "G")}, index=c.index)
    swaps = {"E": -0.08, "G": -0.07}
    a = account.simulate({**BASE, "sleeves": [], "cost_per_fill": 0.0005}, {"core": core}, data, c.index[5], c.index[-1], swaps)
    b = backtest.simulate(core, data, c.index[5], c.index[-1], cost=0.0005, swaps=swaps)
    assert np.allclose(a.equity, b.equity, rtol=1e-9) and len(a.trades) == len(b.trades) and a.borrowed.max() < 1e-9


def test_on_top_borrows_the_slot_and_pays_it_back():
    r = go()
    assert [round(x, 6) for x in r.borrowed] == [0, 0, 0, .2, .2, .2, 0, 0, 0, 0, 0]
    assert r.held.sum(axis=1).max() == pytest.approx(1.2) and r.equity.iloc[-1] == pytest.approx(100_000)


def test_inside_takes_the_slot_out_of_the_core_and_never_borrows():
    r = go(funding="inside", cost_per_fill=0.001)
    assert r.held["Core E"].iloc[4] == pytest.approx(0.8, abs=1e-3) and r.held["S"].iloc[4] == pytest.approx(0.2, abs=1e-3)
    assert r.held["Core E"].iloc[-1] == pytest.approx(1.0, abs=1e-3) and r.borrowed.max() < 1e-4


def test_margin_is_charged_on_what_is_borrowed():
    r = go(margin_rate=0.36)
    nights = 5                                   # bought on Friday 5 Jan, sold on Wednesday 10 Jan
    assert DAYS[4].day_name() == "Friday"
    assert 100_000 - r.equity.iloc[-1] == pytest.approx(20_000 * 0.001 * nights, rel=1e-2)


def test_stop_costs_a_slice_of_the_account_and_does_not_buy_back():
    t = flat()
    t.loc[DAYS[5]:, :] = 80.0                    # gaps through the 10% stop, filled at the open
    r = go({"E": flat(), "G": flat(), "T": t}, sleeve=range(3, 9))
    assert r.equity.iloc[-1] == pytest.approx(96_000)
    assert r.trades["reason"].tolist() == ["stop", "still open"]


def test_core_is_reset_after_drifting_more_than_five_points():
    t = flat()
    t.loc[DAYS[5]:, :] = 150.0                   # the sleeve wins 10% of the account
    r = go({"E": flat(), "G": flat(), "T": t})
    share = r.held["Core E"]
    assert share[DAYS[5]] == pytest.approx(1 / 1.1) and share[DAYS[6]] == pytest.approx(1.0)


def test_size_rule_halves_a_trade_that_starts_on_a_wild_day(monkeypatch):
    monkeypatch.setattr(account.labels, "wild_days", lambda c, bars: pd.Series(1.0, index=c.index))
    assert go(size_rule=True).borrowed.max() == pytest.approx(0.1)
    assert go(size_rule=False).borrowed.max() == pytest.approx(0.2)


def test_system_file_round_trip(tmp_path, monkeypatch):
    from alpha import gates
    monkeypatch.setattr(system, "FILE", tmp_path / "system.yaml")
    lines = [system.sleeve("T", n, f.settings) for n, f in gates.FAMILIES.items()]
    system.update(funding="on_top", margin_rate=0.0, sleeves=lines)
    system.update(slot=0.2)
    assert "# " in system.FILE.read_text() and system.load()["sleeves"] == lines and system.load()["slot"] == 0.2
    for line, f in zip(lines, gates.FAMILIES.values()):
        signal, params = system.signal_of(line)
        assert signal is f.signal and params == {"ticker": "T", **{k: v for k, v in f.settings.items() if k != "line"}}


def test_picking_stops_when_nothing_improves_and_skips_lookalikes():
    from alpha import account_study as study
    rng = np.random.default_rng(3)
    a = pd.Series(rng.normal(0, 1, 200))
    returns = {"A": a, "B": a + rng.normal(0, 0.1, 200), "C": pd.Series(rng.normal(0, 1, 200)), "D": pd.Series(rng.normal(0, 1, 200))}
    worth = {(): 0.2, ("A",): 0.5, ("B",): 0.4, ("C",): 0.3, ("D",): 0.1, ("A", "B"): 0.9, ("A", "C"): 0.6, ("A", "D"): 0.4, ("A", "C", "D"): 0.6}

    def test(sys):
        value = worth[tuple(x["name"] for x in sys["sleeves"])]
        return type("R", (), {"report": {"return_per_drawdown": value}})
    picked, steps = study.pick({}, [{"name": n, "ticker": n} for n in "ABCD"], test, returns)
    assert [p["name"] for p in picked] == ["A", "C"]          # B copies A, D adds nothing
    assert [x["kept"] for x in steps] == [True, True, True, False]
