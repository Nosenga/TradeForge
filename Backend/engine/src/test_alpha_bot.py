"""ALPHA prompt 8: the bot's signals, sizes, orders, stops and checks, on a pretend broker."""

import json
import types

import pandas as pd
import pytest

import mt5_executor
import risk_guard
from alpha import account, bot, broker, limits, live_page, morning, prices, signals, system, vix
from alpha import settings as cfg

HAVE_PRICES = cfg.PRICES.exists() and vix.FILE.exists()
needs_prices = pytest.mark.skipif(not HAVE_PRICES, reason="needs Alpha/data")
SLEEVE = {"name": "USA500 dip-buy", "ticker": "USA500", "family": "DIP-BUY", "enabled": True, "rsi_below": 10,
          "exit_above_avg_days": 5, "max_days": 10, "stop": 0.08}
RULES = {"core": {"engine": "USA100", "safe": "XAUUSD", "line_days": 200}, "funding": "on_top", "slot": 0.2, "margin_rate": 0.0,
         "size_rule": False, "ai_layer": False, "cost_per_fill": 0.0005, "sleeves": [SLEEVE], "filter": {"hold": "CASH", "days": 5, "lookback": 365}}
CLOSE = {"USA100": 25_000.0, "XAUUSD": 4_000.0, "USA500": 7_000.0}
SPECS = {"USA100": broker.Spec(1.0, 0.1, 0.1, 100), "XAUUSD": broker.Spec(100.0, 0.01, 0.01, 50), "USA500": broker.Spec(1.0, 0.1, 0.1, 100)}
DAY = "2026-12-14"


class Pretend:
    """An HFM demo account that fills every order at the close plus a little."""

    def __init__(self, equity=100_000.0, mode="DEMO"):
        self.equity, self.mode, self.held, self.sent, self.refuse, self.stops_hit = equity, mode, [], [], set(), {}
        self.waiting, self.open, self.ids = [], True, set()

    def account(self):
        return {"login": 1, "trade_mode": self.mode, "equity": self.equity, "currency": "USD", "leverage": 200, "hedging": True}

    def positions(self):
        return [dict(p) for p in self.held]

    def open_orders(self):
        return self.waiting

    def stopped(self, ticket):
        return self.stops_hit.get(ticket)

    def deals(self, since):
        return []

    def spec(self, ticker):
        return SPECS[ticker]

    def check(self, order):
        return "10015 Invalid price" if order["ticker"] in self.refuse else ""

    def placed(self, order):
        return (order["part"], order["id"]) in self.ids

    def trades_today(self, ticker, session):
        return self.open

    def send(self, o):
        if o["ticker"] in self.refuse:
            return {"ok": False, "why": "10019 No money"}
        self.sent.append(o)
        self.ids.add((o["part"], o["id"]))
        price = CLOSE[o["ticker"]] + 1
        if o["side"] == "buy":
            ticket = 100 + len(self.sent)
            self.held.append({"ticket": ticket, "ticker": o["ticker"], "lots": o["lots"], "price": price, "now": price, "stop": 0.0,
                              "profit": 0.0, "magic": 0, "comment": o["id"], "long": True})
        else:
            ticket = o["ticket"]
            p = next(p for p in self.held if p["ticket"] == ticket)
            p["lots"] = round(p["lots"] - o["lots"], 8)
            self.held = [p for p in self.held if p["lots"] > 1e-9]
        return {"ok": True, "price": price, "lots": o["lots"], "ticket": ticket}

    def stop_price(self, ticker, price, share):
        return round(price * (1 - share), 2)

    def set_stop(self, ticker, ticket, level):
        next(p for p in self.held if p["ticket"] == ticket)["stop"] = level
        return ""


def seen(core="USA100", **sleeves):
    return bot.Look(core, False, "no active call", {n.replace("_", " "): d for n, d in sleeves.items()},
                    [{"ticker": t, "wild": False} for t in CLOSE])


def orders_for(look, state, equity=100_000.0, last=None, **rules):
    limit, _ = limits.check({**state, "equity": last}, equity, 0.25, None)
    return bot.plan_orders({**RULES, **rules}, look, state, equity, CLOSE, SPECS, DAY, limit=limit)


ENTER = {"USA500 dip-buy": {"action": "enter", "signal": "2026-12-11"}}


def enter(core="USA100"):
    return bot.Look(core, False, "", dict(ENTER), [{"ticker": t, "wild": False} for t in CLOSE])


# ------------------------------------------------------------------ signals

@needs_prices
def test_signals_match_the_backtest_on_the_last_60_days():
    sys = system.load()
    data, fear = prices.bars(account.tickers(sys)), vix.load()
    days = data[sys["core"]["engine"]].index
    first = days[-160]                             # early enough to be out of any trade the backtest began before the bot
    r = account.run(sys, start=first, data=data)
    state, seen_sleeve = bot.empty_state(1), 0
    for i in range(len(days) - 160, len(days)):
        today, before = days[i], days[i - 1]
        cut = {t: b.loc[:before] for t, b in data.items()}
        found = bot.look(sys, cut, fear.loc[:bot.weekday(before, -1)], state, [], today)
        for name, d in found.sleeves.items():
            if d["action"] in ("exit", "swap"):
                state["sleeves"][name]["position"] = None
            if d["action"] in ("enter", "swap"):
                state["sleeves"][name] = {"signal": d["signal"], "position": {"ticker": "x", "day": today}}
        if i < len(days) - 60:
            continue
        core = r.trades[(r.trades["name"] == "core") & (r.trades["entry_date"] <= today)
                        & ((r.trades["exit_date"] > today) | (r.trades["reason"] == "still open"))]
        assert found.core == (core["ticker"].iloc[0] if len(core) else cfg.CASH), today
        for x in account.active(sys):
            t = r.trades[(r.trades["name"] == x["name"]) & (r.trades["entry_date"] <= today)
                         & ((r.trades["exit_date"] > today) | r.trades["reason"].isin(["still open", "stop"]) & (r.trades["exit_date"] >= today))]
            inside = state["sleeves"].get(x["name"], {}).get("position")
            assert bool(inside) == bool(len(t)), (x["name"], today)
            seen_sleeve += bool(inside)
    assert seen_sleeve > 5                         # the test did see the sleeve trade


# ------------------------------------------------------------------ sizes and risk

def test_sizes_round_down_and_a_sleeve_goes_on_top():
    orders, targets, alerts = orders_for(enter(), bot.empty_state(1))
    assert [(o["side"], o["ticker"], o["lots"]) for o in orders] == [("buy", "USA100", 4.0), ("buy", "USA500", 2.8)]
    assert sum(t["share"] for t in targets.values()) == pytest.approx(1.2) and not alerts
    orders, targets, _ = orders_for(enter(), bot.empty_state(1), funding="inside")
    assert orders[0]["lots"] == 3.2 and sum(t["share"] for t in targets.values()) == pytest.approx(1.0)


def test_an_account_that_is_too_small_buys_nothing_and_says_so():
    orders, _, alerts = orders_for(enter(), bot.empty_state(1), equity=80.0)
    assert not orders and len(alerts) == 2


def held(ticker, lots, ticket=5):
    return {"ticker": ticker, "ticket": ticket, "lots": lots, "price": 1.0}


def test_core_switch_drift_and_no_change():
    state = {**bot.empty_state(1), "core": [held("XAUUSD", 0.25)]}
    assert [(o["side"], o["ticker"]) for o in orders_for(seen(), state)[0]] == [("sell", "XAUUSD"), ("buy", "USA100")]
    assert not orders_for(seen(), {**state, "core": [held("USA100", 3.9)]})[0]
    assert [(o["side"], o["lots"]) for o in orders_for(seen(), {**state, "core": [held("USA100", 3.0)]})[0]] == [("buy", 1.0)]
    assert [(o["side"], o["lots"]) for o in orders_for(seen(), {**state, "core": [held("USA100", 5.0)]})[0]] == [("sell", 1.0)]
    assert [o["side"] for o in orders_for(seen(cfg.CASH), {**state, "core": [held("USA100", 4.0)]})[0]] == ["sell"]


def test_after_a_3_percent_fall_no_new_sleeve_trades():
    orders, _, _ = orders_for(enter(), bot.empty_state(1), last=104_000.0)
    assert [o["part"] for o in orders] == ["core"]


# ------------------------------------------------------------------ orders

def go(b, state, look):
    log, warned = [], []
    orders, _, _ = bot.plan_orders(RULES, look, state, b.equity, CLOSE, SPECS, DAY)
    failed = bot.send_orders(b, orders, state, DAY, lambda s: None, log.append, warned.append)
    return failed, log, warned


def test_running_the_order_step_twice_sends_nothing_the_second_time():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())
    assert len(b.sent) == 2 and b.held[1]["stop"] == round(7001 * 0.92, 2) == state["sleeves"]["USA500 dip-buy"]["position"]["stop"]
    bot.reconcile(state, b.positions(), [], b.stopped)
    go(b, state, enter())                                   # with the state it saved
    assert len(b.sent) == 2
    _, log, _ = go(b, bot.empty_state(1), enter())          # and even when that state is lost
    assert len(b.sent) == 2 and [r["result"] for r in log] == ["skipped", "skipped"]


def test_a_failed_sell_stops_the_buy_that_replaces_it():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, seen("XAUUSD"))
    b.refuse = {"XAUUSD"}
    failed, _, warned = go(b, state, seen("USA100"))
    assert failed == 2 and len(b.sent) == 1 and len(warned) == 2 and state["core"][0]["ticker"] == "XAUUSD"
    b.refuse = set()
    go(b, state, seen("USA100"))                            # a rerun finishes the job
    assert [p["ticker"] for p in b.held] == ["USA100"] == [p["ticker"] for p in state["core"]]


def test_exit_and_a_switched_off_sleeve():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())
    go(b, state, bot.Look("USA100", False, "", {"USA500 dip-buy": {"action": "exit", "signal": "2026-12-11"}}, enter().regime))
    assert [p["ticker"] for p in b.held] == ["USA100"] and state["sleeves"]["USA500 dip-buy"] == {"signal": "2026-12-11", "position": None}


@needs_prices
def test_a_disabled_sleeve_is_closed():
    data, fear = prices.bars(["USA100", "XAUUSD", "USA500"]), vix.load()
    state = {**bot.empty_state(1), "sleeves": {SLEEVE["name"]: {"signal": "2026-12-01", "position": held("USA500", 1)}}}
    found = bot.look({**RULES, "sleeves": [{**SLEEVE, "enabled": False}]}, data, fear, state, [], DAY)
    assert found.sleeves[SLEEVE["name"]]["action"] == "exit"
    assert bot.look({**RULES, "sleeves": []}, data, fear, state, [], DAY).sleeves[SLEEVE["name"]]["action"] == "exit"


# ------------------------------------------------------------------ reconcile and the morning check

def test_reconcile():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())
    ticket = state["sleeves"]["USA500 dip-buy"]["position"]["ticket"]
    b.held = [p for p in b.held if p["ticket"] != ticket]
    with pytest.raises(bot.Stop, match="has nothing"):      # gone, and not by its stop
        bot.reconcile(json.loads(json.dumps(state)), b.positions(), [], b.stopped)
    b.stops_hit = {ticket: 6440.0}
    assert "stop filled" in bot.reconcile(state, b.positions(), [], b.stopped)[0]
    assert state["sleeves"]["USA500 dip-buy"]["position"] is None
    with pytest.raises(bot.Stop, match="didn't expect"):
        bot.reconcile(bot.empty_state(1), b.positions(), [], b.stopped)
    with pytest.raises(bot.Stop, match="open order"):
        bot.reconcile(state, b.positions(), [{"ticket": 9, "lots": 1.0, "symbol": "USA30"}], b.stopped)


def test_morning_puts_a_missing_stop_back_and_reports_failed_orders():
    b, state = Pretend(), bot.empty_state(1)
    go(b, state, enter())
    level = b.held[1]["stop"]
    b.held[1]["stop"] = 0.0
    rows = pd.DataFrame([{"session": DAY, "part": "core", "side": "buy", "ticker": "USA100", "result": "failed", "why": "No money"}])
    found = morning.check(b, state, DAY, rows)
    assert b.held[1]["stop"] == level and [bad for _, bad in found] == [False, True]
    assert morning.check(b, state, DAY, rows.iloc[:0]) == []


# ------------------------------------------------------------------ whole runs

@pytest.fixture
def home(tmp_path, monkeypatch):
    """The bot at 01:30 HFM time on Monday 14 December 2026, with its files in a temporary folder."""
    b = Pretend()
    monkeypatch.setattr(bot, "LOGS", tmp_path)
    monkeypatch.setattr(limits, "PAUSE", tmp_path / "PAUSE")
    monkeypatch.setattr(bot, "connect", lambda: b)
    monkeypatch.setattr(broker, "server_now", lambda: pd.Timestamp(f"{DAY} 01:30"))
    monkeypatch.setattr(vix, "live", lambda need: vix.load(need))
    monkeypatch.setattr(live_page, "refresh", lambda: None)
    b.bars = lambda tickers, until: {t: x.loc[:until] for t, x in prices.bars(tickers).items()}
    b.folder = tmp_path
    return b


@needs_prices
def test_the_real_run_trades_once_and_a_dry_run_changes_nothing(home):
    said = []
    out = bot.dry_run(say=said.append)
    assert out["orders"][0]["ticker"] == "XAUUSD" and not home.sent and not list(home.folder.iterdir())
    assert any(x.startswith("MT5 check: it would take this order now") for x in said)
    home.refuse = {"XAUUSD"}
    bot.dry_run(say=said.append)
    assert "REFUSE this now: 10015 Invalid price" in said[-1] and not home.sent
    home.refuse = set()
    assert bot.real_run() == 0 and [o["ticker"] for o in home.sent] == ["XAUUSD"]
    assert {f.name for f in home.folder.iterdir()} == {"state.json", "seen_prices.csv", "orders.csv", "runs.csv", "last_run.json", "rules.jsonl"}
    assert bot.real_run() == 0 and len(home.sent) == 1 and len(pd.read_csv(home.folder / "runs.csv")) == 2


@needs_prices
@pytest.mark.parametrize("change, says", [({"mode": "REAL"}, "only trades demo"), ({"open": False}, "isn't a trading day"),
                                          ({"waiting": [{"ticket": 9, "lots": 1.0, "symbol": "USA30"}]}, "open order")])
def test_the_real_run_stops_without_trading(home, change, says):
    for k, v in change.items():
        setattr(home, k, v)
    assert bot.real_run() == 1 and not home.sent and not (home.folder / "run.lock").exists()
    assert says in pd.read_csv(home.folder / "runs.csv")["result"][0]


def test_only_in_its_hours_and_only_one_at_a_time(home, monkeypatch):
    (home.folder / "run.lock").touch()
    assert bot.real_run() == 1 and "another run" in (home.folder / "alerts.log").read_text()
    monkeypatch.setattr(broker, "server_now", lambda: pd.Timestamp(f"{DAY} 07:00"))
    assert bot.real_run() == 1 and not (home.folder / "runs.csv").exists()


def test_real_accounts_and_the_kill_switch():
    on = risk_guard.RiskLimits(live_trading_enabled=True)
    assert risk_guard.check_alpha({"trade_mode": "DEMO"}, on)
    assert not risk_guard.check_alpha({"trade_mode": "REAL"}, on) and not risk_guard.check_alpha({}, on)
    assert not risk_guard.check_alpha({"trade_mode": "DEMO"}, risk_guard.RiskLimits())


# ------------------------------------------------------------------ AI calls

def test_ai_call_covers_the_sessions_after_it_was_saved():
    days = pd.bdate_range("2026-11-02", "2026-12-31")
    covered = lambda calls: [f"{d:%m-%d}" for d in days if signals.live_call(calls, days, d)]
    call = {"saved_at": "2026-12-09T16:00:00", "action": "CASH", "days": 5}
    assert covered([call]) == ["12-10", "12-11", "12-14", "12-15", "12-16"]                      # Thursday's session opens at 18:00 on Wednesday
    assert covered([{**call, "saved_at": "2026-12-09T18:30:00"}])[0] == "12-11"                  # saved after that open
    assert covered([{**call, "saved_at": "2026-12-09T21:00:00+00:00"}])[0] == "12-10"            # 16:00 in New York
    assert covered([{**call, "action": "hold", "days": 0}]) == []
    newer = {"saved_at": "2026-12-11T12:00:00", "action": "USA100", "days": 5}
    assert signals.live_call([newer, call], days, "2026-12-14")["action"] == "USA100"
    assert covered([call, {**newer, "action": "hold", "days": 0}]) == ["12-10", "12-11"]


@needs_prices
def test_ai_call_only_moves_the_core_when_the_layer_is_on():
    data, fear, state = prices.bars(["USA100", "XAUUSD", "USA500"]), vix.load(), bot.empty_state(1)
    call = [{"saved_at": "2026-12-11T10:00:00", "action": "USA100", "days": 5}]
    plain = bot.look(RULES, data, fear, state, [], DAY)
    off = bot.look(RULES, data, fear, state, call, DAY)
    on = bot.look({**RULES, "ai_layer": True}, data, fear, state, call, DAY)
    assert plain.core == off.core == "XAUUSD" and "layer off" in off.call and off.sleeves == plain.sleeves
    assert on.core == "USA100" and on.sleeves == plain.sleeves


# ------------------------------------------------------------------ the MT5 side

class FakeMT5:
    """Just enough of the MetaTrader5 package to see what the bot asks of it."""
    TRADE_ACTION_DEAL, TRADE_ACTION_PENDING, TRADE_ACTION_SLTP, TRADE_ACTION_REMOVE = 1, 5, 6, 8
    ORDER_TYPE_BUY, ORDER_TYPE_SELL, ORDER_TYPE_BUY_LIMIT, POSITION_TYPE_BUY = 0, 1, 2, 0
    ORDER_TIME_GTC, ORDER_TIME_DAY, ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 0, 1, 2
    ORDER_STATE_FILLED, ORDER_STATE_PARTIAL, DEAL_ENTRY_IN = 4, 3, 0

    def __init__(self):
        self.calc_mode, self.names = 3, {"USA30", "USA100", "USA500", "XAUUSD", "#BTCUSD"}
        self.asked, self.held, self.waiting, self.history, self.mode, self.contract, self.quiet = [], [], [], [], 0, 1.0, 0
        self.step, self.price = 0.01, 100.0

    def terminal_info(self):
        return object()

    def last_error(self):
        return (0, "")

    def account_info(self):
        return types.SimpleNamespace(login=7, server="Demo", currency="USD", trade_mode=self.mode, balance=1.0, equity=1.0, margin_free=1.0,
                                     leverage=200, margin=0.0, margin_mode=2)

    def symbol_select(self, *_):
        return True

    def symbol_info(self, name):
        return types.SimpleNamespace(visible=True, digits=2, filling_mode=2, expiration_mode=15, trade_tick_size=self.step, trade_tick_value=0.01,
                                     volume_min=0.1, volume_step=0.1, volume_max=50.0, trade_contract_size=1.0, trade_calc_mode=self.calc_mode) if name in self.names else None

    def order_calc_profit(self, action, name, lots, bought, sold):
        return (sold - bought) * lots * self.contract

    def symbol_info_tick(self, name):
        self.quiet -= 1
        return types.SimpleNamespace(bid=self.price, ask=self.price + 0.5) if self.quiet < 0 else None

    def positions_get(self, **_):
        return tuple(self.held)

    def orders_get(self):
        return tuple(self.waiting)

    def history_orders_get(self, *_):
        return tuple(self.history)

    def order_check(self, r):
        return types.SimpleNamespace(retcode=10015 if self.off(r) else 0, comment="Invalid price" if self.off(r) else "Done")

    def off(self, r):
        """HFM refuses a price or stop between two steps."""
        return any(abs(r[k] / self.step - round(r[k] / self.step)) > 1e-6 for k in ("price", "sl") if k in r and (k == "sl" or r["action"] == self.TRADE_ACTION_PENDING))

    def order_send(self, r):
        self.asked.append(r)
        if self.off(r):
            return types.SimpleNamespace(retcode=10015, comment="Invalid price")
        if r["action"] == self.TRADE_ACTION_PENDING:
            self.waiting = [types.SimpleNamespace(ticket=3, symbol=r["symbol"], volume_current=r["volume"], price_open=r["price"], magic=r["magic"])]
        if r["action"] == self.TRADE_ACTION_REMOVE:
            self.waiting = []
        if r["action"] == self.TRADE_ACTION_DEAL and "position" not in r:
            self.held.append(types.SimpleNamespace(ticket=3, magic=r["magic"], comment=r["comment"], price_open=100.6, volume=r["volume"]))
        return types.SimpleNamespace(retcode=10009, comment="", price=100.5, volume=r.get("volume", 0.0), order=3)


@pytest.fixture
def mt5(monkeypatch):
    fake = FakeMT5()
    monkeypatch.setattr(mt5_executor, "_mt5", fake)
    monkeypatch.setattr(mt5_executor, "_login_error", "")
    monkeypatch.setattr(broker.keys_check, "missing", lambda: [])
    for k, v in {"LOGIN": "7", "PASSWORD": "x", "SERVER": "Demo", "PATH": "p"}.items():
        monkeypatch.setenv(f"MT5_{k}", v)
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    return fake


def test_a_buy_carries_its_id_and_stop_and_is_found_again(mt5):
    b = broker.Broker()
    o = {"id": bot.order_id(DAY, "buy", "USA500"), "part": "USA500 dip-buy", "side": "buy", "ticker": "USA500", "lots": 2.0, "stop": 0.08}
    assert not b.placed(o)
    r = b.send(o)
    asked = mt5.asked[0]
    assert r == {"ok": True, "price": 100.6, "lots": 2.0, "ticket": 3}
    assert asked["sl"] == 92.46 and asked["comment"] == "261214 B USA500" and broker.MAGIC <= asked["magic"] < broker.MAGIC + 1_000_000
    assert b.placed(o) and not b.placed({**o, "part": "core"})
    b.send({**o, "side": "sell", "ticket": 3})
    assert mt5.asked[1]["position"] == 3 and mt5.asked[1]["type"] == mt5.ORDER_TYPE_SELL and "sl" not in mt5.asked[1]


def test_no_order_leaves_for_a_real_account_or_with_the_switch_off(mt5, monkeypatch):
    b = broker.Broker()
    o = {"id": "x", "part": "core", "side": "buy", "ticker": "USA100", "lots": 1.0}
    mt5.mode = 2
    with pytest.raises(RuntimeError, match="DEMO"):
        b.send(o)
    mt5.mode = 0
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "false")
    with pytest.raises(RuntimeError, match="switched off"):
        b.send(o)
    assert not mt5.asked


def test_the_test_order_is_far_away_and_canceled(mt5):
    assert broker.Broker().test_order("USA30") == "placed and canceled"
    assert mt5.asked[0]["price"] == 50.0 and mt5.asked[0]["volume"] == 0.1 and not mt5.waiting


def test_prices_and_stops_land_on_hfms_price_steps(mt5):
    mt5.step, mt5.price = 1.0, 48777.7                       # USA30 has 2 decimals, but moves a whole point at a time
    b = broker.Broker()
    assert b.test_order("USA30") == "placed and canceled" and mt5.asked[0]["price"] == 24388.0
    mt5.step, mt5.price = 0.1, 7432.71                       # half a step too low is a stop that HFM refuses
    o = {"id": "x", "part": "USA500 dip-buy", "side": "buy", "ticker": "USA500", "lots": 2.0, "stop": 0.08}
    assert b.check(o) == "" and b.send(o)["ok"] and mt5.asked[-1]["sl"] == 6838.5
    assert b.set_stop("USA500", 3, b.stop_price("USA500", 7433.21, 0.08)) == ""
    assert b.set_stop("USA500", 3, 6838.55) == "10015 Invalid price"


def test_a_refused_test_order_says_what_was_asked(mt5):
    mt5.off = lambda r: True
    assert "10015 Invalid price (asked 50.00, bid 100.00, ask 100.50, price step 0.01, 2 decimals)" in broker.Broker().test_order("USA30")


def test_a_check_sends_nothing(mt5):
    b = broker.Broker()
    o = {"id": "x", "part": "core", "side": "buy", "ticker": "XAUUSD", "lots": 0.2}
    assert b.check(o) == "" and "no symbol" in b.check({**o, "ticker": "GER40"}) and not mt5.asked
    mt5.off = lambda r: True
    assert b.check(o) == "10015 Invalid price" and not mt5.asked


def test_trades_the_bot_did_not_place_are_left_alone(mt5):
    b, row = broker.Broker(), dict(symbol="XAUUSD", volume=0.01, price_open=1.0, price_current=1.0, sl=0.0, profit=0.0, swap=0.0, comment="", type=0)
    mt5.held = [types.SimpleNamespace(ticket=i, magic=m, **row) for i, m in enumerate((0, 770077, broker.magic("core")))]
    mt5.waiting = [types.SimpleNamespace(ticket=9, magic=0, symbol="USA30", volume_current=1.0, price_open=1.0)]
    assert [p["ticket"] for p in b.positions()] == [2] and b.open_orders() == [] and b.others() == 3
    with pytest.raises(bot.Stop, match="didn't expect position 2 "):       # its own, but not in its state
        bot.reconcile(bot.empty_state(7), b.positions(), b.open_orders(), b.stopped)
    bot.reconcile({**bot.empty_state(7), "core": [{"ticker": "XAUUSD", "ticket": 2, "lots": 0.01}]}, b.positions(), b.open_orders(), b.stopped)


def test_the_account_check_prints_what_fits(mt5, monkeypatch, capsys):
    mt5.copy_rates_from_pos = lambda *_: [{"close": 100.0}]
    mt5.TIMEFRAME_D1 = 1
    mt5.account_info = lambda real=mt5.account_info: types.SimpleNamespace(**{**vars(real()), "equity": 155.0})
    monkeypatch.setattr("sys.argv", ["broker"])
    monkeypatch.setattr(mt5_executor, "shutdown", lambda: None)
    broker.main()
    said = capsys.readouterr().out
    assert "wants 100% of the account and can hold 97% (1.5 lots)" in said and "wants 20% of the account and can hold 19% (0.3 lots)" in said


def test_a_contract_with_two_values_is_not_traded(mt5):
    b = broker.Broker()
    assert b.spec("USA500").per_point == 1.0
    mt5.contract = 0.1
    with pytest.raises(RuntimeError, match="two values for one lot of USA500"):
        b.spec("USA500")
    mt5.calc_mode = 2                                      # profit comes from the contract size alone, so that is the right one
    assert b.spec("USA500").per_point == 0.1


def test_a_test_order_can_use_crypto(mt5):
    assert broker.Broker().test_order("btcusd") == "placed and canceled" and mt5.asked[0]["symbol"] == "#BTCUSD"
    assert "no symbol NOPE" in broker.Broker().test_order("NOPE")


def test_a_late_first_price_is_waited_for(mt5, monkeypatch):
    monkeypatch.setattr(broker.time, "sleep", lambda s: None)
    mt5.quiet = 2
    assert broker.Broker().test_order("USA30") == "placed and canceled"
    mt5.quiet = 99
    assert "no price for USA30. The market may be closed" in broker.Broker().test_order("USA30")


def test_order_ids_fit_in_an_mt5_comment():
    assert max(len(bot.order_id(DAY, "sell", t, 1234567890)) for t in cfg.instruments()) <= 31


# ------------------------------------------------------------------ the VIX

def test_live_vix_falls_back_and_refuses_a_missing_day(tmp_path, monkeypatch):
    pages = {vix.URL: "observation_date,VIXCLS\n2026-12-09,17.1\n2026-12-10,.\n",
             vix.CBOE: "DATE,OPEN,HIGH,LOW,CLOSE\n12/10/2026,1,1,1,18.5\n12/11/2026,1,1,1,19.5\n"}
    monkeypatch.setattr(vix, "LIVE", tmp_path / "v.csv")
    monkeypatch.setattr(vix.requests, "get", lambda url, timeout: types.SimpleNamespace(text=pages[url], raise_for_status=lambda: None))
    assert vix.live("2026-12-10")["vix"].tolist() == [18.5]          # FRED lists the day without a value, CBOE has it
    assert vix.live("2026-12-11")["vix"].tolist() == [18.5, 19.5]    # FRED is late
    with pytest.raises(RuntimeError, match="no VIX for 2026-12-14"):
        vix.live("2026-12-14")


@pytest.mark.parametrize("need, before", [("2026-12-25", "2026-12-24"), ("2027-01-01", "2026-12-31"), ("2027-03-26", "2027-03-25")])
@pytest.mark.parametrize("listed", ["", "{need},.\n"])
def test_a_day_that_never_gets_a_vix_needs_the_day_before(tmp_path, monkeypatch, need, before, listed):
    page = {"text": f"observation_date,VIXCLS\n2026-12-23,16.0\n{before},17.5\n" + listed.format(need=need)}
    monkeypatch.setattr(vix, "LIVE", tmp_path / "v.csv")
    monkeypatch.setattr(vix.requests, "get", lambda url, timeout: types.SimpleNamespace(**page, raise_for_status=lambda: None))
    assert vix.live(need)["vix"].tolist() == [16.0, 17.5]
    page["text"] = "observation_date,VIXCLS\n2026-12-23,16.0\n"                 # the day before is late too, so it still stops
    with pytest.raises(RuntimeError, match=f"no VIX for {before}"):
        vix.live(need)


def test_on_other_us_holidays_the_vix_is_needed(tmp_path, monkeypatch):
    text = "observation_date,VIXCLS\n2026-11-25,16.0\n2026-11-26,.\n"          # Thanksgiving has a value every year since 2022
    monkeypatch.setattr(vix.requests, "get", lambda url, timeout: types.SimpleNamespace(text=text, raise_for_status=lambda: None))
    with pytest.raises(RuntimeError, match="no VIX for 2026-11-26"):
        vix.live("2026-11-26")


@needs_prices
def test_the_days_without_a_vix_match_its_history():
    days = pd.bdate_range("2022-06-01", cfg.load().data_end)
    missing = days.difference(vix.load().index)
    assert list(missing) == [d for d in days if vix.last_with_value(d) != d]
