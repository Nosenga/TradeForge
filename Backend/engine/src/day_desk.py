"""Day Desk: one page for a manual day trader. Plan, size, stop at the goal or the loss limit, and learn from the journal.

It only reads MT5 (balance, positions, deals, prices) and never sends an order. It can't block a trade placed on a
phone: it warns on the page and through Telegram. Hand-made trades are the ones with magic number 0; trades by the
bots are ignored. "Today" is the trader's own day (DESK_TIMEZONE, default Africa/Johannesburg).
"""
import asyncio
import copy
import json
import math
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import challenge
import learned
import order_flow
from auth import get_current_user_from_token

router = APIRouter(prefix="/api/v1/desk")
TZ = ZoneInfo(os.getenv("DESK_TIMEZONE", "Africa/Johannesburg"))
SYMBOLS = ["XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY"]
# Shares of the lots at TP1 / TP2 / TP3 (1R / 2R / 3R). python -m lab.tp_split: the more that runs to TP3, the better the
# average, on every market tested; TP1-heavy plans win more often and earn less.
SPLITS = {"runner": (0.2, 0.3, 0.5), "thirds": (1 / 3, 1 / 3, 1 / 3), "early": (0.5, 0.3, 0.2), "tp3": (0, 0, 1), "tp2": (0, 1, 0)}
IDEA_SECONDS = 180                         # same symbol and side opened within 3 minutes = one trade, split over TPs
DIGITS = {"XAUUSD": 2, "XAGUSD": 3, "BTCUSD": 2, "USA100": 2, "USDJPY": 3}
SETUPS = ["Candle Range", "Order flow", "London breakout", "Other"]
FLOW = ["agrees", "against", "not checked"]
DEFAULTS = {"goal": 300.0, "goal_currency": "ZAR", "risk_percent": 1.0, "loss_percent": 2.0, "max_trades": 3,
            "range_alerts": True, "range_alerts_1h": False, "flow_alerts": True, "learn_acts": True, "challenge": None}
MONITOR_SECONDS = float(os.getenv("DESK_MONITOR_SECONDS", "30"))
SESSIONS = [("Tokyo", "Asia/Tokyo", (9, 0), (15, 0)), ("London", "Europe/London", (8, 0), (16, 30)),
            ("New York", "America/New_York", (9, 30), (16, 0))]


def require_owner(user: dict = Depends(get_current_user_from_token)):
    owner = os.getenv("MT5_OWNER_USERNAME", "").strip()
    if not owner or user.get("username") != owner:
        raise HTTPException(403, "The Day Desk is limited to the MT5_OWNER_USERNAME account")
    return user


# ------------------------------------------------------------------ storage

def create_desk_tables():
    from database import db_connection
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS desk_settings (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    settings TEXT NOT NULL,
                    alerted TEXT NOT NULL DEFAULT ''
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS desk_journal (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    account BIGINT NOT NULL,
                    position_id BIGINT NOT NULL,
                    symbol VARCHAR(30) NOT NULL,
                    side VARCHAR(4) NOT NULL,
                    lots DOUBLE PRECISION NOT NULL,
                    entry DOUBLE PRECISION NOT NULL,
                    exit DOUBLE PRECISION,
                    stop DOUBLE PRECISION,
                    opened TIMESTAMP NOT NULL,
                    closed TIMESTAMP,
                    profit DOUBLE PRECISION,
                    risk DOUBLE PRECISION,
                    currency VARCHAR(10),
                    setup VARCHAR(40),
                    flow VARCHAR(20),
                    followed_plan BOOLEAN,
                    note TEXT,
                    UNIQUE (user_id, account, position_id)
                )
            """)
            conn.commit()
        finally:
            cur.close()


_settings = {}                      # user -> (settings, alerted). Only this program writes them, so one read is enough


def get_settings(user_id):
    if user_id not in _settings:
        _settings[user_id] = _read_settings(user_id)
    settings, alerted = _settings[user_id]
    return dict(settings), alerted


def _read_settings(user_id):
    from database import db_connection
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute("SELECT settings, alerted FROM desk_settings WHERE user_id = %s", (user_id,))
            row = cur.fetchone()
        finally:
            cur.close()
    return {**DEFAULTS, **(json.loads(row[0]) if row else {})}, (row[1] if row else "")


def save_settings(user_id, settings=None, alerted=None):
    from database import db_connection
    if settings is None:
        settings = get_settings(user_id)[0]
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                INSERT INTO desk_settings (user_id, settings, alerted) VALUES (%s, %s, COALESCE(%s, ''))
                ON CONFLICT (user_id) DO UPDATE SET settings = EXCLUDED.settings,
                    alerted = COALESCE(%s, desk_settings.alerted)
            """, (user_id, json.dumps(settings), alerted, alerted))
            conn.commit()
        finally:
            cur.close()
            _settings.pop(user_id, None)


FIELDS = ("id", "account", "position_id", "symbol", "side", "lots", "entry", "exit", "stop", "opened", "closed", "profit",
          "risk", "currency", "setup", "flow", "followed_plan", "note")


SAVED_FIELDS = ("lots", "entry", "exit", "stop", "closed", "profit", "risk")
_saved = {}                         # (user, account, position) -> what the database has


def save_trades(user_id, trades):
    """Insert or refresh trades read from MT5. The first stop ever seen and all notes are kept. Trades that haven't changed since
    the last time are skipped, and the rest goes in one trip: the database is far away."""
    from database import db_connection
    from psycopg2.extras import execute_values
    now = {(user_id, t["account"], t["position_id"]): (t, tuple(t[k] for k in SAVED_FIELDS)) for t in trades}
    new = {k: v for k, v in now.items() if _saved.get(k) != v[1]}
    if not new:
        return
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            execute_values(cur, """
                    INSERT INTO desk_journal (user_id, account, position_id, symbol, side, lots, entry, exit, stop, opened,
                                              closed, profit, risk, currency)
                    VALUES %s
                    ON CONFLICT (user_id, account, position_id) DO UPDATE SET
                        lots = EXCLUDED.lots, entry = EXCLUDED.entry, exit = EXCLUDED.exit, closed = EXCLUDED.closed,
                        profit = EXCLUDED.profit, stop = COALESCE(desk_journal.stop, EXCLUDED.stop),
                        risk = COALESCE(desk_journal.risk, EXCLUDED.risk)
                """, [(user_id, t["account"], t["position_id"], t["symbol"], t["side"], t["lots"], t["entry"], t["exit"],
                       t["stop"], t["opened"], t["closed"], t["profit"], t["risk"], t["currency"]) for t, _ in new.values()], page_size=1000)
            conn.commit()
            _saved.update({k: v[1] for k, v in new.items()})
            if any(t["closed"] for t, _ in new.values()):
                _journal_rows.pop(user_id, None)                         # a trade closed: there is something new to learn
        finally:
            cur.close()


def load_trades(user_id, days):
    from database import db_connection
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute(f"SELECT {', '.join(FIELDS)} FROM desk_journal WHERE user_id = %s AND opened >= %s ORDER BY opened DESC",
                        (user_id, datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)))
            return [dict(zip(FIELDS, r)) for r in cur.fetchall()]
        finally:
            cur.close()


# ------------------------------------------------------------------ reading MT5

def money_at(mt5, symbol, side, lots, entry, price):
    """Profit in account money if a position moves from entry to price. MT5 works it out; None if it can't."""
    kind = mt5.ORDER_TYPE_BUY if side == "BUY" else mt5.ORDER_TYPE_SELL
    v = mt5.order_calc_profit(kind, symbol, float(lots), float(entry), float(price))
    return None if v is None else float(v)


def read_trades(mt5, account, days=30):
    """Hand-made trades (magic 0) opened in the last `days`, one row per position."""
    from lab.data import server_to_utc
    now = datetime.now(timezone.utc)
    lo, hi = now - timedelta(days=days), now + timedelta(days=1)       # MT5 reads these as server time, so go wide
    deals = [d for d in (mt5.history_deals_get(lo, hi) or ())
             if d.type in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL) and d.position_id]
    stops = {}
    for o in sorted(mt5.history_orders_get(lo, hi) or (), key=lambda o: o.time_setup):
        if o.sl:
            stops.setdefault(o.position_id, float(o.sl))
    open_now = {p.ticket: p for p in (mt5.positions_get() or ())}
    groups = {}
    for d in sorted(deals, key=lambda d: d.time):
        groups.setdefault(d.position_id, []).append(d)
    out = []
    for pid, ds in groups.items():
        ins, outs = [d for d in ds if d.entry == mt5.DEAL_ENTRY_IN], [d for d in ds if d.entry != mt5.DEAL_ENTRY_IN]
        if not ins or ins[0].magic != 0:                                # opened before the window, or by a bot
            continue
        side = "BUY" if ins[0].type == mt5.DEAL_TYPE_BUY else "SELL"
        lots = sum(d.volume for d in ins)
        entry = sum(d.price * d.volume for d in ins) / lots
        live = open_now.get(pid)
        if live is None and not outs:
            continue
        stop = stops.get(pid) or (float(live.sl) if live is not None and live.sl else None)
        profit = sum(d.profit + d.commission + d.swap + getattr(d, "fee", 0.0) for d in ds)
        t = server_to_utc([ins[0].time, outs[-1].time if outs else ins[0].time]).dt.tz_localize(None)
        loss = money_at(mt5, ins[0].symbol, side, lots, entry, stop) if stop else None
        closed = live is None
        out.append({"account": account, "position_id": int(pid), "symbol": ins[0].symbol, "side": side, "lots": round(lots, 2),
                    "entry": float(entry), "stop": stop, "opened": t.iloc[0].to_pydatetime(),
                    "exit": sum(d.price * d.volume for d in outs) / sum(d.volume for d in outs) if outs else None,
                    "closed": t.iloc[1].to_pydatetime() if closed else None,
                    "profit": round(float(profit) + (0.0 if closed else float(live.profit) + float(live.swap)), 2),
                    "risk": round(-loss, 2) if loss is not None and loss < 0 else None})
    return out


def loss_per_lot(mt5, info, account_currency, side, entry, stop):
    """Money lost per lot at the stop: (amount, warning). HFM has wrong values on some indices, so MT5's own answer is
    compared with distance x contract size, and the bigger loss (so the smaller lot) is used."""
    a = money_at(mt5, info.name, side, 1.0, entry, stop)
    rate = rate_to(mt5, info.currency_profit, account_currency)
    b = -abs(entry - stop) * info.trade_contract_size * rate if rate else None
    known = [-v for v in (a, b) if v is not None and v < 0]
    if not known:
        return None, None
    off = len(known) == 2 and max(known) > 1.2 * min(known)
    return max(known), ("MT5 gives two different values for this symbol. The safer, smaller lot is shown: "
                        "check the first trade's profit against it.") if off else None


def merge_ideas(trades):
    """One trade opened as several positions (one per TP) becomes one row, so it counts once."""
    out = []
    for t in sorted(trades, key=lambda t: t["opened"]):
        m = next((x for x in out if x["symbol"] == t["symbol"] and x["side"] == t["side"]
                  and (t["opened"] - x["opened"]).total_seconds() <= IDEA_SECONDS), None)
        if m is None:
            out.append({**t, "ids": [t["id"]] if "id" in t else [], "parts": 1})
            continue
        lots = m["lots"] + t["lots"]
        for k in ("entry", "exit"):
            m[k] = (m[k] * m["lots"] + t[k] * t["lots"]) / lots if m[k] is not None and t[k] is not None else None
        m["closed"] = max(m["closed"], t["closed"]) if m["closed"] and t["closed"] else None
        m["risk"] = m["risk"] + t["risk"] if m["risk"] is not None and t["risk"] is not None else None
        m["profit"], m["lots"], m["parts"] = round(m["profit"] + t["profit"], 2), round(lots, 2), m["parts"] + 1
        for k in ("setup", "flow", "followed_plan", "note"):
            m[k] = m.get(k) if m.get(k) is not None else t.get(k)
        m["ids"] += [t["id"]] if "id" in t else []
    return out


def split_lots(lots, shares, vol_min, step):
    """[(R, lots)] for TP1/2/3. Too small to split? The nearest target is dropped first and the rest runs further."""
    parts = [(r, w) for r, w in zip((1, 2, 3), shares) if w > 0]
    while len(parts) > 1:
        total = sum(w for _, w in parts)
        sizes = [math.floor(lots * w / total / step + 1e-9) * step for _, w in parts]
        sizes[-1] = lots - sum(sizes[:-1])
        if min(sizes) >= vol_min - 1e-9:
            return [(r, round(x, 2)) for (r, _), x in zip(parts, sizes)]
        parts = parts[1:]
    return [(parts[0][0], round(lots, 2))]


def rate_to(mt5, currency, account_currency):
    """How much 1 unit of `currency` is worth in the account's currency, or None when MT5 has no price for it."""
    if currency == account_currency:
        return 1.0
    for sym, flip in ((account_currency + currency, True), (currency + account_currency, False)):
        info = mt5.symbol_info(sym)
        if info is not None and (info.visible or mt5.symbol_select(sym, True)):
            tick = mt5.symbol_info_tick(sym)
            if tick and tick.bid:
                return 1 / tick.bid if flip else tick.bid
    return None


# ------------------------------------------------------------------ the rules (no MT5, no database)

def day_start(now=None):
    """Midnight of the trader's day, as naive UTC like the journal times."""
    local = (now or datetime.now(timezone.utc)).astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def day_state(settings, balance, trades, start, goal):
    """Where the day stands. `goal` is in account money."""
    closed = [t for t in trades if t["closed"] and t["closed"] >= start]
    opened = [t for t in trades if not t["closed"]]
    taken = sum(t["opened"] >= start for t in merge_ideas(trades))
    banked, floating = sum(t["profit"] for t in closed), sum(t["profit"] for t in opened)
    base = max(balance - banked, 0.0)
    limit, risk = base * settings["loss_percent"] / 100, base * settings["risk_percent"] / 100
    total = banked + floating
    if goal and banked >= goal:
        status, text = "GOAL", "You reached your goal. You're done for today, tomorrow is another day."
    elif limit and total <= -limit:
        status, text = "LIMIT", "You're at your loss limit. Stop for today" + (" and close what's open." if opened else ".")
    elif goal and opened and total >= goal:
        status, text = "GOAL_OPEN", "Your open trade puts you at your goal. Close it and you're done for today."
    elif taken >= settings["max_trades"]:
        status, text = "MAX_TRADES", f"You've taken your {settings['max_trades']} trades for today." + (
            " Manage the open one, no new ones." if opened else "")
    else:
        status, text = "OK", f"{settings['max_trades'] - taken} of {settings['max_trades']} trades left today."
    return {"status": status, "text": text, "can_trade": status == "OK", "banked": round(banked, 2),
            "floating": round(floating, 2), "total": round(total, 2), "goal": round(goal, 2) if goal else None,
            "limit": round(limit, 2), "risk": round(risk, 2), "left_to_goal": round(max(goal - total, 0), 2) if goal else None,
            "left_to_limit": round(max(limit + total, 0), 2), "taken": taken, "open": len(opened)}


def goal_check(goal, risk, balance, risk_percent):
    """Is the goal a sane size? lab/daily_goal.py: near 2x the risk per trade, stopping there costs almost nothing."""
    if not goal or not risk:
        return None
    r = goal / risk
    fair, need = 2 * risk, goal / 2 / (risk_percent / 100)
    if r > 3:
        text = (f"This goal is {r:.0f}x what you risk per trade, too big for this balance. A goal that fits is about "
                f"{fair:,.0f}. It suits a balance of about {need:,.0f}.")
        level = "high"
    elif r < 1.5:
        text = (f"This goal is only {r:.1f}x your risk per trade. Stopping that early cuts your good days short while your "
                f"bad days stay full size. About {fair:,.0f} works better.")
        level = "low"
    else:
        text, level = f"Good size: {r:.1f}x your risk per trade.", "ok"
    return {"level": level, "text": text, "r": round(r, 2), "fair": round(fair, 2), "balance_needed": round(need, 2)}


def lot_plan(balance, risk_money, loss_per_lot, vol_min, vol_step, vol_max):
    """Lots so that the stop costs at most risk_money, rounded down to the broker's step."""
    if min(balance, risk_money, loss_per_lot, vol_step) <= 0:
        return None
    lots = math.floor(risk_money / loss_per_lot / vol_step + 1e-9) * vol_step
    too_big = lots < vol_min
    lots = round(min(max(lots, vol_min), vol_max), 8)
    return {"lots": lots, "loss": round(lots * loss_per_lot, 2), "percent": round(lots * loss_per_lot / balance * 100, 2),
            "too_big": too_big}


def sessions(now):
    """Each session's current or next opening, in UTC."""
    out = []
    for name, tz, start, end in SESSIONS:
        local = now.astimezone(ZoneInfo(tz))
        for add in range(8):
            d = local.date() + timedelta(days=add)
            a = datetime(d.year, d.month, d.day, *start, tzinfo=ZoneInfo(tz))
            b = datetime(d.year, d.month, d.day, *end, tzinfo=ZoneInfo(tz))
            if d.weekday() < 5 and b > now:
                out.append({"name": name, "open": a <= now, "opens": a.astimezone(timezone.utc).isoformat(),
                            "closes": b.astimezone(timezone.utc).isoformat()})
                break
    return out


def group_stats(trades, key):
    groups = {}
    for t in trades:
        groups.setdefault(key(t), []).append(t)
    rows = []
    for name, ts in groups.items():
        rs = [t["r"] for t in ts if t["r"] is not None]
        rows.append({"name": name, "trades": len(ts), "win": round(sum(t["profit"] > 0 for t in ts) / len(ts) * 100),
                     "profit": round(sum(t["profit"] for t in ts), 2), "avg_r": round(sum(rs) / len(rs), 2) if rs else None})
    return sorted(rows, key=lambda r: -r["trades"])


def journal_view(rows, settings):
    """Trades with their R, plus what the journal teaches. Only closed trades count in the statistics."""
    rows = merge_ideas(rows)[::-1]
    for t in rows:
        t["r"] = round(t["profit"] / t["risk"], 2) if t["risk"] and t["closed"] else None
    done = [t for t in rows if t["closed"]]
    per_day, extra = {}, []
    for t in sorted(done, key=lambda t: t["opened"]):
        day = t["opened"].replace(tzinfo=timezone.utc).astimezone(TZ).date()
        per_day[day] = per_day.get(day, 0) + 1
        if per_day[day] > settings["max_trades"]:
            extra.append(t)
    hour = lambda t: f"{t['opened'].replace(tzinfo=timezone.utc).astimezone(TZ).hour // 4 * 4:02d}:00"   # noqa: E731
    crt = [t for t in done if t["setup"] == "Candle Range"]
    rs = [t["r"] for t in done if t["r"] is not None]
    return {"trades": rows, "stats": {
        "closed": len(done), "profit": round(sum(t["profit"] for t in done), 2),
        "win": round(sum(t["profit"] > 0 for t in done) / len(done) * 100) if done else None,
        "avg_r": round(sum(rs) / len(rs), 2) if rs else None, "no_stop": sum(t["risk"] is None for t in done),
        "extra_trades": len(extra), "extra_profit": round(sum(t["profit"] for t in extra), 2),
        "by_setup": group_stats(done, lambda t: t["setup"] or "Not tagged"),
        "range_by_flow": group_stats(crt, lambda t: t["flow"] or "not checked"),
        "by_symbol": group_stats(done, lambda t: t["symbol"]), "by_time": group_stats(done, hour),
        "by_plan": group_stats(done, lambda t: {True: "Followed the plan", False: "Broke the plan"}.get(t["followed_plan"], "Not tagged")),
    }}


# ------------------------------------------------------------------ what TradeForge learns from you (learned.py)

LEARN_DAYS, LEARN_FRESH = 365, 600   # how far back it looks; seconds before the journal is read again when nothing changed
_journal_rows = {}                   # user -> (when, journal rows). The database is far away


def learned_view(user_id):
    """The lessons from the journal and the replays together. Never in the way: without them everything else still works."""
    import replay
    now = time.monotonic()
    if user_id not in _journal_rows or now - _journal_rows[user_id][0] > LEARN_FRESH:
        _journal_rows[user_id] = now, load_trades(user_id, LEARN_DAYS)
    practice, skipped = learned.from_replay(replay.sessions(), lambda s: datetime.fromtimestamp(s, timezone.utc).replace(tzinfo=None))
    return learned.view(learned.from_journal(merge_ideas(_journal_rows[user_id][1])) + practice, TZ, get_settings(user_id)[0]["max_trades"], skipped)


def learned_or_none(user_id):
    try:
        return learned_view(user_id)
    except Exception as e:  # noqa: BLE001
        print(f"Lessons from the journal not worked out: {type(e).__name__}: {e}")
        return None


def just_lost(user_id, now):
    """Did a hand trade close at a loss within the last hour?"""
    rows = _journal_rows.get(user_id, (0, []))[1]
    return learned.after_loss([{"closed": t["closed"], "r": t["profit"]} for t in rows], now.astimezone(timezone.utc).replace(tzinfo=None))


# ------------------------------------------------------------------ putting it together

def sync(user_id, days=30):
    """Read MT5 and store the hand-made trades. (mt5 module, account dict, trades)."""
    import mt5_executor
    acc = mt5_executor.connect()
    mt5 = mt5_executor.ensure_connected()
    trades = read_trades(mt5, acc["login"], days)
    for t in trades:
        t["currency"] = acc["currency"]
    save_trades(user_id, trades)
    return mt5, acc, trades


def snapshot(user_id, days=3):
    settings, alerted = get_settings(user_id)
    now, c = datetime.now(timezone.utc).replace(tzinfo=None), settings["challenge"]
    if c:                                                                # everything since it began
        days = max(days, (now - datetime.fromisoformat(c["started"])).days + 2)
    mt5, acc, trades = sync(user_id, days)
    balance, s, note = acc["balance"], None, None
    if c and c["account"] != acc["login"]:
        note = f"Your practice challenge runs on account {c['account']}, but MT5 is logged in to {acc['login']}."
    elif c:
        usd = rate_to(mt5, challenge.RULES["currency"], acc["currency"])
        if usd:
            s = challenge.state(c, trades, usd, now)
            balance, trades = s["balance"] * usd, challenge.mine(c, trades)
        else:
            note = "MT5 has no dollar price for this account, so the challenge can't be followed."
    rate = rate_to(mt5, settings["goal_currency"], acc["currency"])
    day = day_state(settings, balance, trades, day_start(), settings["goal"] * rate if rate else None)
    day.update(balance=round(balance, 2), counted_open=sum(not t["closed"] for t in trades), challenge=s, challenge_note=note)
    if s:
        day["left_to_limit"] = round(min(day["left_to_limit"], s["room"] * usd), 2)
        if s["status"] == "BROKEN":
            day.update(status="LIMIT", text="Your practice challenge is over. " + s["text"], can_trade=False)
    day["goal_note"] = None if rate else f"No {settings['goal_currency']} price in MT5, so the goal can't be checked on this account."
    day["goal_check"] = goal_check(day["goal"], day["risk"], balance, settings["risk_percent"])
    return settings, alerted, mt5, acc, day


def flow_for(symbol, minutes=15):
    """Order flow candles for a symbol, or None. Never stops the page: it's extra information."""
    try:
        import mt5_executor
        return order_flow.read(mt5_executor.ensure_connected(), mt5_executor.broker_symbol(symbol), symbol, minutes, wait=1)
    except order_flow.StillReading:
        return None
    except Exception as e:  # noqa: BLE001
        print(f"Order flow not read for {symbol}: {type(e).__name__}: {e}")
        return None


def add_flow(symbol, rows):
    """Put the order flow reading next to every sweep: r["flow"] while it forms, r["setup"]["flow"] once it's finished."""
    f = None
    for r in rows:
        r["flow"] = r["mark"] = None
        s = r["setup"]
        if s:
            s["flow"] = None
        if r["side"] or (s and not s["done"]):
            f = f or flow_for(symbol)
            if r["side"]:
                level = r["high"] if r["side"] == "SELL" else r["low"]
                r["flow"] = order_flow.for_side(f, r["side"], r["began"], level)
                r["mark"] = order_flow.mark_at(f, r["side"], r["began"], level)
            if s and not s["done"]:
                s["flow"] = order_flow.for_side(f, s["side"], s["began"], s["level"])


BOARD_FRESH = 8                     # seconds; the page moves the prices itself every 3 s
_board, _board_lock = (float("-inf"), None), threading.Lock()


def range_board(hours=(4, 1)):
    """Candle Range state for every symbol. Worked out once for everyone who asks within a few seconds: the page, a second tab, the alerts."""
    global _board
    with _board_lock:
        if time.monotonic() - _board[0] > BOARD_FRESH:
            _board = time.monotonic(), _work_out_board()
        rows = _board[1]
    return copy.deepcopy([{**x, "ranges": [r for r in x["ranges"] if r["hours"] in hours]} for x in rows])


def _work_out_board(hours=(4, 1)):
    """Candle Range state for the symbols, from live MT5 candles."""
    from lab import candle_range, data
    out = []
    for sym in SYMBOLS:
        df = data.from_mt5(sym, bars=400, forming=True)
        if df is None or len(df) < 250:
            out.append({"symbol": sym, "ranges": [], "note": "No MT5 candles"})
            continue
        B = data.Bars(sym, df)
        stale = time.time() - B.t[-1] > 3600
        rows = [] if stale else [r for r in (candle_range.live(B, h, time.time()) for h in hours) if r]
        for r in rows:                             # the stop is calculated, so cut it to the prices MT5 accepts
            if r["setup"]:
                r["setup"].update({k: round(r["setup"][k], DIGITS[sym]) for k in ("sl", "mid")})
        add_flow(sym, rows)
        out.append({"symbol": sym, "ranges": rows, "note": "Market closed" if stale else None})
    return out


_btc = (0.0, None)


def btc_trend():
    """CryptoForge's one surviving rule as background: is Bitcoin's last daily close above its 50-day average?"""
    global _btc
    if time.time() - _btc[0] < 1800:
        return _btc[1]
    out = None
    try:
        import mt5_executor
        mt5 = mt5_executor.ensure_connected()
        rates = mt5.copy_rates_from_pos(mt5_executor.broker_symbol("BTCUSD"), mt5.TIMEFRAME_D1, 1, 50)
        if rates is not None and len(rates) == 50:
            closes = [float(r["close"]) for r in rates]
            out = {"above": closes[-1] > sum(closes) / 50, "close": closes[-1], "average": round(sum(closes) / 50, 2)}
    except Exception as e:  # noqa: BLE001  (background information only)
        print(f"Bitcoin trend not read: {type(e).__name__}")
    _btc = (time.time(), out)
    return out


def upcoming_news(now=None, hours=24):
    from news_guard import REFRESH, calendar
    now = now or datetime.now(timezone.utc)
    if calendar.fetched_at and calendar.usable(now):                  # show the copy we have, fetch the new one meanwhile
        if now - calendar.fetched_at >= REFRESH:
            threading.Thread(target=calendar.refresh, args=(now,), daemon=True).start()
        usable = True
    else:
        usable = calendar.refresh(now)
    rows = [{"title": e["title"], "currency": e["currency"], "time": e["time"].isoformat()} for e in calendar.events
            if e["currency"] in ("USD", "JPY") and e["impact"].lower() == "high"
            and now - timedelta(hours=1) <= e["time"] <= now + timedelta(hours=hours)]
    return {"ok": usable, "events": sorted(rows, key=lambda e: e["time"])}


def alerts_view():
    import notifier
    book = alert_log()
    return {"on": notifier.enabled(), "error": book["error"], "log": book["log"][:6]}


@router.get("/today")
def today(user: dict = Depends(require_owner)):
    now = datetime.now(timezone.utc)
    out = {"now": now.isoformat(), "sessions": sessions(now), "news": upcoming_news(now), "symbols": SYMBOLS,
           "connected": False, "settings": get_settings(user["id"])[0], "alerts": alerts_view()}
    try:
        _, _, _, acc, day = snapshot(user["id"])
        s, c = day["challenge"], out["settings"]["challenge"]
        if s and s["broken"] and not c["broken"]:                          # seen here first: it stays broken, also if the price comes back
            watch_challenge(user["id"], day, now)
        v = learned_or_none(user["id"])
        out["learned"] = v and {"counted": v["counted"], "lessons": [r for r in v["lessons"] if r["status"] != "watching"][:4]}
        out.update(connected=True, day=day, ranges=range_board(), btc_trend=btc_trend(),
                   account={k: acc[k] for k in ("login", "currency", "trade_mode", "balance", "equity")})
    except RuntimeError as e:
        out["error"] = str(e)
    return out


@router.get("/live")
def live(user: dict = Depends(require_owner)):
    """Prices and the open result, for the moving parts of the page. Light: no candles, no history, no database."""
    import mt5_executor
    try:
        mt5 = mt5_executor.ensure_connected()
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    ticks = {s: mt5.symbol_info_tick(mt5_executor.broker_symbol(s)) for s in SYMBOLS}
    mine = [p for p in (mt5.positions_get() or ()) if p.magic == 0]
    return {"prices": {s: t.bid for s, t in ticks.items() if t and t.bid},
            "floating": round(sum(p.profit + p.swap for p in mine), 2), "open": len(mine)}


@router.get("/flow")
def flow(symbol: Literal["XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY"], minutes: Literal["5", "15"] = "15",
         user: dict = Depends(require_owner)):
    """The order flow chart: candles, delta, running delta, the two signs, and who pushed in the last hour."""
    import mt5_executor
    try:
        mt5_executor.ensure_connected()
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    from lab import data
    try:
        f = order_flow.read(mt5_executor.ensure_connected(), mt5_executor.broker_symbol(symbol), symbol, int(minutes))
    except order_flow.StillReading:
        raise HTTPException(503, "MT5 is still loading the quotes for this market. This can take a few minutes after a start, and it appears by itself.")
    except Exception as e:  # noqa: BLE001
        print(f"Order flow not read for {symbol}: {type(e).__name__}: {e}")
        f = None
    if f is None or not f["volume"].any():
        raise HTTPException(503, "No order flow for this market right now")
    n, k = min(order_flow.SHOWN, len(f["t"])), 60 // int(minutes)
    cvd = np.cumsum(f["delta"][-n:])
    bars = [{"t": int(f["t"][i]), **{x: float(f[x][i]) for x in "ohlc"}, "volume": round(float(f["volume"][i]), 4),
             "delta": round(float(f["delta"][i]), 4), "net": round(float(f["net"][i])), "cvd": round(float(cvd[i + n]), 4),
             "absorbed": int(f["absorbed"][i]), "diverged": int(f["diverged"][i])} for i in range(-n, 0)]
    hour = float(f["volume"][-k:].sum())
    return {"symbol": symbol, "minutes": int(minutes), "real": f["real"], "bars": bars, "stale": bool(time.time() - f["t"][-1] > 3600),
            "hour": round(float(f["delta"][-k:].sum()) / hour * 100) if hour else None,
            "check": data.read_json("data/order_flow.json", None)}


class SettingsIn(BaseModel):
    goal: float = Field(..., ge=0, le=10_000_000)
    goal_currency: str = Field("ZAR", pattern="^[A-Z]{3}$")
    risk_percent: float = Field(..., gt=0, le=5)
    loss_percent: float = Field(..., gt=0, le=20)
    max_trades: int = Field(..., ge=1, le=20)
    range_alerts: bool = True
    range_alerts_1h: bool = False
    flow_alerts: bool = True
    learn_acts: bool = True


@router.put("/settings")
def put_settings(body: SettingsIn, user: dict = Depends(require_owner)):
    with _challenge_lock:
        save_settings(user["id"], {**get_settings(user["id"])[0], **body.model_dump()})
    return body


# ------------------------------------------------------------------ practising a funded account (challenge.py)

_challenge_lock = threading.Lock()


def change_challenge(user_id, change):
    """Read, change and save the challenge in one go: the monitor and the page can both do it."""
    with _challenge_lock:
        settings = get_settings(user_id)[0]
        settings["challenge"] = change(copy.deepcopy(settings["challenge"]))
        save_settings(user_id, settings)


def finished(c, s, result):
    """The challenge's history with this attempt added."""
    row = {"phase": s["phase_name"], "result": result, "profit": s["profit"], "trades": s["trades"], "size": c["size"], "from": c["started"][:10],
           "to": datetime.now(timezone.utc).date().isoformat()}
    return c["history"] + [row]


def challenge_now(user_id):
    try:
        _, _, _, acc, day = snapshot(user_id)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    return acc, day


@router.post("/challenge")
def start_challenge(user: dict = Depends(require_owner)):
    """Start in phase 1, or start again after a broken one. Trades from before now don't count."""
    acc, day = challenge_now(user["id"])
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    def change(c):
        s = day["challenge"]
        if c and s and s["status"] != "BROKEN":
            raise HTTPException(409, "A challenge is already running. Stop it first.")
        return challenge.begin(acc["login"], now, history=finished(c, s, "Broken") if c and s else c["history"] if c else [])
    change_challenge(user["id"], change)
    return {"started": True}


@router.post("/challenge/next")
def next_phase(user: dict = Depends(require_owner)):
    _, day = challenge_now(user["id"])
    now, s = datetime.now(timezone.utc).replace(tzinfo=None), day["challenge"]

    def change(c):
        if not c or not s or s["status"] not in ("PASSED", "PAYOUT") or c["phase"] != s["phase"]:
            raise HTTPException(409, "This phase isn't passed yet")
        return challenge.begin(c["account"], now, min(3, c["phase"] + 1), finished(c, s, "Passed" if s["status"] == "PASSED" else "Payout"))
    change_challenge(user["id"], change)
    return {"started": True}


@router.delete("/challenge")
def stop_challenge(user: dict = Depends(require_owner)):
    """Back to the account's own balance. Trades stay in the journal."""
    change_challenge(user["id"], lambda c: None)
    return {"stopped": True}


def watch_challenge(user_id, day, now):
    """Save what has to survive a restart (a broken rule, the equity at the start of a day) and warn on Telegram."""
    s = day.get("challenge")
    if not s:
        return
    now = now.replace(tzinfo=None)
    tell = None

    def change(c):
        nonlocal tell
        if not c or c["started"] + "Z" != s["started"] or c["phase"] != s["phase"]:             # started afresh meanwhile
            return c
        challenge.note_day_open(c, s, now)
        c["broken"] = c["broken"] or s["broken"]
        tell = challenge.news_to_tell(c, s, now)
        return c
    before = get_settings(user_id)[0]["challenge"]
    probe = change(copy.deepcopy(before))
    if probe != before:
        change_challenge(user_id, change)
    if tell and deliver(alert_log(), f"Challenge: {tell[1]}", challenge.message(tell[1], s), kind="warning" if s["status"] in ("OPEN", "BROKEN") else "result") is None:
        change_challenge(user_id, lambda c: {**c, "told": (c["told"] + [tell[0]])[-40:]} if c and c["started"] + "Z" == s["started"] else c)


class LotIn(BaseModel):
    symbol: Literal["XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY"]
    split: Literal["runner", "thirds", "early", "tp3", "tp2"] = "runner"
    side: Literal["BUY", "SELL"]
    stop: float = Field(..., gt=0)
    entry: Optional[float] = Field(None, gt=0)


@router.post("/lot")
def lot(body: LotIn, user: dict = Depends(require_owner)):
    import mt5_executor
    try:
        _, _, mt5, acc, day = snapshot(user["id"])
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    sym = mt5_executor.broker_symbol(body.symbol)
    info = mt5.symbol_info(sym)
    if info is None or (not info.visible and not mt5.symbol_select(sym, True)):
        raise HTTPException(404, f"{sym} isn't offered by this MT5 account")
    tick = mt5.symbol_info_tick(sym)
    entry = body.entry or (tick and (tick.ask if body.side == "BUY" else tick.bid))
    if not entry:
        raise HTTPException(503, f"No live price for {sym}. Type your entry price.")
    sign = 1 if body.side == "BUY" else -1
    dist = sign * (entry - body.stop)
    if dist <= 0:
        raise HTTPException(400, f"For a {body.side} the stop must be {'below' if sign > 0 else 'above'} the entry ({entry:g}).")
    loss, warning = loss_per_lot(mt5, info, acc["currency"], body.side, entry, body.stop)
    now, v = datetime.now(timezone.utc), learned_or_none(user["id"])
    loses, works = learned.before_trade(v, body.symbol, body.side, now.astimezone(TZ).hour // 4 * 4, just_lost(user["id"], now),
                                         day["taken"] >= get_settings(user["id"])[0]["max_trades"]) if v else ([], [])
    halved = bool(loses) and get_settings(user["id"])[0]["learn_acts"]       # lessons only ever make a trade smaller
    plan = lot_plan(day["balance"], day["risk"] / (2 if halved else 1), loss, info.volume_min, info.volume_step, info.volume_max) if loss else None
    if plan is None:
        raise HTTPException(503, f"MT5 couldn't work out the value of {sym}")
    per_price = plan["loss"] / dist                                      # money for a move of 1.0 in price
    need = day["left_to_goal"]
    digits = info.digits
    parts = split_lots(plan["lots"], SPLITS[body.split], info.volume_min, info.volume_step)
    share = {r: x for r, x in parts}
    return {**plan, "symbol": body.symbol, "side": body.side, "entry": round(entry, digits), "stop": body.stop,
            "currency": acc["currency"], "over_limit": plan["loss"] > day["left_to_limit"],
            "targets": [{"r": r, "price": round(entry + sign * r * dist, digits), "lots": share.get(r, 0),
                         "profit": round(r * plan["loss"] * share.get(r, 0) / plan["lots"], 2)} for r in (1, 2, 3)],
            "learned": {"halved": halved, "loses": [learned.say(r) for r in loses], "works": [learned.say(r) for r in works]},
            "full_profit": round(sum(r * plan["loss"] * x / plan["lots"] for r, x in parts), 2),
            "not_split": len(parts) < sum(w > 0 for w in SPLITS[body.split]), "warning": warning,
            "goal_price": round(entry + sign * need / per_price, digits) if need else None,
            "goal_r": round(need / plan["loss"], 1) if need else None, "day": day,
            "news_block": challenge.blocked_by_news(upcoming_news()["events"], body.symbol, datetime.now(timezone.utc)) if day["challenge"] else None}


def plain(row):
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}


@router.get("/journal")
def journal(days: int = Query(90, ge=1, le=730), user: dict = Depends(require_owner)):
    note = None
    try:
        sync(user["id"], days)
    except RuntimeError as e:
        note = f"MT5 couldn't be read, so this shows saved trades only. {e}"
    view = journal_view(load_trades(user["id"], days), get_settings(user["id"])[0])
    return {"note": note, "setups": SETUPS, "flow": FLOW, "stats": view["stats"],
            "trades": [{**plain(t), "habits": learned.habits(t["note"])} for t in view["trades"]]}


@router.get("/learned")
def learned_page(user: dict = Depends(require_owner)):
    return {**learned_view(user["id"]), "acts": get_settings(user["id"])[0]["learn_acts"]}


class NoteIn(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=20)
    setup: Optional[str] = Field(None, max_length=40)
    flow: Optional[Literal["agrees", "against", "not checked"]] = None
    followed_plan: Optional[bool] = None
    note: Optional[str] = Field(None, max_length=2000)


@router.patch("/journal")
def tag_trade(body: NoteIn, user: dict = Depends(require_owner)):
    from database import db_connection
    changes = body.model_dump(exclude_unset=True, exclude={"ids"})                         # keys come from NoteIn, never from the request
    if not changes:
        raise HTTPException(400, "Nothing to save")
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute(f"UPDATE desk_journal SET {', '.join(k + ' = %s' for k in changes)} WHERE id = ANY(%s) AND user_id = %s",
                        (*changes.values(), body.ids, user["id"]))
            found = cur.rowcount
            conn.commit()
        finally:
            cur.close()
    if not found:
        raise HTTPException(404, "Trade not found")
    _journal_rows.pop(user["id"], None)
    return {"saved": True, "read": list(learned.habits(body.note).values())}


# ------------------------------------------------------------------ strategy lab

_lab = None                                       # the running lab process
_lab_job = None                                   # "test", "find", "read" or "teach"
_lab_started = 0.0
JOBS = {"test": "lab.run", "find": "lab.auto", "read": "lab.auto", "teach": "lab.teach"}


def start_lab(job, *args):
    """Run the lab as its own program, so a long test or a bad page can never slow down or stop TradeForge."""
    global _lab, _lab_job, _lab_started
    if _lab is not None and _lab.poll() is None:
        return False
    _lab_started = time.time()
    _lab_job = job
    _lab = subprocess.Popen([sys.executable, "-m", JOBS[job], *args], cwd=Path(__file__).parent)
    return True


@router.get("/lab")
def lab_results(user: dict = Depends(require_owner)):
    from lab import ai, data, judge, library
    res = data.read_json("results.json", {"tests": [], "frozen": [], "exams": 0, "updated": None})
    res.pop("tried", None)
    known = library.everything()                                 # results of an idea deleted from ideas.json are left out
    res["tests"] = [t for t in res["tests"] if t["recipe"] in known]
    res["frozen"] = [f for f in res["frozen"] if f["recipe"] in known]
    diary, routine = data.read_json("finder.json", {}), data.read_json("auto.json", {})
    running = _lab is not None and _lab.poll() is None
    if ai.services() and (diary.get("note") or "").startswith("No AI key"):
        diary["note"] = "Your AI key is found. The first search hasn't run yet."
    keep = ("name", "source", "url", "about", "kind", "missing")
    return {**res, "pass_mark": judge.pass_mark(res["exams"]),
            "recipes": {k: {x: v[x] for x in keep} for k, v in known.items()},
            "running": running, "job": _lab_job if running else None,
            "failed": _lab is not None and not running and _lab.returncode != 0,
            "finder": {"ai": ai.services(), "note": diary.get("note"), "log": diary.get("log", [])[:12], "last": routine.get("last")}}


@router.post("/lab/run")
def lab_run(user: dict = Depends(require_owner)):
    if not start_lab("test"):
        raise HTTPException(409, "The lab is already running")
    return {"started": True}


@router.post("/lab/find")
def lab_find(user: dict = Depends(require_owner)):
    if not start_lab("find"):
        raise HTTPException(409, "The lab is already running")
    return {"started": True}


class ReadBody(BaseModel):
    text: str = Field(min_length=10, max_length=60000)          # a link, or the rules / transcript itself


@router.post("/lab/read")
def lab_read(body: ReadBody, user: dict = Depends(require_owner)):
    from lab import ai, data
    if not ai.services():
        raise HTTPException(400, "Add a free GEMINI_API_KEY or GROQ_API_KEY to Backend/engine/.env first, then restart TradeForge")
    said = body.text.strip()
    if _lab is not None and _lab.poll() is None:
        raise HTTPException(409, "The lab is already running")
    if said.startswith("https://") and not any(c.isspace() for c in said):
        args = (f"--link={said}",)
    else:
        path = data.LAB / "data" / "pasted.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(said, encoding="utf-8")
        args = (f"--text={path}",)
    if not start_lab("read", *args):
        raise HTTPException(409, "The lab is already running")
    return {"started": True}


# ------------------------------------------------------------------ Learn

@router.get("/learn")
def learn(user: dict = Depends(require_owner)):
    from lab import ai, teach
    d = teach.load()
    running = _lab is not None and _lab.poll() is None
    return {"lessons": [{**x, "tests": teach.results(x.get("url"))} for x in d["lessons"]], "note": d["note"], "last": d["last"], "refused": d["refused"][:12],
            "ai": ai.services(), "running": running, "writing": running and _lab_job in ("teach", "find", "read"), "waiting": len(teach.pages())}


@router.post("/learn/find")
def learn_find(user: dict = Depends(require_owner)):
    from lab import ai, teach
    if not ai.services():
        raise HTTPException(400, "Add a free GEMINI_API_KEY or GROQ_API_KEY to Backend/engine/.env first")
    if not start_lab("teach" if teach.pages() else "find"):               # nothing left to read: search the web first
        raise HTTPException(409, "The lab is already running")
    return {"started": True}


class LessonBody(BaseModel):
    hidden: bool


@router.patch("/learn/{lesson}")
def learn_mark(lesson: str, body: LessonBody, user: dict = Depends(require_owner)):
    from lab import data, teach
    d = teach.load()
    row = next((x for x in d["lessons"] if x["id"] == lesson), None)
    if row is None:
        raise HTTPException(404, "Lesson not found")
    row["hidden"] = body.hidden
    data.write_json(teach.FILE, d)
    return {"saved": True}


@router.get("/practice")
def practice(symbol: Literal["XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY"] = "XAUUSD", hours: Literal["1", "4"] = "4",
             user: dict = Depends(require_owner)):
    from lab import practice as p
    try:
        return p.question(symbol, int(hours))
    except (LookupError, FileNotFoundError) as e:
        raise HTTPException(404, f"No practice candles yet. Press Test again on the Strategy lab page first. ({e})")


# ------------------------------------------------------------------ Charts

FRAMES = {"5": ("TIMEFRAME_M5", 200), "15": ("TIMEFRAME_M15", 200), "60": ("TIMEFRAME_H1", 120), "240": ("TIMEFRAME_H4", 0), "1440": ("TIMEFRAME_D1", 0)}


def past_setups(B, hours, last=40):
    """Finished Candle Range setups on this chart and how each one ended, losses included."""
    from lab import candle_range, practice as p
    bl, out = candle_range.blocks(B, hours), []
    for k in range(max(1, len(bl) - last), len(bl) - 1):
        a, b = bl[k]
        side, _, sl, hi, lo = p.judge(B, bl[k - 1], a, b)
        if side is None or np.isnan(B.atr[b - 1]):
            continue
        entry, tp = float(B.o[b]), float(lo if side < 0 else hi)
        r, end, at = p.outcome(B, side, entry, sl, tp, b)
        if end == "time" and b + p.AFTER > B.n:
            r, end = None, "open"
        out.append({"t": int(B.t[b]), "side": "BUY" if side > 0 else "SELL", "hours": hours, "entry": entry, "stop": round(float(sl), 5), "target": tp, "r": r, "end": end})
    return out


_measured, _measuring = {}, threading.Lock()


def measured(symbol):
    """(how far price usually travels, how often the lean was right) from the lab's saved candles, worked out once a day."""
    from lab import data, smc
    if time.time() - _measured.get(symbol, (0, None))[0] > 86400:
        with _measuring:                                              # two charts opened at once don't do it twice
            if time.time() - _measured.get(symbol, (0, None))[0] > 86400:
                try:
                    B = data.Bars(symbol, data.load(symbol, use_mt5=False).tail(50000).reset_index(drop=True))
                    kept = smc.reach(B), smc.score(B)
                except (FileNotFoundError, ValueError, KeyError) as e:
                    print(f"Sweep levels not measured for {symbol}: {type(e).__name__}")
                    kept = None
                _measured[symbol] = time.time(), kept
    return _measured[symbol][1]


_got_ready = False


def get_ready():
    """Once after the start, in the background: read what the Charts page needs, so the first chart doesn't have to wait for it."""
    global _got_ready
    if _got_ready:
        return
    _got_ready = True
    import mt5_executor
    for symbol in SYMBOLS:
        try:
            measured(symbol)
            order_flow.read(mt5_executor.ensure_connected(), mt5_executor.broker_symbol(symbol), symbol, 60, FRAMES["60"][1], wait=0)
        except order_flow.StillReading:
            pass                                                      # it carries on by itself
        except Exception as e:  # noqa: BLE001  (the page reads it itself then)
            print(f"{symbol} not read ahead: {type(e).__name__}: {e}")
        time.sleep(0.2)


@router.get("/chart")
def chart(symbol: Literal["XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY"], minutes: Literal["5", "15", "60", "240", "1440"] = "15",
          user: dict = Depends(require_owner)):
    """Everything for the Charts page in one answer: candles, order flow, ranges, past setups and the trader's own trades."""
    import mt5_executor
    from lab import candle_range, data, smc
    try:
        mt5 = mt5_executor.ensure_connected()
        account = mt5.account_info()
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    name = mt5_executor.broker_symbol(symbol)
    frame, with_flow = FRAMES[minutes]
    rates = mt5.copy_rates_from_pos(name, getattr(mt5, frame), 0, 500)
    if rates is None or len(rates) == 0:
        raise HTTPException(503, f"MT5 has no candles for {name} right now")
    when = data.server_to_utc(np.asarray(rates["time"], "int64"))
    keep = when.notna().to_numpy()
    if minutes == "1440":                                                 # a daily candle belongs to its date, not to a clock time
        t = np.asarray(rates["time"], "int64")
    else:
        t = when.ffill().bfill().astype("datetime64[s, UTC]").astype("int64").to_numpy()
    out = {"symbol": symbol, "minutes": int(minutes), "digits": DIGITS[symbol], "stale": bool(time.time() - t[-1] > max(3600, int(minutes) * 120)),
           "candles": [[int(t[i]), *(float(rates[k][i]) for k in ("open", "high", "low", "close"))] for i in range(len(t)) if keep[i]],
           "flow": None, "flow_loading": False, "ranges": [], "setups": [], "smc": None, "open": [], "trades": []}
    if with_flow:
        try:
            f = order_flow.read(mt5, name, symbol, int(minutes), with_flow)
        except order_flow.StillReading:
            f, out["flow_loading"] = None, True
        except Exception as e:  # noqa: BLE001  (extra information)
            print(f"Order flow not read for {symbol}: {type(e).__name__}: {e}")
            f = None
        if f is not None and f["volume"].any():
            n = min(with_flow, len(f["t"]))
            out["flow"] = {"real": f["real"], "bars": [[int(f["t"][i]), round(float(f["delta"][i]), 4), round(float(f["net"][i])), int(f["absorbed"][i]),
                                                       int(f["diverged"][i])] for i in range(-n, 0)]}
    df = data.from_mt5(symbol, bars=4000, forming=True)                   # the hourly 200 average needs a few hundred hours
    if df is not None and len(df) >= 250:
        B = data.Bars(symbol, df)
        if time.time() - B.t[-1] <= 3600:
            out["ranges"] = [r for r in (candle_range.live(B, h, time.time()) for h in (4, 1)) if r]
        known = measured(symbol)
        if known:                                                          # levels are worth seeing while the market is closed too
            out["smc"] = smc.view(B, *known)
        out["setups"] = past_setups(B, 4)
    for p in mt5.positions_get() or ():
        if p.magic == 0 and p.symbol == name:
            out["open"].append({"side": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL", "lots": p.volume, "entry": p.price_open, "stop": p.sl or None,
                                "target": p.tp or None, "profit": round(p.profit + p.swap, 2)})
    try:
        rows = [x for x in load_trades(user["id"], 400) if x["symbol"] == name and (account is None or x["account"] == account.login)]
        out["trades"] = [{**plain({k: x[k] for k in ("side", "lots", "entry", "exit", "stop", "opened", "closed", "profit")}),
                          "r": round(x["profit"] / x["risk"], 2) if x["risk"] and x["closed"] else None} for x in merge_ideas(rows)]
    except Exception as e:  # noqa: BLE001  (the chart is still useful without them)
        print(f"Own trades not read: {type(e).__name__}: {e}")
    return out


# ------------------------------------------------------------------ Classic: the old bots

def _scheduler():
    from bot_scheduler import bot_scheduler
    return bot_scheduler


def park_classic_once():
    """The first start of the new TradeForge switches the old bots off. After that the switch on the Classic page decides."""
    from lab import data
    mark = data.LAB / "data" / "classic.json"
    if not mark.exists():
        _scheduler().set_paused(True)
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text(json.dumps({"parked": datetime.now(timezone.utc).isoformat(timespec="minutes")}), encoding="utf-8")


def classic_state(user_id):
    s = _scheduler()
    mine = s.get_all_bots(user_id)
    return {"on": not s.paused, "bots": len(mine), "started": sum(b["status"] == "RUNNING" for b in mine),
            "mt5": sum(b["status"] == "RUNNING" and b.get("execution_mode") == "MT5" for b in mine)}


@router.get("/classic")
def classic(user: dict = Depends(require_owner)):
    return classic_state(user["id"])


class ClassicBody(BaseModel):
    on: bool


@router.post("/classic")
def classic_switch(body: ClassicBody, user: dict = Depends(require_owner)):
    _scheduler().set_paused(not body.on)
    return classic_state(user["id"])


# ------------------------------------------------------------------ alerts

ALERTS = {"GOAL": "🎯", "GOAL_OPEN": "🎯", "LIMIT": "🛑", "MAX_TRADES": "✋"}


def pending_alert(day, alerted, today_key):
    """(message, new `alerted` value) the first time a status shows up today, else (None, alerted)."""
    sent = alerted.split(":")[1].split(",") if alerted.startswith(today_key + ":") else []
    if day["status"] not in ALERTS or day["status"] in sent:
        return None, alerted
    msg = f"{ALERTS[day['status']]} <b>{escape(day['text'])}</b>\nToday: {day['total']:+,.2f}\nNo more setups are sent until tomorrow."
    return msg, f"{today_key}:{','.join(sent + [day['status']])}"


def flow_line(f):
    if not f:
        return "Check order flow before you enter. "
    return f"Order flow{'' if f['real'] else ' (estimate)'}: <b>{f['verdict']}</b>, {escape(f['why'])}.\n"


def range_alert(symbol, r, late=False, own=None):
    s = r["setup"]
    risk = abs(s["entry"] - s["sl"])
    reward = abs(s["target"] - s["entry"]) / risk if risk else 0
    note = (f"⏰ Late: this formed at {datetime.fromtimestamp(s['at'], TZ):%H:%M}. Price is now <b>{r['price']:g}</b>, "
            f"with {reward_now(r):.1f}R left to the target.\n") if late else ""
    return (f"🕯 <b>Candle Range {r['hours']}h {s['side']} {escape(symbol)}</b>\n{note}<code>Entry  {s['entry']:g}</code>\n"
            f"<code>Stop   {s['sl']:g}</code>\n<code>Middle {s['mid']:g}</code>\n<code>Target {s['target']:g} ({reward:.1f}R)</code>\n"
            f"{flow_line(s.get('flow'))}{f'📓 {escape(own)}' + chr(10) if own else ''}The bare rules had no edge in testing.")


def flow_alert(symbol, r):
    """An order flow mark at the edge of the range, while the candle is still open. A heads-up, not an entry."""
    m, side, edge = r["mark"], r["side"], "high" if r["side"] == "SELL" else "low"
    left = int(r["closes_in"]) // 60
    return (f"🌊 <b>Order flow at the {r['hours']}h {edge}, {escape(symbol)}</b>\n{escape(m['why'].capitalize())}{'' if m['real'] else ' (estimate from MT5)'}.\n"
            f"<code>Price      {r['price']:g}</code>\n<code>Range {edge:<4} {r[edge]:g}</code>\n"
            f"Not an entry yet. It becomes a {side} setup only if the {r['hours']}h candle closes back {'below' if side == 'SELL' else 'above'} the {edge}, "
            f"in {f'{left // 60}h {left % 60}m' if left >= 60 else f'{left}m'}.\nThese marks had no edge in testing.")


def reward_now(r):
    """R left when you enter at the current price. Below zero when price is already past the stop or the target."""
    s, side = r["setup"], 1 if r["setup"]["side"] == "BUY" else -1
    risk = side * (r["price"] - s["sl"])
    return side * (s["target"] - r["price"]) / risk if risk > 0 else -1.0


DAY_DONE = "not sent: your trading day was finished"
ON_TIME, WORTH, ALERT_FILE = 900, 0.5, "data/alerts.json"     # seconds after the close; smallest target in R, as in the lab


def alert_log():
    from lab import data
    d = data.read_json(ALERT_FILE, {})
    return {"done": d.get("done", {}), "log": d.get("log", []), "error": d.get("error")}


def save_alert(book, title, result, key=None, at=None):
    from lab import data
    if key:
        book["done"] = dict(list({**book["done"], key: result}.items())[-300:])
    book["log"] = ([{"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "title": title, "result": result, "formed": at}] + book["log"])[:30]
    (data.LAB / "data").mkdir(parents=True, exist_ok=True)
    data.write_json(ALERT_FILE, book)


def deliver(book, title, text, key=None, at=None, result="sent", kind="signal", unproven=False):
    """Send one message and write down what happened. A setup that Telegram didn't take is tried again on the next round."""
    import notifier
    problem = notifier.deliver(text, kind, unproven)
    if problem is None:
        book["error"] = None
        save_alert(book, title, result, key, at)
    elif book["error"] != problem:                                     # written down once, not every 30 seconds
        book["error"] = problem
        save_alert(book, title, f"not delivered: {problem}", None, at)
    return problem


def setup_alerts(settings, day, now, lessons=None):
    """Candle Range setups for Telegram. Each one is handled once, also over a restart. One that formed while TradeForge was
    closed still goes out, marked as late, for half a candle, as long as neither stop nor target was touched."""
    setups = [h for h, on in ((4, settings["range_alerts"]), (1, settings.get("range_alerts_1h"))) if on]
    marks = [4] + [1] * bool(settings.get("range_alerts_1h")) if settings.get("flow_alerts") else []
    hours = tuple(sorted({*setups, *marks}, reverse=True))
    if not hours:
        return
    book = alert_log()
    for row in range_board(hours=hours):
        for r in row["ranges"]:
            m, s = r.get("mark"), r["setup"]
            if m and r["hours"] in marks:                                  # one per candle: the first mark is the news
                key, title = f"flow-{row['symbol']}-{r['hours']}-{r['began']}", f"{row['symbol']} {r['hours']}h order flow"
                if key not in book["done"]:
                    if day["can_trade"]:
                        deliver(book, title, flow_alert(row["symbol"], r), key, m["at"], unproven=True)
                    else:
                        save_alert(book, title, DAY_DONE, key, m["at"])
            if not s or s["done"] or r["hours"] not in setups:
                continue
            key, age = f"{row['symbol']}-{r['hours']}-{s['at']}", now.timestamp() - s["at"]
            if key in book["done"] or age >= r["hours"] * 1800:
                continue
            title, risk, late = f"{row['symbol']} {r['hours']}h {s['side']}", abs(s["entry"] - s["sl"]), age >= ON_TIME
            if not risk or abs(s["target"] - s["entry"]) < WORTH * risk:
                save_alert(book, title, "not sent: the target is too close for the stop", key, s["at"])
            elif not day["can_trade"]:
                save_alert(book, title, DAY_DONE, key, s["at"])
            elif late and reward_now(r) < WORTH:
                continue                                                   # price may still come back while it counts
            else:
                own = learned.for_setup(lessons, row["symbol"], s["side"], now.astimezone(TZ).hour // 4 * 4, "Candle Range", (s.get("flow") or {}).get("verdict")) if lessons else None
                deliver(book, title, range_alert(row["symbol"], r, late, own), key, s["at"], "sent late" if late else "sent", unproven=True)


def lesson_alerts(lessons, now):
    """A message the first time TradeForge trusts a lesson about you. Once per lesson, also when it comes and goes."""
    if not lessons:
        return
    book = alert_log()
    for r in lessons["lessons"]:
        key = f"lesson-{r['key']}-{r['status']}"
        if r["status"] == "watching" or not r["fact"] or key in book["done"]:
            continue
        what = "This costs you money. The lot size for it is halved, unless you switched that off." if r["status"] == "loses" else "This works for you. Keep doing it at your normal size."
        deliver(book, f"Learned: {r['name']}", f"📓 <b>TradeForge learned something about you</b>\n{escape(learned.say(r))}.\n{what}", key, int(now.timestamp()), kind="activity")


def monitor_once(user_id, now=None):
    now = now or datetime.now(timezone.utc)
    settings, alerted, _, _, day = snapshot(user_id)
    msg, new = pending_alert(day, alerted, now.astimezone(TZ).date().isoformat())
    if msg and deliver(alert_log(), day["text"], msg, kind="result" if day["status"].startswith("GOAL") else "warning") is None:
        save_settings(user_id, alerted=new)
    watch_challenge(user_id, day, now)
    lessons = learned_or_none(user_id)
    setup_alerts(settings, day, now, lessons)
    lesson_alerts(lessons, now)


@router.post("/alerts/test")
def alert_test(user: dict = Depends(require_owner)):
    problem = deliver(alert_log(), "Test message", "✅ <b>Test from the Day Desk</b>\nTelegram alerts work.", kind="activity")
    if problem:
        raise HTTPException(502, f"Telegram didn't take it: {problem}")
    return {"sent": True}


_flow_checked = 0.0


def check_flow():
    """Once a day: how good is the MT5 estimate? Compared with Binance's real numbers on Bitcoin, kept in Lab/data."""
    global _flow_checked
    from lab import data
    if time.time() - _flow_checked < 86400:
        return
    _flow_checked = time.time()
    import mt5_executor
    try:
        out = order_flow.compare(mt5_executor.ensure_connected(), mt5_executor.broker_symbol("BTCUSD"))
    except order_flow.StillReading:
        _flow_checked -= 86400 - 300                                      # again in five minutes
        return
    if out:
        (data.LAB / "data").mkdir(parents=True, exist_ok=True)
        data.write_json("data/order_flow.json", {**out, "at": datetime.now(timezone.utc).isoformat(timespec="minutes")})


def lab_due(now=None):
    """What the lab should do next by itself: (job, *arguments) or None. Weekly: find, test, combine. Monthly: test everything
    again with new candles. Daily: update the paper results. If the PC was off, it catches up at the next start."""
    from lab import data
    if time.time() - _lab_started < 6 * 3600:                             # a run that crashed isn't restarted in a loop
        return None
    res = data.read_json("results.json", None)
    if not res or not res.get("updated"):
        return None
    now = now or datetime.now(timezone.utc)

    def older(when, **age):
        return not when or now - datetime.fromisoformat(when) > timedelta(**age)
    if older(res.get("full") or max((t["tested"] for t in res["tests"] if t.get("tested")), default=None), days=30):
        return ("test",)
    routine = data.read_json("auto.json", {})
    from lab import ai
    key_added = (routine.get("note") or "").startswith("No AI key") and ai.services()
    if key_added or older(routine.get("last"), days=1 if routine.get("retry") else 7):
        return ("find",)
    if not data.read_json("lessons.json", {}).get("last") and routine and ai.services():      # no round of lessons finished yet
        return ("teach",)
    return ("test", "--forward") if older(res["updated"], hours=24) else None


async def run_forever(stop=lambda: False):
    from database import get_user_by_username
    owner = os.getenv("MT5_OWNER_USERNAME", "").strip()
    if not owner:
        return
    user, last_error = None, None
    while not stop():
        wait = MONITOR_SECONDS
        try:
            user = user or await asyncio.to_thread(get_user_by_username, owner)
            if user:
                await asyncio.to_thread(monitor_once, user["id"])
                await asyncio.to_thread(get_ready)
                await asyncio.to_thread(check_flow)
                due = lab_due()
                if due:
                    start_lab(*due)
            last_error = None
        except Exception as e:  # noqa: BLE001  (MT5 closed, no network...): keep going, print once
            if str(e) != last_error:
                print(f"⚠️  Day Desk monitor: {e}")
            last_error, wait = str(e), 120
        await asyncio.sleep(wait)
