"""
Prompt 9: the bot's messages to my phone, through TradeForge's Telegram bot.

    python -m alpha.alerts        send a test message

Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in Backend/engine/.env. Without them, or when Telegram
can't be reached, alerts are only in Alpha/logs/alerts.log. A message that fails never stops the bot.
"""

import json
import os
from html import escape

import pandas as pd
from dotenv import load_dotenv

import notifier
from alpha import keys_check
from alpha import settings as cfg

LONGEST = 3500                  # Telegram takes 4,096 characters, tags included


def send(text: str) -> str:
    """Send one message now. Returns what went wrong, or an empty text. The token is never in it."""
    if "TELEGRAM_BOT_TOKEN" not in os.environ:
        load_dotenv(keys_check.ENV)
    if not notifier.enabled():
        return "Telegram isn't set up"
    try:
        notifier._post(f"{notifier.header('lab')}<b>ALPHA bot</b>\n{escape(text[:LONGEST], quote=False)}")
        return ""
    except Exception as e:                       # whatever goes wrong, the bot has to carry on
        token = notifier._creds()[0]
        return f"{type(e).__name__}: {e}".replace(token, "***")


def once(text: str, session: str, logs) -> str:
    """send(), but not when the same text already went out for this session. The bot retries every 30 minutes."""
    path = logs / "sent.json"
    sent = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    texts = sent.get("texts", []) if sent.get("session") == session else []
    if text in texts:
        return ""
    wrong = send(text)
    if not wrong:
        path.write_text(json.dumps({"session": session, "texts": [*texts, text]}, indent=1) + "\n", encoding="utf-8", newline="\n")
    return wrong


def held(ticker: str) -> str:
    return "cash" if ticker == cfg.CASH else ticker


def evening(done: dict) -> str:
    """The summary after a run. `done` is what bot.work returned."""
    out = [f"Run for {pd.Timestamp(done['session']):%a %d %b %Y}: {'some orders failed' if done['failed'] else 'done'}"]
    if done["regime"]:
        r = done["regime"][0]                    # the engine comes first
        out.append(f"{r['ticker']} is {'above' if r['above'] else 'below'} its {done['line_days']}-day line")
    out.append(f"Core: {held(done['core'])}{' (market filter on)' if done['filter_on'] else ''}")
    out.append(f"AI call: {done['call']}")
    does = {"enter": "buy signal", "exit": "exit signal", "swap": "exit, then buy again", "none": "no signal"}
    for name, s in done["sleeves"].items():
        out.append(f"{name}: {'in a trade' if s['position'] else 'flat'}, {does[s['action']]}")
    out += [f"Order: {o['side']} {o['lots']:g} lots of {o['ticker']}, about {o['value']:,.0f} {done['currency']}" for o in done["orders"]] or ["No orders"]
    if done.get("limits"):
        out.append(f"Risk limits on: {done['limits']}")
    return "\n".join([*out, f"Account: {done['equity']:,.2f} {done['currency']}"])


def morning(session: str, orders: pd.DataFrame, found: list, equity: float, currency: str) -> str:
    """The summary after the morning check. `orders` is orders.csv, `found` is what morning.check returned."""
    rows = orders[orders["session"] == session]
    out = [f"Check for {pd.Timestamp(session):%a %d %b %Y}: {'look at this' if any(bad for _, bad in found) else 'all good'}"]
    for r in rows[rows["result"] == "filled"].to_dict("records"):
        stop = f", stop at {float(r['stop']):,.2f}" if r["stop"] == r["stop"] and r["stop"] else ""
        out.append(f"Filled: {r['side']} {float(r['lots']):g} lots of {r['ticker']} at {float(r['fill']):,.2f}{stop}")
    if len(out) == 1:
        out.append("No orders filled")
    return "\n".join([*out, *(text for text, _ in found), f"Account: {equity:,.2f} {currency}"])


def main():
    wrong = send("Test message. Your phone alerts work.")
    raise SystemExit(f"Not sent: {wrong}" if wrong else print("Sent. Check your phone."))


if __name__ == "__main__":
    main()
