"""
The check after the bot's run: are the positions right, and does every sleeve trade still have its stop?

    python -m alpha.morning

The bot already reads its fills and sets the stops, because MT5 fills at once. This looks again
later in the day, puts back a stop that has gone missing, and alerts for orders that didn't fill.
"""

import pandas as pd

from alpha import alerts, bot, live_page


def check(broker, state: dict, session: str, rows: pd.DataFrame) -> list:
    """Fix what can be fixed. Changes `state` for stops that filled. Returns [(text, is an alert)]."""
    held = broker.positions()
    out = [(n, False) for n in bot.reconcile(state, held, broker.open_orders(), broker.stopped)]
    now = {p["ticket"]: p for p in held}
    for name, s in state["sleeves"].items():
        p = s["position"]
        if not p or abs(now[p["ticket"]]["stop"] - p["stop"]) < 1e-6:
            continue
        why = broker.set_stop(p["ticker"], p["ticket"], p["stop"])
        out.append((f"{name}: couldn't put its stop back at {p['stop']:,.2f} ({why})", True) if why else
                   (f"{name}: its stop was gone or moved, and is back at {p['stop']:,.2f}", False))
    for _, r in rows[(rows["session"] == session) & (rows["result"] == "failed")].iterrows():
        out.append((f"{r['part']}: the {r['side']} of {r['ticker']} didn't fill ({r['why']})", True))
    return out


def main():
    from alpha.broker import server_now
    session = f"{server_now():%Y-%m-%d}"
    row = {"time": bot.now(), "session": session}
    try:
        with bot.Lock():
            state = bot.read_state()
            if not state or state["session"] != session:
                raise bot.Stop(f"the bot has no finished run for {session}")
            broker = bot.connect()
            account = broker.account()
            if account["login"] != state["login"]:
                raise bot.Stop("Alpha/logs/state.json belongs to another account")
            path = bot.LOGS / "orders.csv"
            rows = pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame(columns=bot.ORDER_COLUMNS)
            found = check(broker, state, session, rows)
            for text, bad in found:
                bot.alert(text) if bad else print(text)
            bot.write_json("state.json", state)
            bad = sum(b for _, b in found)
            row |= {"result": "check: " + ("; ".join(t for t, _ in found) or "all good"), "equity": round(account["equity"], 2), "failed": bad}
            bot.tell(alerts.morning(session, rows, found, account["equity"], account["currency"]))
            print("Everything is as it should be." if not found else f"{len(found)} things found.")
    except Exception as e:
        row["result"] = f"check stopped: {e}"
        bot.alert(f"morning check: {e}")
    bot.add_row("runs.csv", bot.RUN_COLUMNS, row)
    live_page.refresh()


if __name__ == "__main__":
    main()
