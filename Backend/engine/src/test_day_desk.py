"""Day Desk rules, with a pretend MT5: no terminal, no database, no Telegram."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS

import numpy as np
import pytest

import day_desk as dd

NOW = datetime(2026, 12, 31, 14, 0, tzinfo=timezone.utc)
S = dict(dd.DEFAULTS)
START = dd.day_start(NOW)


def trade(profit, closed=True, hours=2, **kw):
    t = START + timedelta(hours=hours)
    return {"opened": t, "closed": t + timedelta(hours=1) if closed else None, "profit": profit, "risk": 100.0, "symbol": "XAUUSD", "side": "BUY",
            "lots": 0.1, "entry": 3700.0, "exit": 3710.0 if closed else None, "note": None,
            "setup": None, "flow": None, "followed_plan": None, **kw}


def test_the_day_starts_at_midnight_in_south_africa():
    assert START == datetime(2026, 12, 30, 22, 0)


@pytest.mark.parametrize("trades,status", [
    ([], "OK"),
    ([trade(320)], "GOAL"),
    ([trade(100), trade(210, closed=False)], "GOAL_OPEN"),
    ([trade(-150), trade(-160, closed=False)], "LIMIT"),
    ([trade(10), trade(-5, hours=3), trade(20, hours=4)], "MAX_TRADES"),
    ([trade(500, hours=-10)], "OK"),                         # yesterday's win doesn't count
])
def test_day_state(trades, status):
    d = dd.day_state(S, 15000 + sum(t["profit"] for t in trades if t["closed"] and t["closed"] >= START), trades, START, 300)
    assert d["status"] == status and d["can_trade"] == (status == "OK")
    assert d["limit"] == 300 and d["risk"] == 150


def test_limit_uses_the_balance_before_todays_trades():
    d = dd.day_state(S, 9900, [trade(-100)], START, 300)
    assert d["limit"] == 200 and d["left_to_limit"] == 100


def test_goal_check():
    assert dd.goal_check(300, 16.5, 1650, 1)["level"] == "high"
    assert dd.goal_check(300, 16.5, 1650, 1)["balance_needed"] == 15000
    assert dd.goal_check(300, 150, 15000, 1)["level"] == "ok"
    assert dd.goal_check(300, 300, 30000, 1)["level"] == "low"
    assert dd.goal_check(None, 150, 15000, 1) is None


def test_lots_round_down_and_warn_when_the_smallest_is_too_big():
    p = dd.lot_plan(15000, 150, 10000, 0.01, 0.01, 50)
    assert p["lots"] == 0.01 and p["loss"] == 100 and not p["too_big"]
    p = dd.lot_plan(1650, 16.5, 10000, 0.01, 0.01, 50)
    assert p["too_big"] and p["percent"] == pytest.approx(6.06)
    assert dd.lot_plan(1650, 0, 10000, 0.01, 0.01, 50) is None


def test_alert_goes_out_once_per_status_per_day():
    day = {"status": "GOAL", "text": "Done", "total": 310.0}
    msg, sent = dd.pending_alert(day, "", "2026-12-31")
    assert "310" in msg
    assert dd.pending_alert(day, sent, "2026-12-31") == (None, sent)
    assert dd.pending_alert(day, sent, "2027-01-01")[0]
    assert dd.pending_alert({**day, "status": "LIMIT"}, sent, "2026-12-31")[1] == "2026-12-31:GOAL,LIMIT"
    assert dd.pending_alert({**day, "status": "OK"}, "", "2026-12-31")[0] is None


def test_sessions_open_and_weekend():
    s = {x["name"]: x for x in dd.sessions(datetime(2026, 12, 30, 15, 0, tzinfo=timezone.utc))}
    assert s["London"]["open"] and s["New York"]["open"] and not s["Tokyo"]["open"]
    s = {x["name"]: x for x in dd.sessions(datetime(2027, 1, 2, 12, 0, tzinfo=timezone.utc))}       # Saturday
    assert s["London"]["opens"].startswith("2027-01-04T08:00")


def fake_mt5(positions=()):
    # Server time = New York + 7h. 2026-12-31 12:00 server = 10:00 UTC.
    t = int(datetime(2026, 12, 31, 12, tzinfo=timezone.utc).timestamp())
    deal = lambda pid, entry, typ, price, profit=0.0, magic=0, dt=0: NS(     # noqa: E731
        position_id=pid, entry=entry, type=typ, price=price, volume=0.1, profit=profit, commission=-1.0 if entry else 0.0,
        swap=0.0, fee=0.0, magic=magic, time=t + dt, symbol="XAUUSD")
    deals = [deal(1, 0, 0, 3700), deal(1, 1, 1, 3710, 100, dt=3600),           # hand-made buy, closed
             deal(2, 0, 1, 3700), deal(3, 0, 0, 3700, magic=771000001),        # hand-made sell, open; Alpha's trade
             deal(0, 0, 2, 0, 5000)]                                          # deposit
    orders = [NS(position_id=1, sl=0.0, time_setup=t), NS(position_id=1, sl=3695.0, time_setup=t + 60)]
    return NS(DEAL_TYPE_BUY=0, DEAL_TYPE_SELL=1, DEAL_ENTRY_IN=0, ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1,
              history_deals_get=lambda a, b: deals, history_orders_get=lambda a, b: orders, positions_get=lambda: positions,
              order_calc_profit=lambda kind, sym, lots, a, b: (b - a) * lots * 100 * (1 if kind == 0 else -1))


def test_reading_trades_from_mt5():
    rows = dd.read_trades(fake_mt5([NS(ticket=2, sl=3705.0, profit=-20.0, swap=0.0)]), 123)
    a, b = rows
    assert len(rows) == 2 and a["position_id"] == 1 and b["position_id"] == 2       # the bot's trade is left out
    assert a["side"] == "BUY" and a["profit"] == 99 and a["stop"] == 3695 and a["risk"] == 50
    assert a["opened"] == datetime(2026, 12, 31, 10, 0) and a["closed"] == datetime(2026, 12, 31, 11, 0)
    assert b["side"] == "SELL" and b["closed"] is None and b["profit"] == -20 and b["risk"] == 50


def test_journal_statistics():
    rows = [trade(200, setup="Candle Range", flow="agrees"), trade(-100, setup="Candle Range", flow="against", hours=3),
            trade(-100, hours=4), trade(-50, hours=5), trade(10, closed=False, hours=6), trade(30, risk=None, hours=30)]
    v = dd.journal_view(rows, S)["stats"]
    assert v["closed"] == 5 and v["profit"] == -20 and v["no_stop"] == 1
    assert v["extra_trades"] == 1 and v["extra_profit"] == -50                       # the 4th trade of the day
    flow = {r["name"]: r for r in v["range_by_flow"]}
    assert flow["agrees"]["avg_r"] == 2 and flow["against"]["avg_r"] == -1


def test_goal_in_rand_on_a_dollar_account():
    tick = {"USDZAR": NS(bid=20.0)}
    mt5 = NS(symbol_info=lambda s: NS(visible=True) if s in tick else None, symbol_info_tick=tick.get)
    assert dd.rate_to(mt5, "ZAR", "USD") == pytest.approx(0.05)
    assert dd.rate_to(mt5, "ZAR", "ZAR") == 1
    assert dd.rate_to(mt5, "ZAR", "EUR") is None


def test_routes_are_for_the_owner_only(monkeypatch):
    monkeypatch.setenv("MT5_OWNER_USERNAME", "me")
    assert dd.require_owner({"username": "me"})["username"] == "me"
    with pytest.raises(dd.HTTPException):
        dd.require_owner({"username": "you"})


def test_a_trade_split_over_three_tps_counts_once():
    parts = [trade(10), trade(20, hours=2.01), trade(-30, hours=2.02)]
    m = dd.merge_ideas(parts)
    assert len(m) == 1 and m[0]["profit"] == 0 and m[0]["risk"] == 300 and m[0]["lots"] == 0.3 and m[0]["parts"] == 3
    assert dd.day_state(S, 15000, parts, START, 300)["taken"] == 1
    assert len(dd.merge_ideas([trade(1), trade(1, hours=2.2)])) == 2


def test_lots_split_over_the_targets():
    runner = dd.SPLITS["runner"]
    assert dd.split_lots(0.10, runner, 0.01, 0.01) == [(1, 0.02), (2, 0.03), (3, 0.05)]
    assert dd.split_lots(0.03, runner, 0.01, 0.01) == [(2, 0.01), (3, 0.02)]          # 20% of 0.03 is too small for TP1
    assert dd.split_lots(0.01, runner, 0.01, 0.01) == [(3, 0.01)]
    assert dd.split_lots(0.09, dd.SPLITS["thirds"], 0.01, 0.01) == [(1, 0.03), (2, 0.03), (3, 0.03)]
    assert dd.split_lots(0.05, dd.SPLITS["tp2"], 0.01, 0.01) == [(2, 0.05)]


def test_wrong_broker_value_gives_the_smaller_lot():
    mt5 = NS(ORDER_TYPE_BUY=0, ORDER_TYPE_SELL=1, order_calc_profit=lambda k, s, lots, a, b: (b - a) * 0.1)
    info = NS(name="USA100", currency_profit="USD", trade_contract_size=1.0)
    loss, warning = dd.loss_per_lot(mt5, info, "USD", "BUY", 26000, 25900)
    assert loss == 100 and "smaller lot" in warning
    mt5.order_calc_profit = lambda k, s, lots, a, b: b - a
    assert dd.loss_per_lot(mt5, info, "USD", "BUY", 26000, 25900) == (100, None)


# ------------------------------------------------------------------ the lab's own schedule, Classic

@pytest.fixture
def lab_folder(tmp_path, monkeypatch):
    from lab import ai, data
    monkeypatch.setattr(data, "LAB", tmp_path)
    monkeypatch.setattr(dd, "_lab_started", 0.0)
    monkeypatch.setattr(ai, "ENV", tmp_path / "none")                      # never the owner's real keys
    for k in ai.FROM_FILE:
        monkeypatch.delenv(k, raising=False)
    return data


def test_the_lab_looks_after_itself(lab_folder, monkeypatch):
    ago = lambda **k: (NOW - timedelta(**k)).isoformat()                    # noqa: E731
    res = lambda full, upd: lab_folder.write_json("results.json", {"updated": upd, "full": full, "tests": []})       # noqa: E731
    assert dd.lab_due(NOW) is None                                         # nothing there yet: the owner starts it
    res(ago(days=31), ago(hours=1))
    assert dd.lab_due(NOW) == ("test",)
    res(ago(days=3), ago(hours=1))
    assert dd.lab_due(NOW) == ("find",)
    lab_folder.write_json("auto.json", {"last": ago(days=2)})
    assert dd.lab_due(NOW) is None
    lab_folder.write_json("auto.json", {"last": ago(days=2), "retry": True})
    assert dd.lab_due(NOW) == ("find",)                                    # nothing could be read last time: try again
    lab_folder.write_json("auto.json", {"last": ago(days=2), "retry": False})
    lab_folder.write_json("auto.json", {"last": ago(days=2), "note": "No AI key is set, so no pages were read"})
    assert dd.lab_due(NOW) is None
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert dd.lab_due(NOW) == ("find",)                                    # a key was added: search now, not next week
    monkeypatch.delenv("GROQ_API_KEY")
    res(ago(days=3), ago(hours=30))
    assert dd.lab_due(NOW) == ("test", "--forward")


def test_old_bots_are_switched_off_once_only(lab_folder, monkeypatch):
    class Bots:
        paused, calls = False, []

        def set_paused(self, x):
            self.paused = x
            self.calls.append(x)

        def get_all_bots(self, user_id):
            return [{"status": "RUNNING", "execution_mode": "MT5"}, {"status": "STOPPED", "execution_mode": "PAPER"}]
    s = Bots()
    monkeypatch.setattr(dd, "_scheduler", lambda: s)
    dd.park_classic_once()
    assert s.paused and dd.classic_state(1) == {"on": False, "bots": 2, "started": 1, "mt5": 1}
    dd.classic_switch(dd.ClassicBody(on=True), {"id": 1})
    dd.park_classic_once()                                                 # a restart leaves the owner's choice alone
    assert not s.paused and s.calls == [True, False]


def test_a_pasted_strategy_needs_a_key_and_never_becomes_an_option(lab_folder, monkeypatch):
    seen = []
    monkeypatch.setattr(dd, "start_lab", lambda job, *a: seen.append((job, *a)) or True)
    for k in ("GEMINI_API_KEY", "GROQ_API_KEY", "LAB_OLLAMA"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(dd.HTTPException):
        dd.lab_read(dd.ReadBody(text="https://example.com/a"), {"id": 1})
    monkeypatch.setenv("GROQ_API_KEY", "x")
    dd.lab_read(dd.ReadBody(text="https://example.com/a"), {"id": 1})
    dd.lab_read(dd.ReadBody(text="--no-search buy the break of the high"), {"id": 1})
    assert seen[0] == ("read", "--link=https://example.com/a")
    assert seen[1][1].startswith("--text=") and (lab_folder.LAB / "data" / "pasted.txt").read_text().startswith("--no-search")


def test_live_prices_count_hand_trades_only(monkeypatch):
    import mt5_executor
    ticks = {"XAUUSD": NS(bid=3700.5), "BTCUSD": NS(bid=0.0)}
    mt5 = NS(symbol_info_tick=ticks.get, positions_get=lambda: [NS(magic=0, profit=50.0, swap=-1.5), NS(magic=771000001, profit=900.0, swap=0.0)])
    monkeypatch.setattr(mt5_executor, "ensure_connected", lambda: mt5)
    monkeypatch.setattr(mt5_executor, "broker_symbol", lambda s: s)
    assert dd.live({"id": 1}) == {"prices": {"XAUUSD": 3700.5}, "floating": 48.5, "open": 1}


def test_setup_alerts_late_once_and_with_a_reason(lab_folder, monkeypatch):
    import notifier
    at, out = 1798725600, []
    def row(price=100., target=106., done=False, hours=4):                                       # noqa: E306
        return [{"symbol": "XAUUSD", "ranges": [{"hours": hours, "price": price, "setup": {"side": "BUY", "entry": 100., "sl": 98., "mid": 103., "target": target, "at": at, "done": done}}]}]
    board = {"rows": row()}
    monkeypatch.setattr(dd, "range_board", lambda hours: [{**x, "ranges": [r for r in x["ranges"] if r["hours"] in hours]} for x in board["rows"]])
    monkeypatch.setattr(notifier, "deliver", lambda t, *k: out.append(t) or fail[0])
    fail, on, day = [None], {"range_alerts": True, "range_alerts_1h": False}, {"can_trade": True}
    when = lambda m: datetime.fromtimestamp(at + 60 * m, timezone.utc)                            # noqa: E731
    fresh = lambda: (lab_folder.LAB / "data" / "alerts.json").unlink(missing_ok=True)              # noqa: E731
    fail[0] = "HTTP 500"
    dd.setup_alerts(on, day, when(1)); dd.setup_alerts(on, day, when(2))                          # noqa: E702
    assert len(out) == 2 and len(dd.alert_log()["log"]) == 1 and dd.alert_log()["error"] == "HTTP 500"      # tried again, logged once
    fail[0] = None
    dd.setup_alerts(on, day, when(3)); dd.setup_alerts(on, day, when(4))                          # noqa: E702
    assert len(out) == 3 and "Late" not in out[-1] and dd.alert_log()["error"] is None
    fresh(); board["rows"] = row(price=101.)                                                      # noqa: E702
    dd.setup_alerts(on, day, when(60))
    assert len(out) == 4 and "Late" in out[-1] and "1.7R left" in out[-1] and dd.alert_log()["log"][0]["result"] == "sent late"
    fresh(); dd.setup_alerts(on, day, when(121)); board["rows"] = row(done=True); dd.setup_alerts(on, day, when(1))      # noqa: E702
    board["rows"] = row(price=105.); dd.setup_alerts(on, day, when(60))                           # noqa: E702
    board["rows"] = row(hours=1); dd.setup_alerts(on, day, when(1))                               # noqa: E702
    assert len(out) == 4 and not dd.alert_log()["log"]
    dd.setup_alerts({**on, "range_alerts_1h": True}, day, when(1))
    assert len(out) == 5
    fresh(); board["rows"] = row(target=100.5); dd.setup_alerts(on, day, when(1))                 # noqa: E702
    assert "too close" in dd.alert_log()["log"][0]["result"]
    fresh(); board["rows"] = row(); dd.setup_alerts(on, {"can_trade": False}, when(1))            # noqa: E702
    assert "finished" in dd.alert_log()["log"][0]["result"] and len(out) == 5


def test_order_flow_marks_at_the_edge_of_a_range(lab_folder, monkeypatch):
    import notifier
    import order_flow
    t = np.arange(10) * 900 + 9000
    z = lambda: np.zeros(10, int)                                                                  # noqa: E731
    f = {"t": t, "h": np.full(10, 101.), "l": np.full(10, 99.), "volume": np.ones(10), "absorbed": z(), "diverged": z(), "real": False}
    now = t[-1] + 60
    assert order_flow.mark_at(f, "SELL", t[3], 100., now) is None
    f["absorbed"][8] = -1
    assert order_flow.mark_at(f, "SELL", t[3], 100., now) == {"why": "heavy buying was absorbed", "at": int(t[8]), "real": False}
    assert order_flow.mark_at(f, "BUY", t[3], 100., now) is None                                   # it points the other way
    assert order_flow.mark_at(f, "SELL", t[3], 102., now) is None                                  # not beyond the level
    assert order_flow.mark_at(f, "SELL", t[3], 100., now + 3600) is None                           # old news
    out = []
    monkeypatch.setattr(notifier, "deliver", lambda text, kind, unproven: out.append((text, kind, unproven)))
    r = {"hours": 4, "side": "SELL", "price": 101., "high": 100., "low": 90., "began": 5, "closes_in": 4900, "setup": None, "mark": {"why": "heavy buying was absorbed", "at": 7, "real": False}}
    monkeypatch.setattr(dd, "range_board", lambda hours: [{"symbol": "XAUUSD", "ranges": [r]}])
    on, now = {"range_alerts": True, "flow_alerts": True}, datetime.now(timezone.utc)
    dd.setup_alerts({**on, "flow_alerts": False}, {"can_trade": True}, now)
    assert not out
    dd.setup_alerts(on, {"can_trade": True}, now); dd.setup_alerts(on, {"can_trade": True}, now)      # noqa: E702
    assert len(out) == 1 and out[0][1:] == ("signal", True) and "closes back below the high, in 1h 21m" in out[0][0]


def test_every_message_says_what_kind_it_is():
    import notifier
    assert notifier.header("signal", True) == "🛠 <b>TradeForge</b> │ 📈 <b>SIGNAL</b> · ⚠️ <b>UNPROVEN</b>\n"
    assert notifier.header("result").endswith("📊 <b>RESULT</b>\n") and notifier.event_kind("KILL_SWITCH") == "warning"


def test_a_telegram_problem_never_shows_the_token(monkeypatch):
    import notifier
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "5")
    def boom(text):                                                                                # noqa: E306
        raise RuntimeError("bad url bot123:abc")
    monkeypatch.setattr(notifier, "_post", boom)
    assert notifier.deliver("x") == "bad url bot***"
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "")
    assert "missing" in notifier.deliver("x")
