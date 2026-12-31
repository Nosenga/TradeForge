"""
Live order execution through the official MetaTrader5 Python package
(free, from MetaQuotes: `pip install MetaTrader5`, Windows only).

How it works: Python drives the MT5 terminal installed on this PC.
- If MT5_LOGIN, MT5_PASSWORD and MT5_SERVER are set in Backend/engine/.env,
  TradeForge starts the terminal itself (MT5_PATH if it can't find it) and
  logs in to that account, so nobody has to open MT5 and log in first.
- If they are empty, it uses whatever account the open terminal is logged in to.
The password is read from .env only: it is never stored in the database, sent
by the API, shown on the dashboard or written to logs or error messages.

Safety:
- Every order goes through risk_guard.check_order() (kill switch, DEMO only,
  lot cap, max positions, daily loss limit, stop loss required).
- Every TradeForge order carries MAGIC, and close_all() only touches
  positions with that magic number, so manual trades are left alone.
- The MetaTrader5 import is lazy: the rest of the app (and the tests) run
  without it, and nothing connects until you call connect().
"""

import functools
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import risk_guard

MAGIC = 770077                     # tags TradeForge's own orders
DEVIATION_POINTS = 20              # max slippage accepted on market orders
TRADE_RETCODE_DONE = 10009

_mt5 = None                         # the MetaTrader5 module once loaded
_connecting = threading.Lock()      # one thread starts or logs in to MT5, the others don't wait for a minute with it
_ordering = threading.RLock()       # one order at a time, so the risk guard always counts the order before it
WAIT_FOR_MT5 = 3                    # seconds
_login_error = ""                   # last failed auto-login (never holds the password)
_retry_at = 0.0                     # no new login attempt before this time: repeated wrong
LOGIN_RETRY_SECONDS = 60            # passwords can get an account blocked by the broker


def _load():
    global _mt5
    if _mt5 is None:
        try:
            import MetaTrader5 as mt5   # noqa: N813
        except ImportError as e:
            raise RuntimeError("MetaTrader5 package not installed: pip install MetaTrader5 "
                               "(Windows only, needs the MT5 terminal installed)") from e
        _mt5 = mt5
    return _mt5


def broker_symbol(symbol: str) -> str:
    """TradeForge name -> broker name.

    MT5_SYMBOL_MAP wins for single symbols (e.g. "BTCUSD=BTCUSD.x,XAUUSD=GOLD");
    otherwise MT5_SYMBOL_SUFFIX is appended (e.g. 'b' or '.raw').
    """
    symbol = symbol.upper()
    for pair in os.getenv("MT5_SYMBOL_MAP", "").split(","):
        if "=" in pair:
            ours, theirs = (s.strip() for s in pair.split("=", 1))
            if ours.upper() == symbol and theirs:
                return theirs
    return symbol + os.getenv("MT5_SYMBOL_SUFFIX", "")


def find_symbols(search: str = "") -> list:
    """Broker symbol names containing `search` (to fill in MT5_SYMBOL_MAP)."""
    mt5 = ensure_connected()
    pattern = f"*{search.upper()}*" if search else "*"
    rows = mt5.symbols_get(group=pattern) or ()
    return [{"name": s.name, "description": getattr(s, "description", ""),
             "visible": bool(getattr(s, "visible", False))} for s in rows][:200]


def login_settings() -> Optional[dict]:
    """Account details from .env, or None when auto-login is not set up.
    Never return this from an API route: it holds the password."""
    login = os.getenv("MT5_LOGIN", "").strip()
    password = os.getenv("MT5_PASSWORD", "")
    server = os.getenv("MT5_SERVER", "").strip()
    if not (login and password and server):
        return None
    try:
        login_no = int(login)
    except ValueError:
        raise RuntimeError("MT5_LOGIN in .env must be the account NUMBER (digits only)")
    return {"login": login_no, "password": password, "server": server}


def auto_login_enabled() -> bool:
    return bool(os.getenv("MT5_LOGIN", "").strip() and os.getenv("MT5_PASSWORD", "")
                and os.getenv("MT5_SERVER", "").strip())


def _error(mt5) -> str:
    """MT5's last error, which never contains the password."""
    try:
        code, text = mt5.last_error()
        pw = os.getenv("MT5_PASSWORD", "")
        text = str(text).replace(pw, "***") if pw else str(text)
        return f"{text} (code {code})"
    except Exception:
        return "unknown error"


def _ready(mt5, creds) -> bool:
    if mt5.terminal_info() is None:
        return False
    info = mt5.account_info() if creds else None
    return not creds or (info is not None and info.login == creds["login"] and info.server == creds["server"])


def ensure_connected():
    """Return the MetaTrader5 module, connected and (with .env details) logged in."""
    mt5 = _load()
    creds = login_settings()
    if not (creds and _login_error) and _ready(mt5, creds):
        return mt5
    if not _connecting.acquire(timeout=WAIT_FOR_MT5):
        raise RuntimeError("MT5 is still starting. This page tries again by itself.")
    try:
        return _connect(mt5, creds)
    finally:
        _connecting.release()


def _connect(mt5, creds):
    global _login_error, _retry_at
    if creds and _login_error and time.time() < _retry_at:
        raise RuntimeError(f"{_login_error} Retrying in {int(_retry_at - time.time())} s.")
    if mt5.terminal_info() is None:
        kwargs = {}
        path = os.getenv("MT5_PATH", "").strip()
        if creds:
            kwargs.update(creds, timeout=60000)
        ok = mt5.initialize(path, **kwargs) if path else mt5.initialize(**kwargs)
        if not ok:
            hint = (f"Check MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in .env (server like "
                    f"{creds['server']!r} must match MT5 exactly)" if creds
                    else "Is MetaTrader 5 open and logged in? Or set MT5_LOGIN, MT5_PASSWORD "
                         "and MT5_SERVER in .env to log in automatically")
            msg = f"Could not start or log in to MT5: {_error(mt5)}. {hint}."
            if creds:
                _login_error, _retry_at = msg, time.time() + LOGIN_RETRY_SECONDS
            raise RuntimeError(msg)
        _login_error = ""
        return mt5
    if creds:
        info = mt5.account_info()
        if info is None or info.login != creds["login"] or info.server != creds["server"]:
            # terminal open but logged out or on another account: log in to the .env one
            if not mt5.login(creds["login"], password=creds["password"], server=creds["server"],
                             timeout=60000):
                _login_error = (f"MT5 login to account {creds['login']} on {creds['server']} "
                                f"failed: {_error(mt5)}. Check the details in .env.")
                _retry_at = time.time() + LOGIN_RETRY_SECONDS
                raise RuntimeError(_login_error)
    _login_error = ""
    return mt5


def connect() -> dict:
    ensure_connected()
    return account()


def shutdown():
    if _mt5 is not None:
        _mt5.shutdown()


def account() -> dict:
    mt5 = _load()
    info = mt5.account_info()
    if info is None:
        raise RuntimeError(f"No account info from MT5: {mt5.last_error()}")
    modes = {
        getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0): "DEMO",
        getattr(mt5, "ACCOUNT_TRADE_MODE_CONTEST", 1): "CONTEST",
        getattr(mt5, "ACCOUNT_TRADE_MODE_REAL", 2): "REAL",
    }
    return {
        "login": info.login,
        "server": info.server,
        "currency": info.currency,
        "trade_mode": modes.get(info.trade_mode, "UNKNOWN"),
        "balance": float(info.balance),
        "equity": float(info.equity),
        "margin_free": float(info.margin_free),
        "leverage": info.leverage,
        "auto_login": auto_login_enabled(),
    }


def positions(only_tradeforge: bool = False) -> list:
    mt5 = _load()
    rows = mt5.positions_get() or ()
    out = []
    for p in rows:
        if only_tradeforge and p.magic != MAGIC:
            continue
        out.append({
            "ticket": p.ticket,
            "symbol": p.symbol,
            "action": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
            "lots": float(p.volume),
            "entry_price": float(p.price_open),
            "stop_loss": float(p.sl) or None,
            "take_profit": float(p.tp) or None,
            "profit": float(p.profit),
            "magic": p.magic,
        })
    return out


def trade_history(symbol: str, days: int = 90, now: Optional[datetime] = None) -> list:
    """TradeForge's own MT5 deals (MAGIC) on one symbol over the last `days`, for chart markers.

    Times are converted from broker server time to UTC like the candles.
    Each deal is an entry ("in") or an exit ("out"); exits carry the profit.
    """
    import mt5_data  # local import: mt5_data imports this module
    mt5 = _load()
    now = now or datetime.now(timezone.utc)
    offset_h = mt5_data.server_offset_hours(mt5)
    # history_deals_get reads in server time, so widen the window by the offset
    start = now - timedelta(days=days)
    deals = mt5.history_deals_get(start - timedelta(hours=24), now + timedelta(hours=24)) or ()
    sym = broker_symbol(symbol)
    entry_in = getattr(mt5, "DEAL_ENTRY_IN", 0)
    out = []
    for d in deals:
        if d.magic != MAGIC or d.symbol != sym or d.type not in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL):
            continue
        ts = datetime.fromtimestamp(int(d.time), tz=timezone.utc) - timedelta(hours=offset_h)
        out.append({
            "time": ts.replace(tzinfo=None).isoformat(),
            "side": "BUY" if d.type == mt5.DEAL_TYPE_BUY else "SELL",
            "entry": "in" if d.entry == entry_in else "out",
            "price": float(d.price),
            "lots": float(d.volume),
            "profit": float(d.profit) if d.entry != entry_in else None,
            "position_id": getattr(d, "position_id", None),
        })
    return out


def day_start_balance(acc: dict, now: Optional[datetime] = None) -> float:
    """Balance at 00:00 UTC = current balance minus today's closed-deal results."""
    mt5 = _load()
    now = now or datetime.now(timezone.utc)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    deals = mt5.history_deals_get(midnight, now) or ()
    today = sum(float(d.profit) + float(getattr(d, "commission", 0)) + float(getattr(d, "swap", 0))
                for d in deals if d.type in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL))
    return acc["balance"] - today


def _filling_mode(mt5, info) -> int:
    flags = getattr(info, "filling_mode", 0)
    if flags & 1:                         # SYMBOL_FILLING_FOK
        return mt5.ORDER_FILLING_FOK
    if flags & 2:                         # SYMBOL_FILLING_IOC
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


def pip_size(symbol: str) -> float:
    """Same rule as bot_scheduler.pip_size: $1 for BTC, 0.01 for gold and JPY, else 0.0001."""
    symbol = symbol.upper()
    if symbol.startswith("BTC"):
        return 1.0
    return 0.01 if symbol == "XAUUSD" or "JPY" in symbol else 0.0001


def _one_at_a_time(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with _ordering:
            return fn(*args, **kwargs)
    return run


@_one_at_a_time
def place_order(symbol: str, action: str, lot_size: float,
                stop_loss: Optional[float], take_profit: Optional[float] = None,
                limits: Optional[risk_guard.RiskLimits] = None,
                stop_loss_pips: Optional[int] = None,
                take_profit_pips: Optional[int] = None,
                stop_loss_distance: Optional[float] = None,
                take_profit_distance: Optional[float] = None) -> dict:
    """Send a market order after the risk guard says yes. Returns a result dict, never raises on refusal.

    Bots pass stop_loss_pips/take_profit_pips; the prices are then measured
    from the live MT5 entry price (ask for BUY, bid for SELL).
    """
    mt5 = _load()
    sym = broker_symbol(symbol)
    action = action.upper()

    info = mt5.symbol_info(sym)
    if info is None or (not info.visible and not mt5.symbol_select(sym, True)):
        return {"success": False, "reason": f"Symbol {sym} not available in MT5"}
    tick = mt5.symbol_info_tick(sym)
    if tick is None:
        return {"success": False, "reason": f"No price for {sym}"}
    price = tick.ask if action == "BUY" else tick.bid

    pip = pip_size(symbol)
    sign = 1 if action == "BUY" else -1
    if stop_loss is None and stop_loss_distance:       # ATR/structure stops (price units)
        stop_loss = round(price - sign * stop_loss_distance, 5)
    if take_profit is None and take_profit_distance:
        take_profit = round(price + sign * take_profit_distance, 5)
    if stop_loss is None and stop_loss_pips:
        stop_loss = round(price - sign * stop_loss_pips * pip, 5)
    if take_profit is None and take_profit_pips:
        take_profit = round(price + sign * take_profit_pips * pip, 5)

    acc = account()
    decision = risk_guard.check_order(
        symbol=symbol, action=action, lot_size=lot_size, price=price,
        stop_loss=stop_loss, account=acc, open_positions=positions(),
        day_start_balance=day_start_balance(acc), limits=limits,
    )
    if not decision:
        return {"success": False, "reason": decision.reason}

    request = {
        "action": mt5.TRADE_ACTION_DEAL,
        "symbol": sym,
        "volume": float(lot_size),
        "type": mt5.ORDER_TYPE_BUY if action == "BUY" else mt5.ORDER_TYPE_SELL,
        "price": price,
        "sl": float(stop_loss),
        "tp": float(take_profit) if take_profit else 0.0,
        "deviation": DEVIATION_POINTS,
        "magic": MAGIC,
        "comment": "TradeForge",
        "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": _filling_mode(mt5, info),
    }
    result = mt5.order_send(request)
    if result is None:
        return {"success": False, "reason": f"order_send failed: {mt5.last_error()}"}
    if result.retcode != TRADE_RETCODE_DONE:
        return {"success": False, "reason": f"Broker rejected order: {result.retcode} {result.comment}"}
    return {"success": True, "ticket": result.order, "price": result.price,
            "symbol": sym, "action": action, "lots": float(lot_size),
            "stop_loss": float(stop_loss), "take_profit": float(take_profit) if take_profit else None}


@_one_at_a_time
def close_all() -> dict:
    """Emergency stop: close every open TradeForge position (magic number) at market."""
    mt5 = _load()
    closed, errors = [], []
    for p in positions(only_tradeforge=True):
        tick = mt5.symbol_info_tick(p["symbol"])
        info = mt5.symbol_info(p["symbol"])
        if tick is None or info is None:
            errors.append(f"{p['ticket']}: no price")
            continue
        is_buy = p["action"] == "BUY"
        result = mt5.order_send({
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": p["symbol"],
            "volume": p["lots"],
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "position": p["ticket"],
            "price": tick.bid if is_buy else tick.ask,
            "deviation": DEVIATION_POINTS,
            "magic": MAGIC,
            "comment": "TradeForge close-all",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": _filling_mode(mt5, info),
        })
        if result is not None and result.retcode == TRADE_RETCODE_DONE:
            closed.append(p["ticket"])
        else:
            errors.append(f"{p['ticket']}: {getattr(result, 'retcode', None)} {getattr(result, 'comment', mt5.last_error())}")
    return {"closed": closed, "errors": errors}
