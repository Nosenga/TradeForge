"""What TradeForge learns from the journal and the replays. No MT5, no database, no Telegram."""
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import learned

TZ, T0 = ZoneInfo("Africa/Johannesburg"), datetime(2026, 6, 1, 6, 0)


def t(r, i=0, **kw):
    at = kw.pop("at", T0 + timedelta(days=i))
    return {"source": "mt5", "group": "a", "symbol": "XAUUSD", "side": "BUY", "opened": at, "closed": at + timedelta(minutes=30), "r": r, "setup": None, "flow": None,
            "followed_plan": None, "note": None, **kw}


def by_key(trades, **kw):
    return {r["key"]: r for r in learned.view(trades, TZ, 3, **kw)["lessons"]}


@pytest.mark.parametrize("note,keys", [
    ("I chased it, FOMO", {"chased"}), ("Didn't chase this time", set()), ("did not chase, waited for the close", {"waited"}),
    ("closed too early", {"closed-early"}), ("Entered too early", {"entered-early"}), ("I didn’t wait", {"entered-early"}), ("moved my stop", {"moved-stop"}),
    ("Moving Average is a valuable indicator, Target the latest liquidity level", {"moving-average", "key-level"}),
    ("OBs, Overall trend (EMA Crossover / Moving Average confirmation)", {"key-level", "with-trend", "moving-average"}),
    ("it broke the recent HL, which indicated a Change of Character, then I marked the supply zone", {"structure-break", "key-level"}),
    ("#asian-range looked clean", {"asian-range"}), ("chased it #no-chased", set()), ("#chased", {"chased"}), ("", set()), (None, set()),
    ("the market was small, mad day", set()),
])
def test_reading_notes(note, keys):
    assert set(learned.habits(note)) == keys


def test_the_page_offers_the_same_habits():
    page = Path(__file__).parents[3] / "Frontend/src/pages/desk/Learned.tsx"
    if not page.exists():
        pytest.skip("no frontend here")
    text = page.read_text(encoding="utf-8")
    assert all(f"'{k}': '{name}'" in text for k, (name, _) in learned.HABITS.items())


def test_a_clear_loser_is_trusted_and_a_short_run_is_not():
    loser = [t(r, i) for i, r in enumerate([-1, -1, -0.8, 0.5, -1] * 8)]
    assert by_key(loser)["market:XAUUSD"]["status"] == "loses"
    few = by_key(loser[:10])["market:XAUUSD"]
    assert few["status"] == "watching" and "20 more trades" in few["why"]
    assert not by_key(loser[:4])


def test_luck_is_shared_over_all_patterns():
    assert learned.edge(40, 20) > learned.edge(40, 1) > 2.5
    assert learned.edge(20, 1) == pytest.approx(3.579, abs=0.03)      # Student's t, 19 degrees, 0.1% on each side


def test_a_pattern_that_stopped_is_not_trusted():
    old = [t(r, i) for i, r in enumerate([-1, -1, -1, -0.9] * 15 + [0.1, 0.2] * 30)]
    got = by_key(old)["market:XAUUSD"]
    assert got["status"] == "watching" and "part of the time" in got["why"]


def test_replays_count_but_dont_prove_a_winner_alone():
    good = [t(r, i, source="replay") for i, r in enumerate([1, 2, -1, 1.5, 1] * 10)]
    got = by_key(good)["market:XAUUSD"]
    assert got["status"] == "watching" and got["replay"] == 50 and "10 more MT5 trades" in got["why"]
    assert by_key(good + [t(r, 60 + i) for i, r in enumerate([1, 1.5, -1, 2, 1] * 2)])["market:XAUUSD"]["status"] == "works"
    bad = [t(r, i, source="replay") for i, r in enumerate([-1, -1, -1, 0.5, -1] * 10)]
    assert by_key(bad)["market:XAUUSD"]["status"] == "loses"
    got = by_key(bad + [t(0.4, 60 + i) for i in range(5)])["market:XAUUSD"]
    assert got["status"] == "watching" and "opposite" in got["why"]


def test_after_a_loss_and_over_the_maximum():
    rows = []
    for d in range(6):
        day = T0 + timedelta(days=d)
        rows += [t(-1, at=day), t(-1, at=day + timedelta(minutes=50)), t(1, at=day + timedelta(hours=5)), t(-1, at=day + timedelta(hours=8))]
    got = by_key(rows)
    assert got["afterloss"]["trades"] == 6 and got["extra"]["trades"] == 6
    assert got["time:08"]["trades"] == 12                             # 06:00 UTC is 08:00 in South Africa


def test_the_same_days_replayed_twice_count_once():
    trade = {"side": "BUY", "status": "CLOSED", "r": 1.0, "opened": 150, "closed": 160, "setup": None, "followed_plan": None, "note": ""}
    s = {"id": "1", "symbol": "XAUUSD", "made": "2027-01-01", "start": 100, "at": 200, "trades": [trade, {**trade, "status": "OPEN", "r": None}]}
    utc = lambda x: datetime.fromtimestamp(x, timezone.utc).replace(tzinfo=None)                   # noqa: E731
    rows, skipped = learned.from_replay([{**s, "id": "2", "made": "2027-01-02"}, s, {**s, "id": "3", "made": "2027-01-03", "symbol": "BTCUSD"}], utc)
    assert [r["group"] for r in rows] == ["1", "3"] and skipped == 1


def test_only_facts_reach_the_lot_size():
    rows = [t(r, i, setup="Candle Range", note="chased") for i, r in enumerate([-1, -1, -0.8, 0.5, -1] * 8)]
    v = learned.view(rows, TZ, 3)
    assert {"setup:Candle Range", "habit:chased"} <= {r["key"] for r in v["lessons"] if r["status"] == "loses"}
    loses, works = learned.before_trade(v, "XAUUSD", "BUY", 8, False)
    assert {r["key"] for r in loses} == {"market:XAUUSD", "side:XAUUSD:BUY", "time:08"} and not works
    assert learned.before_trade(v, "BTCUSD", "BUY", 12, True) == ([], [])
    assert "You lose on these" in learned.for_setup(v, "XAUUSD", "BUY", 8, "Candle Range")
    assert learned.for_setup(v, "BTCUSD", "SELL", 12, "Candle Range").startswith("You lose")      # the setup itself loses, on any market
    assert "Too early" in learned.for_setup(learned.view(rows[:6], TZ, 3), "XAUUSD", "BUY", 8, "Candle Range")


def random_trader(rng, trades=200, mean=0.0):
    out = []
    for i in range(trades):
        at = T0 + timedelta(days=i // 3, hours=rng.choice((0, 4, 8, 12)), minutes=rng.randrange(60))
        out.append(t((2 if rng.random() < 1 / 3 else -1) + mean, at=at, symbol=rng.choice(("XAUUSD", "BTCUSD", "USA100")), side=rng.choice(("BUY", "SELL")),
                     setup=rng.choice(("Candle Range", "Order flow", None))))
    return out


def ever_trusted(rows, step=5):
    return any(r["status"] != "watching" for n in range(learned.MIN, len(rows) + 1, step) for r in learned.view(rows[:n], TZ, 9)["lessons"])


def test_a_coin_flipper_rarely_teaches_it_anything():
    """200 trades with no pattern at all, looked at again and again. False lessons must stay rare."""
    rng = random.Random(7)
    assert sum(ever_trusted(random_trader(rng), 10) for _ in range(60)) <= 9


# ------------------------------------------------------------------ on the Day Desk

LOSER = [t(r, i) for i, r in enumerate([-1, -1, -0.8, 0.5, -1] * 8)]


def test_the_lot_is_halved_only_for_a_trusted_loser(monkeypatch):
    from types import SimpleNamespace as NS

    import day_desk as dd
    import mt5_executor
    info = NS(visible=True, digits=2, volume_min=0.01, volume_step=0.01, volume_max=50)
    day = {"balance": 15000, "risk": 150, "taken": 0, "left_to_goal": None, "left_to_limit": 300, "challenge": None}
    settings = dict(dd.DEFAULTS)
    monkeypatch.setattr(mt5_executor, "broker_symbol", lambda s: s)
    monkeypatch.setattr(dd, "snapshot", lambda u: (None, None, NS(symbol_info=lambda s: info, symbol_info_tick=lambda s: NS(ask=100.0, bid=100.0)), {"currency": "ZAR"}, day))
    monkeypatch.setattr(dd, "loss_per_lot", lambda *a: (1000.0, None))
    monkeypatch.setattr(dd, "get_settings", lambda u: (settings, ""))
    monkeypatch.setattr(dd, "learned_view", lambda u: learned.view(LOSER, TZ, 3))
    ask = lambda symbol: dd.lot(dd.LotIn(symbol=symbol, side="BUY", stop=90.0), {"id": 1})           # noqa: E731
    assert ask("BTCUSD")["lots"] == 0.15 and not ask("BTCUSD")["learned"]["halved"]
    gold = ask("XAUUSD")
    assert gold["lots"] == 0.07 and gold["learned"]["halved"] and "Gold" in gold["learned"]["loses"][0]
    settings["learn_acts"] = False
    assert ask("XAUUSD")["lots"] == 0.15 and ask("XAUUSD")["learned"]["loses"]
    monkeypatch.setattr(dd, "learned_view", lambda u: 1 / 0)                                          # a fault here must never stop the lot size
    assert ask("XAUUSD")["lots"] == 0.15


def test_journal_and_replays_together(monkeypatch):
    import day_desk as dd
    import replay
    row = {"id": 1, "account": 5, "position_id": 1, "symbol": "#BTCUSD", "side": "BUY", "lots": 0.1, "entry": 1.0, "exit": 2.0, "stop": 0.5, "opened": T0, "closed": T0 + timedelta(hours=1),
           "profit": 50.0, "risk": 100.0, "currency": "ZAR", "setup": None, "flow": None, "followed_plan": None, "note": None}
    reads = []
    monkeypatch.setattr(dd, "load_trades", lambda u, days: reads.append(days) or [row, {**row, "id": 2, "closed": None}, {**row, "id": 3, "risk": None, "opened": T0 + timedelta(hours=2)}])
    monkeypatch.setattr(dd, "get_settings", lambda u: (dict(dd.DEFAULTS), ""))
    practice = {"side": "BUY", "status": "CLOSED", "r": 1.0, "opened": 150, "closed": 160, "setup": None, "followed_plan": None, "note": "waited"}
    monkeypatch.setattr(replay, "sessions", lambda: [{"id": "1", "symbol": "XAUUSD", "made": "x", "start": 100, "at": 200, "trades": [practice]}])
    v = dd.learned_view(1)
    dd.learned_view(1)
    assert reads == [dd.LEARN_DAYS]                                                                   # read once, then remembered
    assert v["counted"]["replay"] == 1 and v["no_stop"] == 1


def test_a_lesson_is_sent_once(monkeypatch, tmp_path):
    import day_desk as dd
    import notifier
    from lab import data
    out = []
    monkeypatch.setattr(data, "LAB", tmp_path)
    monkeypatch.setattr(notifier, "deliver", lambda text, *a: out.append(text))
    v, now = learned.view(LOSER, TZ, 3), datetime.now(timezone.utc)
    dd.lesson_alerts(None, now)
    dd.lesson_alerts(v, now)
    n = len(out)
    dd.lesson_alerts(v, now)
    assert n == len(out) == 3 and "learned something about you" in out[0]
    setup = {"hours": 4, "price": 1, "setup": {"side": "BUY", "entry": 100., "sl": 98., "mid": 103., "target": 106., "at": 0}}
    text = dd.range_alert("XAUUSD", setup, own=learned.for_setup(v, "XAUUSD", "BUY", 8, "Candle Range"))
    assert "📓 You lose on these" in text and "📓" not in dd.range_alert("XAUUSD", setup)
