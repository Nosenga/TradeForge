"""Practise a funded account ("prop firm challenge") on your own demo, with the firm's rules, before paying for one.

It starts from the challenge's size and adds the result of every trade you place by hand after the start. So take the lots
from the Day Desk: while a challenge runs, they are worked out for its size and not for the demo's balance.
It only watches. It can't close or block a trade, and the firm's own dashboard always has the last word.

Rules of The5ers High Stakes New, as published by comparison sites on 31 December 2026 (check the5ers.com before paying):
- 10% profit in phase 1 and 5% in phase 2, each with 3 days of at least 0.5% profit. No time limit.
- a day may not lose more than 5%, counted from the higher of balance and equity when the previous day closed, open trades included
- the account may never be 10% below its start. This line doesn't move.
- no new trades from 2 minutes before to 2 minutes after big news
- after both phases: a payout every 14 days, 80% for the trader
The firm's day ends at midnight on its MT5 server. New York + 7 hours is used here, like HFM: midnight in South Africa in winter.
"""
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

RULES = {"firm": "The5ers High Stakes New", "currency": "USD", "targets": {1: 10.0, 2: 5.0, 3: None}, "day_loss": 5.0, "total_loss": 10.0,
         "size": 2500, "fee": 19, "good_day": 0.5, "good_days": 3, "news_minutes": 2, "payout_days": 14, "split": 80}
PHASES = {1: "Phase 1", 2: "Phase 2", 3: "Funded"}
NEW_YORK = ZoneInfo("America/New_York")


def server_day(utc_naive):
    """The date on the firm's server at a (naive UTC) moment."""
    ny = utc_naive.replace(tzinfo=timezone.utc).astimezone(NEW_YORK).replace(tzinfo=None)
    return (ny + timedelta(hours=7)).date()


def day_ends(utc_naive):
    """When the firm's current day ends, naive UTC."""
    end = datetime.combine(server_day(utc_naive) + timedelta(days=1), datetime.min.time()) - timedelta(hours=7)
    return end.replace(tzinfo=NEW_YORK).astimezone(timezone.utc).replace(tzinfo=None)


def begin(account, now, phase=1, history=()):
    return {"size": RULES["size"], "phase": phase, "account": account, "started": now.isoformat(timespec="seconds"), "day_open": {}, "broken": None,
            "told": [], "history": list(history)[-20:]}


def mine(c, trades):
    """Only trades opened on the same account after the start."""
    start = datetime.fromisoformat(c["started"])
    return [t for t in trades if t["account"] == c["account"] and t["opened"] >= start]


def state(c, trades, rate, now):
    """Where the challenge stands, in its own currency. `trades` are the trader's own, in account money; `rate` is what 1 unit of the
    challenge's currency is worth in account money; `now` is naive UTC."""
    size, target = float(c["size"]), RULES["targets"][c["phase"]]
    rows = mine(c, trades)
    closed = sorted((t for t in rows if t["closed"]), key=lambda t: t["closed"])
    opened = [t for t in rows if not t["closed"]]
    floating = sum(t["profit"] for t in opened) / rate
    total_floor = size * (1 - RULES["total_loss"] / 100)
    balance, today, days, broken = size, server_day(now), {}, c["broken"]

    def day_floor(day, balance_at_open):
        base = max(balance_at_open, c["day_open"].get(day.isoformat(), 0))
        return base - min(base, size) * RULES["day_loss"] / 100                # the smaller amount, to be on the safe side
    for t in closed:
        day = server_day(t["closed"])
        d = days.setdefault(day, {"open": balance, "profit": 0.0})
        balance += t["profit"] / rate
        d["profit"] += t["profit"] / rate
        if not broken and balance <= total_floor + 1e-9:
            broken = {"rule": "total", "day": day.isoformat()}
        if not broken and balance <= day_floor(day, d["open"]) + 1e-9:
            broken = {"rule": "day", "day": day.isoformat()}
    equity = balance + floating
    d = days.get(today, {"open": balance, "profit": 0.0})
    floor = day_floor(today, d["open"])
    if not broken and equity <= max(floor, total_floor) + 1e-9:
        broken = {"rule": "total" if equity <= total_floor + 1e-9 else "day", "day": today.isoformat()}
    limit = min(max(d["open"], c["day_open"].get(today.isoformat(), 0)), size) * RULES["day_loss"] / 100
    room_today, room_total = max(0.0, equity - floor), max(0.0, equity - total_floor)
    good = sum(x["profit"] >= size * RULES["good_day"] / 100 - 1e-9 for x in days.values())
    profit, need = balance - size, size * target / 100 if target else None
    age = (now - datetime.fromisoformat(c["started"])).total_seconds() / 86400
    if broken:
        status = "BROKEN"
    elif target and profit >= need - 1e-9 and good >= RULES["good_days"] and not opened:
        status = "PASSED"
    elif not target and age >= RULES["payout_days"] and good >= RULES["good_days"] and profit > 0 and not opened:
        status = "PAYOUT"
    else:
        status = "OPEN"
    r = lambda x: round(x, 2)                                                 # noqa: E731
    return {"firm": RULES["firm"], "currency": RULES["currency"], "size": c["size"], "fee": RULES["fee"], "phase": c["phase"],
            "phase_name": PHASES[c["phase"]], "status": status, "broken": broken, "text": say(status, broken, target, profit, need, good, opened, age),
            "balance": r(balance), "equity": r(equity), "profit": r(profit), "target": r(need) if need else None, "target_percent": target,
            "day": {"profit": r(d["profit"] + floating), "limit": r(limit), "room": r(room_today), "ends": day_ends(now).isoformat() + "Z"},
            "total": {"limit": r(size - total_floor), "room": r(room_total), "floor": r(total_floor)}, "room": r(min(room_today, room_total)),
            "good_days": good, "good_days_needed": RULES["good_days"], "good_day": r(size * RULES["good_day"] / 100), "trades": len(rows),
            "open": len(opened), "started": c["started"] + "Z", "payout": r(max(0.0, profit) * RULES["split"] / 100) if not target else None,
            "history": c["history"][::-1]}


def say(status, broken, target, profit, need, good, opened, age):
    missing = RULES["good_days"] - good
    days = f"{missing} more day{'s' if missing > 1 else ''} of at least {RULES['good_day']:g}% profit"
    if status == "BROKEN":
        return ("The account fell 10% below its start, so it would be closed." if broken["rule"] == "total"
                else "You lost more than 5% in one day, so the account would be closed.")
    if status == "PASSED":
        return "Target reached inside every limit. You can start the next phase."
    if status == "PAYOUT":
        return "You could ask for a payout now."
    if target and profit >= need - 1e-9:
        return f"Target reached. You still need {days}." if missing > 0 else "Target reached. Close your open trade to pass."
    if target:
        return f"${need - profit:,.2f} to go" + (f", and {days}." if missing > 0 else ". You have enough good days.")
    waiting = [f"{math.ceil(RULES['payout_days'] - age)} more days"] * (age < RULES["payout_days"]) + [days] * (missing > 0) + ["a profit"] * (profit <= 0)
    return "For a payout you still need " + " and ".join(waiting) + "." if waiting else "Close your open trade to ask for a payout."


def note_day_open(c, s, now):
    """The firm counts a day from the higher of balance and equity. Remember the equity when it is seen right after the day began."""
    day = server_day(now).isoformat()
    if day in c["day_open"] or now - (day_ends(now) - timedelta(days=1)) > timedelta(minutes=10):
        return False
    c["day_open"] = {day: s["equity"]} | dict(list(c["day_open"].items())[-60:])
    return True


ALERT = {"half": "Half of today's loss limit is used", "close": "Less than a quarter of your loss limit is left",
         "BROKEN": "Challenge over", "PASSED": "Phase passed", "PAYOUT": "Payout possible"}


def news_to_tell(c, s, now):
    """(key, title) of the most important thing not told yet, or None. Limits are told once a day, results once."""
    if s["status"] != "OPEN":
        key = f"{s['status']}-{c['phase']}-{c['started']}"
        return None if key in c["told"] else (key, ALERT[s["status"]])
    if not s["trades"]:
        return None
    left = min(s["day"]["room"] / s["day"]["limit"], s["total"]["room"] / s["total"]["limit"] * 2)       # the total only matters near its end
    level = "close" if left < .25 else "half" if left <= .5 else None
    key = f"{level}-{server_day(now)}"
    if level is None or key in c["told"] or f"close-{server_day(now)}" in c["told"]:
        return None
    return key, ALERT[level]


def message(title, s):
    icon = {"BROKEN": "🛑", "PASSED": "🏆", "PAYOUT": "💰"}.get(s["status"], "⚠️")
    lines = [f"{icon} <b>{title}</b> ({s['phase_name']}, practice)", s["text"] if s["status"] != "OPEN" else "Stop here, or make the next trade smaller.",
             f"<code>Balance    ${s['balance']:,.2f}</code>"]
    if s["status"] == "OPEN":
        lines += [f"<code>Room today ${s['day']['room']:,.2f}</code>", f"<code>Room total ${s['total']['room']:,.2f}</code>"]
    return "\n".join(lines)


def blocked_by_news(events, symbol, now):
    """The big news that forbids a new trade right now, or None. `events` as in the Day Desk, `now` with a time zone."""
    wanted = ("USD", "JPY") if "JPY" in symbol else ("USD",)
    for e in events:
        if e["currency"] in wanted and abs((datetime.fromisoformat(e["time"]) - now).total_seconds()) <= RULES["news_minutes"] * 60:
            return e["title"]
    return None
