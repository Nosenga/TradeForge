"""ALPHA prompt 3: the core's picks, switch versions, and the lock on the test years."""

import numpy as np
import pandas as pd
import pytest

from alpha import core, prices, system
from alpha import settings as cfg
from alpha.signals import trend_switch

DAYS = pd.bdate_range("2020-07-01", "2026-12-11")
S = cfg.load()


def frame(close):
    close = pd.Series(close, index=DAYS)
    return pd.DataFrame({"open": close.shift(1).fillna(close), "high": close, "low": close, "close": close})


def walk(seed, drift, vol=0.01):
    return 100 * np.cumprod(1 + np.random.default_rng(seed).normal(drift, vol, len(DAYS)))


def test_switch_versions():
    d = {"A": frame(walk(1, 0.0002))}
    c = d["A"]["close"]
    i = 700
    line = lambda n: c.iloc[i - n + 1:i + 1].mean()
    on = lambda **kw: trend_switch(d, "A", "CASH", **kw)["hold"].iloc[i] == "A"
    assert on() == (c.iloc[i] > line(200)) and on(line=100) == (c.iloc[i] > line(100))
    assert on(fast=50) == (line(50) > line(200))


def test_switches_ignore_the_first_buy():
    h = pd.Series(["A", "A", "B", "A"], index=DAYS[:4])
    assert [(x["from"], x["to"]) for x in core.switches(h)] == [("A", "B"), ("B", "A")]


def test_safe_asset_counts_swap_and_correlation():
    engine = frame(walk(2, -0.0004))
    r = engine["close"].pct_change().fillna(0)
    data = {"E": engine, "TWIN": frame(100 * np.cumprod(1 + r + 0.002)), "GOOD": frame(walk(3, 0.0004, 0.002))}
    s = type("S", (), {"train": S.train, "safe": ["CASH", "TWIN", "GOOD"]})
    inst = {t: {"swap_per_year": 0.0} for t in data}
    best, rows = core.pick_safe("E", s, inst, data)
    assert best == "GOOD" and not rows["TWIN"]["allowed"]          # moves with the engine
    inst["GOOD"]["swap_per_year"] = -0.5
    assert core.pick_safe("E", s, inst, data)[0] == "CASH"


@pytest.fixture
def lab(monkeypatch):
    """Fake prices for the engine, recording the last day that was ever handed out."""
    seen = []

    def use(close):
        book = {"USA100": frame(close)}
        monkeypatch.setattr(core.prices, "bars", lambda ts: {t: book[t] for t in ts if t != cfg.CASH})
        monkeypatch.setattr(core, "pick_engine", lambda s: ("USA100", {"USA100": 0.1}))
        monkeypatch.setattr(core, "pick_safe", lambda e, s, i, d: (cfg.CASH, {}))
        real = core.backtest.run
        monkeypatch.setattr(core.backtest, "require_checked", lambda: None)
        monkeypatch.setattr(core.backtest, "guard_once", lambda *a: None)
        monkeypatch.setattr(core.backtest, "run", lambda sig, data, *a, **k: (
            seen.append(max(b.index[-1] for b in data.values())), real(sig, data, *a, **k))[1])
        s = type("S", (), {**S.__dict__, "safe": [cfg.CASH]})
        return core.find(s, {"USA100": {"swap_per_year": 0.0}})[0], seen
    return use


def test_locked_years_stay_closed_when_a_neighbor_loses(lab):
    out, seen = lab(walk(4, -0.001))
    assert not out["neighbors_pass"] and out["locked_test"] == "not opened" and not out["passed"]
    assert max(seen) <= pd.Timestamp(S.train[1])


def test_locked_test_runs_when_training_passes(lab):
    out, _ = lab(100 * 1.001 ** np.arange(len(DAYS)))
    assert out["neighbors_pass"] and out["locked_pass"]
    assert out["locked_test"]["dates"] == list(S.locked) and out["training"]["switches"] == 0


def test_system_file_keeps_the_other_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "FILE", tmp_path / "system.yaml")
    system.update(sleeves=[{"ticker": "X"}])
    system.update(core={"engine": "A"})
    assert system.load() == {"sleeves": [{"ticker": "X"}], "core": {"engine": "A"}}


def test_add_downloads_only_the_extra_symbol(tmp_path, monkeypatch):
    from alpha import prices as p
    monkeypatch.setattr(cfg, "PRICES", tmp_path / "prices.csv")
    monkeypatch.setattr(cfg, "INSTRUMENTS", tmp_path / "instruments.json")
    cfg.INSTRUMENTS.write_text('{"USA100": {"broker": "USA100", "type": "index", "swap_per_year": -0.08}}')
    asked = []
    day = frame(walk(5, 0.0)).assign(spread=1.0).rename_axis("date")
    monkeypatch.setattr(p, "from_mt5", lambda t, broker, s: (asked.append(broker), (day, 0.0))[1])
    p.main(["--add", "US100.F"])
    assert asked == ["US100.F"] and set(p.load()["ticker"]) == {"US100.F"}
    assert cfg.instruments()["US100.F"]["swap_per_year"] == 0.0
    assert cfg.instruments()["USA100"]["swap_per_year"] == -0.08
