"""
Which bot settings are filled in, in Backend/engine/.env. Prints "set" or "missing", never a value.
The bot uses the same MT5 login as the rest of TradeForge.

    python -m alpha.keys_check
"""

import os

from dotenv import load_dotenv

from alpha import settings as cfg

ENV = cfg.ROOT / "Backend" / "engine" / ".env"
NEEDED = ("MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER")


def missing() -> list:
    load_dotenv(ENV)
    return [k for k in NEEDED if not os.getenv(k, "").strip()]


def main():
    gone = missing()
    for k in NEEDED:
        print(f"{k:20} {'missing' if k in gone else 'set'}")
    path = os.getenv("MT5_PATH", "").strip()
    print(f"{'MT5_PATH':20} {'set' if path else 'not set, so Python looks for MT5 itself'}")
    on = os.getenv("LIVE_TRADING_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
    print(f"{'LIVE_TRADING_ENABLED':20} {'true' if on else 'not true, so the bot cannot send orders'}")
    if gone or not on:
        raise SystemExit("Fill in what's missing in Backend/engine/.env, then run this again.")


if __name__ == "__main__":
    main()
