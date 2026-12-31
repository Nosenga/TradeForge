"""ALPHA prompt 10: a new Fed statement gets one call, an old one is written down as missed, practice stays apart."""

import json
from pathlib import Path

import pandas as pd
import pytest

from alpha import ai_calls, alerts, bot, fed, fed_check, signals
from alpha import settings as cfg

GOOD = '{"action": "cash", "days": 5, "reason": "The Fed sounds worried."}'
PAGE = '<title>Federal Reserve issues FOMC statement</title><div id="article"><p>On March 3, 2026 the Committee raised rates by 1/4 percent in {}.</p></div>'


@pytest.fixture
def check(tmp_path, monkeypatch):
    phone, days = [], ["20261028", "20261209", "20270127"]
    pages = {fed.CALENDAR: "".join(f'<a href="/newsevents/pressreleases/monetary{d}a.htm">x</a>' for d in days)}
    pages |= {f"{fed.SITE}/newsevents/pressreleases/monetary{d}a.htm": PAGE.format(d[:4]) for d in days}
    for name in ("REAL", "PRACTICE", "WORK"):
        monkeypatch.setattr(fed_check, name, tmp_path / name)
    (tmp_path / "REAL").mkdir()
    monkeypatch.setattr(fed, "FOLDER", tmp_path / "fed")
    monkeypatch.setattr(fed, "get", pages.__getitem__)
    monkeypatch.setattr(fed_check, "core_now", lambda rules: "XAUUSD")
    monkeypatch.setattr(fed_check, "page", lambda: None)
    monkeypatch.setattr(alerts, "send", lambda text: phone.append(text) or "")
    monkeypatch.setattr(bot, "alert", phone.append)

    def at(time):
        monkeypatch.setattr(fed_check, "clock", lambda: pd.Timestamp(time, tz="America/New_York"))
    at("2026-12-09 17:00")
    return type("Check", (), {"phone": phone, "at": staticmethod(at), "home": tmp_path})


def test_a_new_statement_gets_one_call_that_the_bot_can_follow(check):
    assert fed_check.look() == "ask"
    packet = (check.home / "WORK" / "packet.txt").read_text(encoding="utf-8")
    assert "HOLDS NOW: XAUUSD" in packet and "Reply with only this JSON" in packet
    assert not any(x in packet for x in ("2026", "March", "Committee", "1/4"))
    assert fed_check.save(GOOD) == "saved"
    call = fed_check.saved(check.home / "REAL")[0]
    assert set(call) == {"statement_date", "saved_at", "action", "days", "reason", "model", "pass", "source_url"}
    assert call["action"] == cfg.CASH and call["pass"] == "hidden" and call["saved_at"] == "2026-12-09T17:00:00-05:00"
    days = pd.bdate_range("2026-12-01", "2026-12-10")
    assert signals.live_call([call], days, "2026-12-10") and not signals.live_call([call], days, "2026-12-09")
    assert "cash for 5 trading days" in check.phone[0] and "PRACTICE" not in check.phone[0]
    with pytest.raises(SystemExit, match="never overwritten"):
        fed_check.save(GOOD)
    assert fed_check.look() == "nothing" and len(check.phone) == 1


@pytest.mark.parametrize("time, want", [("2026-12-16 17:00", "ask"), ("2026-12-17 17:00", "missed"), ("2027-01-27 17:00", "ask")])
def test_an_old_statement_counts_as_missed(check, time, want):
    check.at(time)
    assert fed_check.look() == want
    if want == "missed":
        assert "2026-12-09" in check.phone[0] and fed_check.missed()[0]["weekdays_late"] == "6"
        assert fed_check.look() == "nothing" and len(check.phone) == 1 and not fed_check.saved(check.home / "REAL")


def test_practice_stays_apart(check):
    check.at("2026-12-25 04:00")
    assert fed_check.look(practice=True) == "ask"
    with pytest.raises(SystemExit, match="other mode"):
        fed_check.save(GOOD)
    assert fed_check.save(GOOD, practice=True) == "saved" and check.phone[0].startswith("PRACTICE")
    assert not list((check.home / "REAL").iterdir()) and len(fed_check.saved(check.home / "PRACTICE")) == 1


def test_a_bad_reply_is_asked_again_and_then_holds(check):
    fed_check.look()
    assert fed_check.save("I think cash") == "ask again" and not list((check.home / "REAL").iterdir())
    assert fed_check.save("I think cash", again=True) == "saved"
    call = fed_check.saved(check.home / "REAL")[0]
    assert (call["action"], call["days"]) == ("hold", 0) and "Failed call" in call["reason"]


def test_the_page(check):
    now = pd.Timestamp("2026-12-09 17:30", tz="America/New_York")
    assert f"{fed_check.next_session(now):%Y-%m-%d}" == "2026-12-10"
    assert f"{fed_check.next_session(pd.Timestamp('2026-12-11 17:30', tz='America/New_York')):%Y-%m-%d}" == "2026-12-14"
    fed_check.look()
    fed_check.save(GOOD)
    calls = fed_check.saved(check.home / "REAL")
    page = "".join(fed_check.section(calls, [], [], False, now))
    assert "Active for Thursday 10 December</td><td>cash for 5 trading days" in page and "The Fed sounds worried." in page and "Off." in page
    assert "<script>" not in "".join(fed_check.section([{**calls[0], "reason": "<script>"}], [], [], True, now))


def test_both_copies_of_every_skill_are_the_same():
    root = Path(cfg.HOME).parent
    files = lambda d: {str(f.relative_to(root / d)): f.read_bytes() for f in (root / d).rglob("*") if f.is_file()}
    assert files(".claude/skills") == files(".agents/skills") and "Never" in files(".claude/skills")[str(Path("fed-check/SKILL.md"))].decode()
    assert ai_calls.MODEL.encode() in files(".claude/skills")[str(Path("fed-check/SKILL.md"))]
