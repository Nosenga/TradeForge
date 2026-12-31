"""
Routes for the Forge Hub Telegram bot (the ForgeHub folder next to this repo).

- Every route needs the X-Forge-Hub-Key header to equal FORGE_HUB_KEY in .env
  (blank = routes off), and the call must come from this PC (127.0.0.1).
- Pause only stops NEW entries. Paper positions are still managed (SL/TP), MT5
  positions keep their broker SL/TP, and the kill switch, DEMO-only rule and
  risk limits are not touched.
"""

import asyncio
import hmac
import os
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from bot_scheduler import bot_scheduler

router = APIRouter(prefix="/api/v1/hub", include_in_schema=False)


def require_hub(request: Request, x_forge_hub_key: str = Header(default="")):
    want = os.getenv("FORGE_HUB_KEY", "").strip()
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Forge Hub routes only answer this PC")
    if not want or not hmac.compare_digest(x_forge_hub_key.encode(), want.encode()):
        raise HTTPException(403, "Forge Hub key missing or wrong (FORGE_HUB_KEY in Backend/engine/.env)")


def _mt5_today():
    """TradeForge's closed MT5 deals since 00:00 UTC (magic 770077 only)."""
    import mt5_executor
    mt5 = mt5_executor.ensure_connected()
    acc = mt5_executor.account()
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    deals = [d for d in (mt5.history_deals_get(midnight, datetime.now(timezone.utc)) or ())
             if d.magic == mt5_executor.MAGIC and d.entry == getattr(mt5, "DEAL_ENTRY_OUT", 1)]
    pnl = [float(d.profit) + float(getattr(d, "commission", 0)) + float(getattr(d, "swap", 0)) for d in deals]
    return {"closed": len(deals), "wins": sum(p > 0 for p in pnl), "losses": sum(p < 0 for p in pnl),
            "pnl": round(sum(pnl), 2), "currency": acc["currency"], "account": acc,
            "open": len(mt5_executor.positions(only_tradeforge=True))}


def _paper_today():
    from database import db_connection
    midnight = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("SELECT pnl FROM positions WHERE status = 'CLOSED' AND close_time >= %s", (midnight,))
            pnl = [float(r[0] or 0) for r in cur.fetchall()]
            cur.execute("SELECT COUNT(*) FROM positions WHERE status = 'OPEN'")
            open_n = cur.fetchone()[0]
        finally:
            cur.close()
    return {"closed": len(pnl), "wins": sum(p > 0 for p in pnl), "losses": sum(p < 0 for p in pnl),
            "pnl": round(sum(pnl), 2), "open": open_n}


@router.get("/status", dependencies=[Depends(require_hub)])
async def hub_status():
    running = [b for b in bot_scheduler.bots.values() if b.is_running]
    lines = [f"{len(running)} bot(s) running: " + (", ".join(
        f"#{b.bot_id} {b.symbol} {b.timeframe} {b.execution_mode}" for b in running) or "none")]
    live = os.getenv("LIVE_TRADING_ENABLED", "false").strip().lower() == "true"
    lines.append(f"MT5 live orders {'ON (demo only)' if live else 'OFF (kill switch)'}")
    if any(b.execution_mode == "MT5" for b in running):
        try:
            import mt5_executor
            acc = await asyncio.to_thread(mt5_executor.connect)
            lines.append(f"MT5 {acc['trade_mode']} · balance {acc['balance']:.2f} {acc['currency']} "
                         f"· equity {acc['equity']:.2f}")
        except Exception as e:  # noqa: BLE001
            lines.append(f"MT5 not reachable: {e}")
    try:                                   # Day Desk: the last alerts and whether they reached you
        import day_desk
        for e in day_desk.alert_log()["log"][:3]:
            lines.append(f"Day Desk {str(e.get('at', ''))[11:16]} UTC: {e.get('title', '')} ({e.get('result', '')})")
    except Exception:  # noqa: BLE001
        pass
    if bot_scheduler.paused:
        lines.append("Paused from Telegram: no new bot entries. Send /resume trade to undo.")
    return {"paused": bot_scheduler.paused, "lines": lines}


@router.post("/pause", dependencies=[Depends(require_hub)])
async def hub_pause():
    bot_scheduler.set_paused(True)
    return {"message": "No new entries. Paper SL/TP are still watched; MT5 trades keep their broker SL/TP."}


@router.post("/resume", dependencies=[Depends(require_hub)])
async def hub_resume():
    bot_scheduler.set_paused(False)
    return {"message": "Bots take new entries again on their next check (within a minute)."}


@router.get("/today", dependencies=[Depends(require_hub)])
async def hub_today():
    out = {"lines": []}
    if any(b.execution_mode == "MT5" for b in bot_scheduler.bots.values()):
        try:
            m = await asyncio.to_thread(_mt5_today)
            out.update({k: m[k] for k in ("closed", "wins", "losses", "pnl", "currency", "open")})
            out["lines"].append("MT5 demo (TradeForge trades only)")
        except Exception as e:  # noqa: BLE001
            out["lines"].append(f"MT5 not reachable: {e}")
    try:
        p = await asyncio.to_thread(_paper_today)
        out["lines"].append(f"Paper: {p['closed']} closed ({p['wins']}W {p['losses']}L) · "
                            f"{p['pnl']:+.2f} USD · {p['open']} open")
    except Exception as e:  # noqa: BLE001
        out["lines"].append(f"Paper results unavailable: {e}")
    return out


class LocalForge:
    """ForgeHub's in-process adapter for TradeForge (used when the listener runs inside TradeForge)."""
    key, name, icon, can_pause = "tradeforge", "TradeForge", "🛠", True
    label = "🛠 TradeForge"

    def alive(self):
        return True

    def status(self):
        return asyncio.run(hub_status())

    def pause(self):
        return asyncio.run(hub_pause())["message"]

    def resume(self):
        return asyncio.run(hub_resume())["message"]

    def today(self):
        return asyncio.run(hub_today())


def start_listener():
    """Start ForgeHub's Telegram command listener in a thread (no-op without a token or with FORGE_HUB_COMMANDS=false)."""
    if os.getenv("FORGE_HUB_COMMANDS", "true").strip().lower() == "false":
        return None
    from forgehub import forges as fg
    from forgehub.config import Settings
    from forgehub.hub import Hub
    import threading
    s = Settings.load()
    if not (s.token and s.chat_id):
        return None
    hub = Hub(s, forges=fg.build(s, local=LocalForge()))
    threading.Thread(target=hub.run_when_free, args=("TradeForge",), name="forgehub", daemon=True).start()
    return hub
