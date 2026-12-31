"""ALPHA prompt 6: the quarterly re-pick and rosters that change over time."""

import json

import numpy as np
import pandas as pd
import pytest

from alpha import account, picking, prices, repick
from alpha import settings as cfg

DAYS = pd.bdate_range("2020-07-01", "2026-12-11")


def fake_market(seed=11):
    s = cfg.load()
    rng = np.random.default_rng(seed)
    out = {}
    for t in dict.fromkeys([s.market, *s.sleeves]):
        close = pd.Series(100 * np.cumprod(1 + rng.normal(0.0006, 0.01, len(DAYS))), index=DAYS)
        out[t] = pd.DataFrame({"open": close.shift().fillna(100), "high": close * 1.003, "low": close * 0.997, "close": close})
    return s, out


def test_windows_and_quarter_ends():
    assert repick.windows("2026-09-30") == (("2023-10-01", "2025-09-30"), ("2025-10-01", "2026-09-30"))
    ends = picking.quarter_ends(DAYS)
    assert len(ends) == 11 and ends[0] == pd.Timestamp("2024-03-29") and ends[-1] == pd.Timestamp("2026-09-30")


@pytest.mark.parametrize("day", ["2025-03-31", "2025-09-30"])
def test_roster_never_reads_the_future(day, monkeypatch, tmp_path):
    monkeypatch.setattr(repick.gates.backtest, "require_checked", lambda: None)
    monkeypatch.setattr(repick.gates.backtest, "guard_once", lambda *a: None)
    s, bars = fake_market()
    inst = {t: {"swap_per_year": 0.0} for t in bars}
    full = repick.roster(day, bars, s, inst)
    cut = repick.roster(day, {t: b.loc[:day] for t, b in bars.items()}, s, inst)
    crash = {t: b.copy() for t, b in bars.items()}
    for b in crash.values():
        b.loc[pd.Timestamp(day) + pd.Timedelta(days=1):] *= 0.2
    assert json.dumps(full) == json.dumps(cut) == json.dumps(repick.roster(day, crash, s, inst))
    assert full["candidates"] and len(full["roster"]) <= 3


def plan(ids):
    return pd.DataFrame({"hold": ["CASH" if i < 0 else "T" for i in ids], "trade": ids}, index=DAYS[:len(ids)])


def picked(ids, on):
    """`on`: {bar: is the sleeve on the roster}"""
    return account.while_picked(plan(ids), "S", {DAYS[i]: ["S"] if x else [] for i, x in on.items()})["trade"].tolist()


def test_a_new_sleeve_waits_a_dropped_one_exits_and_a_kept_one_stays():
    ids = [-1, 2, 2, 2, -1, 6, 6, 6, 6, -1]
    assert picked(ids, {2: True}) == [-1, -1, -1, -1, -1, 6, 6, 6, 6, -1]          # was mid-trade, so it waits
    assert picked(ids, {0: True, 6: False}) == [-1, 2, 2, 2, -1, 6, -1, -1, -1, -1]
    assert picked(ids, {0: True, 6: True}) == ids
    assert picked(ids, {5: True}) == [-1] * 5 + [6, 6, 6, 6, -1]                    # its entry signal is that same close


def test_live_prices_leave_out_a_day_that_has_not_closed(monkeypatch, tmp_path):
    today = (pd.Timestamp.now("America/New_York").tz_localize(None) + pd.Timedelta(hours=7)).normalize()
    days = pd.date_range(end=today, periods=10)
    d = pd.DataFrame({k: 1.0 for k in ("open", "high", "low", "close", "spread")}, index=days).rename_axis("date")
    monkeypatch.setattr(prices, "LIVE", tmp_path / "live.csv")
    monkeypatch.setattr(prices, "from_mt5", lambda t, broker, s: (d, 0.0))
    out = prices.live(["USA30"], f"{today:%Y-%m-%d}")
    assert out["USA30"].index.max() < today
