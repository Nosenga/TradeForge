"""ALPHA prompt 9: what the scheduler decides, the messages to the phone, and the Windows task."""

import types
import xml.etree.ElementTree as ET

import pandas as pd
import pytest

import notifier
from alpha import alerts, bot, broker, schedule, tick
from test_alpha_bot import DAY, home, needs_prices  # noqa: F401

MONDAY = "2026-12-14"


@pytest.mark.parametrize("time, ran, checked, warned, want", [
    (f"{MONDAY} 01:04", None, None, None, "nothing"), (f"{MONDAY} 01:05", "2026-12-11", None, None, "run"),
    (f"{MONDAY} 06:29", None, None, None, "run"), (f"{MONDAY} 03:05", MONDAY, None, None, "nothing"),
    (f"{MONDAY} 06:35", None, None, None, "missed"), (f"{MONDAY} 20:05", None, None, None, "missed"),
    (f"{MONDAY} 07:05", None, None, MONDAY, "nothing"), (f"{MONDAY} 16:35", MONDAY, None, None, "check"),
    (f"{MONDAY} 17:05", MONDAY, MONDAY, None, "nothing"), (f"{MONDAY} 18:05", MONDAY, None, None, "nothing"),
    ("2026-12-12 02:05", None, None, None, "nothing"), ("2026-12-13 23:35", None, None, None, "nothing")])
def test_what_to_do_at_every_time(time, ran, checked, warned, want):
    assert tick.decide(pd.Timestamp(time), ran, checked, warned) == want


@pytest.fixture
def phone(monkeypatch):
    got = []
    monkeypatch.setattr(alerts, "send", lambda text: got.append(text) or "")
    return got


@needs_prices
def test_a_whole_day(home, phone, monkeypatch):  # noqa: F811
    at = lambda clock: monkeypatch.setattr(broker, "server_now", lambda: pd.Timestamp(f"{DAY} {clock}"))
    at("01:05")
    assert tick.tick(dry=True) == "run" and not home.sent and not phone
    assert [tick.tick(), tick.tick()] == ["run", "nothing"] and len(home.sent) == 1
    assert len(phone) == 1 and "USA100 is below its 200-day line" in phone[0] and "Core: XAUUSD" in phone[0] and "Order: buy" in phone[0]
    at("16:35")
    assert [tick.tick(), tick.tick()] == ["check", "nothing"]
    assert len(phone) == 2 and "all good" in phone[1] and "Filled: buy" in phone[1]


@needs_prices
def test_a_run_that_stops_is_tried_again_and_alerts_once(home, phone, monkeypatch):  # noqa: F811
    good = home.bars
    home.bars = lambda *a: (_ for _ in ()).throw(RuntimeError("no VIX yet"))
    assert [tick.tick(), tick.tick()] == ["run", "run"]
    assert len(phone) == 1 and "crashed at: prices" in phone[0] and not home.sent
    home.bars = good
    tick.tick()
    assert len(home.sent) == 1 and len(phone) == 2


def test_a_missed_run_alerts_once_and_a_holiday_does_not(home, phone, monkeypatch):  # noqa: F811
    monkeypatch.setattr(broker, "server_now", lambda: pd.Timestamp(f"{DAY} 09:05"))
    home.open = False
    assert tick.tick() == "holiday" and not phone
    home.open = True
    assert [tick.tick(), tick.tick()] == ["missed", "nothing"] and len(phone) == 1 and "no finished run" in phone[0]


def test_a_closed_mt5_is_reported(home, phone, monkeypatch):  # noqa: F811
    def gone():
        raise RuntimeError("MT5 is closed")
    monkeypatch.setattr(bot, "connect", gone)
    assert tick.tick() == "run" and "connecting to MT5" in phone[0] and "MT5 is closed" in phone[0]


# ------------------------------------------------------------------ the phone

def test_a_message_is_escaped_and_the_token_never_shows(monkeypatch):
    sent = []
    assert "isn't set up" in alerts.send("x")                    # conftest.py empties the Telegram settings
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "SECRET")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(notifier, "_post", sent.append)
    assert alerts.send("a < b") == "" and "a &lt; b" in sent[0] and "ALPHA bot" in sent[0]

    def broken(text):
        raise ValueError("https://api.telegram.org/botSECRET/sendMessage")
    monkeypatch.setattr(notifier, "_post", broken)
    assert "ValueError" in alerts.send("x") and "SECRET" not in alerts.send("x")


def test_a_message_that_failed_is_sent_again(tmp_path, monkeypatch):
    answers = ["no internet", "", ""]
    monkeypatch.setattr(alerts, "send", lambda text: answers.pop(0))
    assert alerts.once("x", DAY, tmp_path) == "no internet" and alerts.once("x", DAY, tmp_path) == "" and len(answers) == 1
    assert alerts.once("x", DAY, tmp_path) == "" and len(answers) == 1
    alerts.once("x", "2026-12-15", tmp_path)
    assert not answers


def test_the_check_summary_names_what_is_wrong():
    rows = pd.DataFrame([{"session": DAY, "result": "failed", "side": "buy", "ticker": "USA500", "lots": "2", "fill": "", "stop": ""}])
    text = alerts.morning(DAY, rows, [("USA500 dip-buy: the buy of USA500 didn't fill (No money)", True)], 100_000.0, "USD")
    assert "look at this" in text and "didn't fill" in text and "No orders filled" in text


# ------------------------------------------------------------------ the Windows task

def test_the_task(monkeypatch):
    monkeypatch.setenv("USERDOMAIN", "PC&1")
    monkeypatch.setenv("USERNAME", "me")
    root = ET.fromstring(schedule.task().split("?>", 1)[1])
    text = {e.tag.split("}")[1]: e.text for e in root.iter()}
    assert text["Interval"] == "PT30M" and text["StartBoundary"].endswith(":05:00") and text["Arguments"] == "-m alpha.tick --log"
    assert text["UserId"] == "PC&1\\me" and text["DisallowStartIfOnBatteries"] == "false" and "WakeToRun" not in text
    assert text["WorkingDirectory"] == str(schedule.SOURCE) and (schedule.SOURCE / "alpha" / "tick.py").exists()


@pytest.mark.parametrize("word, made", [("on", True), ("off", False), (None, False)])
def test_only_on_makes_the_task(tmp_path, monkeypatch, capsys, word, made):
    asked = []
    monkeypatch.setattr(schedule.cfg, "HOME", tmp_path)
    (tmp_path / "logs").mkdir()
    monkeypatch.setattr(schedule.sys, "platform", "win32")
    monkeypatch.setattr(schedule.sys, "argv", ["schedule", *([word] if word else [])])
    monkeypatch.setattr(schedule, "schtasks", lambda *a: asked.append(a[0]) or types.SimpleNamespace(returncode=0 if made else 1, stdout="", stderr=""))
    schedule.main()
    assert ("/Create" in asked) == made and ("ON" in capsys.readouterr().out) == made and not list((tmp_path / "logs").iterdir())
