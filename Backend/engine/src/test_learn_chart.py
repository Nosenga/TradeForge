"""Lessons written by AI, Candle Range practice, sweep levels and the Charts answer. Pretend data only."""
import json
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest

import day_desk as dd
from lab import ai, candle_range, data, find, practice, smc, teach

PAGE = ("Gold is quiet in the Asian session because London and New York are closed. When London opens at 08:00 the range of the night is often broken on both sides. "
        "Traders who enter on the first break get stopped when price turns around. Waiting for a candle to close back inside the range removes many of these losses. "
        "In our sample the first break failed 58% of the time. The stop belongs beyond the extreme of the false break and not inside the range. "
        "Costs matter: spreads are wider in the first minutes after the open. ") * 3
Q = ["When London opens at 08:00 the range of the night is often broken on both sides.", "Waiting for a candle to close back inside the range removes many of these losses.",
     "The stop belongs beyond the extreme of the false break and not inside the range."]


def lesson(**kw):
    return {"useful": True, "why": "x", "topic": "sessions", "title": "Why the first London break often fails", "idea": "At the London open, price can poke out of the quiet night range and then return. "
            "The article says waiting for proof saves losing trades.", "points": [
                {"text": "The night range is easily broken on either side once London starts.", "quote": Q[0]},
                {"text": "A close back inside tells you that the break did not hold.", "quote": Q[1]},
                {"text": "Your stop goes past the furthest point of the poke, never within the box.", "quote": Q[2]}],
            "use": "Mark the night's high and low before London and wait for a full candle back inside.", "careful": "The article claims 58% of first breaks failed, from its own sample.",
            "check": {"ask": "Where does the stop go?", "options": ["Inside the range", "Past the poke"], "answer": 1, "because": "It should only be hit if the idea is wrong."}, **kw}


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "LAB", tmp_path)
    monkeypatch.setattr(ai, "services", lambda: ["Groq"])
    find.KEPT.clear()


class Reader:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def ask(self, talk):
        self.asked.append(talk)
        return self.answers.pop(0)


OK = {"supported": True, "new": True, "useful": 5}


def test_a_good_lesson_is_kept():
    got, why = teach.write(Reader(lesson(), OK), "t", PAGE, [])
    assert why is None and len(got["points"]) == 3 and got["check"]["answer"] == 1


@pytest.mark.parametrize("change,why", [
    ({"useful": False}, "not worth"),
    ({"topic": "stocks"}, "topic"),
    ({"careful": ""}, "missing"),
    ({"points": [{"text": "Something that sounds right but isn't there at all.", "quote": "London always reverses at noon every single day."}] * 3}, "real sentence"),
    ({"use": "This secret setup is guaranteed to work for you every single day."}, "advert"),
    ({"careful": "The article claims 85% of first breaks failed in its sample."}, "aren't on the page: 85"),
    ({"idea": "Waiting for a candle to close back inside the range removes many of these losses. The stop belongs beyond it."}, "copies"),
    ({"title": "Reading order flow at a sweep"}, "already covered"),
])
def test_bad_lessons_are_refused(change, why):
    got, said = teach.check(lesson(**change), PAGE, teach.BUILT_IN)
    assert got is None and why in said


def test_the_second_look_has_the_last_word():
    for v, why in (({**OK, "supported": False, "problem": "it turns the stop around"}, "turns the stop"), ({**OK, "useful": 3}, "too thin"), ({**OK, "new": False}, "nothing new"), ({}, "mistake")):
        got, said = teach.write(Reader(lesson(), v), "t", PAGE, [])
        assert got is None and why in said


def test_the_ai_may_correct_itself_once():
    r = Reader(lesson(careful="It claims 85% here, from its sample only."), lesson(), OK)
    assert teach.write(r, "t", PAGE, [])[0] and "85" in r.asked[1][-1]["content"]


def finder(*rows):
    data.write_json("finder.json", {"log": [{"title": t, "url": u, "result": r} for t, u, r in rows]})


def test_a_round_reads_each_page_once_and_links_the_lab_results(monkeypatch):
    u = "https://a.com/x"
    finder(("London", u, "found: idea"), ("Dead", "https://b.com", "skipped: gone"), ("London", u, "again"))
    web = NS(get=lambda url: PAGE)
    new, note = teach.round_(web, Reader(lesson(), OK))
    assert len(new) == 1 and "kept 1 new lesson" in note and teach.pages() == []
    assert teach.round_(web, Reader())[0] == []                                              # nothing is asked twice
    row = teach.load()["lessons"][0]
    assert row["site"] == "a.com" and not row["hidden"]
    from lab import library
    monkeypatch.setattr(library, "ideas", lambda: [{"id": "web_1", "name": "London fade", "kind": "web", "url": u}])
    data.write_json("results.json", {"tests": [{"recipe": "web_1", "symbol": "XAUUSD", "verdict": "FAIL", "exam": {"avg": -.1, "n": 40}}]})
    assert dd.learn({})["lessons"][0]["tests"] == [{"name": "London fade", "symbol": "XAUUSD", "verdict": "FAIL", "avg": -.1, "n": 40}]


def test_a_thrown_away_lesson_teaches_the_next_round():
    teach.add({**teach.check(lesson(), PAGE, [])[0]}, "p", "https://a.com/x")
    id_ = teach.load()["lessons"][0]["id"]
    dd.learn_mark(id_, dd.LessonBody(hidden=True), {})
    assert teach.load()["lessons"][0]["hidden"]
    r = Reader({"useful": False, "why": "no"})
    teach.write(r, "t", PAGE, teach.load()["lessons"])
    assert "threw these away" in r.asked[0][0]["content"] and "first London break" in r.asked[0][0]["content"]
    with pytest.raises(dd.HTTPException):
        dd.learn_mark("nope", dd.LessonBody(hidden=True), {})


def test_no_ai_changes_nothing_and_no_answer_is_not_a_refusal(monkeypatch):
    finder(("London", "https://a.com/x", "found"))

    class Off:
        def ask(self, talk):
            raise ai.NoAI("No AI service answered")
    assert teach.round_(NS(get=lambda u: PAGE), Off()) == ([], "No AI service answered") and len(teach.pages()) == 1
    monkeypatch.setattr(ai, "services", lambda: [])
    assert "No AI key" in teach.round_()[1]


# ------------------------------------------------------------------ candles

def frame(n=6000, seed=2):
    t = pd.date_range("2026-01-04 23:00", periods=int(n * 1.6), freq="15min", tz="UTC")
    ny = t.tz_convert("America/New_York")
    t = t[~((ny.dayofweek == 5) | ((ny.dayofweek == 4) & (ny.hour >= 17)) | ((ny.dayofweek == 6) & (ny.hour < 17)) | (ny.hour == 17))][:n]
    rng = np.random.default_rng(seed)
    c = 3000 + np.cumsum(rng.normal(0, 2, len(t)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"time": t, "open": o, "high": np.maximum(o, c) + rng.random(len(t)), "low": np.minimum(o, c) - rng.random(len(t)), "close": c, "spread": .3})


def test_practice_agrees_with_the_rules_and_its_results(monkeypatch):
    import random
    B = data.Bars("XAUUSD", frame())
    monkeypatch.setitem(practice._bars, "XAUUSD", B)
    rng, kinds = random.Random(1), set()
    for _ in range(40):
        q = practice.question("XAUUSD", 4, rng)
        json.dumps(q)
        kinds.add(q["answer"])
        c2 = [x for x in q["before"] if x[0] >= q["sweep_from"]]
        up, dn = max(x[2] for x in c2) > q["high"], min(x[3] for x in c2) < q["low"]
        if q["answer"]:
            assert up != dn and q["low"] < c2[-1][4] < q["high"] and (q["answer"] == "SELL") == up
            p = q["plan"][q["answer"]]
            assert p["end"] in ("target", "stop", "time") and (p["end"] != "stop" or p["r"] < -.99) and (p["end"] != "target" or p["r"] > 0)
        assert len(q["after"]) == practice.AFTER and q["after"][0][1] == q["entry"]
    assert kinds == {"BUY", "SELL", None}


def test_levels_and_lean_only_use_the_past():
    df = frame()
    far = smc.reach(data.Bars("XAUUSD", df))
    full = data.Bars("XAUUSD", df)
    H = smc.hours(full)
    lean = smc.lean_of(*smc.votes(full, H))
    for i in (700, 900, 1000):
        cut = data.Bars("XAUUSD", df.iloc[:int(H["e"][i])].reset_index(drop=True))
        h = smc.hours(cut)
        assert smc.lean_of(*smc.votes(cut, h))[-1] == lean[i]
        for x in smc.levels(cut, h, far):
            if x["swept"] is None:
                assert 0 <= x["chance"] <= 100
                assert (cut.h[-1] <= x["price"]) if x["side"] == "above" else (cut.l[-1] >= x["price"])
    v = smc.view(full, far, smc.score(full))
    json.dumps(v)
    assert len(v["lean"]["reasons"]) == 3 and 35 < v["lean"]["record"]["right"] < 65             # random prices: a coin flip


def test_votes_that_disagree_make_no_lean():
    a = lambda *x: smc.lean_of(*(np.array([v]) for v in x))[0]                                      # noqa: E731
    assert a(1, 1, 0) == 1 and a(-1, -1, -1) == -1 and a(1, 1, -1) == 0 and a(1, 0, 0) == 0


def test_the_chart_answer(monkeypatch):
    import mt5_executor
    now = pd.Timestamp.now(tz="UTC").floor("15min")
    df = frame(700)
    shift = now - df["time"].iloc[-1]
    rates = np.zeros(500, dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8")])
    server = (now.tz_convert("America/New_York").tz_localize(None) + pd.Timedelta(hours=7) - pd.Timestamp(0)) // pd.Timedelta(seconds=1)
    rates["time"] = server - 900 * np.arange(500)[::-1]
    for k in ("open", "high", "low", "close"):
        rates[k] = df[k].to_numpy()[-500:]
    pos = [NS(magic=0, symbol="XAUUSD", type=0, volume=.1, price_open=3000., sl=0., tp=0., profit=5., swap=0.), NS(magic=7, symbol="XAUUSD")]
    mt5 = NS(TIMEFRAME_M15=15, TIMEFRAME_D1=99, POSITION_TYPE_BUY=0, account_info=lambda: NS(login=1), copy_rates_from_pos=lambda *a: rates, positions_get=lambda: pos)
    monkeypatch.setattr(mt5_executor, "ensure_connected", lambda: mt5)
    monkeypatch.setattr(mt5_executor, "broker_symbol", lambda s: s)
    monkeypatch.setattr(data, "from_mt5", lambda *a, **k: df.assign(time=df["time"] + shift))
    dd._measured.clear()
    data_dir = data.LAB / "data"
    data_dir.mkdir()
    frame().to_csv(data_dir / "XAUUSD_15min.csv", index=False)
    monkeypatch.setattr(dd, "load_trades", lambda u, d: (_ for _ in ()).throw(RuntimeError("no database")))
    out = json.loads(json.dumps(dd.chart("XAUUSD", "15", {"id": 1})))
    assert len(out["candles"]) == 500 and abs(out["candles"][-1][0] - now.timestamp()) < 1 and out["open"][0]["stop"] is None and len(out["open"]) == 1
    assert out["smc"]["levels"] and out["setups"] and out["flow"] is None
    assert {s["end"] for s in out["setups"]} <= {"target", "stop", "time", "open"}


def test_a_clock_time_needs_its_zone():
    from lab import teach
    assert teach.loose_time(["At 07:00 place a buy stop"]) == "07:00"
    assert teach.loose_time(["Wait until 8 am"]) == "8 am"
    assert teach.loose_time(["At 07:00 London time the range ends", "A 2:1 target", "Risk 1.5R"]) is None
