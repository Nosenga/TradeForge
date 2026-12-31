"""ALPHA prompt 13: which reviews are due, what they say, and that they never change a rule."""

import shutil

import pandas as pd
import pytest

from alpha import alerts, bot, kill, live_page, prices, repick, replay, review, rotate, system, tick
from alpha import settings as cfg
from test_alpha_bot import SLEEVE, needs_prices
from test_alpha_replay import live  # noqa: F401

FIRST = pd.Timestamp("2026-12-29")


def test_what_is_due():
    names = lambda *a: {k: v and review.name(v) for k, v in review.due(*a).items()}
    assert names(pd.Timestamp("2027-01-02"), None, {}) == {"monthly": None, "quarterly": None}
    assert names(pd.Timestamp("2026-12-31"), FIRST, {}) == {"monthly": None, "quarterly": None}
    assert names(pd.Timestamp("2027-01-02"), FIRST, {}) == {"monthly": "2026-12", "quarterly": "2026-Q4"}
    assert names(pd.Timestamp("2027-01-09"), FIRST, {"monthly": "2026-12", "quarterly": "2026-Q4"}) == {"monthly": None, "quarterly": None}
    assert names(pd.Timestamp("2027-02-06"), FIRST, {"monthly": "2026-12", "quarterly": "2026-Q4"}) == {"monthly": "2027-01", "quarterly": None}
    after = review.next_due(pd.Timestamp("2026-12-26"), FIRST, {})
    assert after == {"weekly": "Saturday 02 January 2027", "monthly": "Saturday 02 January 2027", "quarterly": "Saturday 02 January 2027"}


@pytest.mark.parametrize("time, ran, reviewed, want", [
    ("2027-01-02 09:35", "2027-01-01", "2026-12-26", "nothing"), ("2027-01-02 10:05", "2027-01-01", "2026-12-26", "review"),
    ("2027-01-03 12:05", "2027-01-01", "2026-12-26", "review"), ("2027-01-03 12:05", "2027-01-01", "2027-01-02", "nothing"),
    ("2027-01-02 10:05", None, None, "nothing"), ("2027-01-04 16:35", "2027-01-04", "2026-12-26", "check")])
def test_the_schedule_reviews_once_every_weekend(time, ran, reviewed, want):
    assert tick.decide(pd.Timestamp(time), ran, None, None, reviewed) == want


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """Copies of every file a review could touch, and a list of messages."""
    phone = []
    shutil.copytree(cfg.HOME / "config", tmp_path / "config")
    monkeypatch.setattr(system, "FILE", tmp_path / "config" / "system.yaml")
    monkeypatch.setattr(kill, "CONFIG", tmp_path / "config")
    monkeypatch.setattr(review, "FOLDER", tmp_path / "reviews")
    monkeypatch.setattr(review, "REPORTS", tmp_path / "reports")
    monkeypatch.setattr(repick, "FOLDER", tmp_path / "repick")
    monkeypatch.setattr(bot, "LOGS", tmp_path)
    monkeypatch.setattr(replay, "write", lambda out: None)
    monkeypatch.setattr(live_page, "refresh", lambda: None)
    monkeypatch.setattr(alerts, "send", lambda text: phone.append(text) or "")
    monkeypatch.setattr(bot, "tell", phone.append)
    return type("Desk", (), {"home": tmp_path, "phone": phone, "rules": staticmethod(lambda: [f.read_bytes() for f in sorted((tmp_path / "config").iterdir())])})


def test_before_the_first_run(desk):
    assert review.run("2026-12-26") == {"weekly": "done", "monthly": "not due", "quarterly": "not due"}
    text = (desk.home / "reports" / "weekly" / "2026-12-26.md").read_text(encoding="utf-8")
    assert "nothing to compare" in text and "## For later" in text and len(desk.phone) == 1
    f = desk.home / "reports" / "weekly" / "2026-12-26.md"
    f.write_text(text + "- try a wider stop\n", encoding="utf-8")
    review.run("2026-12-26")
    assert f.read_text(encoding="utf-8").count("For later") == 1 and "try a wider stop" in f.read_text(encoding="utf-8")


@needs_prices
def test_every_part_after_60_sessions(live, desk):  # noqa: F811
    rules = desk.rules()
    live()                                       # 1 September to 23 November 2026
    desk.phone.clear()
    (bot.LOGS / "alerts.log").write_text("2026-11-20 01:06:00 something odd\n2026-11-01 01:06:00 too old\n", encoding="utf-8")
    assert review.run("2026-11-24") == {"weekly": "done", "monthly": "done", "quarterly": "done"}
    read = lambda f: (desk.home / "reports" / f).read_text(encoding="utf-8")
    week, month, quarter = read("weekly/2026-11-24.md"), read("monthly/2026-10.md"), read("quarterly/2026-Q3.md")
    assert "something odd" in week and "too old" not in week and "below its high" in week and "0 gaps without an explanation" in week
    assert "live on 22 trading days" in month and "| USA500 dip-buy | " in month and "nan" not in month.lower()
    assert "2026-Q3: the re-pick chose USA500 dip-buy, XLY dip-buy" in quarter and "OK, ticker is free: nothing else trades XLY" in quarter
    assert 'python -m alpha.rotate --add "XLY dip-buy" --yes' in quarter and "before you say yes" in quarter
    assert len(desk.phone) == 3 and all(len(x.splitlines()) == 4 for x in desk.phone)
    assert desk.rules() == rules
    assert review.run("2026-11-25") == {"weekly": "done", "monthly": "not due", "quarterly": "not due"}
    page = "".join(review.section(pd.Timestamp("2026-11-25")))
    assert "waiting for your yes" in page and "2026-Q3" in page


@needs_prices
def test_a_part_without_data_stays_due(live, desk, monkeypatch):  # noqa: F811
    live()
    desk.phone.clear()
    honest = replay.run
    monkeypatch.setattr(replay, "run", lambda b: (_ for _ in ()).throw(RuntimeError("MT5 is closed")))
    out = review.run("2026-11-24")
    assert "MT5 is closed" in out["weekly"] and out["monthly"] == "done" and "weekly" not in review.read_state()
    assert any("tries again" in x for x in desk.phone)
    monkeypatch.setattr(replay, "run", honest)
    assert review.run("2026-11-24")["weekly"] == "done"


def test_a_short_month():
    runs = pd.DataFrame({"at_close": 1.0}, index=pd.bdate_range("2026-12-29", "2026-12-31"))
    lines = review.monthly(pd.Period("2026-12", "M"), runs, None)
    assert "3 trading days" in lines[0] and "nothing to judge" in lines[1]


@needs_prices
def test_a_proposal_waits_for_my_yes(desk, monkeypatch):
    better = {**SLEEVE, "name": "XLK dip-buy", "ticker": "XLK"}
    found = {"as_of": "2026-09-30", "pick_window": ("2023-10-01", "2025-09-30"), "recent_year": ("2025-10-01", "2026-09-30"), "roster": [better], "candidates": []}
    monkeypatch.setattr(repick, "roster", lambda *a: found)
    monkeypatch.setattr(rotate, "checks", lambda *a: [("ticker is free", True, "yes")])
    lines, commands = review.quarterly(pd.Period("2026Q3"))
    assert commands == ['python -m alpha.rotate --retire "USA500 dip-buy" --add "XLK dip-buy" --yes'] and "before you say yes" in lines[2]
    proposal = {"quarter": "2026-Q3", "made": "2026-10-03", "commands": commands}
    assert review.approved(proposal) == "waiting for your yes"
    monkeypatch.setattr(bot, "now", lambda: "2026-10-05 09:00:00")
    kill.log("added", "XLK dip-buy", "in place of USA500 dip-buy", "me")
    assert review.approved(proposal) == "approved and done"


def test_a_quarter_after_the_research_days_asks_mt5(monkeypatch):
    asked = []
    monkeypatch.setattr(prices, "live", lambda t, until: asked.append((t, until)) or {})
    kill.bars_through.cache_clear()
    assert kill.bars_through(("USA30",), "2026-12-31") == {} == kill.bars_through(("USA30",), "2026-12-31") and asked == [(("USA30",), "2026-12-31")]
    kill.bars_through.cache_clear()
