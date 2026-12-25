"""ALPHA prompt 8B: the pause, the bad-day stop and the borrowing stop, with made-up account histories."""

import json

import pandas as pd
import pytest

from alpha import bot, limits, live_page, system
from alpha import settings as cfg
from test_alpha_bot import CLOSE, DAY, Pretend, SPECS, enter, go, home, needs_prices  # noqa: F401

LINE = 0.25


def check(state=None, equity=100_000.0, paused=None, **known):
    return limits.check({**bot.empty_state(1), **(state or {}), **known}, equity, LINE, paused)


def plan(look, state, limit, equity=100_000.0):
    return bot.plan_orders({**system.load(), "slot": 0.2}, look, state, equity, CLOSE, SPECS, DAY, limit=limit)[0]


# ------------------------------------------------------------------ pause and sell all

def test_a_pause_blocks_entries_but_the_core_still_switches_and_exits_still_go_out():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())
    paused, alerts = check(state, paused="paused by hand")
    assert "paused" in alerts[0]
    out = bot.Look("XAUUSD", False, "", {"USA500 dip-buy": {"action": "exit", "signal": "2026-12-11"}}, enter().regime)
    assert [(o["side"], o["part"], o["ticker"]) for o in plan(out, state, paused)] == [
        ("sell", "USA500 dip-buy", "USA500"), ("sell", "core", "USA100"), ("buy", "core", "XAUUSD")]
    assert [o["part"] for o in plan(enter(), bot.empty_state(1), paused)] == ["core"]
    swap = bot.Look("USA100", False, "", {"USA500 dip-buy": {"action": "swap", "signal": DAY}}, enter().regime)
    assert [(o["side"], o["part"]) for o in plan(swap, state, paused)] == [("sell", "USA500 dip-buy")]


def test_sell_all_sells_every_position_and_buys_nothing_after():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())
    stop, _ = check(state, paused="Sell All")
    orders = plan(enter(), state, stop)
    assert {(o["side"], o["ticker"], o["lots"]) for o in orders} == {("sell", p["ticker"], p["lots"]) for p in b.held} and len(orders) == 2
    bot.send_orders(b, orders, state, DAY, lambda s: None, lambda r: None, lambda t: None)
    assert not b.held and not state["core"] and not plan(enter(), state, stop)


@pytest.mark.parametrize("name, text, line", [("PAUSE", "", ""), ("PAUSE", "sell all\nplease", "sell all"), ("PAUSE.txt", "\ufeffSELL ALL\r\n", "SELL ALL")])
def test_the_pause_file(tmp_path, monkeypatch, name, text, line):
    monkeypatch.setattr(limits, "PAUSE", tmp_path / "PAUSE")
    assert limits.pause_line() is None
    (tmp_path / name).write_text(text, encoding="utf-8")
    assert limits.pause_line() == line and check(paused=line)[0].no_entries and check(paused=line)[0].sell_all == bool(line)


# ------------------------------------------------------------------ bad day

def test_drops_of_2_4_and_6_percent():
    quiet, small, bad = (limits.check(
        {**bot.empty_state(1), "equity": 100_000.0}, e, LINE, None)[0] for e in (98_000.0, 96_000.0, 94_000.0))
    assert not quiet.no_entries and small.no_entries and small.pause is None
    assert bad.pause.startswith("bad day: the account fell 6.0%") and small.names == "3% rule" and bad.names == "bad day"


@needs_prices
def test_a_6_percent_drop_pauses_until_the_file_is_removed(home):  # noqa: F811
    pause = home.folder / "PAUSE"
    assert bot.real_run() == 0 and not pause.exists()
    home.equity = 94_000.0
    bot.dry_run(say=lambda t: None)
    assert not pause.exists()                                   # a dry run changes nothing
    assert bot.real_run() == 0 and pause.read_text().startswith("bad day: the account fell 6.0%")
    home.equity = 99_000.0
    assert bot.real_run() == 0 and pause.exists()               # a recovery doesn't end it
    pause.unlink()
    assert bot.real_run() == 0 and not pause.exists()


@needs_prices
def test_the_same_fall_does_not_pause_again_after_a_run_that_stopped(home):  # noqa: F811
    assert bot.real_run() == 0
    home.equity, good = 94_000.0, home.bars
    home.bars = lambda *a: (_ for _ in ()).throw(RuntimeError("no prices"))
    assert bot.real_run() == 1 and (home.folder / "PAUSE").exists()
    (home.folder / "PAUSE").unlink()
    home.bars = good
    assert bot.real_run() == 0 and not (home.folder / "PAUSE").exists()


@needs_prices
def test_sell_all_works_without_prices(home):  # noqa: F811
    assert bot.real_run() == 0 and home.held
    (home.folder / "PAUSE").write_text("sell all")
    home.bars = lambda *a: (_ for _ in ()).throw(RuntimeError("no prices"))
    assert bot.real_run() == 0 and not home.held
    rows = pd.read_csv(home.folder / "orders.csv")
    assert rows["side"].tolist() == ["buy", "sell"] and rows["limit"].tolist()[1] == "sell all"


# ------------------------------------------------------------------ borrowing

def test_a_deep_fall_stops_borrowing_until_half_of_it_is_back():
    history = [(100_000, False), (80_000, False), (74_000, True), (80_000, True), (87_000, True), (88_000, False), (76_000, False), (110_000, False), (82_000, True)]
    state = bot.empty_state(1)
    for equity, stopped in history:
        limit, _ = limits.check(state, equity, LINE, None)
        assert limit.no_borrowing == stopped, equity
        state.update(high=limit.high, borrowing_stop=limit.no_borrowing)


def test_only_new_sleeve_trades_go_the_inside_way():
    stop = limits.Limits(no_borrowing=True)
    assert [(o["ticker"], o["lots"]) for o in plan(enter(), bot.empty_state(1), stop)] == [("USA100", 3.2), ("USA500", 2.8)]
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())                                       # this trade borrowed, so the core stays at 100%
    same = bot.Look("USA100", False, "", {"USA500 dip-buy": {"action": "none", "signal": "2026-12-11"}}, enter().regime)
    assert not plan(same, state, stop)
    b, state = Pretend(), bot.empty_state(1)                     # this one didn't, and keeps its room after borrowing is back
    bot.send_orders(b, plan(enter(), state, stop), state, DAY, lambda s: None, lambda r: None, lambda t: None)
    assert state["sleeves"]["USA500 dip-buy"]["position"]["inside"] and not plan(same, state, limits.Limits())
    out = bot.Look("USA100", False, "", {"USA500 dip-buy": {"action": "exit", "signal": "2026-12-11"}}, enter().regime)
    assert [(o["side"], o["ticker"]) for o in plan(out, state, limits.Limits())] == [("sell", "USA500"), ("buy", "USA100")]


def test_the_order_log_names_the_limit():
    free = plan(enter(), bot.empty_state(1), None)
    stop = plan(enter(), bot.empty_state(1), limits.Limits(pause=""))
    assert [(o["part"], o["limit"]) for o in bot.compare(stop, free, "pause")] == [("USA500 dip-buy", "pause")] and "limit" not in stop[0]
    less = plan(enter(), bot.empty_state(1), limits.Limits(no_borrowing=True))
    assert not bot.compare(less, free, "borrowing stop") and [o.get("limit") for o in less] == ["borrowing stop", None]


# ------------------------------------------------------------------ the commands

def test_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(limits, "PAUSE", tmp_path / "PAUSE")
    monkeypatch.setattr(bot, "LOGS", tmp_path)
    monkeypatch.setattr(live_page, "refresh", lambda: None)

    def say(*words):
        monkeypatch.setattr("sys.argv", ["limits", *words])
        limits.main()
        return capsys.readouterr().out
    assert "trades normally" in say()
    assert "no new sleeve trades" in say("pause") and "sells every position" in say("sell") and limits.pause_line() == "sell all"
    assert "trades normally" in say("resume") and not (tmp_path / "PAUSE").exists()
    with pytest.raises(SystemExit, match="hasn't made a real run"):
        say("borrow")
    bot.write_json("state.json", {**bot.empty_state(1), "equity": 70_000.0, "high": 100_000.0, "borrowing_stop": True})
    assert "off: the account is 0.0% below" in say("borrow")
    assert json.loads((tmp_path / "state.json").read_text())["high"] == 70_000.0


def test_the_borrowing_line_is_the_worst_drop_of_the_rules_in_use():
    if not (cfg.HOME / "results" / "current.json").exists():
        pytest.skip("python -m alpha.overview hasn't run")
    now = json.loads((cfg.HOME / "results" / "current.json").read_text())
    assert now["rules"] == json.loads(json.dumps(system.load(), default=str)), "system.yaml changed: run python -m alpha.overview"
    assert limits.tested_fall() == -now["training"]["max_drawdown"]
