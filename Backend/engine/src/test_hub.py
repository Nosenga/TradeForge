"""Forge Hub: pause stops new entries only, routes need the key + localhost, alerts are filtered and tagged."""

import asyncio
import os
from unittest import mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import bot_scheduler as bs
import hub_api
import notifier


@pytest.fixture
def sched(tmp_path, monkeypatch):
    monkeypatch.setattr(bs, "HUB_STATE_FILE", str(tmp_path / "hub_state.json"))
    s = bs.BotScheduler()
    monkeypatch.setattr(hub_api, "bot_scheduler", s)
    return s


def _bot(mode="PAPER"):
    return bs.TradingBot(1, 1, 1, "EURUSD", "1h", 0.01, execution_mode=mode)


def test_pause_survives_restart(sched):
    assert sched.paused is False
    sched.set_paused(True)
    assert bs._load_paused() is True
    sched.set_paused(False)
    assert bs._load_paused() is False


def test_paused_bot_manages_positions_but_skips_entries(sched):
    sched.set_paused(True)
    bot = _bot()
    with mock.patch.object(sched, "_manage_open_positions", new=mock.AsyncMock()) as manage, \
         mock.patch.object(bs.MarketHours, "is_symbol_tradable") as tradable:
        asyncio.run(sched._process_bot(bot))
    manage.assert_awaited_once()          # open paper trades still get their SL/TP checked
    tradable.assert_not_called()          # ...but nothing past that runs (no signal, no order)


def _client(sched, host="127.0.0.1"):
    app = FastAPI()
    app.include_router(hub_api.router)

    async def with_host(scope, receive, send):      # works with old and new Starlette TestClients
        if scope["type"] == "http":
            scope = {**scope, "client": (host, 50000)}
        await app(scope, receive, send)
    return TestClient(with_host)


def test_routes_need_key_and_localhost(sched, monkeypatch):
    monkeypatch.setenv("FORGE_HUB_KEY", "k1")
    c = _client(sched)
    assert c.get("/api/v1/hub/status").status_code == 403
    assert c.get("/api/v1/hub/status", headers={"X-Forge-Hub-Key": "bad"}).status_code == 403
    assert _client(sched, "192.168.1.50").get("/api/v1/hub/status",
                                              headers={"X-Forge-Hub-Key": "k1"}).status_code == 403
    r = c.get("/api/v1/hub/status", headers={"X-Forge-Hub-Key": "k1"})
    assert r.status_code == 200 and r.json()["paused"] is False


def test_blank_key_turns_routes_off(sched, monkeypatch):
    monkeypatch.setenv("FORGE_HUB_KEY", "")
    assert _client(sched).post("/api/v1/hub/pause", headers={"X-Forge-Hub-Key": ""}).status_code == 403
    assert sched.paused is False


def test_pause_resume_routes(sched, monkeypatch):
    monkeypatch.setenv("FORGE_HUB_KEY", "k1")
    c, h = _client(sched), {"X-Forge-Hub-Key": "k1"}
    c.post("/api/v1/hub/pause", headers=h)
    assert sched.paused is True
    c.post("/api/v1/hub/resume", headers=h)
    assert sched.paused is False


def test_alert_filter():
    assert notifier.bot_event(3, "MT5_ORDER", "BUY 0.01 EURUSD", "EURUSD").startswith("🟢")
    assert notifier.bot_event(3, "KILL_SWITCH", "Daily loss limit") is not None
    assert notifier.bot_event(3, "INFO", "Trade closed: P&L +1.00") is not None
    assert notifier.bot_event(3, "INFO", "something routine") is None
    assert "&lt;b&gt;" in notifier.bot_event(3, "MT5_REFUSED", "<b>")      # message text is escaped


def test_send_is_off_without_creds_and_tagged_with(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    assert notifier.send("x") is False
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    with mock.patch.object(notifier, "_post") as post:
        assert notifier.send("hello") is True
        notifier._q.join()
    assert post.call_args[0][0].startswith(notifier.TAG)


def test_forgehub_copy_matches_signalforge():
    """forgehub/ is copied between SignalForge and TradeForge; the shared files must stay identical."""
    import pathlib
    here = pathlib.Path(__file__).parent / "forgehub"
    other = pathlib.Path(__file__).parents[4] / "signalforge" / "backend" / "forgehub"
    if not other.exists():
        pytest.skip("SignalForge not next to TradeForge")
    for name in ("__init__.py", "config.py", "forges.py", "hub.py", "telegram.py", "layout.py"):
        assert (here / name).read_bytes() == (other / name).read_bytes(), name


def test_local_adapter_and_listener_off(sched, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    assert hub_api.start_listener() is None
    f = hub_api.LocalForge()
    assert f.status()["paused"] is False
    f.pause()
    assert sched.paused is True
    f.resume()
    assert sched.paused is False


def test_menu_lists_tradeforge_first():
    from forgehub import forges as fg
    from forgehub.config import Settings
    s = Settings.load({})
    keys = list(fg.build(s, local=hub_api.LocalForge()))
    assert keys[0] == "tradeforge" and isinstance(fg.build(s, local=hub_api.LocalForge())["tradeforge"], hub_api.LocalForge)
