"""
Keeps paper positions alive whether or not a paper bot is running.

Before this, open paper positions (manual trades included) were only priced,
checked for SL/TP and counted into equity/margin inside a RUNNING *paper*
bot's tick. With only MT5 bots (or none) running, a manual paper trade never
moved and the account's equity/margin stayed stale.

refresh_user(user_id) prices every open position (live MT5 tick when MT5 is
the data source, else the last 1h close), closes it if its SL or TP is hit,
then recomputes equity, used margin and free margin. run_forever() does that
for every user with open positions every PAPER_MONITOR_SECONDS (default 15).
"""

import asyncio
import os
import time

from database import db_connection
from orders import OrderManager
from paper_account import PaperAccountManager

INTERVAL = float(os.getenv("PAPER_MONITOR_SECONDS", "15"))


def hit_level(action: str, price: float, sl, tp):
    """'SL' / 'TP' if the price reached one, else None (stop checked first)."""
    if action == "BUY":
        if sl and price <= sl:
            return "SL"
        if tp and price >= tp:
            return "TP"
    else:
        if sl and price >= sl:
            return "SL"
        if tp and price <= tp:
            return "TP"
    return None


refreshed = {}                     # user -> when their positions were last priced


def positions_now(user_id: int) -> list:
    """Open positions with recent prices. The monitor prices them every INTERVAL, so a page only does it when that didn't happen."""
    rows = OrderManager.get_positions(user_id)
    if rows and time.monotonic() - refreshed.get(user_id, float("-inf")) > INTERVAL + 5:
        refresh_user(user_id)
        rows = OrderManager.get_positions(user_id)
    return rows


def refresh_user(user_id: int, price_now=None) -> list:
    """Reprice one user's open paper positions. Returns [{position_id, symbol, reason, price}] closed."""
    if price_now is None:
        from market_data import current_price as price_now
    closed = []
    refreshed[user_id] = time.monotonic()
    for p in OrderManager.get_positions(user_id):
        try:
            price, _, _ = price_now(p["symbol"], p.get("action"))
            if price is None:
                continue
            OrderManager.update_position(p["position_id"], price)
            sl = float(p["stop_loss"]) if p.get("stop_loss") else None
            tp = float(p["take_profit"]) if p.get("take_profit") else None
            hit = hit_level(p["action"], price, sl, tp)
            if hit and OrderManager.close_position(p["position_id"], exit_price=price,
                                                    reason=f"{hit} hit @ {price}"):
                closed.append({"position_id": p["position_id"], "symbol": p["symbol"],
                               "reason": hit, "price": price})
        except Exception as e:
            print(f"❌ Paper monitor: position {p.get('position_id')}: {e}")
    refresh_equity(user_id)
    return closed


def refresh_equity(user_id: int) -> None:
    """equity = balance + open P&L; free margin = equity - used margin."""
    try:
        positions = OrderManager.get_positions(user_id)
        open_pnl = sum(float(p.get("pnl") or 0) for p in positions)
        PaperAccountManager.update_equity(user_id, open_pnl, OrderManager.total_used_margin(positions))
    except Exception as e:
        print(f"❌ Paper monitor: equity for user {user_id}: {e}")


def users_with_open_positions() -> list:
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute("SELECT DISTINCT user_id FROM positions WHERE status = 'OPEN'")
            return [r[0] for r in cur.fetchall()]
        finally:
            cur.close()


def refresh_all() -> None:
    for user_id in users_with_open_positions():
        for c in refresh_user(user_id):
            print(f"💰 Paper monitor: closed {c['symbol']} ({c['reason']} @ {c['price']}) for user {user_id}")


async def run_forever(stop=lambda: False):
    while not stop():
        try:
            await asyncio.to_thread(refresh_all)
        except Exception as e:
            print(f"❌ Paper monitor: {e}")
        await asyncio.sleep(INTERVAL)
