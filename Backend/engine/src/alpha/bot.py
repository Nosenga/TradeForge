"""
The bot: trades Alpha/config/system.yaml on the HFM demo account, once for every trading day.

    python -m alpha.bot                                 the real run
    python -m alpha.bot --dry-run                       every step, without sending or changing anything
    python -m alpha.bot --dry-run --as-of 2026-12-11    the same, as if that day had just closed
    python -m alpha.bot --dry-run --force pause         the same, with a risk limit of alpha/limits.py switched on

A day on HFM's clock ends at 17:00 New York time and the next one opens at 18:00. The real run
works from 01:05 to 07:00 HFM time, Monday to Friday, so its orders fill soon after the open that
the backtest trades at. HFM time is South African time from November to March, and an hour ahead
of it the rest of the year.

It stops without trading when the account isn't what Alpha/logs/state.json says it should be, or
when any price is missing. The signals are the backtest's own code. alpha/morning.py checks the
stops afterwards, and alpha/tick.py starts both when the schedule is on.
"""

import argparse
import csv
import json
import time
from dataclasses import dataclass, field

import pandas as pd

from alpha import account, alerts, kill, labels, limits, prices, signals, system, vix
from alpha import seen as saw
from alpha import settings as cfg

LOGS = cfg.HOME / "logs"
CALLS = cfg.HOME / "calls" / "fed"
OPENS, CLOSES = pd.Timedelta(hours=1, minutes=5), pd.Timedelta(hours=7)      # HFM time
LOCK_HOURS, MOST_OVER = 6, 1.05
RUN_COLUMNS = ["time", "session", "result", "core", "ai_call", "orders", "failed", "equity", "at_close"]
ORDER_COLUMNS = ["time", "session", "id", "part", "side", "ticker", "lots", "stop", "result", "fill", "ticket", "why", "limit"]


STEP = {"now": "start"}          # where the run is, so an alert can say where it failed


def step(name: str):
    STEP["now"] = name


class Stop(Exception):
    """The run can't go on. `alert` False means nothing is wrong, such as a holiday."""

    def __init__(self, why, alert=True):
        super().__init__(why)
        self.alert = alert


# ------------------------------------------------------------------ files

def now() -> str:
    return f"{pd.Timestamp.now():%Y-%m-%d %H:%M:%S}"


def alert(text: str):
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(LOGS / "alerts.log", "a", encoding="utf-8") as f:
        f.write(f"{now()} {text}\n")
    print(f"ALERT: {text}")
    tell(text)


def tell(text: str):
    """Send a message to my phone, once for each session. A failure is only written down."""
    from alpha.broker import server_now
    wrong = alerts.once(text, f"{server_now():%Y-%m-%d}", LOGS)
    if wrong:
        print(f"Phone: {wrong}")


def add_row(file, columns: list, row: dict):
    path = LOGS / file
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columns)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in columns})


def write_rules(sys: dict, session: str):
    """Keep system.yaml as it was from each session on, because alpha/replay.py has to follow the same rules."""
    path = LOGS / "rules.jsonl"
    old = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    if not old or json.loads(old[-1])["rules"] != sys:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"session": session, "rules": sys}) + "\n")


def read_state():
    path = LOGS / "state.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_json(file: str, content: dict):
    """Written beside the old file first, so a crash can't leave half a file."""
    part = LOGS / f"{file}.new"
    part.write_text(json.dumps(content, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    part.replace(LOGS / file)


def empty_state(login) -> dict:
    return {"login": login, "session": None, "equity": None, "high": None, "borrowing_stop": False, "core": [], "sleeves": {}}


class Lock:
    def __enter__(self):
        LOGS.mkdir(parents=True, exist_ok=True)
        self.path = LOGS / "run.lock"
        if self.path.exists() and time.time() - self.path.stat().st_mtime > LOCK_HOURS * 3600:
            self.path.unlink()
        try:
            self.path.open("x").close()
        except FileExistsError:
            raise Stop("another run is busy, or stopped halfway in the last 6 hours (Alpha/logs/run.lock)") from None

    def __exit__(self, *_):
        self.path.unlink(missing_ok=True)


# ------------------------------------------------------------------ step 3: does the account match?

def reconcile(state: dict, held: list, open_orders: list, stopped) -> list:
    """Compare the account with the state. Takes stopped-out sleeves off the state and returns notes.

    stopped(ticket): the price its stop filled at, or None.
    """
    have, notes, wrong = {p["ticket"]: p for p in held}, [], []
    parts = [("core", p) for p in state["core"]] + [(n, s["position"]) for n, s in state["sleeves"].items() if s["position"]]
    for name, p in parts:
        there = have.pop(p["ticket"], None)
        if there and there["long"] and there["ticker"] == p["ticker"] and abs(there["lots"] - p["lots"]) < 1e-6:
            continue
        fill = stopped(p["ticket"]) if there is None and name != "core" else None
        if fill is None:
            wrong.append(f"{name} should hold {p['lots']:g} lots of {p['ticker']} (position {p['ticket']}), the account has "
                         + (f"{there['lots']:g} lots of {there['ticker']}" if there else "nothing"))
        else:
            notes.append(f"{name}: its stop filled at {fill:,.2f}, so it's flat")
            state["sleeves"][name]["position"] = None
    wrong += [f"the bot didn't expect position {t} ({p['lots']:g} lots of {p['ticker']})" for t, p in have.items()]
    wrong += [f"the bot didn't place open order {o['ticket']} ({o['lots']:g} lots of {o['symbol']})" for o in open_orders]
    if wrong:
        raise Stop("the account isn't what the bot expects: " + "; ".join(wrong))
    return notes


# ------------------------------------------------------------------ steps 5 to 7: the signals

@dataclass
class Look:
    """Everything decided from the closes, before any sizes."""
    core: str
    filter_on: bool
    call: str                                     # what the log says about the AI call
    sleeves: dict = field(default_factory=dict)   # name -> {action: enter, exit, swap or none, signal: date}
    regime: list = field(default_factory=list)


def read_calls() -> list:
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(CALLS.glob("*.json"))]


def look(sys: dict, data: dict, fear, state: dict, calls: list, session) -> Look:
    """What the core holds and what each sleeve does at the open of `session`."""
    plan = account.core_plan(sys, data, fear=fear)
    out = Look(plan["hold"].iloc[-1], bool(plan["filter"].iloc[-1]) if "filter" in plan else False, "no active call")
    call = signals.live_call(calls, plan.index, session)
    if call:
        out.call = f"{call['action']} for {call['days']} days, saved {call['saved_at']}"
        if not sys.get("ai_layer"):
            out.call += " (seen, layer off)"
        elif out.filter_on:
            out.call += " (the market filter comes first)"
        else:
            out.core = call["action"]
    lines = {x["name"]: x for x in sys.get("sleeves") or []}
    for name in dict.fromkeys([*lines, *state["sleeves"]]):
        x, mine = lines.get(name), state["sleeves"].get(name, {"position": None, "signal": None})
        inside, action, signal = mine["position"], "none", mine["signal"]
        if not x or not x["enabled"]:
            action = "exit" if inside else "none"
        else:
            p = account.guarded(*system.signal_of(x), data)
            trade = p["trade"].iloc[-1]
            began = f"{p.index[int(trade) - 1]:%Y-%m-%d}" if p["hold"].iloc[-1] != cfg.CASH else None
            fresh = began is not None and trade == len(p) and began != signal
            if inside and began != signal:
                action = "swap" if fresh else "exit"
            elif not inside and fresh:
                action = "enter"
            if fresh:
                signal = began
        out.sleeves[name] = {"action": action, "signal": signal}
    for t, b in data.items():
        close = b["close"]
        wild = labels.wild_days(close, labels.MARKET_BARS).iloc[-1]
        out.regime.append({"ticker": t, "close": float(close.iloc[-1]), "day": f"{close.index[-1]:%Y-%m-%d}",
                           "line": float(labels.line(close, sys["core"]["line_days"]).iloc[-1]), "wild": bool(wild == 1)})
        out.regime[-1]["above"] = out.regime[-1]["close"] > out.regime[-1]["line"]
    return out


# ------------------------------------------------------------------ steps 8 and 9: sizes and risk

def order_id(session, side: str, ticker: str, ticket=None) -> str:
    """Short enough for MT5's comment. The part (core or a sleeve) is in the order's magic number."""
    return f"{pd.Timestamp(session):%y%m%d} {side[0].upper()} {ticker}" + (f" {ticket}" if ticket else "")


def plan_orders(sys: dict, seen: Look, state: dict, equity: float, close: dict, specs: dict, session, leverage=100, limit=None) -> tuple:
    """(orders, targets, alerts). Sells come first. The targets are shares of equity."""
    limit = limit or limits.Limits()
    orders, alerts, targets = [], [], {}
    day = f"{pd.Timestamp(session):%Y-%m-%d}"

    def sell(part, p, lots):
        orders.append({"id": order_id(day, "sell", p["ticker"], p["ticket"]), "part": part, "side": "sell", "ticker": p["ticker"],
                       "lots": lots, "ticket": p["ticket"], "all": lots >= p["lots"] - 1e-9})

    def buy(part, ticker, lots, target, **more):
        orders.append({"id": order_id(day, "buy", ticker), "part": part, "side": "buy", "ticker": ticker, "lots": lots, "target": target, **more})

    lines = {x["name"]: x for x in sys.get("sleeves") or []}
    if limit.sell_all:
        for part, p in [("core", p) for p in state["core"]] + [(n, s["position"]) for n, s in state["sleeves"].items() if s["position"]]:
            sell(part, p, p["lots"])
            orders[-1]["limit"] = limits.SELL
        return orders, targets, alerts
    inside = sys["funding"] == "inside" or limit.no_borrowing
    if not inside and leverage <= 1:
        inside = True
        alerts.append("this account can't borrow, so sleeve trades come out of the core")
    entries, slots, from_core = [], {}, 0.0         # from_core: the share that sleeve trades took out of the core
    for name, d in seen.sleeves.items():
        p = (state["sleeves"].get(name) or {}).get("position")
        if d["action"] in ("exit", "swap"):
            sell(name, p, p["lots"])
        elif p:
            slots[name] = p["share"]
            from_core += p["share"] if p.get("inside", sys["funding"] == "inside") else 0.0
        if d["action"] in ("enter", "swap") and not limit.no_entries:
            x = lines[name]
            wild = next(r["wild"] for r in seen.regime if r["ticker"] == x["ticker"])
            slots[name] = sys["slot"] * (0.5 if sys["size_rule"] and wild else 1)
            from_core += slots[name] if inside else 0.0
            entries.append((name, x, d["signal"]))

    share = 1 - from_core
    core = state["core"]
    if core and core[0]["ticker"] != seen.core:
        for p in core:
            sell("core", p, p["lots"])
        core = []
    if seen.core != cfg.CASH:
        t = seen.core
        targets["core"] = {"ticker": t, "share": share}
        want, have = specs[t].lots(share * equity, close[t]), round(sum(p["lots"] for p in core), 8)
        drifted = abs(specs[t].value(have, close[t]) / equity - share) > account.DRIFT
        if not core and not want:
            alerts.append(f"{share:.0%} of the account is less than the smallest order in {t}, so the core stays in cash")
        elif not core or drifted:
            more = round(want - have, 8)
            if more >= specs[t].lot_min - 1e-9:
                buy("core", t, more, share * equity)
            for p in reversed(core):
                cut = round(min(p["lots"], -more), 8)
                if cut >= specs[t].lot_min - 1e-9:
                    # what stays open can't be smaller than HFM's smallest position
                    sell("core", p, cut if p["lots"] - cut >= specs[t].lot_min - 1e-9 else p["lots"])
                    more = round(more + cut, 8)
    for name in slots:
        ticker = lines[name]["ticker"] if name in lines else state["sleeves"][name]["position"]["ticker"]
        targets[name] = {"ticker": ticker, "share": slots[name]}
    for name, x, signal in entries:
        t, target = x["ticker"], slots[name] * equity
        lots = specs[t].lots(target, close[t])
        if lots:
            buy(name, t, lots, target, stop=x["stop"], signal=signal, share=slots[name], inside=inside)
        else:
            alerts.append(f"{name}: {slots[name]:.0%} of the account is less than the smallest order in {t}, so it's skipped")

    most = 1 + sys["slot"] * len(slots)
    if sum(x["share"] for x in targets.values()) > most + 1e-9:
        raise Stop(f"the targets add up to more than {most:.0%} of the account")
    for o in [o for o in orders if o["side"] == "buy"]:
        after = o["lots"] + (sum(p["lots"] for p in core) if o["part"] == "core" else 0)
        if specs[o["ticker"]].value(after, close[o["ticker"]]) > MOST_OVER * o["target"]:
            orders.remove(o)
            alerts.append(f"{o['id']} would be more than 105% of its target, so it isn't sent")
    return sorted(orders, key=lambda o: o["side"] == "buy"), targets, alerts


def at_close(equity: float, held: list, specs: dict, close: dict) -> float:
    """What the account was worth at the last close, for alpha/replay.py. The run itself reads it after the next open."""
    return equity - sum(specs[p["ticker"]].value(p["lots"], p["now"] - close[p["ticker"]]) for p in held)


def compare(orders: list, plain: list, names: str) -> list:
    """Mark the orders that a limit changed, and return the ones it stopped. `plain` is the plan without limits."""
    key = lambda o: (o["part"], o["id"])
    before = {key(o): o["lots"] for o in plain}
    for o in orders:
        if before.get(key(o)) != o["lots"]:
            o["limit"] = names
    kept = {key(o) for o in orders}
    return [{**o, "limit": names} for o in plain if key(o) not in kept]


# ------------------------------------------------------------------ steps 10 and 11: send and write down

def apply(state: dict, order: dict, fill: dict):
    """Change the state for one order that filled."""
    part, sleeve = order["part"], order["part"] != "core"
    if order["side"] == "buy":
        p = {"ticker": order["ticker"], "ticket": fill["ticket"], "lots": fill["lots"], "price": fill["price"]}
        if sleeve:
            state["sleeves"][part] = {"signal": order["signal"], "position": {**p, "share": order["share"], "inside": order["inside"], "stop": fill.get("stop")}}
        else:
            state["core"].append(p)
        return
    mine = [state["sleeves"][part]["position"]] if sleeve else state["core"]
    p = next(p for p in mine if p["ticket"] == order["ticket"])
    p["lots"] = round(p["lots"] - fill["lots"], 8)
    if p["lots"] <= 1e-9:
        if sleeve:
            state["sleeves"][part]["position"] = None
        else:
            state["core"].remove(p)


def send_orders(broker, orders: list, state: dict, session, save, log, warn) -> int:
    """Send each order once and save the state after every fill. Returns how many failed."""
    failed, stuck = 0, set()
    for o in orders:
        row = {"time": now(), "session": session, **{k: o.get(k, "") for k in ("id", "part", "side", "ticker", "lots", "limit")}}
        if o["side"] == "buy" and o["part"] in stuck:
            r = {"ok": False, "why": "its old position is still open"}
        elif broker.placed(o):
            log({**row, "result": "skipped", "why": "already sent"})
            continue
        else:
            r = broker.send(o)
        if not r["ok"]:
            failed += 1
            stuck.add(o["part"])
            log({**row, "result": "failed", "why": r["why"]})
            warn(f"{o['part']}: the {o['side']} of {o['lots']:g} lots of {o['ticker']} failed ({r['why']})")
            continue
        if o["side"] == "buy" and o.get("stop"):
            r["stop"] = broker.stop_price(o["ticker"], r["price"], o["stop"])
        apply(state, o, r)
        save(state)
        log({**row, "lots": r["lots"], "stop": r.get("stop", ""), "result": "filled", "fill": r["price"], "ticket": r["ticket"]})
        if r["lots"] < o["lots"] - 1e-9:
            warn(f"{o['part']}: only {r['lots']:g} of {o['lots']:g} lots of {o['ticker']} filled")
            if o["side"] == "sell":
                stuck.add(o["part"])
        if r.get("stop"):
            why = broker.set_stop(o["ticker"], r["ticket"], r["stop"])
            if why:
                warn(f"{o['part']}: couldn't move its stop to {r['stop']:,.2f} ({why})")
    return failed


# ------------------------------------------------------------------ the run

def weekday(day, step: int) -> pd.Timestamp:
    return pd.Timestamp(day) + step * pd.offsets.BDay()


def saved_data(tickers: list, day):
    """The research prices up to `day`, when they reach that far."""
    if pd.Timestamp(day) > pd.Timestamp(cfg.load().data_end):
        return None
    return {t: b.loc[:pd.Timestamp(day)] for t, b in prices.bars(tickers).items()}


def used_tickers(sys: dict, state: dict) -> list:
    held = [p["ticker"] for p in state["core"]] + [s["position"]["ticker"] for s in state["sleeves"].values() if s["position"]]
    return list(dict.fromkeys([*account.tickers(sys), *held]))


def work(broker, dry: bool, as_of, say, force=None) -> dict:
    """Steps 2 to 11. Returns what the dashboard shows. `broker` None is a dry run without MT5.

    force: a risk limit to switch on, only for a dry run.
    """
    from alpha.broker import Spec, server_now
    step("rules and account")
    sys, warnings = system.load(), []

    def warn(text):
        warnings.append(text)
        say(f"would alert: {text}") if dry else alert(text)

    session = weekday(as_of, 1) if as_of else server_now().normalize()
    if not sys.get("sleeves") or not sys.get("funding"):
        sys = {**sys, "sleeves": [], "ai_layer": False, "funding": "on_top"}
        warn("system.yaml has no sleeves or funding, so the bot trades the core alone")
    if broker:
        a = broker.account()
        if a["trade_mode"] != "DEMO":
            raise Stop(f"this is a {a['trade_mode']} account, and the bot only trades demo accounts")
        if not a["hedging"]:
            raise Stop("this account adds positions together (netting). The bot needs a hedging demo account")
        held, waiting = broker.positions(), broker.open_orders()
    else:
        a = {"login": None, "equity": cfg.load().start_money, "currency": "USD", "leverage": 100}
        held, waiting = [], []

    if not as_of and (session.dayofweek > 4 or not broker.trades_today(sys["core"]["engine"], session)):
        raise Stop(f"{session:%A %d %B} isn't a trading day, or the market isn't open yet", alert=False)
    say(f"Session: {session:%a %d %b %Y}")

    step("comparing the account with state.json")
    state = (read_state() if broker else None) or empty_state(a["login"])
    if state["login"] != a["login"]:
        raise Stop("Alpha/logs/state.json belongs to another account")
    for note in reconcile(state, held, waiting, broker.stopped if broker else lambda t: None):
        say(note)
    say(f"Account: {a['equity']:,.2f} {a['currency']}, {len(held)} positions, as expected" if broker else
        f"Account: no MT5 connection, so this uses {a['equity']:,.0f} USD and no positions")

    step("risk limits")
    limit, found = limits.check(state, a["equity"], limits.tested_fall(), limits.pause_line(), force)
    for text in found:
        warn(text)
    if limit.bad_day is not None and not dry and limits.pause_line() is None:
        limits.write_pause(limit.pause)
        state.update(equity=a["equity"], high=limit.high)       # so that the same fall can't pause it again after a resume
        write_json("state.json", state)

    step("kill lines")
    out_now = kill.check(sys, state, a["equity"], held, broker, session, warn) if broker else []
    limit.core_line = bool(state.get("kill", {}).get("core_crossed"))
    if out_now:
        sys = {**sys, "sleeves": [{**x, "enabled": x["enabled"] and x["name"] not in out_now} for x in sys["sleeves"]]}
        if not dry:
            write_json("state.json", state)
            kill.switch_off(sys, out_now, state, session)

    try:
        seen, close = read_market(sys, state, broker, session, as_of, say, keep=not dry)
    except (Stop, RuntimeError) as e:
        if not limit.sell_all:
            raise
        warn(f"no signals today ({e}), but selling everything doesn't need them")
        seen, close = Look(cfg.CASH, False, "not read"), {p["ticker"]: p["now"] for p in held}

    step("order sizes")
    # without MT5 the lot sizes aren't known, so a dry run counts plain units
    specs = {t: broker.spec(t) if broker else Spec(1.0, 0.01, 0.01, 1e9) for t in close}
    was_worth = at_close(a["equity"], held, specs, close)
    plan = lambda which: plan_orders(sys, seen, state, a["equity"], close, specs, session, a["leverage"], which)
    orders, targets, alerts = plan(limit)
    blocked = compare(orders, plan(None)[0], limit.names) if limit.names else []
    for text in alerts:
        warn(text)
    show = [{**{k: o.get(k) for k in ("id", "part", "side", "ticker", "lots", "stop", "limit")},
             "value": specs[o["ticker"]].value(o["lots"], close[o["ticker"]])} for o in orders]
    for o in show:
        stop = f", stop {o['stop']:.0%} below the fill" if o["stop"] else ""
        why = f" (changed by: {o['limit']})" if o["limit"] else ""
        say(f"{'Would send' if dry else 'Order'}: {o['side']} {o['lots']:g} {'lots' if broker else 'units'} of {o['ticker']} for {o['part']}, "
            f"about {o['value']:,.0f} {a['currency']}{stop}{why}  [{o['id']}]")
    if dry and broker and not as_of:
        for o in orders:
            wrong = broker.check(o)
            say(f"MT5 check: it would {f'REFUSE this now: {wrong}' if wrong else 'take this order now'}  [{o['id']}]")
    for o in blocked:
        say(f"Not sent because of {o['limit']}: {o['side']} {o['lots']:g} {'lots' if broker else 'units'} of {o['ticker']} for {o['part']}")
    if not orders:
        say("No orders")
    failed, day = 0, f"{session:%Y-%m-%d}"
    if not dry:
        step("sending the orders")
        write_rules(sys, day)
        save = lambda s: write_json("state.json", s)
        log = lambda r: add_row("orders.csv", ORDER_COLUMNS, r)
        state.update(high=limit.high, borrowing_stop=limit.no_borrowing)
        save(state)
        for o in blocked:
            log({"time": now(), "session": day, **{k: o[k] for k in ("id", "part", "side", "ticker", "lots", "limit")}, "result": "blocked"})
        failed = send_orders(broker, orders, state, day, save, log, warn)
        a, held = broker.account(), broker.positions()
        state.update(session=day, equity=a["equity"], high=max(limit.high, a["equity"]))
        save(state)
    return {"time": now(), "session": day, "dry": dry, "connected": bool(broker), "currency": a["currency"], "equity": a["equity"],
            "at_close": was_worth, "killed": out_now, "core": seen.core,
            "filter_on": seen.filter_on, "ai_layer": bool(sys.get("ai_layer")), "call": seen.call, "regime": seen.regime, "line_days": sys["core"]["line_days"],
            "sleeves": {n: {**d, "position": (state["sleeves"].get(n) or {}).get("position")} for n, d in seen.sleeves.items()},
            "targets": targets, "orders": show, "positions": held, "alerts": warnings, "failed": failed, "limits": limit.names}


def read_market(sys: dict, state: dict, broker, session, as_of, say, keep=False) -> tuple:
    """Steps 4 to 7: (what the signals say, the last close of every ticker). Stops when a price is missing.

    keep: save the prices for alpha/replay.py.
    """
    step("prices")
    tickers = used_tickers(sys, state)
    data = saved_data(tickers, as_of) if as_of else None
    if data is None:
        if not broker:
            raise Stop("those prices need the MT5 connection")
        late = [] if as_of else [t for t in tickers if not broker.trades_today(t, session)]
        if late:
            raise Stop(f"no price today for {' '.join(late)}")
        data = broker.bars(tickers, as_of or session - pd.Timedelta(days=1))
    last = data[sys["core"]["engine"]].index[-1]
    if as_of and last != pd.Timestamp(as_of):
        raise Stop(f"{as_of} isn't a trading day for {sys['core']['engine']}")
    fear = None
    step("the VIX")
    if sys.get("filter"):
        need = f"{weekday(last, -1):%Y-%m-%d}"
        fear = vix.load(need) if as_of and last <= pd.Timestamp(cfg.load().data_end) else vix.live(need)
    say(f"Prices: up to {last:%a %d %b %Y}")
    if keep:
        try:
            saw.save(data, fear, session)
        except (OSError, ValueError) as e:       # only the replay needs it, so the run goes on
            say(f"Couldn't save the prices for the replay: {e}")

    step("signals")
    seen = look(sys, data, fear, state, read_calls(), session)
    for r in seen.regime:
        say(f"  {r['ticker']:8} {r['close']:>10,.2f}  {'above' if r['above'] else 'below'} its {sys['core']['line_days']}-day line, {'wild' if r['wild'] else 'calm'}")
    say(f"Core: {'cash' if seen.core == cfg.CASH else seen.core}{' (market filter on)' if seen.filter_on else ''}")
    for name, d in seen.sleeves.items():
        say(f"{name}: {'no change' if d['action'] == 'none' else 'exit and enter again' if d['action'] == 'swap' else d['action']}")
    say(f"AI call: {seen.call}")
    return seen, {t: float(b["close"].iloc[-1]) for t, b in data.items()}


def connect():
    from alpha.broker import Broker
    return Broker()


def dry_run(as_of=None, offline=False, say=print, force=None) -> dict:
    broker = None
    if not offline:
        try:
            broker = connect()
        except RuntimeError as e:
            if not as_of:
                raise Stop(f"{e}. Without MT5, add --as-of and a date", alert=False) from None
            say(f"MT5: {e}")
    return work(broker, True, as_of, say, force)


def real_run() -> int:
    from alpha import live_page
    from alpha.broker import server_now
    clock = server_now() - server_now().normalize()
    if not OPENS <= clock < CLOSES:
        print(f"The bot trades between 01:05 and 07:00 HFM time, and it's {server_now():%H:%M} there now. Use --dry-run to look.")
        return 1
    row = {"time": now(), "session": f"{server_now():%Y-%m-%d}"}
    try:
        with Lock():
            try:
                step("connecting to MT5")
                done = work(connect(), False, None, print)
                write_json("last_run.json", done)
                row |= {"result": "orders failed" if done["failed"] else "ok", "core": done["core"], "ai_call": done["call"],
                        "orders": len(done["orders"]), "failed": done["failed"], "equity": round(done["equity"], 2), "at_close": round(done["at_close"], 2)}
                tell(alerts.evening(done))
                if done["killed"]:
                    from alpha import overview
                    step("the tests of the rules without that sleeve")
                    overview.refresh()
            except Stop as e:
                row["result"] = f"stopped: {e}"
                alert(f"the run stopped at: {STEP['now']}. {e}") if e.alert else print(e)
            except Exception as e:                       # anything else must be seen too
                row["result"] = f"crashed: {type(e).__name__}: {e}"
                alert(f"the run crashed at: {STEP['now']} ({type(e).__name__}: {e})")
            add_row("runs.csv", RUN_COLUMNS, row)
            live_page.refresh()
    except Stop as e:
        alert(str(e))
        return 1
    return 0 if row["result"] == "ok" else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--as-of", help="a finished trading day, like 2026-12-11. Only with --dry-run")
    ap.add_argument("--force", choices=limits.FORCE, help="show what this risk limit would change. Only with --dry-run")
    args = ap.parse_args()
    if (args.as_of or args.force) and not args.dry_run:
        ap.error("--as-of and --force only work with --dry-run")
    if not args.dry_run:
        raise SystemExit(real_run())
    try:
        dry_run(args.as_of, force=args.force)
    except (Stop, RuntimeError) as e:
        raise SystemExit(f"Stopped: {e}")


if __name__ == "__main__":
    main()
