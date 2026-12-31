"""Practising a funded account: the firm's limits, days and phases, with pretend trades."""
import copy
from datetime import datetime, timedelta, timezone

import pytest

import challenge as ch
import day_desk as dd

T0 = datetime(2027, 1, 4, 6, 0)                                    # Monday, 08:00 in South Africa


def t(profit, day=0, hour=2, closed=True, account=1, opened=None):
    at = T0 + timedelta(days=day, hours=hour)
    return {"account": account, "opened": opened or at - timedelta(minutes=30), "closed": at if closed else None, "profit": profit}


def run(trades, day=0, hour=5, rate=1.0, phase=1, **kw):
    c = {**ch.begin(1, T0, phase), **kw}
    return ch.state(c, trades, rate, T0 + timedelta(days=day, hours=hour))


def test_a_fresh_challenge_has_all_its_room():
    s = run([])
    assert (s["status"], s["balance"], s["target"], s["day"]["room"], s["total"]["room"]) == ("OPEN", 2500, 250, 125, 250)
    assert s["day"]["ends"] == "2027-01-04T22:00:00Z"                 # midnight in South Africa
    assert ch.day_ends(datetime(2027, 7, 5, 6)) == datetime(2027, 7, 5, 21)                    # an hour earlier in summer


def test_only_hand_trades_after_the_start_on_this_account_count():
    s = run([t(-50), t(-900, account=2), t(-900, hour=3, opened=T0 - timedelta(minutes=1))])
    assert s["profit"] == -50 and s["trades"] == 1


def test_money_is_changed_to_dollars():
    assert run([t(-900)], rate=18.0)["profit"] == -50


def test_five_percent_in_a_day_ends_it_open_trades_included():
    assert run([t(-120)])["status"] == "OPEN"
    assert run([t(-125)])["broken"]["rule"] == "day"
    assert run([t(-60), t(-65, hour=3, closed=False)])["broken"] == {"rule": "day", "day": "2027-01-04"}
    assert run([t(-70), t(-70, day=1)], day=1)["status"] == "OPEN"                             # two days
    assert run([t(-60), t(-70, hour=3), t(300, hour=4)])["status"] == "BROKEN"                 # winning it back doesn't help


def test_ten_percent_in_total_ends_it():
    s = run([t(-100), t(-100, day=1), t(-50, day=2)], day=2)
    assert s["broken"]["rule"] == "total"
    s = run([t(200), t(-100, day=1), t(-100, day=2)], day=3)
    assert s["status"] == "OPEN" and s["total"]["room"] == 250                                # the line stays at 2,250


def test_a_day_counts_from_the_higher_of_balance_and_equity():
    c = {"day_open": {"2027-01-05": 2600}}
    assert run([t(-20, day=1)], day=1, **c)["day"]["room"] == 2480 - (2600 - 125)
    assert run([t(-30, day=1)], day=1, **c)["status"] == "BROKEN"


def test_equity_at_the_start_of_a_day_is_remembered():
    c = ch.begin(1, T0)
    midnight = datetime(2027, 1, 4, 22, 0)
    assert ch.note_day_open(c, {"equity": 2560.0}, midnight + timedelta(minutes=1)) and c["day_open"] == {"2027-01-05": 2560.0}
    assert not ch.note_day_open(c, {"equity": 2700.0}, midnight + timedelta(minutes=2))
    assert not ch.note_day_open(ch.begin(1, T0), {"equity": 2560.0}, midnight + timedelta(hours=1))        # too late to know


def test_passing_needs_the_profit_three_good_days_and_nothing_open():
    s = run([t(250)])
    assert s["status"] == "OPEN" and "2 more days" in s["text"]
    wins = [t(100), t(100, day=1), t(50, day=2)]
    assert run(wins, day=2)["status"] == "PASSED"
    assert "Close your open trade" in run(wins + [t(5, day=2, hour=3, closed=False)], day=2)["text"]
    assert run([t(240), t(5, day=1), t(5, day=2)], day=2)["good_days"] == 1                    # 5 dollars isn't 0.5%
    assert run([t(100), t(12.5, day=1), t(12.5, day=2)], day=2, phase=2)["status"] == "PASSED"


def test_the_funded_phase_waits_for_a_payout():
    wins = [t(20), t(20, day=1), t(20, day=2)]
    s = run(wins, day=5, phase=3)
    assert s["status"] == "OPEN" and s["target"] is None and s["payout"] == 48 and "more days" in s["text"]
    assert run(wins, day=14, phase=3)["status"] == "PAYOUT"


def test_warnings_go_out_once():
    c, now = ch.begin(1, T0), T0 + timedelta(hours=5)
    tell = lambda trades: ch.news_to_tell(c, ch.state(c, trades, 1.0, now), now)               # noqa: E731
    assert tell([]) is None and tell([t(-30)]) is None
    key, text = tell([t(-70)])
    assert "Half" in text
    c["told"].append(key)
    assert tell([t(-70)]) is None
    key, text = tell([t(-100)])
    assert "quarter" in text
    c["told"].append(key)
    assert tell([t(-70)]) is None and tell([t(-130)])[1] == "Challenge over"
    assert "$2,370.00" in ch.message("Challenge over", ch.state(c, [t(-130)], 1.0, now))


def test_big_news_blocks_two_minutes_around_it():
    now = datetime(2027, 1, 4, 13, 30, tzinfo=timezone.utc)
    e = lambda m, cur="USD": [{"title": "CPI", "currency": cur, "time": (now + timedelta(minutes=m)).isoformat()}]     # noqa: E731
    assert ch.blocked_by_news(e(2), "XAUUSD", now) == "CPI" and ch.blocked_by_news(e(-2), "XAUUSD", now)
    assert ch.blocked_by_news(e(3), "XAUUSD", now) is None and ch.blocked_by_news(e(0, "JPY"), "XAUUSD", now) is None
    assert ch.blocked_by_news(e(0, "JPY"), "USDJPY", now)


@pytest.fixture
def desk(monkeypatch):
    """The Day Desk with a database in memory, a rand account and trades to choose."""
    box = {"settings": dict(dd.DEFAULTS), "alerted": "", "trades": [], "sent": [], "account": 7}
    monkeypatch.setattr(dd, "get_settings", lambda u: (copy.deepcopy(box["settings"]), box["alerted"]))

    def save(u, settings=None, alerted=None):
        box["settings"] = copy.deepcopy(settings) if settings is not None else box["settings"]
        box["alerted"] = alerted if alerted is not None else box["alerted"]
    monkeypatch.setattr(dd, "save_settings", save)
    monkeypatch.setattr(dd, "sync", lambda u, days: (None, {"login": box["account"], "currency": "ZAR", "balance": 1_800_000.0}, box["trades"]))
    monkeypatch.setattr(dd, "rate_to", lambda mt5, a, b: {"USD": 18.0, "ZAR": 1.0}[a])
    monkeypatch.setattr(dd, "deliver", lambda book, title, text, **k: box["sent"].append(title))
    monkeypatch.setattr(dd, "setup_alerts", lambda *a: None)
    monkeypatch.setattr(dd, "alert_log", lambda: {})
    return box


def hand(profit, closed=True, minutes=1):
    at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=minutes)
    return {"account": 7, "opened": at, "closed": at if closed else None, "profit": profit, "symbol": "XAUUSD", "side": "BUY", "lots": .01,
            "entry": 1., "exit": 1., "risk": 300.}


ME = {"id": 1}


def test_the_plan_uses_the_challenge_and_not_the_demo_balance(desk):
    assert dd.snapshot(1)[4]["risk"] == 18000
    dd.start_challenge(ME)
    day = dd.snapshot(1)[4]
    assert day["risk"] == 450 and day["limit"] == 900 and day["balance"] == 45000                # 1% and 2% of $2,500, in rand
    with pytest.raises(dd.HTTPException):
        dd.start_challenge(ME)
    dd.put_settings(dd.SettingsIn(goal=100, risk_percent=1, loss_percent=2, max_trades=3), ME)
    assert desk["settings"]["challenge"]                                                       # saving the plan keeps it
    desk["account"] = 8
    assert "runs on account 7" in dd.snapshot(1)[4]["challenge_note"] and dd.snapshot(1)[4]["risk"] == 18000
    desk["account"] = 7
    dd.stop_challenge(ME)
    assert dd.snapshot(1)[4]["challenge"] is None


def test_a_broken_rule_stays_broken_and_is_counted(desk):
    dd.start_challenge(ME)
    desk["trades"] = [hand(-2300, closed=False)]
    dd.monitor_once(1)
    assert any("Challenge over" in x for x in desk["sent"])
    desk["trades"] = [hand(500, closed=False)]                                                 # the price came back: too late
    day = dd.snapshot(1)[4]
    assert day["challenge"]["status"] == "BROKEN" and not day["can_trade"]
    n = len(desk["sent"])
    dd.monitor_once(1)
    assert len([x for x in desk["sent"][n:] if "Challenge" in x]) == 0
    with pytest.raises(dd.HTTPException):
        dd.next_phase(ME)
    dd.start_challenge(ME)
    c = desk["settings"]["challenge"]
    assert c["broken"] is None and [h["result"] for h in c["history"]] == ["Broken"]


def test_the_next_phase_starts_fresh(desk):
    dd.start_challenge(ME)
    c = desk["settings"]["challenge"]
    old = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=4)
    c["started"] = old.isoformat(timespec="seconds")
    desk["trades"] = [{**hand(1600), "opened": old + timedelta(days=d, minutes=1), "closed": old + timedelta(days=d, minutes=2)} for d in range(3)]
    dd.next_phase(ME)
    s = dd.snapshot(1)[4]["challenge"]
    assert s["phase"] == 2 and s["profit"] == 0 and s["history"][0]["result"] == "Passed"
