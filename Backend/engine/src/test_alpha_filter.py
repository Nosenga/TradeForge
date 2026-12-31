"""ALPHA prompt 5B: the VIX filter on the core."""

import numpy as np
import pandas as pd

from alpha import backtest, filter_study, ideas_log
from alpha.signals import fear_jump, trend_switch

DAYS = pd.bdate_range("2023-01-02", periods=500)


def data(jumps):
    close = pd.Series(np.linspace(100, 200, len(DAYS)), index=DAYS)
    e = pd.DataFrame({k: close for k in ("open", "high", "low", "close")})
    v = pd.Series(15.0, index=pd.bdate_range("2021-06-01", DAYS[-1]))
    for d in jumps:
        v[d] = 30.0
    return {"E": e, "VIX": pd.DataFrame({"vix": v})}


def test_filter_holds_cash_for_five_days_from_the_day_after_the_value_is_known():
    d = data([DAYS[300]])
    plan = fear_jump(d, "E", "CASH")
    on = np.flatnonzero(plan["filter"])
    # Tuesday's VIX is known at the next close, so cash from the open after that, for five days
    assert on.tolist() == [301, 302, 303, 304, 305]
    assert (plan["hold"].iloc[on] == "CASH").all() and plan["hold"].iloc[306] == "E" == plan["hold"].iloc[300]
    spans = filter_study.stretches(plan, DAYS[0], DAYS[-1])
    assert spans == [(DAYS[302], DAYS[306])]


def test_a_vix_that_stays_high_only_counts_once_and_a_new_jump_starts_over():
    assert fear_jump(data(DAYS[300:310]), "E", "CASH")["filter"].sum() == 5
    assert fear_jump(data([DAYS[300], DAYS[302]]), "E", "CASH")["filter"].sum() == 7


def test_filter_without_jumps_is_the_core_and_it_never_peeks():
    d = data([])
    same = fear_jump(d, "E", "CASH")["hold"] == trend_switch({"E": d["E"]}, "E", "CASH")["hold"]
    assert same.all()
    rng = np.random.default_rng(2)
    d["VIX"]["vix"] = 15 + rng.normal(0, 3, len(d["VIX"]))
    d["E"]["close"] = 100 * np.cumprod(1 + rng.normal(0, 0.02, len(DAYS)))
    backtest.guard(fear_jump, d, {"engine": "E", "safe": "CASH"})


def test_ideas_log_keeps_one_row_per_idea(tmp_path, monkeypatch):
    monkeypatch.setattr(ideas_log, "FILE", tmp_path / "log.csv")
    ideas_log.log("5B", "a", "rule", False, "training", x=1.0)
    ideas_log.log("5B", "b", "rule", True, "passed", x=2.0)
    ideas_log.log("5B", "a", "rule", False, "training", x=3.0)
    t = pd.read_csv(ideas_log.FILE).set_index("name")
    assert len(t) == 2 and t.loc["a", "x"] == 3.0
