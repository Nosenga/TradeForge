"""Order flow: signs, readings, the MT5 estimate and Binance, with pretend data. No network, no terminal."""
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import numpy as np
import pytest
import requests

import day_desk as dd
import order_flow as of

T0 = int(datetime(2026, 12, 30, 8, tzinfo=timezone.utc).timestamp())          # server time; UTC is 2 hours earlier in winter


@pytest.fixture(autouse=True)
def clean():
    of._cells.clear()
    of._klines.clear()


def flat(n=30):
    return [np.full(n, x, float) for x in (100, 101, 99, 100, 10, 0)]


def test_absorption_and_divergence_follow_the_backtested_rules():
    o, h, l, c, v, d = flat()
    v[25], d[25], c[25] = 40, -20, 100.8                    # busy, 50% net selling, closed high: buyers absorbed it
    a, dv, net = of.signs(o, h, l, c, v, d)
    assert a[25] == 1 and a.sum() == 1 and net[25] == -50 and not dv.any()
    c[25] = 99.2                                            # closed low: just selling
    assert not of.signs(o, h, l, c, v, d)[0].any()
    o, h, l, c, v, d = flat()
    d[5], l[25] = -8, 98                                    # new low, but the selling was long ago
    d[6] = 3
    assert of.signs(o, h, l, c, v, d)[1][25] == 1
    d[25] = -9                                              # new selling confirms the low
    assert of.signs(o, h, l, c, v, d)[1][25] == 0


def test_reading_takes_the_newest_sign_then_the_push_since_the_turn():
    _, h, l, _, v, d = flat(6)
    zero = np.zeros(6)
    l[2] = 97
    d[3:] = 5
    r = of.reading(1, 1, h, l, v, d, zero, zero)
    assert r == {"verdict": "agrees", "why": "50% net buying since the turn"}
    d[3:] = -5
    assert of.reading(1, 1, h, l, v, d, zero, zero)["verdict"] == "against"
    d[3:] = 0.5
    assert of.reading(1, 1, h, l, v, d, zero, zero)["verdict"] == "unclear"
    ab = zero.copy()
    ab[0], ab[2] = 1, -1                                    # candle 0 is before the sweep
    assert of.reading(-1, 1, h, l, v, d, ab, zero) == {"verdict": "agrees", "why": "heavy buying was absorbed"}
    assert of.reading(1, 6, h, l, v, d, zero, zero)["verdict"] == "unclear"
    l[5] = 90
    assert "no candle" in of.reading(1, 1, h, l, v, d, zero, zero)["why"]


def ticks(points):
    a = np.zeros(len(points), dtype=[("time", "i8"), ("bid", "f8"), ("ask", "f8")])
    for i, (t, p) in enumerate(points):
        a[i] = t, p, p + 0.2
    return a


def minutes(ticks):
    """1-minute candles from (time, price) quotes, the way MT5 makes them."""
    t, p = ticks["time"] // 60 * 60, ticks["bid"]
    first = np.flatnonzero(np.r_[True, t[1:] != t[:-1]]) if len(t) else np.zeros(0, int)
    last = np.r_[first[1:], len(t)]
    out = np.zeros(len(first), dtype=[("time", "i8"), ("close", "f8"), ("tick_volume", "u8")])
    out["time"], out["close"], out["tick_volume"] = t[first], p[last - 1], last - first
    return out


def test_the_estimate_follows_big_minutes_not_flicker():
    rng, pts = np.random.default_rng(0), []
    for m in range(90):                                                       # quiet, then a strong rise in minute 85
        base = 100 + rng.normal(0, .02) + (3 if m >= 85 else 0)
        pts += [(T0 + m * 60 + s, base + (.5 if s % 2 else -.5) * (s < 58)) for s in range(0, 60, 2)]
    x = minutes(ticks(pts))
    got = of.share_minutes(x["time"], x["close"], x["tick_volume"])
    assert got[T0 + 85 * 60][0] == 150 and got[T0 + 85 * 60][1] > 20             # 30 quotes of the first minute, all buyers
    assert got[T0][1] == 0                                                    # nothing to compare the first minutes with


class Mt5:
    TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M15 = 1, 5, 15

    def __init__(self, n=69):
        self.n, self.asked = n, []
        rng = np.random.default_rng(1)
        t = np.arange(T0, T0 + n * 900, 6)
        p = 100 + np.cumsum(rng.normal(0, .05, len(t)))
        self.ticks = ticks(list(zip(t, p)))

    def copy_rates_from_pos(self, name, tf, pos, count):
        a = np.zeros(self.n, dtype=[("time", "i8")] + [(k, "f8") for k in ("open", "high", "low", "close")])
        for i in range(self.n):
            x = self.ticks["bid"][self.ticks["time"] // 900 == T0 // 900 + i]
            a[i] = T0 + i * 900, x[0], x.max(), x.min(), x[-1]
        return a[-count:]

    def copy_rates_range(self, name, tf, a, b):
        self.asked.append(a)
        return minutes(self.ticks[(self.ticks["time"] >= a) & (self.ticks["time"] < b)])


def test_gold_is_an_estimate_and_later_reads_are_short(monkeypatch):
    m = Mt5()
    monkeypatch.setattr(of.time, "time", lambda: T0 + 69 * 900)
    f = of.read(m, "XAUUSD", "XAUUSD")
    assert not f["real"] and len(f["t"]) == 69 and f["t"][0] == T0 - 7200                      # server time became UTC
    assert (np.abs(f["delta"]) <= f["volume"]).all() and f["volume"].min() > 0
    up = f["c"] > f["o"]
    assert f["net"][up].mean() > 0 > f["net"][~up].mean()
    again = of.read(m, "XAUUSD", "XAUUSD")
    assert np.allclose(again["delta"], f["delta"])
    assert m.asked == [T0 - of.WARM_UP, T0 + 69 * 900 - 300 - of.WARM_UP]                              # only the newest 5 minutes again
    assert f["absorbed"][-1] == f["diverged"][-1] == 0


def klines(n=80, status=200):
    rows = [[(T0 - 7200 + i * 900) * 1000, "1", "1", "1", "1", "10", 0, "0", 0, "7", "0", "0"] for i in range(n)]
    return NS(json=lambda: rows, raise_for_status=lambda: None if status == 200 else (_ for _ in ()).throw(requests.HTTPError()))


def test_bitcoin_uses_binance_and_falls_back_to_the_estimate(monkeypatch):
    monkeypatch.setattr(of.requests, "get", lambda *a, **k: klines())
    f = of.read(Mt5(), "#BTCUSD", "BTCUSD")
    assert f["real"] and set(f["volume"]) == {10.0} and set(f["delta"]) == {4.0} and f["net"][0] == 40
    of._klines.clear()
    monkeypatch.setattr(of.requests, "get", lambda *a, **k: klines(status=451))
    assert not of.read(Mt5(), "#BTCUSD", "BTCUSD")["real"]


def test_reading_a_setup_starts_where_the_sweep_does():
    f = of.read(Mt5(), "XAUUSD", "XAUUSD")
    since, low = int(f["t"][50]), float(np.sort(f["l"][50:])[2])
    r = of.for_side(f, "BUY", since, low)
    assert r["verdict"] in dd.FLOW + ["unclear"] and r["real"] is False and r["why"]
    assert of.for_side(f, "BUY", since, -1.0) is None                                          # nothing was swept
    assert of.for_side(f, "BUY", int(f["t"][0]) - 900, low) is None                            # too long ago to read
    assert of.for_side(None, "BUY", since, low) is None


def test_the_estimate_is_scored_against_binance(monkeypatch):
    m = Mt5(150)
    moves = {}
    for i, r in enumerate(m.copy_rates_from_pos("", 15, 0, 150)):
        moves[int(r["time"]) - 7200] = (10.0, 5.0 if r["close"] > r["open"] else -5.0)
    monkeypatch.setattr(of, "binance", lambda *a: moves)
    out = of.compare(m, "#BTCUSD")
    assert out["candles"] > 100 and out["same"] > 70 and out["colour"] > 95 and out["correlation"] > .4
    monkeypatch.setattr(of, "binance", lambda *a: (_ for _ in ()).throw(requests.ConnectionError()))
    assert of.compare(m, "#BTCUSD") is None


def test_flow_never_stops_the_range_board(monkeypatch):
    rows = [{"side": "SELL", "high": 101.0, "low": 99.0, "began": T0, "setup": {"side": "BUY", "done": False, "began": T0, "level": 99.0}},
            {"side": None, "setup": None}]
    import mt5_executor
    monkeypatch.setattr(mt5_executor, "ensure_connected", lambda: (_ for _ in ()).throw(RuntimeError("closed")))
    dd.add_flow("XAUUSD", rows)
    assert rows[0]["flow"] is None and rows[0]["setup"]["flow"] is None and rows[1]["flow"] is None


def test_the_alert_says_what_order_flow_says():
    s = {"side": "BUY", "entry": 100.0, "sl": 99.0, "mid": 101.0, "target": 102.0}
    say = lambda f: dd.range_alert("XAUUSD", {"hours": 4, "setup": {**s, "flow": f}})           # noqa: E731
    assert "Order flow (estimate): <b>agrees</b>, heavy selling was absorbed" in say({"verdict": "agrees", "why": "heavy selling was absorbed", "real": False})
    assert "Check order flow" in say(None)


def test_settings_written_inside_the_name_are_understood():
    from lab import rules
    assert rules._trigger({"type": "failed_breakout{n:60}"}, "entry") == {"type": "failed_breakout", "n": 60, "tf": 15}
    assert rules._trigger({"type": "window_break(start='03:00', end='05:00')"}, "entry")["end"] == "05:00"
    with pytest.raises(rules.BadRules):
        rules._trigger({"type": "nonsense{n:60}"}, "entry")


def test_the_chart_can_be_sent_to_the_browser(monkeypatch):
    import json

    import mt5_executor
    m = Mt5()
    monkeypatch.setattr(mt5_executor, "ensure_connected", lambda: m)
    d = json.loads(json.dumps(dd.flow("XAUUSD", "15", {})))
    assert len(d["bars"]) == of.SHOWN and d["real"] is False and d["bars"][0]["cvd"] == d["bars"][0]["delta"] and -100 <= d["hour"] <= 100
