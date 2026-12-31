"""
The bot's connection to the HFM demo account in MetaTrader 5.

    python -m alpha.broker                 print the account, its positions and its open orders
    python -m alpha.broker --test-order    also place one far-away order, show it and cancel it
    python -m alpha.broker --test-order BTCUSD SOLUSD    the same with other symbols, such as crypto at the weekend

The bot shares the demo account and the MT5 login (MT5_* in .env) with the rest of TradeForge. It
knows its own trades by their magic number and leaves all others alone. Every order passes risk_guard.check_alpha: the kill switch has to be
on and the broker has to say the account is a demo. MT5 has no opening auction, so the bot sends
market orders just after the market opens, and a sleeve's stop is attached to its position.
"""

import argparse
import math
import os
import time
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

import mt5_executor
import risk_guard
from alpha import keys_check, prices, system
from alpha import settings as cfg

MAGIC = 771_000_000              # to 771,999,999: the bot's own orders, one number for each part
DEVIATION_POINTS = 200
HEDGING = 2                      # ACCOUNT_MARGIN_MODE_RETAIL_HEDGING
BY_CONTRACT = (0, 2, 4, 5)        # SYMBOL_CALC_MODE_FOREX, _CFD, _CFDLEVERAGE, _FOREX_NO_LEVERAGE
STOP_FILLED = 4                  # DEAL_REASON_SL
DONE = (10008, 10009, 10010, 10025)     # placed, done, done in part, nothing to change


@dataclass
class Spec:
    """How a ticker is sold: one lot at `price` is worth `price * per_point` in the account's currency."""
    per_point: float
    lot_min: float
    lot_step: float
    lot_max: float

    def value(self, lots: float, price: float) -> float:
        return lots * price * self.per_point

    def lots(self, value: float, price: float) -> float:
        """The most lots that `value` buys, rounded down. 0 when that's less than the smallest order."""
        n = math.floor(value / (price * self.per_point) / self.lot_step + 1e-9) * self.lot_step
        return round(min(n, self.lot_max), 8) if n >= self.lot_min - 1e-9 else 0.0


def magic(part: str) -> int:
    return MAGIC + zlib.crc32(part.encode()) % 1_000_000


def on_grid(price: float, info) -> float:
    """`price` rounded down to a price that HFM accepts. USA30 is quoted with 2 decimals, but its price moves in bigger steps,
    and an order or a stop between two steps is refused as an invalid price."""
    step = info.trade_tick_size or 10 ** -info.digits
    return round(math.floor(price / step + 1e-6) * step, info.digits)


def ours(row) -> bool:
    """Whether the bot placed this position or order."""
    return MAGIC <= row.magic < MAGIC + 1_000_000


def server_now() -> pd.Timestamp:
    """HFM's clock, which is New York time + 7 hours all year."""
    return pd.Timestamp.now("America/New_York").tz_localize(None) + pd.Timedelta(hours=7)


class Broker:
    def __init__(self):
        gone = keys_check.missing()
        if gone:
            raise RuntimeError(f"missing in .env: {', '.join(gone)}. Run: python -m alpha.keys_check")
        self.mt5 = mt5_executor.ensure_connected()
        self.names = {t: x["broker"] for t, x in cfg.instruments().items()}
        self.login = int(os.environ["MT5_LOGIN"])

    def account(self) -> dict:
        a = mt5_executor.account()
        if a["login"] != self.login:
            raise RuntimeError("MT5 is logged in to another account. Another app may have switched it: close that app, or give it the same login.")
        info = self.mt5.account_info()
        return {**a, "margin": float(info.margin), "hedging": info.margin_mode == HEDGING}

    def allowed(self):
        ok = risk_guard.check_alpha(self.account())
        if not ok:
            raise RuntimeError(ok.reason)

    def spec(self, ticker: str) -> Spec:
        name = self.names[ticker]
        self.mt5.symbol_select(name, True)
        i = self.mt5.symbol_info(name)
        if i is None or not i.trade_tick_size or not i.trade_tick_value:
            raise RuntimeError(f"HFM gives no contract details for {name}")
        by_tick, by_profit = i.trade_tick_value / i.trade_tick_size, self.per_point(name)
        # USA500's tick value is 10 times too big. These modes work with the contract size and don't use it.
        if i.trade_calc_mode not in BY_CONTRACT and abs(by_tick / by_profit - 1) > 0.02:
            raise RuntimeError(f"HFM gives two values for one lot of {name} when the price moves by 1: {by_tick:g} from its tick value, {by_profit:g} from "
                               f"MT5's profit calculator (contract size {i.trade_contract_size:g}, calculation mode {i.trade_calc_mode})")
        return Spec(by_profit, i.volume_min, i.volume_step, i.volume_max)

    def per_point(self, name: str) -> float:
        """What one lot gains when the price rises by 1, from MT5's own profit calculator."""
        p = self.mt5.order_calc_profit(self.mt5.ORDER_TYPE_BUY, name, 1.0, 1000.0, 2000.0)
        if not p or p < 0:
            raise RuntimeError(f"MT5 can't calculate the profit on {name}: {self.mt5.last_error()}")
        return p / 1000

    def quote(self, name: str) -> tuple:
        """(contract details, last price, what's wrong). A symbol that was just added needs a moment to get its price."""
        self.mt5.symbol_select(name, True)
        for wait in (0, 1, 2, 4):
            time.sleep(wait)
            info, tick = self.mt5.symbol_info(name), self.mt5.symbol_info_tick(name)
            if info is None:
                return None, None, f"HFM has no symbol {name}"
            if tick is not None and tick.bid and tick.ask:
                return info, tick, ""
        return info, None, f"HFM sends no price for {name}. The market may be closed"

    # ------------------------------------------------------------ what the account holds

    def positions(self) -> list:
        """The bot's own positions."""
        tickers = {v: k for k, v in self.names.items()}
        rows = self.mt5.positions_get()
        if rows is None:
            raise RuntimeError(f"MT5 didn't list the positions: {self.mt5.last_error()}")
        return [{"ticket": p.ticket, "ticker": tickers.get(p.symbol, p.symbol), "lots": round(float(p.volume), 8), "price": float(p.price_open),
                 "now": float(p.price_current), "stop": float(p.sl), "profit": float(p.profit) + float(p.swap), "magic": p.magic,
                 "comment": p.comment, "long": p.type == self.mt5.POSITION_TYPE_BUY} for p in rows if ours(p)]

    def open_orders(self) -> list:
        """The bot's own open orders."""
        rows = self.mt5.orders_get()
        if rows is None:
            raise RuntimeError(f"MT5 didn't list the open orders: {self.mt5.last_error()}")
        return [{"ticket": o.ticket, "symbol": o.symbol, "lots": float(o.volume_current), "price": float(o.price_open)} for o in rows if ours(o)]

    def others(self) -> int:
        """How many positions and open orders in the account aren't the bot's."""
        return sum(not ours(x) for x in (*(self.mt5.positions_get() or ()), *(self.mt5.orders_get() or ())))

    def stopped(self, ticket: int):
        """The price a position's stop filled at, or None when something else closed it."""
        deals = [d for d in self.mt5.history_deals_get(position=ticket) or () if d.entry != self.mt5.DEAL_ENTRY_IN]
        return float(deals[-1].price) if deals and all(d.reason == STOP_FILLED for d in deals) else None

    def deals(self, since) -> list:
        """Every fill of the bot since that day, stops included, with HFM's server day."""
        rows = self.mt5.history_deals_get(pd.Timestamp(since).to_pydatetime() - timedelta(days=1), datetime.now() + timedelta(days=2))
        if rows is None:
            raise RuntimeError(f"MT5 didn't give the deal history: {self.mt5.last_error()}")
        tickers = {v: k for k, v in self.names.items()}
        return [{"date": pd.Timestamp(d.time, unit="s").normalize(), "order": d.order, "position": d.position_id, "magic": d.magic,
                 "side": "buy" if d.type == self.mt5.DEAL_TYPE_BUY else "sell", "ticker": tickers.get(d.symbol, d.symbol),
                 "lots": float(d.volume), "price": float(d.price), "stop": d.reason == STOP_FILLED,
                 "result": float(d.profit) + float(d.swap) + float(d.commission)} for d in rows if ours(d)]

    def placed(self, order: dict) -> bool:
        """Whether an order with this id is already in the account or its last few days of history."""
        now = datetime.now(timezone.utc)
        history = self.mt5.history_orders_get(now - timedelta(days=4), now + timedelta(days=1))
        if history is None:
            raise RuntimeError(f"MT5 didn't give the order history: {self.mt5.last_error()}")
        filled = [o for o in history if o.state in (self.mt5.ORDER_STATE_FILLED, self.mt5.ORDER_STATE_PARTIAL)]
        here = [*filled, *(self.mt5.positions_get() or ()), *(self.mt5.orders_get() or ())]
        return any(o.comment == order["id"] and o.magic == magic(order["part"]) for o in here)

    # ------------------------------------------------------------ prices

    def trades_today(self, ticker: str, session) -> bool:
        """True once MT5 has a bar for `session`. It also means the bars before it are complete."""
        name = self.names[ticker]
        self.mt5.symbol_select(name, True)
        for wait in (0, 1, 2, 4):
            time.sleep(wait)
            r = self.mt5.copy_rates_from_pos(name, self.mt5.TIMEFRAME_D1, 0, 1)
            if r is not None and len(r) and pd.Timestamp(int(r[0]["time"]), unit="s").normalize() == pd.Timestamp(session):
                return True
        return False

    def bars(self, tickers: list, until) -> dict:
        return prices.live(tickers, f"{pd.Timestamp(until):%Y-%m-%d}")

    # ------------------------------------------------------------ orders

    def _send(self, request: dict) -> tuple:
        self.allowed()
        r = self.mt5.order_send(request)
        if r is None:
            return None, f"{self.mt5.last_error()}"
        return (r, "") if r.retcode in DONE else (None, f"{r.retcode} {r.comment}")

    def request(self, order: dict) -> tuple:
        """(what MT5 is asked for one market order, what's wrong)."""
        mt5, name = self.mt5, self.names[order["ticker"]]
        info, tick, why = self.quote(name)
        if why:
            return None, why
        buy = order["side"] == "buy"
        request = {"action": mt5.TRADE_ACTION_DEAL, "symbol": name, "volume": order["lots"],
                   "type": mt5.ORDER_TYPE_BUY if buy else mt5.ORDER_TYPE_SELL, "price": tick.ask if buy else tick.bid,
                   "deviation": DEVIATION_POINTS, "magic": magic(order["part"]), "comment": order["id"],
                   "type_time": mt5.ORDER_TIME_GTC, "type_filling": mt5_executor._filling_mode(mt5, info)}
        if not buy:
            request["position"] = order["ticket"]
        elif order.get("stop"):
            request["sl"] = self.stop_price(order["ticker"], tick.ask, order["stop"])
        return request, ""

    def check(self, order: dict) -> str:
        """Ask MT5 whether it would take this order now, without sending it. Returns what's wrong, or an empty text."""
        request, why = self.request(order)
        if why:
            return why
        r = self.mt5.order_check(request)
        if r is None:
            return f"{self.mt5.last_error()}"
        return "" if r.retcode in (0, *DONE) else f"{r.retcode} {r.comment}"

    def send(self, order: dict) -> dict:
        """One market order. A buy opens a position, a sell closes one or part of it."""
        buy = order["side"] == "buy"
        request, why = self.request(order)
        if why:
            return {"ok": False, "why": why}
        r, why = self._send(request)
        if r is None:
            return {"ok": False, "why": why}
        out = {"ok": True, "price": float(r.price), "lots": round(float(r.volume or order["lots"]), 8), "ticket": r.order}
        if buy:
            p = self._opened(order, r.order)
            if p is None:
                return {**out, "ok": False, "why": "MT5 took the order but shows no position for it. Check MT5."}
            out.update(ticket=p.ticket, price=float(p.price_open), lots=round(float(p.volume), 8))
        return out

    def _opened(self, order: dict, ticket: int):
        for wait in (0, 0.5, 1, 2, 4):
            time.sleep(wait)
            for p in self.mt5.positions_get(symbol=self.names[order["ticker"]]) or ():
                if p.magic == magic(order["part"]) and (p.ticket == ticket or p.comment == order["id"]):
                    return p
        return None

    def stop_price(self, ticker: str, price: float, share: float) -> float:
        """`share` below `price`, rounded down to a price that HFM accepts."""
        return on_grid(price * (1 - share), self.mt5.symbol_info(self.names[ticker]))

    def set_stop(self, ticker: str, ticket: int, level: float) -> str:
        """Put a position's stop at `level`. Returns what went wrong, or an empty text."""
        return self._send({"action": self.mt5.TRADE_ACTION_SLTP, "symbol": self.names[ticker], "position": ticket, "sl": level, "tp": 0.0})[1]

    def find(self, symbol: str) -> str:
        """HFM's name for a ticker. Its crypto names start with a #."""
        names = [self.names.get(symbol.upper(), symbol), symbol.upper(), f"#{symbol.upper()}"]
        return next((n for n in names if self.mt5.symbol_info(n) is not None), names[0])

    def test_order(self, ticker: str) -> str:
        """Buy the smallest size at half the last price, for today only, show it, then cancel it."""
        mt5, name = self.mt5, self.find(ticker)
        info, tick, why = self.quote(name)
        if why:
            return f"failed: {why}"
        today_only, price = info.expiration_mode & 2, on_grid(tick.bid / 2, info)
        r, why = self._send({"action": mt5.TRADE_ACTION_PENDING, "symbol": name, "volume": info.volume_min, "type": mt5.ORDER_TYPE_BUY_LIMIT,
                             "price": price, "magic": magic("test"), "comment": "ALPHA test",
                             "type_time": mt5.ORDER_TIME_DAY if today_only else mt5.ORDER_TIME_GTC, "type_filling": mt5.ORDER_FILLING_RETURN})
        if r is None:
            return (f"failed: {why} (asked {price:.{info.digits}f}, bid {tick.bid:.{info.digits}f}, ask {tick.ask:.{info.digits}f}, "
                    f"price step {info.trade_tick_size:g}, {info.digits} decimals)")
        seen = [o for o in self.open_orders() if o["ticket"] == r.order]
        for o in seen:
            print(f"In the account: order {o['ticket']}, buy {o['lots']:g} lots of {o['symbol']} at {o['price']:,.2f}")
        gone, why = self._send({"action": mt5.TRADE_ACTION_REMOVE, "order": r.order})
        if gone is None:
            return f"placed but NOT canceled ({why}). Cancel order {r.order} in MT5."
        left = any(o["ticket"] == r.order for o in self.open_orders())
        return "placed and canceled" if seen and not left else "failed: check the open orders in MT5"

    def close(self):
        mt5_executor.shutdown()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test-order", nargs="*", metavar="SYMBOL", help="a far-away order, canceled at once. Without a symbol, the market ticker")
    args = ap.parse_args()
    try:
        b = Broker()
        a = b.account()
        money = lambda v: f"{v:,.2f} {a['currency']}"
        print(f"Account:       {a['trade_mode']} on {a['server']}, {'hedging' if a['hedging'] else 'NETTING (the bot needs a hedging account)'}")
        print(f"Equity:        {money(a['equity'])}\nBalance:       {money(a['balance'])}\nFree margin:   {money(a['margin_free'])}\nLeverage:      1:{a['leverage']}")
        print(f"Bot's own:     {len(b.positions())} positions, {len(b.open_orders())} open orders\nNot the bot's: {b.others()} (it leaves these alone)")
        slot = system.load().get("slot") or 0
        for t in ("USA100", "XAUUSD", "USA500"):
            r = b.mt5.copy_rates_from_pos(b.names[t], b.mt5.TIMEFRAME_D1, 0, 1)
            if r is not None and len(r):
                try:
                    price, s = float(r[0]["close"]), b.spec(t)
                except RuntimeError as e:
                    print(f"{t + ':':14} {e}")
                    continue
                share = slot if t == "USA500" else 1.0
                lots = s.lots(share * a["equity"], price)
                print(f"{t + ':':14} the smallest order is {s.lot_min:g} lots, worth {money(s.value(s.lot_min, price))}. "
                      f"The bot wants {share:.0%} of the account and can hold {s.value(lots, price) / a['equity']:.0%} ({lots:g} lots)")
        if args.test_order is not None:
            for t in args.test_order or [cfg.load().market]:
                print(f"Test order:    {t} {b.test_order(t)}")
        b.close()
    except RuntimeError as e:
        raise SystemExit(f"Stopped: {e}")


if __name__ == "__main__":
    main()
