"""The Replay page: candles that never show the future, where a replay may start, and the saved practice trades. Pretend data only."""
import random
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest
from fastapi import HTTPException

import replay as rp
from lab import data


def steps(start, n, minutes, seed=1):
    """A random walk that trades all the time, with a weekend left out."""
    t = pd.date_range(start, periods=n, freq=f"{minutes}min", tz="UTC")
    c = 2000 + np.cumsum(np.random.default_rng(seed).normal(0, 1, n))
    o = np.r_[2000, c[:-1]]
    df = pd.DataFrame({"time": t, "open": o, "high": np.maximum(o, c) + .5, "low": np.minimum(o, c) - .5, "close": c, "spread": .3})
    return df[df["time"].dt.dayofweek < 5].reset_index(drop=True)


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "LAB", tmp_path)
    (tmp_path / "data").mkdir()
    steps("2026-01-01", 96 * 200, 15).to_csv(rp.path_of("XAUUSD", 15), index=False)
    steps("2026-05-04", 288 * 70, 5).to_csv(rp.path_of("XAUUSD", 5), index=False)
    return tmp_path


def test_nothing_after_the_moment_is_in_the_history():
    at = int(pd.Timestamp("2026-06-10 09:35", tz="UTC").timestamp())
    got, rows = rp.candles("XAUUSD", 5, at), rp.bars("XAUUSD", 5)
    seen = rows[rows[:, 0] < at]
    assert got["ahead"][0][0] == at
    for m, cs in got["history"].items():
        assert cs[-1][0] < at and cs[-1][4] == round(seen[-1, 4], 5), m                # the open candle stops at the newest step
        assert all(a[0] < b[0] for a, b in zip(cs, cs[1:]))
    four = got["history"][240][-1]
    assert four[0] % 3600 == 0 and four[2] < rows[(rows[:, 0] >= four[0]) & (rows[:, 0] < four[0] + 14400), 2].max() + 1e-5


def test_four_hour_candles_follow_hfms_clock():
    rows = rp.bars("XAUUSD", 15)
    for t, *_ in rp.build(rows, 240):
        ny = pd.Timestamp(t, unit="s", tz="UTC").tz_convert("America/New_York")
        assert (ny.hour + 7) % 4 == 0
    days = rp.build(rows, 1440)
    assert all(d[0] % 86400 == 0 for d in days)


def test_bigger_charts_reach_back_into_the_15_minute_years():
    lo = rp.span("XAUUSD")[5][0]
    assert len(rp.candles("XAUUSD", 5, lo)["history"][1440]) > 60


def test_the_clock_change_keeps_time_moving_forward():
    df = steps("2026-03-05", 288 * 8, 5)
    df["time"] = pd.date_range("2026-03-05", periods=len(df), freq="5min", tz="UTC")     # straight through the night the clocks change
    df.to_csv(rp.path_of("BTCUSD", 5), index=False)
    for m in (15, 60, 240, 1440):
        t = [c[0] for c in rp.build(rp.bars("BTCUSD", 5), m)]
        assert t == sorted(set(t))


def test_a_random_start_is_a_four_hour_close_on_a_weekday_with_room_to_play():
    rows = rp.bars("XAUUSD", 5)
    for seed in range(30):
        base, at = rp.pick("XAUUSD", rng=random.Random(seed))
        r = rows[rows[:, 0] == at][0]
        assert base == 5 and (at + r[6] * 3600) % 14400 == 0 and at <= rows[-1, 0] - rp.AFTER


def test_older_days_use_the_15_minute_step_and_days_outside_are_refused():
    assert rp.pick("XAUUSD", int(pd.Timestamp("2026-03-02", tz="UTC").timestamp()))[0] == 15
    assert rp.pick("XAUUSD", int(pd.Timestamp("2026-06-02", tz="UTC").timestamp()))[0] == 5
    with pytest.raises(HTTPException) as e:
        rp.pick("XAUUSD", int(pd.Timestamp("2020-01-01", tz="UTC").timestamp()))
    assert "between" in e.value.detail
    with pytest.raises(HTTPException):
        rp.pick("XAGUSD")


def test_the_spread_is_never_below_the_usual_one():
    assert rp.bars("XAUUSD", 5)[:, 5].min() >= .3


def test_reading_from_mt5_stops_at_what_is_known_and_merges(monkeypatch):
    import mt5_executor
    asked = []
    server = np.arange(0, 12000) * 300 + int(pd.Timestamp("2026-11-09").timestamp())

    def copy(name, frame, start, n):
        asked.append(start)
        t = server[max(0, len(server) - start - n):len(server) - start]
        return pd.DataFrame({"time": t, "open": 1., "high": 2., "low": .5, "close": 1.5, "tick_volume": 1, "spread": 20}).to_records(index=False)
    mt5 = NS(TIMEFRAME_M5=5, symbol_info=lambda n: NS(visible=True, point=.01), copy_rates_from_pos=copy)
    monkeypatch.setattr(mt5_executor, "ensure_connected", lambda: mt5)
    monkeypatch.setattr(mt5_executor, "broker_symbol", lambda s: s)
    monkeypatch.setattr(rp.time, "sleep", lambda s: None)
    rp.bring_in("XAGUSD")
    assert asked == [1, 5001, 10001] and len(data._read(rp.path_of("XAGUSD", 5))) == 11999            # not the open candle
    asked.clear()
    rp.bring_in("XAGUSD")
    assert asked == [1]
    df = data._read(rp.path_of("XAGUSD", 5))
    assert len(df) == 11999 and df["spread"].iloc[0] == .2


def test_a_replay_is_saved_changed_and_removed(monkeypatch):
    monkeypatch.setattr(rp, "top_up", lambda: False)
    s = rp.begin(rp.Start(symbol="XAUUSD", hide_date=True), {})
    t = rp.Trade(id="a", side="BUY", status="OPEN", entry=2000, stop=1990, first_stop=1990, target=2020, placed=1, opened=1, risk=100)
    rp.change(s["id"], rp.Change(at=s["at"] + 300, trades=[t]), {})
    rp.change(s["id"], rp.Change(note="ok"), {})
    got = rp.overview({})["sessions"][0]
    assert got["at"] == s["at"] + 300 and got["trades"][0]["target"] == 2020 and got["note"] == "ok" and got["hide_date"]
    rp.remove(s["id"], {})
    assert rp.overview({})["sessions"] == []
    with pytest.raises(HTTPException):
        rp.change(s["id"], rp.Change(note="x"), {})
