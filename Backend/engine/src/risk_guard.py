"""
Risk guard for live (MetaTrader) orders.

EVERY order that would go to a real MT5 terminal must pass check_order()
first. It is pure Python with no MT5 import, so it is easy to test and the
same rules apply whichever connection is used (Python package or EA).

Rules, strictest first:
1. Kill switch: LIVE_TRADING_ENABLED must be "true" in .env (default off).
2. Demo accounts only. There is deliberately NO setting to allow a real-money
   account; changing that needs a code change and a written decision.
3. Symbol must be on the allow-list.
4. Every order needs a stop loss on the correct side of the entry price.
5. Lot size <= MAX_LOT_SIZE.
6. Open positions < MAX_OPEN_POSITIONS (and one per symbol, like the bots).
7. Today's loss (realised + open) must be under MAX_DAILY_LOSS_PERCENT of the
   balance at the start of the UTC day. Once hit, no new orders until tomorrow.
"""

import os
from dataclasses import dataclass, field
from typing import List, Optional


def _env_bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class RiskLimits:
    live_trading_enabled: bool = False
    max_lot_size: float = 0.10
    max_open_positions: int = 3
    max_daily_loss_percent: float = 2.0
    allowed_symbols: List[str] = field(default_factory=lambda: ["EURUSD", "USDJPY", "XAUUSD"])

    @classmethod
    def from_env(cls) -> "RiskLimits":
        symbols = os.getenv("LIVE_ALLOWED_SYMBOLS", "EURUSD,USDJPY,XAUUSD")
        return cls(
            live_trading_enabled=_env_bool("LIVE_TRADING_ENABLED"),
            max_lot_size=float(os.getenv("LIVE_MAX_LOT_SIZE", "0.10")),
            max_open_positions=int(os.getenv("LIVE_MAX_OPEN_POSITIONS", "3")),
            max_daily_loss_percent=float(os.getenv("LIVE_MAX_DAILY_LOSS_PERCENT", "2.0")),
            allowed_symbols=[s.strip().upper() for s in symbols.split(",") if s.strip()],
        )


@dataclass
class Decision:
    allowed: bool
    reason: str

    def __bool__(self):
        return self.allowed


def check_alpha(account: dict, limits: Optional[RiskLimits] = None) -> Decision:
    """The two rules every order of the ALPHA bot has to pass: the kill switch, and demo accounts only.

    Its sizes, stops and loss limit come from Alpha/config/system.yaml and alpha/bot.py, so the lot cap
    and symbol list above, which belong to the older bots, don't apply.
    """
    limits = limits or RiskLimits.from_env()
    if not limits.live_trading_enabled:
        return Decision(False, "Trading is switched off (set LIVE_TRADING_ENABLED=true in .env)")
    mode = str(account.get("trade_mode", "")).upper()
    if mode != "DEMO":
        return Decision(False, f"Refused: account is {mode or 'UNKNOWN'}, only DEMO accounts are allowed")
    return Decision(True, "OK")


def check_order(symbol: str, action: str, lot_size: float, price: float,
                stop_loss: Optional[float], account: dict,
                open_positions: list, day_start_balance: float,
                limits: Optional[RiskLimits] = None) -> Decision:
    """Decide whether a live order may be sent.

    account: {"trade_mode": "DEMO" | "REAL" | "CONTEST", "balance": float, "equity": float}
    open_positions: list of dicts with at least "symbol"
    day_start_balance: account balance at 00:00 UTC today
    """
    limits = limits or RiskLimits.from_env()
    symbol = (symbol or "").upper()
    action = (action or "").upper()

    if not limits.live_trading_enabled:
        return Decision(False, "Live trading is switched off (set LIVE_TRADING_ENABLED=true in .env)")

    mode = str(account.get("trade_mode", "")).upper()
    if mode != "DEMO":
        return Decision(False, f"Refused: account is {mode or 'UNKNOWN'}, only DEMO accounts are allowed")

    if symbol not in limits.allowed_symbols:
        return Decision(False, f"{symbol} is not in LIVE_ALLOWED_SYMBOLS")

    if action not in ("BUY", "SELL"):
        return Decision(False, f"Unknown action {action}")

    if stop_loss is None or stop_loss <= 0:
        return Decision(False, "Every live order needs a stop loss")
    if (action == "BUY" and stop_loss >= price) or (action == "SELL" and stop_loss <= price):
        return Decision(False, "Stop loss is on the wrong side of the entry price")

    if lot_size <= 0 or lot_size > limits.max_lot_size:
        return Decision(False, f"Lot size {lot_size} is above the {limits.max_lot_size} cap")

    if len(open_positions) >= limits.max_open_positions:
        return Decision(False, f"Already {len(open_positions)} open positions (max {limits.max_open_positions})")
    if any(str(p.get("symbol", "")).upper() == symbol for p in open_positions):
        return Decision(False, f"A position on {symbol} is already open")

    if day_start_balance and day_start_balance > 0:
        equity = float(account.get("equity", account.get("balance", 0)))
        loss_pct = (day_start_balance - equity) / day_start_balance * 100
        if loss_pct >= limits.max_daily_loss_percent:
            return Decision(False, f"Daily loss limit hit ({loss_pct:.2f}% >= "
                                   f"{limits.max_daily_loss_percent}%); no new orders until tomorrow (UTC)")

    return Decision(True, "OK")
