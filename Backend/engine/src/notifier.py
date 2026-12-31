"""
Telegram alerts for TradeForge bots, through the same free bot as the other Forges.
Every message starts with a line that says which Forge it is from and what kind of message it is, the same in all Forges.

Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in Backend/engine/.env (same values as
SignalForge). Blank = alerts off. Messages go out from a background thread and
never raise, so Telegram can never slow down or break the bot loop. The token is
never printed.
"""

import json
import os
import queue
import threading
import urllib.error
import urllib.request
from html import escape

API = "https://api.telegram.org"
TAG = "🛠 <b>TradeForge</b>"
# The same kinds and icons in every Forge, so a message is recognised at a glance.
KINDS = {"signal": "📈", "activity": "⚙️", "result": "📊", "warning": "⚠️", "lab": "🧪", "hub": "🧭"}

_q: "queue.Queue[str]" = queue.Queue(maxsize=200)
_worker = None
_lock = threading.Lock()


def _creds():
    return os.getenv("TELEGRAM_BOT_TOKEN", "").strip(), os.getenv("TELEGRAM_CHAT_ID", "").strip()


def header(kind="activity", unproven=False) -> str:
    """First line of a message. `unproven` = the setup hasn't passed a test on prices it had never seen."""
    return f"{TAG} │ {KINDS[kind]} <b>{kind.upper()}</b>{' · ⚠️ <b>UNPROVEN</b>' if unproven else ''}\n"


def enabled() -> bool:
    token, chat = _creds()
    return bool(token and chat)


def send(html: str, kind="activity", unproven=False) -> bool:
    """Queue an HTML message, with its header. Returns False when alerts are off or the queue is full."""
    global _worker
    if not enabled():
        return False
    with _lock:
        if _worker is None:
            _worker = threading.Thread(target=_run, name="tradeforge-telegram", daemon=True)
            _worker.start()
    try:
        _q.put_nowait(header(kind, unproven) + html)
        return True
    except queue.Full:
        return False


def deliver(html: str, kind="activity", unproven=False):
    """Send now and say what happened: None when Telegram took it, else the reason. Never raises, never shows the token."""
    token, _ = _creds()
    if not enabled():
        return "TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing in Backend/engine/.env"
    try:
        _post(header(kind, unproven) + html)
        return None
    except Exception as e:  # noqa: BLE001
        return str(e).replace(token, "***")


def _run():
    while True:
        text = _q.get()
        try:
            _post(text)
        except Exception as e:  # noqa: BLE001
            token, _ = _creds()
            print(f"⚠️  Telegram: {str(e).replace(token, '***') if token else e}")
        finally:
            _q.task_done()


def _post(text: str):
    token, chat = _creds()
    data = json.dumps({"chat_id": chat, "text": text, "parse_mode": "HTML",
                       "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(f"{API}/bot{token}/sendMessage", data=data,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"network error: {e.reason}") from None


# ------------------------------------------------------------------ messages
ALERT_TYPES = {"MT5_ORDER": "🟢", "MT5_REFUSED": "🛑", "KILL_SWITCH": "🛑"}


def event_kind(log_type):
    return "warning" if log_type in ("MT5_REFUSED", "KILL_SWITCH") else "activity"


def bot_event(bot_id, log_type, message, symbol=None):
    """The bot_logs events worth a phone alert: MT5 orders and refusals, kill switches, closed trades."""
    icon = ALERT_TYPES.get(log_type)
    if icon is None and log_type == "INFO" and str(message).startswith("Trade closed"):
        icon = "💰"
    if icon is None:
        return None
    where = f" {escape(symbol)}" if symbol else ""
    return f"{icon} <b>Bot {bot_id}{where}</b> · {escape(log_type.replace('_', ' ').title())}\n{escape(str(message))}"


def paper_open(bot_id, action, symbol, price, sl, tp):
    icon = "🟢" if action == "BUY" else "🔴"
    return (f"{icon} <b>Bot {bot_id} paper {escape(action)} {escape(symbol)}</b>\n"
            f"<code>Entry {price}</code>\n<code>SL    {sl}</code>\n<code>TP    {tp}</code>")
