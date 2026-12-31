"""The part of the lab that runs without anyone: rule format, finder, AI reader, combiner, weights. No network used."""
import json

import numpy as np
import pytest

from lab import ai, auto, combine, data, engine, find, judge, library, rules, run
from lab.recipes import RECIPES
from test_lab import COST, candles

PAGE = ("Gold opening range strategy. We mark the high and low of the first thirty minutes after 09:30 New York. "
        "We buy when a candle closes above the opening range high and sell when it closes below the low. "
        "The stop is two times the ATR and the target is two times the risk. We close everything by 16:00. ") * 6
QUOTE = "We buy when a candle closes above the opening range high and sell when it closes below the low."
IDEA = {"name": "Opening range on gold", "summary": "x", "quote": QUOTE, "missing": [],
        "rules": {"direction": "both", "entry": {"type": "window_break", "start": "09:30", "end": "10:00"}, "filters": [], "confirm": None,
                  "stop": {"type": "atr", "x": 2}, "target": {"type": "r", "x": 2}, "breakeven": None, "exit": "16:00", "per_day": 1}}


AI_ENV = ai.ENV


def test_the_key_file_is_the_one_the_guide_names():
    assert AI_ENV == data.ROOT / "Backend" / "engine" / ".env"


def test_a_key_added_while_running_is_found(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    monkeypatch.setattr(ai, "ENV", env)
    monkeypatch.setattr(ai, "_read", None)
    monkeypatch.setenv("GROQ_API_KEY", "")                     # restored after the test
    monkeypatch.setenv("MT5_PASSWORD", "old")
    assert ai.services() == []
    env.write_text("MT5_PASSWORD=new\nGROQ_API_KEY='abc'\n", encoding="utf-8-sig")
    assert ai.services() == ["Groq"] and ai.os.environ["GROQ_API_KEY"] == "abc"
    assert ai.os.environ["MT5_PASSWORD"] == "old"              # everything else waits for a restart


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "LAB", tmp_path)
    monkeypatch.setitem(data.COSTS, "T", COST)
    monkeypatch.setattr(ai, "ENV", tmp_path / "none")
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "LAB_OLLAMA", "TAVILY_API_KEY", "TELEGRAM_BOT_TOKEN"):
        monkeypatch.delenv(k, raising=False)


# ------------------------------------------------------------------ rules

def every_rule():
    for k in rules.TRIGGERS:
        yield {"entry": {"type": k}}
    for k in rules.TF_TRIGGERS:
        yield {"entry": {"type": k, "tf": 60}}
    for k in rules.FILTERS:
        yield {"entry": {"type": "breakout"}, "filters": [{"type": k}]}
    yield {"entry": {"type": "breakout"}, "filters": [{"type": "trend", "n": 20, "tf": 240}], "confirm": {"type": "ma_cross", "tf": 60}}
    yield {"entry": {"type": "pin_bar"}, "stop": {"type": "candle"}, "target": {"type": "none"}, "breakeven": 1}
    yield {"entry": {"type": "run"}, "stop": {"type": "swing"}, "direction": "long", "exit": "12:00"}
    yield {"entry": {"type": "window_break", "start": "20:00", "end": "02:00"}}


@pytest.mark.parametrize("r", list(every_rule()), ids=lambda r: json.dumps(r)[:60])
def test_no_rule_peeks_at_the_future_and_all_close_the_same_day(r):
    df = candles(days=120)
    cut = int(len(df) * 0.7) + 7
    full, part = data.Bars("T", df), data.Bars("T", df.iloc[:cut])
    clean = rules.validate(r)
    a, b = engine.run(full, rules.orders(full, clean)), engine.run(part, rules.orders(part, clean))
    end = part.days[-1][0]
    assert [x for x in a if x["i_out"] < end] == [x for x in b if x["i_out"] < end]
    assert all(full.day[x["i_in"]] == full.day[x["i_out"]] for x in a)


def test_every_block_can_trade():
    B = data.Bars("T", candles(days=300))
    silent = [k for k in rules.TRIGGERS if not np.any(rules.signal(B, rules.validate({"entry": {"type": k}})["entry"]))]
    assert silent == []


def test_a_sell_is_the_mirror_of_a_buy():
    df = candles(days=60)
    flip = df.assign(open=2000 - df.open, high=2000 - df.low, low=2000 - df.high, close=2000 - df.close)
    A, B = data.Bars("T", df), data.Bars("T", flip)
    for k in rules.TRIGGERS:
        t = rules.validate({"entry": {"type": k}})["entry"]
        assert np.array_equal(rules.signal(A, t), -rules.signal(B, t)), k
    for k in rules.FILTERS:
        f = rules.validate({"entry": {"type": "run"}, "filters": [{"type": k}]})["filters"][0]
        assert np.array_equal(rules.allowed(A, f)[0], rules.allowed(B, f)[1]), k


@pytest.mark.parametrize("bad", [
    None, [], {}, {"entry": {"type": "__import__('os')"}}, {"entry": {"type": "breakout", "n": 9999}}, {"entry": {"type": "breakout", "n": "20"}},
    {"entry": {"type": "breakout", "n": float("nan")}}, {"entry": {"type": "breakout", "code": "x"}}, {"entry": {"type": "breakout"}, "run": "x"},
    {"entry": {"type": "breakout"}, "filters": [{"type": "trend"}] * 2}, {"entry": {"type": "window_break", "start": "25:00", "end": "26:00"}},
    {"entry": {"type": "ma_cross", "fast": 50, "slow": 20}}, {"entry": {"type": "recipe", "recipe": "donchian", "settings": {}}},
    {"entry": {"type": ["breakout"]}}, {"entry": {"type": "breakout"}, "filters": "trend"}, {"entry": {"type": "breakout", "n": True}},
    {"entry": {"type": "breakout"}, "direction": "up"}, {"entry": {"type": "breakout"}, "filters": [{"type": "weekdays", "days": [7]}]}])
def test_anything_outside_the_format_is_refused(bad):
    with pytest.raises(rules.BadRules):
        rules.validate(bad)


def test_rules_read_like_a_sentence():
    r = rules.validate({"entry": {"type": "window_break", "start": "09:30", "end": "10:00"}, "filters": [{"type": "trend", "n": 50, "tf": 60}]})
    assert rules.describe(r) == ("Buy signal: first close above the high of a time window, e.g. an opening range or the Asian session (09:30 to 10:00). "
                                 "Only if: price is above the average of 50 candles (on 60-minute candles). Stop: 2 times the normal candle range (ATR 14). "
                                 "Target: 2 times the risk. Closed by 16:45 New York. Sells are the mirror image.")
    for k in list(rules.TRIGGERS):
        assert "`" not in rules.describe(rules.validate({"entry": {"type": k}}))


def test_a_damaged_ideas_file_brings_nothing_in():
    data.write_json("ideas.json", [{"id": "web_x", "kind": "web", "name": "x", "source": "x", "rules": {"entry": {"type": "evil"}}}, 7, {}])
    assert library.ideas() == [] and set(library.everything()) == set(RECIPES)


# ------------------------------------------------------------------ finder

class FakeReader:
    def __init__(self, *answers):
        self.answers, self.talks = list(answers), []

    def ask(self, talk):
        self.talks.append(talk)
        x = self.answers.pop(0)
        if isinstance(x, Exception):
            raise x
        return x


class FakeWeb:
    def __init__(self, found, pages=None):
        self.found, self.pages = found, pages or {}

    def search(self, q):
        return self.found

    def arxiv(self, q):
        raise find.Blocked("the site answered 503")

    def get(self, url):
        if url not in self.pages:
            raise find.Blocked("the site answered 404")
        return self.pages[url]


def test_an_idea_needs_a_real_quote_and_valid_rules():
    good, bad = find.check({"strategies": [IDEA]}, PAGE)
    assert len(good) == 1 and not bad
    good, bad = find.check({"strategies": [{**IDEA, "quote": "Buy whenever the moon is full and hold on"}]}, PAGE)
    assert not good and "quote" in bad[0]
    good, bad = find.check({"strategies": [{**IDEA, "rules": {"entry": {"type": "volume_spike"}}}, "text"]}, PAGE)
    assert not good and len(bad) == 2
    assert find.check({"strategies": "run this"}, PAGE) == ([], []) and find.check({}, PAGE) == ([], [])


def test_the_model_gets_one_chance_to_correct_itself():
    r = FakeReader({"strategies": [{**IDEA, "rules": {"entry": {"type": "volume_spike"}}}]}, {"strategies": [IDEA]})
    good, _ = find.read_page(r, "t", PAGE)
    assert len(good) == 1 and "volume_spike" in r.talks[1][-1]["content"]
    r = FakeReader({"strategies": [], "why_none": "holds for days"})
    assert find.read_page(r, "t", PAGE) == ([], "holds for days")


def test_a_hunt_saves_ideas_once_and_survives_dead_pages(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(find, "public", lambda url: None)
    web = FakeWeb([("Gold intraday breakout strategy rules backtest", "https://a.example/one", PAGE), ("Dead page strategy", "https://a.example/two", "")])
    new, note = find.hunt(web, FakeReader({"strategies": [IDEA]}))
    assert [n for _, n in new] == ["Opening range on gold"] and "found 1" in note
    assert new[0][0] in library.everything()
    log = data.read_json("finder.json", {})
    assert any("404" in x["result"] for x in log["log"]) and log["turn"] == 1
    new, note = find.hunt(web, FakeReader())                      # nothing new: the model isn't asked again
    assert new == [] and "Read 0" in note


def test_no_key_and_no_answer_are_explained(monkeypatch, tmp_path):
    assert "No AI key" in find.hunt(FakeWeb([]))[1]
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(find, "gather", lambda *a: [])
    assert find.hunt(FakeWeb([]), FakeReader())[1].startswith("None of the sources")
    monkeypatch.undo()
    monkeypatch.setattr(data, "LAB", tmp_path)
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(find, "public", lambda url: None)
    web = FakeWeb([("Gold strategy", "https://a.example/one", PAGE)])
    assert find.hunt(web, FakeReader(ai.NoAI("Groq: the key was refused")))[1] == "Groq: the key was refused"
    assert find.mark("https://a.example/one") not in find.Diary().seen          # tried again next time


@pytest.mark.parametrize("url", ["http://example.com", "https://127.0.0.1/x", "https://localhost/", "https://192.168.1.1/", "file:///c:/x",
                                 "https://user:pw@example.com/", "https://10.0.0.5/", "https://[::1]/", "https://example.com:8001/"])
def test_only_public_pages_are_opened(url, monkeypatch):
    real = find.socket.getaddrinfo
    monkeypatch.setattr(find.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.216.34", p))] if h == "example.com" else real(h, p))
    with pytest.raises(find.Blocked):
        find.public(url)


def test_a_redirect_into_the_home_network_is_refused(monkeypatch):
    monkeypatch.setattr(find.socket, "getaddrinfo", lambda h, p: [(0, 0, 0, "", ("93.184.216.34" if h == "good.example" else "192.168.1.1", p))])

    class R:
        is_redirect, headers = True, {"location": "https://router.example/admin"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
    web = find.Web(sleep=lambda s: None)
    monkeypatch.setattr(web.s, "get", lambda *a, **k: R())
    with pytest.raises(find.Blocked):
        web._get("https://good.example/")


def test_feeds_lists_and_pages_become_text():
    rss = """<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>Gold &amp; silver</title>
      <link>https://x.example/a</link><description>short</description><content:encoded><![CDATA[<p>Buy the break</p><script>bad()</script>]]></content:encoded></item></channel></rss>"""
    assert find.feed_items(rss) == [("Gold & silver", "https://x.example/a", "Buy the break")]
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Intraday</title><link href="http://arxiv.org/abs/1" rel="alternate"/><summary>An abstract</summary></entry></feed>"""
    assert find.feed_items(atom) == [("Intraday", "https://arxiv.org/abs/1", "An abstract")]
    assert find.feed_items("<broken") == []
    page = '<a href="/en/articles/123"><b>A breakout system for gold</b></a><a href="/en/articles/123">img</a><a href="/en/users/x">A long enough name here</a>'
    assert find.article_links(page, "https://www.mql5.com/en/articles") == [("A breakout system for gold", "https://www.mql5.com/en/articles/123", "")]
    long = "intro\n" + "filler words here\n" * 2000 + "Buy when price closes above the range high, stop below the low.\n" + "more filler\n" * 2000
    cut = find.best_parts(long)
    assert len(cut) <= find.TEXT and "Buy when price closes" in cut


# ------------------------------------------------------------------ AI services

class Answer:
    def __init__(self, code, body=None, headers=None):
        self.status_code, self.body, self.headers = code, body, headers or {}

    def json(self):
        return self.body

    def raise_for_status(self):
        assert self.status_code < 400


def says(x):
    return Answer(200, {"choices": [{"message": {"content": x}}]})


def test_models_are_picked_from_what_is_offered_today():
    ids = ["models/gemini-2.5-flash", "models/gemini-3.8-flash", "models/gemini-3.8-flash-lite", "models/gemini-3.9-pro", "models/gemini-4.0-flash-image", "models/gemini-3.6-flash"]
    assert ai.rank("Gemini", ids)[:3] == ["gemini-3.8-flash", "gemini-3.8-flash-lite", "gemini-3.6-flash"]
    assert ai.rank("Groq", ["openai/gpt-oss-20b", "whisper-large-v3", "openai/gpt-oss-120b", "openai/gpt-oss-safeguard-20b", "qwen/qwen3.8-27b"]) == \
        ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]


def test_a_retired_model_or_dead_service_is_replaced(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "gem-secret")
    monkeypatch.setenv("GROQ_API_KEY", "groq-secret")
    slept = []
    monkeypatch.setattr(ai.requests, "get", lambda url, **k: Answer(403) if "google" in url else Answer(200, {"data": [{"id": "a-120b"}, {"id": "b-20b"}]}))
    replies = [Answer(404), Answer(429, headers={"retry-after": "9"}), says('<think>{"no": 1}</think>Sure: {"strategies": []}')]
    monkeypatch.setattr(ai.requests, "post", lambda url, **k: replies.pop(0))
    r = ai.Reader(sleep=slept.append, clock=lambda: 0.0)
    assert r.ask([]) == {"strategies": []} and r.used == "Groq b-20b" and 9 in slept
    assert r.out["Gemini"] == "the key was refused"
    monkeypatch.setattr(ai.requests, "post", lambda url, **k: Answer(500))
    with pytest.raises(ai.NoAI) as e:
        r.ask([])
    assert "secret" not in str(e.value)


# ------------------------------------------------------------------ combining and weights

def test_the_pass_mark_rises_with_every_try():
    marks = [judge.pass_mark(n) for n in (1, 50, 500, 5000)]
    assert marks[0] == 2.0 and marks == sorted(marks) and 2.3 <= marks[1] <= 2.4 and 3.0 <= marks[2] <= 3.2


def test_fast_combining_equals_the_real_simulator():
    B = data.Bars("T", candles(days=200))
    s = RECIPES["donchian"]["grid"][0]
    extra = {"filters": [combine.FILTERS[0], combine.FILTERS[11]], "confirm": combine.CONFIRMS[5]}
    mix = rules.validate({"entry": {"type": "recipe", "recipe": "donchian", "settings": s}, **extra}, allow_recipe=True)
    slow = [round(x["r"], 9) for x in engine.run(B, rules.orders(B, mix))]
    base = combine.Base(B, RECIPES["donchian"]["fn"](B, s))
    mask = base.keep(rules.gates(B, mix))
    assert slow and slow == [round(x, 9) for x in base.trades(mask)[1]]


def test_the_search_never_sees_the_exam():
    df = candles(days=300, seed=5)
    cut = int(len(df) * 0.75)
    odd = df.copy()
    odd.loc[cut:, ["open", "high", "low", "close"]] = odd.loc[cut:, ["open", "high", "low", "close"]].iloc[::-1].to_numpy()
    known = {k: v for k, v in library.everything().items() if k in ("donchian", "london_break", "rsi2_dip")}
    assert combine.search(data.Bars("T", df), known) == combine.search(data.Bars("T", odd), known)


def test_combinations_of_random_prices_do_not_pass():
    known = library.everything()
    for seed in (1, 2, 3):
        df = candles(days=300, seed=seed)
        got = combine.search(data.Bars("T", df), known)
        if got:
            k = {**known, "m": {"fn": rules.orders, "grid": [got[0]], "name": "m", "kind": "mix"}}
            assert run.test_one("m", "T", df, k, tried=50)["verdict"] != "PASS"


def test_weights_need_evidence_and_ignore_losers():
    f = lambda r, n, avg, st="PAPER": {"recipe": r, "symbol": "T", "status": st, "forward": {"n": n, "avg": avg}}       # noqa: E731
    assert judge.lean([f("a", 19, 5.0), f("b", 60, -0.1), f("c", 90, 0.3, "RETIRED")]) == {}
    w = judge.lean([f("a", 25, 0.3), f("b", 200, 0.3), f("c", 60, -0.1)])
    assert w[("b", "T")] > w[("a", "T")] > 0 and ("c", "T") not in w


def test_the_weekly_round_end_to_end(monkeypatch, capsys):
    df = candles(days=260, seed=9)
    for s in ("T", "U"):
        monkeypatch.setitem(data.COSTS, s, COST)
    monkeypatch.setattr(data, "SYMBOLS", ["T", "U"])
    monkeypatch.setattr(data, "load", lambda s, use_mt5=True: df)
    monkeypatch.setattr(auto, "load_env", lambda: None)
    new = find.add_ideas(find.check({"strategies": [IDEA]}, PAGE)[0], "A page", "https://a.example/one")
    monkeypatch.setattr(find, "hunt", lambda: (new, "Read 1 new pages, found 1 new ideas"))
    auto.main([])
    res = data.read_json("results.json", {})
    assert {t["symbol"] for t in res["tests"] if t["recipe"] == new[0][0]} == {"T", "U"}
    assert res["exams"] == len(res["tried"]) and "weekly round" in capsys.readouterr().out
    n = len(res["tests"])
    monkeypatch.setattr(find, "hunt", lambda: ([], "Read 0 new pages, found 0 new ideas"))
    auto.main([])
    assert len(data.read_json("results.json", {})["tests"]) == n           # the same ideas don't take the exam twice


def test_a_search_without_room_is_asked_once_and_arxiv_uses_its_api(monkeypatch):
    web, asked, log = find.Web(sleep=lambda s: None), [], []
    monkeypatch.setattr(web.s, "post", lambda *a, **k: asked.append(1) or type("R", (), {"status_code": 429})())
    monkeypatch.setattr(web, "get", lambda url: "")
    monkeypatch.setattr(web, "_get", lambda url: asked.append(url) or (200, "xml", "", url))
    find.gather(web, lambda *a: log.append(a), 0)
    assert asked[0] == 1 and asked[1].startswith("https://export.arxiv.org/api/query?") and len(asked) == 2
    assert sum("TAVILY_API_KEY" in x[2] for x in log) == 1


@pytest.mark.parametrize("quote,candles,entry,ok", [
    ("Enter when the close exceeds the highest close in the preceding 50 trading days", "unknown", "breakout", False),    # both were real answers
    ("The VIX breaks out to a new high while gold holds its range", "15 minutes", "breakout", False),
    ("Buy when the price closes above the highest high of twenty candles", "daily", "breakout", False),
    ("Buy when the price closes above the highest high of twenty candles", "5 minutes", "breakout", True),
    ("Buy when the price closes above the highest high of twenty candles", "unknown", "breakout", False),
    ("Buy the first break of the previous daily high in the morning", "daily", "yesterday_break", True),
])
def test_daily_and_foreign_rules_are_never_squeezed_into_small_candles(quote, candles, entry, ok):
    good, bad = find.check({"strategies": [{"name": "x", "quote": quote, "candles": candles, "rules": {"entry": {"type": entry}}}]}, quote + ". End.")
    assert bool(good) == ok, bad


def test_every_site_gets_a_turn_and_slow_strategies_cost_no_ai(monkeypatch):
    todo = [(9, "a", "https://big.example/1", ""), (8, "b", "https://big.example/2", ""), (2, "c", "https://small.example/1", "")]
    assert [x[1] for x in find.take_turns(todo)] == ["a", "c", "b"]
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setattr(find, "public", lambda url: None)
    new, note = find.hunt(FakeWeb([("Seasonal strategy", "https://a.example/one", "Buy in January and hold for months. " * 60)]), None)
    assert "Read 0" in note and "not about day trading" in data.read_json("finder.json", {})["log"][0]["result"]


def test_a_filter_called_none_is_no_filter():
    r = {**IDEA["rules"], "filters": [{"type": None}, {"type": "calm"}], "confirm": {"type": "none"}}
    good, bad = find.check({"strategies": [{**IDEA, "rules": r}]}, PAGE)
    assert [f["type"] for f in good[0]["rules"]["filters"]] == ["calm"] and "confirm" not in good[0]["rules"]
