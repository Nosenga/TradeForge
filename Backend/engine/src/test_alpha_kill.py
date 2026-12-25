"""ALPHA prompt 12: the kill lines inside the bot's run, the statuses, the bench and a swap."""

import shutil

import pandas as pd
import pytest
import yaml

from alpha import account, bot, broker, kill, overview, replay, rotate, system
from alpha import settings as cfg
from test_alpha_bot import DAY, SLEEVE, SPECS, Pretend, home, needs_prices  # noqa: F401
from test_alpha_replay import live  # noqa: F401

NAME = SLEEVE["name"]
LIMIT = {"core": {"line": 0.38}, "sleeves": {NAME: {"line": 0.13, "trades_a_year": 10}}}
REVIEW = {"trades": {"after_months": 3, "least": 0.5, "most": 2.0}, "watch": {"share_of_line": 0.5, "fewer_trades_than": 5}}
ROSTER = {"as_of": "2026-09-30", "roster": [{"name": NAME}]}


@pytest.fixture
def files(tmp_path, monkeypatch):
    """The rule files in a temporary folder, because these tests change them."""
    shutil.copytree(cfg.HOME / "config", tmp_path / "config")
    monkeypatch.setattr(system, "FILE", tmp_path / "config" / "system.yaml")
    monkeypatch.setattr(kill, "CONFIG", tmp_path / "config")
    monkeypatch.setattr(rotate, "FILE", tmp_path / "bench.csv")
    monkeypatch.setattr(bot, "LOGS", tmp_path)
    monkeypatch.setattr(overview, "refresh", lambda: None)
    return tmp_path


def deal(ticket, side, price, day, result=0.0, name=NAME):
    return {"magic": broker.magic(name), "date": pd.Timestamp(day), "position": ticket, "side": side, "ticker": "USA500", "lots": 1.0, "price": price, "result": result}


def test_live_drawdown_is_on_the_sleeves_own_money():
    deals = [deal(1, "buy", 1000, "2026-12-01"), deal(1, "sell", 1100, "2026-12-03", 100.0),
             deal(2, "buy", 1000, "2026-12-07"), deal(2, "sell", 900, "2026-12-09", -100.0),
             deal(3, "buy", 1000, "2026-12-10"), deal(9, "buy", 1000, "2026-12-01", name="core"), deal(8, "sell", 500, "2026-12-01", -500.0)]
    r = kill.live(NAME, "2026-12-01", deals, [{"ticket": 3, "profit": -100.0}], SPECS["USA500"], 1.0)
    assert r["worth"] == pytest.approx(1.1 * 0.9 * 0.9) and r["high"] == pytest.approx(1.1)
    assert r["fall"] == pytest.approx(1 - 0.81) and r["trades"] == 3


@needs_prices
def test_the_bot_switches_a_sleeve_off_and_closes_it(live, files, monkeypatch):  # noqa: F811
    limit = {**kill.lines(), "sleeves": {NAME: {"line": 0.0001, "trades_a_year": 9.5}}}
    monkeypatch.setattr(kill, "lines", lambda: limit)
    said = []
    honest = bot.alert
    monkeypatch.setattr(bot, "alert", lambda text: said.append(text) or honest(text))
    out = live()
    assert not system.load()["sleeves"][0]["enabled"] and sum("switched off" in x for x in said) == 1
    changes = pd.read_csv(files / "changes.csv")
    assert changes["change"].tolist() == ["switched off"] and changes["by"].tolist() == ["the bot"]
    day = pd.Timestamp(changes["session"].iloc[0])
    orders = pd.read_csv(files / "orders.csv", parse_dates=["session"])
    mine = orders[orders["part"] == NAME]
    assert len(mine) % 2 == 0 and mine["session"].max() <= day and (orders["part"] == "core").any()
    assert replay.summary(out)["rules"] == 0                    # the replay drops the sleeve on the same day
    assert kill.statuses(day)[0][1] == "out"


@needs_prices
def test_a_dry_run_and_the_core_line_change_no_files(home, files, monkeypatch):  # noqa: F811
    before = system.FILE.read_bytes()
    state = {**bot.empty_state(1), "kill": {"top": 200_000.0, "core_crossed": False, "sleeves": {}}}
    bot.write_json("state.json", state)
    said = []
    done = bot.dry_run(say=said.append)
    assert "core kill line" in done["limits"] and any("core's kill line" in x for x in said) and done["core"] == "XAUUSD"
    assert system.FILE.read_bytes() == before and bot.read_state()["kill"]["core_crossed"] is False
    bot.real_run()
    assert bot.read_state()["kill"]["core_crossed"] and [o["part"] for o in home.sent] == ["core"]      # the core keeps running


def test_a_sleeve_that_comes_back_starts_again():
    sys, warned = {"sleeves": [SLEEVE]}, []
    state = {"kill": {"top": 1.0, "core_crossed": False, "sleeves": {NAME: {"since": "2026-01-01", "high": 1.5, "fall": 0.2, "out": "2026-06-01"}}}}
    assert kill.check(sys, state, 1.0, [], Pretend(), DAY, warned.append) == []
    assert state["kill"]["sleeves"][NAME] == {"since": DAY, "worth": 1.0, "high": 1.0, "fall": 0.0, "trades": 0}


@pytest.mark.parametrize("mine, roster, want", [
    ({"fall": 0.0, "trades": 3}, ROSTER, "watch"), ({"fall": 0.0, "trades": 5}, ROSTER, "keep"), ({"fall": 0.07, "trades": 5}, ROSTER, "watch"),
    ({"fall": 0.0, "trades": 1, "since": "2026-06-01"}, ROSTER, "review"), ({"fall": 0.0, "trades": 15, "since": "2026-06-01"}, ROSTER, "review"),
    ({"fall": 0.0, "trades": 5}, {**ROSTER, "roster": []}, "review"), (None, ROSTER, "watch")])
def test_statuses(mine, roster, want):
    known = {"sleeves": {NAME: {"since": "2026-11-01", **mine}}} if mine else {}
    assert kill.status(SLEEVE, known, LIMIT, REVIEW, roster, "2026-12-14")[0] == want
    assert kill.status({**SLEEVE, "enabled": False}, known, LIMIT, REVIEW, roster, "2026-12-14")[0] == "out"


@needs_prices
def test_the_saved_lines_come_from_the_tests(files):
    before = kill.lines()
    kill.write(system.load())
    assert kill.lines() == before and before["sleeves"][NAME]["line"] == pytest.approx(0.131, abs=0.001)
    assert kill.rules("review_rules.yaml") == REVIEW


@needs_prices
def test_a_swap_needs_every_check_and_my_yes(files, monkeypatch, capsys):
    from alpha import live_page
    monkeypatch.setattr(live_page, "refresh", lambda: None)
    before = system.FILE.read_bytes()

    def rotate_with(*args):
        monkeypatch.setattr("sys.argv", ["rotate", *args])
        rotate.main()
        return capsys.readouterr().out
    assert "XAUUSD is used by the core" in rotate_with("--retire", NAME, "--add", "XAUUSD pullback", "--yes")
    assert "Nothing changed" in rotate_with("--retire", NAME, "--add", "GER40 low close") and system.FILE.read_bytes() == before
    assert "Done." in rotate_with("--retire", NAME, "--add", "GER40 low close", "--yes")
    new = system.load()
    assert [x["name"] for x in new["sleeves"]] == ["GER40 low close"] == list(kill.lines()["sleeves"])
    assert {k: v for k, v in new.items() if k != "sleeves"} == {k: v for k, v in yaml.safe_load(before).items() if k != "sleeves"}
    log = pd.read_csv(files / "changes.csv")
    assert log["change"].tolist() == ["retired", "added"]
    old, new_one = log["tests"]
    assert old.count("a year, worst drop") == 2 and "2022-01-03 to 2024-12-31: +4.8% a year, worst drop 4.8%" in new_one
    assert "correlation at most 0.6: " in new_one and "return per drawdown" in new_one
    assert NAME in pd.read_csv(rotate.FILE)["name"].tolist()
    assert account.run(new).report["trades"] > 0 and overview.final_rules(new)[2][1].startswith("Buy GER40")
    with pytest.raises(SystemExit, match="isn't on the bench"):
        rotate_with("--add", "BTCUSD breakout")


@needs_prices
def test_a_sleeve_that_passes_later_reaches_the_bench(files, monkeypatch, capsys):
    from alpha import ideas_log, live_page
    monkeypatch.setattr(live_page, "refresh", lambda: None)
    monkeypatch.setattr(ideas_log, "FILE", files / "ideas_log.csv")
    dip = {"rsi_below": 10, "exit_average": 5, "max_days": 10, "stop": 0.08}
    numbers = dict(train_return_per_drawdown=0.5, train_return_per_year=0.05, train_max_drawdown=-0.1, locked_return_per_year=0.04, locked_max_drawdown=-0.08)
    ideas_log.log("5B", "a filter", "no sleeve", True, "passed")
    ideas_log.log("x", "GER40 dip-buy", "failed", False, "locked test", [system.sleeve("GER40", "dip-buy", dip)], **numbers)
    ideas_log.log("x", "DE40 dip-buy", "passed", True, "passed", [system.sleeve("GER40", "dip-buy", dip)], **numbers)
    ideas_log.log("4C", "two stocks", "a stock rule", True, "passed", [system.sleeve(t, "dip-buy", dip) for t in ("TSLA", "NFLX")], **numbers)
    ideas_log.log("btc", "BTCUSD trend hold", "a trend rule", True, "passed", [system.sleeve("BTCUSD", "trend hold", {"line": 50})], **numbers)
    t = rotate.write_bench(system.load()).set_index("name")
    assert {"GER40 dip-buy", "TSLA dip-buy", "NFLX dip-buy", "BTCUSD trend hold"} <= set(t.index) and t.index.is_unique and "a filter" not in t.index
    assert t.loc["TSLA dip-buy", "second_return_per_year"] == 0.04 and "instruments.json" in t.loc["TSLA dip-buy", "verdict"]
    assert t.loc["BTCUSD trend hold", "return_per_drawdown"] == pytest.approx(0.514, abs=0.001) and "weekends" in t.loc["BTCUSD trend hold", "verdict"]
    monkeypatch.setattr(cfg, "HOME", files)
    (files / "results").mkdir()
    shutil.copy(rotate.FILE, files / "results" / "bench.csv")
    monkeypatch.setattr(kill, "repick_file", lambda: ROSTER)
    assert "TSLA dip-buy" in "".join(kill.section())


@needs_prices
def test_a_sleeve_the_bot_cannot_trade_is_never_swapped_in(files, monkeypatch, capsys):
    from alpha import live_page
    monkeypatch.setattr(live_page, "refresh", lambda: None)
    before = system.FILE.read_bytes()
    monkeypatch.setattr("sys.argv", ["rotate", "--retire", NAME, "--add", "BTCUSD trend hold", "--yes"])
    rotate.main()
    said = capsys.readouterr().out
    assert "FAILED the bot can trade it" in said and "Nothing changed" in said and system.FILE.read_bytes() == before
