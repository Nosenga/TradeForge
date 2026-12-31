"""Day Desk: one page for a manual day trader. Plan, size, stop at the goal or the loss limit, and learn from the journal.

It only reads MT5 (balance, positions, deals, prices) and never sends an order. It can't block a trade placed on a
phone: it warns on the page and through Telegram. Hand-made trades are the ones with magic number 0; trades by the
bots are ignored. "Today" is the trader's own day (DESK_TIMEZONE, default Africa/Johannesburg).
"""
import asyncio
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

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
            "range_alerts": True}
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


def get_settings(user_id):
    from database import db_connection
    with db_connection() as conn:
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


FIELDS = ("id", "account", "position_id", "symbol", "side", "lots", "entry", "exit", "stop", "opened", "closed", "profit",
          "risk", "currency", "setup", "flow", "followed_plan", "note")


def save_trades(user_id, trades):
    """Insert or refresh trades read from MT5. The first stop ever seen and all notes are kept."""
    from database import db_connection
    if not trades:
        return
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            for t in trades:
                cur.execute("""
                    INSERT INTO desk_journal (user_id, account, position_id, symbol, side, lots, entry, exit, stop, opened,
                                              closed, profit, risk, currency)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (user_id, account, position_id) DO UPDATE SET
                        lots = EXCLUDED.lots, entry = EXCLUDED.entry, exit = EXCLUDED.exit, closed = EXCLUDED.closed,
                        profit = EXCLUDED.profit, stop = COALESCE(desk_journal.stop, EXCLUDED.stop),
                        risk = COALESCE(desk_journal.risk, EXCLUDED.risk)
                """, (user_id, t["account"], t["position_id"], t["symbol"], t["side"], t["lots"], t["entry"], t["exit"],
                      t["stop"], t["opened"], t["closed"], t["profit"], t["risk"], t["currency"]))
            conn.commit()
        finally:
            cur.close()


def load_trades(user_id, days):
    from database import db_connection
    with db_connection() as conn:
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
    mt5, acc, trades = sync(user_id, days)
    rate = rate_to(mt5, settings["goal_currency"], acc["currency"])
    day = day_state(settings, acc["balance"], trades, day_start(), settings["goal"] * rate if rate else None)
    day["goal_note"] = None if rate else f"No {settings['goal_currency']} price in MT5, so the goal can't be checked on this account."
    day["goal_check"] = goal_check(day["goal"], day["risk"], acc["balance"], settings["risk_percent"])
    return settings, alerted, mt5, acc, day


def range_board(hours=(4, 1)):
    """Candle Range state for the four symbols, from live MT5 candles."""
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
        out.append({"symbol": sym, "ranges": rows, "note": "Market closed" if stale else None})
    return out


def upcoming_news(now=None, hours=24):
    from news_guard import calendar
    now = now or datetime.now(timezone.utc)
    usable = calendar.refresh(now)
    rows = [{"title": e["title"], "currency": e["currency"], "time": e["time"].isoformat()} for e in calendar.events
            if e["currency"] in ("USD", "JPY") and e["impact"].lower() == "high"
            and now - timedelta(hours=1) <= e["time"] <= now + timedelta(hours=hours)]
    return {"ok": usable, "events": sorted(rows, key=lambda e: e["time"])}


@router.get("/today")
def today(user: dict = Depends(require_owner)):
    now = datetime.now(timezone.utc)
    out = {"now": now.isoformat(), "sessions": sessions(now), "news": upcoming_news(now), "symbols": SYMBOLS,
           "connected": False, "settings": get_settings(user["id"])[0]}
    try:
        _, _, _, acc, day = snapshot(user["id"])
        out.update(connected=True, day=day, ranges=range_board(),
                   account={k: acc[k] for k in ("login", "currency", "trade_mode", "balance", "equity")})
    except RuntimeError as e:
        out["error"] = str(e)
    return out


class SettingsIn(BaseModel):
    goal: float = Field(..., ge=0, le=10_000_000)
    goal_currency: str = Field("ZAR", pattern="^[A-Z]{3}$")
    risk_percent: float = Field(..., gt=0, le=5)
    loss_percent: float = Field(..., gt=0, le=20)
    max_trades: int = Field(..., ge=1, le=20)
    range_alerts: bool = True


@router.put("/settings")
def put_settings(body: SettingsIn, user: dict = Depends(require_owner)):
    save_settings(user["id"], body.model_dump())
    return body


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
    plan = lot_plan(acc["balance"], day["risk"], loss, info.volume_min, info.volume_step, info.volume_max) if loss else None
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
            "full_profit": round(sum(r * plan["loss"] * x / plan["lots"] for r, x in parts), 2),
            "not_split": len(parts) < sum(w > 0 for w in SPLITS[body.split]), "warning": warning,
            "goal_price": round(entry + sign * need / per_price, digits) if need else None,
            "goal_r": round(need / plan["loss"], 1) if need else None, "day": day}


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
    return {"note": note, "setups": SETUPS, "flow": FLOW, "stats": view["stats"], "trades": [plain(t) for t in view["trades"]]}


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
    return {"saved": True}


# ------------------------------------------------------------------ strategy lab

_lab = None                                       # the running lab process
_lab_started = 0.0


def start_lab(*args):
    global _lab, _lab_started
    if _lab is not None and _lab.poll() is None:
        return False
    _lab_started = time.time()
    _lab = subprocess.Popen([sys.executable, "-m", "lab.run", *args], cwd=Path(__file__).parent)
    return True


@router.get("/lab")
def lab_results(user: dict = Depends(require_owner)):
    from lab import data
    from lab.recipes import RECIPES
    res = data.read_json("results.json", {"tests": [], "frozen": [], "exams": 0, "updated": None})
    about = {k: {"name": v["name"], "source": v["source"], "url": v["url"], "about": (v["fn"].__doc__ or "").strip().split("\n")[0]}
             for k, v in RECIPES.items()}
    about["candle_range"]["about"] = "The next 4h candle sweeps one side of the range, closes back inside, trade to the other side."
    running = _lab is not None and _lab.poll() is None
    return {**res, "recipes": about, "running": running, "failed": _lab is not None and not running and _lab.returncode != 0}


@router.post("/lab/run")
def lab_run(user: dict = Depends(require_owner)):
    if not start_lab():
        raise HTTPException(409, "The lab is already running")
    return {"started": True}


# ------------------------------------------------------------------ alerts

ALERTS = {"GOAL": "🎯", "GOAL_OPEN": "🎯", "LIMIT": "🛑", "MAX_TRADES": "✋"}


def pending_alert(day, alerted, today_key):
    """(message, new `alerted` value) the first time a status shows up today, else (None, alerted)."""
    sent = alerted.split(":")[1].split(",") if alerted.startswith(today_key + ":") else []
    if day["status"] not in ALERTS or day["status"] in sent:
        return None, alerted
    msg = f"{ALERTS[day['status']]} <b>{escape(day['text'])}</b>\nToday: {day['total']:+,.2f}"
    return msg, f"{today_key}:{','.join(sent + [day['status']])}"


def range_alert(symbol, r):
    s = r["setup"]
    risk = abs(s["entry"] - s["sl"])
    reward = abs(s["target"] - s["entry"]) / risk if risk else 0
    return (f"🕯 <b>Candle Range {r['hours']}h {s['side']} {escape(symbol)}</b>\n<code>Entry  {s['entry']:g}</code>\n"
            f"<code>Stop   {s['sl']:g}</code>\n<code>Middle {s['mid']:g}</code>\n<code>Target {s['target']:g} ({reward:.1f}R)</code>\n"
            "Check order flow before you enter. The bare rules had no edge in testing.")


_seen = set()                                     # Candle Range setups already announced


def monitor_once(user_id, now=None):
    import notifier
    now = now or datetime.now(timezone.utc)
    settings, alerted, _, _, day = snapshot(user_id)
    msg, new = pending_alert(day, alerted, now.astimezone(TZ).date().isoformat())
    if msg:
        save_settings(user_id, settings, new)
        notifier.send(msg)
    if settings["range_alerts"] and day["can_trade"]:
        for row in range_board(hours=(4,)):
            for r in row["ranges"]:
                s = r["setup"]
                if s and not s["done"] and now.timestamp() - s["at"] < 900 and (row["symbol"], s["at"]) not in _seen:
                    _seen.add((row["symbol"], s["at"]))
                    notifier.send(range_alert(row["symbol"], r))


def lab_due(now=None):
    """Paper results once a day, a full retest with new candles once a month."""
    from lab import data
    if time.time() - _lab_started < 6 * 3600:                             # a run that crashed isn't restarted in a loop
        return None
    res = data.read_json("results.json", None)
    if not res or not res.get("updated"):
        return None
    now = now or datetime.now(timezone.utc)
    tested = max((t["tested"] for t in res["tests"]), default=None)
    if tested and now - datetime.fromisoformat(tested) > timedelta(days=30):
        return ()
    return ("--forward",) if now - datetime.fromisoformat(res["updated"]) > timedelta(hours=24) else None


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
                due = lab_due()
                if due is not None:
                    start_lab(*due)
            last_error = None
        except Exception as e:  # noqa: BLE001  (MT5 closed, no network...): keep going, print once
            if str(e) != last_error:
                print(f"⚠️  Day Desk monitor: {e}")
            last_error, wait = str(e), 120
        await asyncio.sleep(wait)
