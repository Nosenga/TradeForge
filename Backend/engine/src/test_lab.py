"""Strategy lab: the simulator, the no-peeking rule and the pass mark, all on made-up candles."""
import numpy as np
import pandas as pd
import pytest

from lab import data, engine, judge, run
from lab.engine import Order
from lab.recipes import RECIPES

COST = {"spread_factor": 1.0, "slip": 0.0}


def candles(days=160, seed=1, drift=0.0, spread=0.02):
    """Random M15 walk, Monday to Friday, with drift per candle."""
    t = pd.date_range("2025-01-06", periods=days * 96, freq="15min", tz="UTC")
    t = t[t.tz_convert("America/New_York").tz_localize(None).__add__(pd.Timedelta(hours=7)).dayofweek < 5]
    rng = np.random.default_rng(seed)
    steps = rng.normal(drift, 0.25, (len(t), 4))
    path = 1000 + steps.cumsum().reshape(len(t), 4)
    o = np.r_[1000, path[:-1, 3]]
    allp = np.c_[o, path]
    return pd.DataFrame({"time": t, "open": o, "high": allp.max(1), "low": allp.min(1), "close": path[:, 3], "spread": spread})


def flat(rows, spread=0.0):
    t = pd.date_range("2025-01-07 14:00", periods=len(rows), freq="15min", tz="UTC")
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"]).assign(time=t, spread=spread)
    return data.Bars("T", df, costs=COST)


def test_stop_counts_first_when_one_candle_hits_both():
    B = flat([(100, 100, 100, 100), (100, 103, 98, 100), (100, 100, 100, 100)])
    tr = engine.fill(B, Order(1, 1, 99, 2, tp_r=2))
    assert tr["why"] == "stop" and tr["r"] == pytest.approx(-1)


def test_target_time_exit_and_gap_through_the_stop():
    rows = [(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 102.5, 100, 102), (97, 97, 96, 96)]
    assert engine.fill(flat(rows), Order(1, 1, 99, 3, tp_r=2))["r"] == pytest.approx(2)
    assert engine.fill(flat(rows), Order(1, -1, 101, 2))["why"] == "time"
    gap = [(100, 100, 100, 100), (100, 100.5, 99.5, 100), (97, 97, 96, 96), (97, 97, 97, 97)]
    assert engine.fill(flat(gap), Order(1, 1, 99, 3))["r"] == pytest.approx(-3)


def test_spread_is_paid_both_ways():
    rows = [(100, 100, 100, 100)] * 4
    for side, sl in ((1, 99), (-1, 101)):
        tr = engine.fill(flat(rows, spread=0.1), Order(1, side, sl, 3))
        assert tr["r"] < 0


def test_trade_is_skipped_when_costs_eat_the_risk():
    assert engine.fill(flat([(100, 100, 100, 100)] * 4, spread=0.6), Order(1, 1, 99.8, 3)) is None


@pytest.mark.parametrize("name", list(RECIPES))
def test_no_recipe_peeks_at_the_future(name, monkeypatch):
    """Cutting the history short must not change any trade that was already closed."""
    monkeypatch.setitem(data.COSTS, "T", COST)
    df = candles()
    cut = int(len(df) * 0.7)
    full, part = data.Bars("T", df), data.Bars("T", df.iloc[:cut])
    for s in RECIPES[name]["grid"]:
        a = [x for x in run.trades(full, name, s) if x["i_out"] < part.days[-1][0]]
        b = [x for x in run.trades(part, name, s) if x["i_out"] < part.days[-1][0]]
        assert a == b


@pytest.mark.parametrize("name", list(RECIPES))
def test_every_trade_is_closed_the_same_day(name, monkeypatch):
    monkeypatch.setitem(data.COSTS, "T", COST)
    B = data.Bars("T", candles())
    for x in run.trades(B, name, RECIPES[name]["grid"][0]):
        assert B.day[x["i_in"]] == B.day[x["i_out"]]


def test_random_prices_do_not_pass(monkeypatch):
    monkeypatch.setitem(data.COSTS, "T", COST)
    verdicts = [run.test_one(n, "T", candles(days=400, seed=k))["verdict"] for n in RECIPES for k in (3, 4)]
    assert verdicts.count("PASS") <= 1          # luck lets about 1 in 40 through


def test_pass_mark_and_forward_status():
    good = judge.stats([1, -0.5] * 60)
    assert judge.decide(good, good, [good] * 4, good, 0.1)[0] == "PASS"
    assert judge.decide(good, good, [good] * 4, good, -0.1)[0] == "CLOSE"
    bad = judge.stats([-1, 0.5] * 60)
    assert judge.decide(good, bad, [good, good, bad, bad], bad, 0.1)[0] == "FAIL"
    assert judge.forward_status(judge.stats([1, -0.5] * 10)) == "PAPER"
    assert judge.forward_status(judge.stats([1, -0.5] * 30)) == "PROVEN"
    assert judge.forward_status(judge.stats([1, -0.99] * 40)) == "PAPER"
    assert judge.forward_status(judge.stats([1, -1] * 50)) == "RETIRED"
    assert judge.paper_worthy("CLOSE", [good] * 4, 0.1) and not judge.paper_worthy("CLOSE", [good] * 3 + [bad], 0.1)
    assert judge.forward_status(judge.stats([-1, 0.5] * 16)) == "RETIRED"


def test_candle_range_setup_is_read_like_the_chart():
    """C1 100-104, C2 spikes to 105 and closes at 102: SELL, stop above 105, target 100."""
    from lab import candle_range as cr
    c0 = [(102, 104, 100, 102)] * 60                       # quiet bars that all span the C1 range
    t = pd.date_range("2025-01-07 05:00", periods=60 + 17, freq="15min", tz="UTC")     # 07:00 HFM
    rows = c0 + [(102, 105, 101, 102)] + [(102, 103, 101, 102)] * 16
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"]).assign(time=t, spread=0.0)
    B = data.Bars("T", df, costs=COST)
    bl = cr.blocks(B, 4)
    k = next(i for i, (a, b) in enumerate(bl) if a <= 60 < b)
    side, sl, hi, lo = cr.sweep(B, bl[k - 1], *bl[k])
    assert (side, hi, lo) == (-1, 104, 100) and sl > 105
    out = cr.live(B, 4, B.t[-1] + 900)
    assert out["setup"] is None or out["setup"]["side"] == "SELL"
    assert 0 <= out["closes_in"] <= 4 * 3600


def test_split_exit_banks_each_part():
    rows = [(100, 100, 100, 100), (100, 100.5, 99.5, 100), (100, 101.2, 100, 101), (101, 102.2, 101, 102), (102, 102, 98, 98)]
    half = ((0.5, 1), (0.5, 2))
    assert engine.fill(flat(rows), Order(1, 1, 99, 5, parts=half))["r"] == pytest.approx(1.5)
    thirds = ((0.5, 1), (0.25, 2), (0.25, 3))
    assert engine.fill(flat(rows), Order(1, 1, 99, 5, parts=thirds))["r"] == pytest.approx(0.5 + 0.5 - 0.25)
    assert engine.fill(flat(rows), Order(1, 1, 99, 5, parts=thirds, be_r=1))["r"] == pytest.approx(0.5 + 0.5 - 0.0)
