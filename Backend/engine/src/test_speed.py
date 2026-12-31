"""What makes TradeForge quick must not make it wrong: remembered answers, fewer database trips, reads in parts."""
import asyncio
import contextlib
import threading
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

import auth
import database
import day_desk as dd
import mt5_executor
import order_flow as of
import slow_log
from test_order_flow import minutes


class Conn:
    def __init__(self, dead=False):
        self.dead, self.closed, self.autocommit, self.asked = dead, 0, False, []

    def cursor(self):
        def execute(sql, args=None):
            self.asked.append(sql)
            if self.dead:
                raise database.psycopg2.OperationalError("gone")
        return NS(execute=execute, close=lambda: None)


class Pool:
    def __init__(self, *conns):
        self.idle, self.dropped = list(conns), []

    def getconn(self):
        return self.idle.pop() if self.idle else Conn()

    def putconn(self, c, close=False):
        (self.dropped if close else self.idle).append(c)


def test_a_connection_is_only_tested_after_a_rest(monkeypatch):
    c = Conn()
    monkeypatch.setattr(database, "connection_pool", Pool(c))
    for _ in range(3):
        with database.db_connection():
            pass
    assert c.asked == ["SELECT 1"] and not c.autocommit
    database._last_used[c] -= 1000
    with database.db_connection(read_only=True) as conn:
        assert conn.autocommit
    assert c.asked == ["SELECT 1"] * 2 and not c.autocommit


def test_after_sleep_every_dead_connection_is_skipped(monkeypatch):
    dead = [Conn(dead=True) for _ in range(6)]
    pool = Pool(*dead)
    monkeypatch.setattr(database, "connection_pool", pool)
    monkeypatch.setattr(database.time, "sleep", lambda s: pytest.fail("no waiting for connections that slept"))
    for c in dead:
        database._last_used[c] = time.monotonic() - 1000
    with database.db_connection() as conn:
        assert conn not in dead
    assert len(pool.dropped) == 6


def test_a_dead_database_gives_up(monkeypatch):
    pool = Pool()
    pool.getconn = lambda: Conn(dead=True)
    monkeypatch.setattr(database, "connection_pool", pool)
    monkeypatch.setattr(database.time, "sleep", lambda s: None)
    assert database.get_database_connection() is None


def test_the_account_is_read_once_a_minute_and_unknown_ones_never_kept(monkeypatch):
    asked = []
    monkeypatch.setattr(auth, "get_user_by_username", lambda n: asked.append(n) or ({"username": n, "is_active": True} if n == "me" else None))
    auth.known_user("me")["is_active"] = False                       # a caller can't change the kept copy
    assert auth.known_user("me")["is_active"] and asked == ["me"]
    assert auth.known_user("x") is None and auth.known_user("x") is None and asked == ["me", "x", "x"]
    auth._known["me"] = auth._known["me"][0] - 61, auth._known["me"][1]
    auth.known_user("me")
    assert asked[-1] == "me" and len(asked) == 4


def test_unchanged_trades_are_not_written_again(monkeypatch):
    sent = []

    @contextlib.contextmanager
    def db(read_only=False):
        yield NS(cursor=lambda: NS(close=lambda: None), commit=lambda: None)
    monkeypatch.setattr(database, "db_connection", db)
    monkeypatch.setattr("psycopg2.extras.execute_values", lambda cur, sql, rows, page_size: sent.append([r[2] for r in rows]))
    t = {"account": 1, "symbol": "XAUUSD", "side": "BUY", "lots": .1, "entry": 1., "exit": None, "stop": .9, "opened": 0, "closed": None, "profit": 5.,
         "risk": 1., "currency": "ZAR"}
    a, b = {**t, "position_id": 1}, {**t, "position_id": 2}
    dd.save_trades(7, [a, b])
    dd.save_trades(7, [a, b])
    dd.save_trades(7, [a, {**b, "profit": 6.}])
    assert sent == [[1, 2], [2]]


def test_settings_are_read_again_after_a_change(monkeypatch):
    kept = {"goal": 300.}
    monkeypatch.setattr(dd, "_read_settings", lambda u: ({**dd.DEFAULTS, **kept}, "x"))
    dd.get_settings(1)[0]["goal"] = 1
    assert dd.get_settings(1) == ({**dd.DEFAULTS, "goal": 300.}, "x")

    @contextlib.contextmanager
    def db(read_only=False):
        yield NS(cursor=lambda: NS(close=lambda: None, execute=lambda *a: kept.update(goal=500.)), commit=lambda: None)
    monkeypatch.setattr(database, "db_connection", db)
    dd.save_settings(1, {"goal": 500.})
    assert dd.get_settings(1)[0]["goal"] == 500


def test_the_board_is_worked_out_once_and_nobody_can_change_it(monkeypatch):
    made = []
    monkeypatch.setattr(dd, "_work_out_board", lambda: made.append(1) or time.sleep(.05) or [{"symbol": "XAUUSD", "ranges": [{"hours": 4}, {"hours": 1}], "note": None}])
    got = []
    ts = [threading.Thread(target=lambda: got.append(dd.range_board())) for _ in range(5)]
    [t.start() for t in ts], [t.join() for t in ts]
    got[0][0]["ranges"].clear()
    assert made == [1] and dd.range_board(hours=(4,))[0]["ranges"] == [{"hours": 4}]


class Ticks:
    TIMEFRAME_M1 = 1

    def __init__(self, now, gap=()):
        self.now, self.gap, self.asked = now, gap, []

    def copy_rates_range(self, name, tf, lo, hi):
        self.asked.append((lo, hi))
        t = np.arange(-(-lo // 7) * 7, min(hi, self.now) + 1, 7)
        t = t[[not any(a <= x < b for a, b in self.gap) for x in t]] if self.gap else t
        out = np.zeros(len(t), dtype=[("time", "i8"), ("bid", "f8"), ("ask", "f8")])
        out["time"], out["bid"] = t, 100 + np.sin(t / 5000.) + np.sin(t / 77.) / 20
        out["ask"] = out["bid"]
        return minutes(out)


def test_a_longer_chart_reads_only_the_older_part_and_quiet_minutes_are_not_read_twice(monkeypatch):
    now, first = 1_790_000_150, 1_790_000_150 // 300 * 300 - 6 * 3600
    monkeypatch.setattr(of.time, "time", lambda: now)
    m = Ticks(now, gap=[(first - 9000, first + 900)])                    # no quotes in the first 15 minutes
    of.mt5_flow(m, "a", first)
    m.asked.clear()
    of.mt5_flow(m, "a", first)
    assert [a for a, _ in m.asked] == [now // 300 * 300 - of.WARM_UP]
    m.asked.clear()
    have = of.mt5_flow(m, "a", first - 6 * 3600)
    assert m.asked[1] == (first - 6 * 3600 - of.WARM_UP, first) and len(m.asked) == 2 and min(have) == first - 6 * 3600


def test_nobody_waits_a_minute_for_mt5_to_start(monkeypatch):
    monkeypatch.setattr(mt5_executor, "_load", lambda: NS(terminal_info=lambda: None))
    monkeypatch.setattr(mt5_executor, "WAIT_FOR_MT5", .01)
    with mt5_executor._connecting, pytest.raises(RuntimeError, match="still starting"):
        mt5_executor.ensure_connected()


def test_slow_requests_are_logged_without_the_question(monkeypatch, capsys):
    monkeypatch.setattr(slow_log, "SLOW", .01)

    async def app(scope, receive, send):
        await asyncio.sleep(.02)
    asyncio.run(slow_log.SlowLog(app)({"type": "http", "method": "GET", "path": "/a", "query_string": b"token=1"}, None, None))
    out = capsys.readouterr().out
    assert "GET /a" in out and "token" not in out


def test_nobody_waits_for_slow_quotes(monkeypatch):
    now, first, go = 1_790_000_150, 1_790_000_150 // 300 * 300 - 6 * 3600, threading.Event()
    monkeypatch.setattr(of.time, "time", lambda: now)
    m = Ticks(now)
    quick = m.copy_rates_range
    m.copy_rates_range = lambda *a: (go.wait(20), quick(*a))[1]
    began = time.monotonic()
    with pytest.raises(of.StillReading):
        of.mt5_flow(m, "slow", first, wait=.2)
    with pytest.raises(of.StillReading):                                  # known to be slow: the next one doesn't wait at all
        of.mt5_flow(m, "slow", first, wait=.2)
    assert time.monotonic() - began < 2
    go.set()
    of._jobs["slow"].join(10)
    assert len(of.mt5_flow(m, "slow", first)) > 60                        # it went on in the background
    go.clear()                                                            # slow again: what is known stays on the page
    assert len(of.mt5_flow(m, "slow", first, wait=.1)) > 60
    go.set()
    of._jobs["slow"].join(10)


def test_a_longer_chart_gives_the_same_as_reading_it_all_at_once(monkeypatch):
    now, first = 1_790_000_000, 1_790_000_000 // 300 * 300 - 5 * 86400
    monkeypatch.setattr(of.time, "time", lambda: now)
    of.mt5_flow(Ticks(now), "a", first + 2 * 86400)
    parts, whole = of.mt5_flow(Ticks(now), "a", first), of.mt5_flow(Ticks(now), "b", first)
    assert parts.keys() == whole.keys() and all(np.allclose(parts[k], whole[k]) for k in parts)


def test_a_backend_that_stands_still_says_where(tmp_path):
    import subprocess
    import sys
    code = ("import asyncio, time, slow_log; slow_log.FROZEN = .5\n"
            "async def main():\n    t = asyncio.create_task(slow_log.watch_freezes())\n    await asyncio.sleep(.1)\n    stuck()\n"
            "def stuck(): time.sleep(1.2)\nasyncio.run(main())")
    out = subprocess.run([sys.executable, "-c", code], cwd=slow_log.__file__.rsplit("slow_log", 1)[0] or ".", capture_output=True, text=True, timeout=30)
    assert "Timeout" in out.stderr and "in stuck" in out.stderr
