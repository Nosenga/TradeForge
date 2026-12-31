"""
Order Management - FIXED
- Correct PnL for JPY pairs and BTC
- Realistic margin with leverage
- Connection bug already fixed in your version - kept it
- Restores get_orders, place_order, save_position, update_order_status and the
  Order/Position models that were dropped in cb224ec
"""
import uuid
from datetime import datetime
from typing import Optional, List, Dict
from database import db_connection
from paper_account import PaperAccountManager

CONTRACT_SIZE = 100000
LEVERAGE = 100

def get_pnl_multiplier(symbol: str) -> float:
    symbol = symbol.upper()
    if symbol in {"EURUSD", "AUDUSD", "GBPUSD", "USDJPY", "USDCAD"}:
        return 100000.0
    if symbol == "XAUUSD":
        return 100.0
    if symbol == "BTCUSD":
        return 1.0
    raise ValueError(f"Unsupported symbol for P&L: {symbol}")

def calc_pnl(action: str, entry: float, current: float, lots: float,
             symbol: str, exit_price: float = None) -> float:
    symbol = symbol.upper()
    mult = get_pnl_multiplier(symbol)
    if action.upper() == "BUY":
        pnl_delta = current - entry
    elif action.upper() == "SELL":
        pnl_delta = entry - current
    else:
        raise ValueError(f"Unsupported action for P&L: {action}")

    if symbol in {"USDJPY", "USDCAD"}:
        if exit_price is None:
            raise ValueError(f"exit_price required for {symbol} P&L")
        return pnl_delta * lots * mult / exit_price
    return pnl_delta * lots * mult


def calc_margin(symbol: str, lots: float, price: float,
                leverage: float = LEVERAGE) -> float:
    symbol = symbol.upper()
    units_by_symbol = {
        "EURUSD": 100000.0,
        "AUDUSD": 100000.0,
        "GBPUSD": 100000.0,
        "USDJPY": 100000.0,
        "USDCAD": 100000.0,
        "XAUUSD": 100.0,
        "BTCUSD": 1.0,
    }
    if symbol not in units_by_symbol:
        raise ValueError(f"Unsupported symbol for margin: {symbol}")

    notional = lots * units_by_symbol[symbol]
    if symbol not in {"USDJPY", "USDCAD"}:
        notional *= price
    return notional / leverage


class Order:
    """Order model."""
    def __init__(self, user_id, symbol, action, lot_size, order_type="MARKET",
                 entry_price=None, stop_loss=None, take_profit=None):
        self.order_id = str(uuid.uuid4())
        self.user_id = user_id
        self.symbol = symbol
        self.action = action
        self.lot_size = lot_size
        self.order_type = order_type
        self.entry_price = entry_price
        self.stop_loss = stop_loss
        self.take_profit = take_profit
        self.status = "PENDING"
        self.created_at = datetime.utcnow().isoformat()
        self.filled_at = None
        self.filled_price = None


class Position:
    """Position model."""
    def __init__(self, order_id, user_id, symbol, action, lots, entry_price,
                 stop_loss=None, take_profit=None):
        self.position_id = str(uuid.uuid4())
        self.order_id = order_id
        self.user_id = user_id
        self.symbol = symbol
        self.action = action
        self.lots = lots
        self.entry_price = entry_price
        self.stop_loss = stop_loss
        self.take_profit = take_profit
        self.current_price = entry_price
        self.pnl = 0.0
        self.open_time = datetime.utcnow().isoformat()
        self.close_time = None
        self.status = "OPEN"


class OrderManager:
    def __init__(self, user_id: int):
        self.user_id = user_id
        self.orders: Dict[str, Order] = {}
        self.positions: Dict[str, Position] = {}
        account = PaperAccountManager.get_or_create(user_id)
        self.balance = account['balance']
        self.account = account

    @staticmethod
    def total_used_margin(positions) -> float:
        total = 0.0
        for position in positions:
            price = position.get("current_price")
            if price is None:
                price = position.get("entry_price")
            if price is None:
                raise ValueError(
                    "Position missing both current_price and entry_price"
                )
            total += calc_margin(
                position["symbol"], float(position["lots"]), float(price)
            )
        return total

    @staticmethod
    def save_order(order): # same as yours
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("""
                    INSERT INTO orders (order_id, user_id, symbol, action, lot_size,
                        order_type, entry_price, stop_loss, take_profit, status, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (order.order_id, order.user_id, order.symbol, order.action,
                      order.lot_size, order.order_type, order.entry_price,
                      order.stop_loss, order.take_profit, order.status, order.created_at))
                conn.commit()
                return True
            except Exception as e:
                print(f"❌ Error saving order: {e}")
                conn.rollback()
                return False
            finally:
                cur.close()

    @staticmethod
    def get_orders(user_id: int, status: str = None) -> List[dict]:
        """Get orders for a user."""
        with db_connection(read_only=True) as conn:
            cur = conn.cursor()
            try:
                query = "SELECT * FROM orders WHERE user_id = %s"
                params = [user_id]

                if status:
                    query += " AND status = %s"
                    params.append(status)

                query += " ORDER BY created_at DESC"

                cur.execute(query, params)
                rows = cur.fetchall()

                return [{
                    'order_id': row[0],
                    'user_id': row[1],
                    'symbol': row[2],
                    'action': row[3],
                    'lot_size': row[4],
                    'order_type': row[5],
                    'entry_price': row[6],
                    'stop_loss': row[7],
                    'take_profit': row[8],
                    'status': row[9],
                    'created_at': row[10],
                    'filled_at': row[11],
                    'filled_price': row[12]
                } for row in rows]
            finally:
                cur.close()

    def place_order(self, symbol: str, action: str, lot_size: float,
                    stop_loss: float = None, take_profit: float = None,
                    order_type: str = "MARKET") -> Optional[Order]:
        """Place a market or limit order."""
        lot_size = float(lot_size)

        # Fill price: live MT5 quote when MT5 is the data source (BUY at ask,
        # SELL at bid); otherwise the last closed 1h candle, which can be an hour old.
        import market_data
        live = getattr(market_data, "live_quote", None)
        quote = live(symbol) if live else None
        if quote:
            current_price = float(quote["ask"] if action.upper() == "BUY" else quote["bid"])
        else:
            data = market_data.get_or_fetch_market_data(symbol, "1h", 1)
            if not data:
                print(f"❌ Could not get price for {symbol}")
                return None
            current_price = float(data[0]['close'])
        entry_price = current_price if order_type == "MARKET" else None

        # Create order
        order = Order(
            user_id=self.user_id,
            symbol=symbol,
            action=action,
            lot_size=lot_size,
            order_type=order_type,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit
        )

        if not self.save_order(order):
            return None
        self.orders[order.order_id] = order

        # For MARKET orders, simulate immediate fill
        if order_type == "MARKET":
            order.status = "FILLED"
            order.filled_at = datetime.utcnow().isoformat()
            order.filled_price = current_price

            self.update_order_status(
                order_id=order.order_id,
                status="FILLED",
                filled_at=order.filled_at,
                filled_price=order.filled_price
            )

            # Create position
            position = Position(
                order_id=order.order_id,
                user_id=self.user_id,
                symbol=symbol,
                action=action,
                lots=lot_size,
                entry_price=current_price,
                stop_loss=stop_loss,
                take_profit=take_profit
            )
            self.positions[position.position_id] = position
            if not self.save_position(position):
                self.positions.pop(position.position_id, None)
                self.orders.pop(order.order_id, None)
                self.update_order_status(order_id=order.order_id, status="REJECTED")
                return None

        return order

    @staticmethod
    def save_position(position: Position):
        """Save position to database."""
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("""
                    INSERT INTO positions (
                        position_id, order_id, user_id, symbol, action,
                        lots, entry_price, stop_loss, take_profit,
                        current_price, pnl, open_time, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    position.position_id, position.order_id, position.user_id,
                    position.symbol, position.action, position.lots,
                    position.entry_price, position.stop_loss,
                    position.take_profit, position.current_price,
                    position.pnl, position.open_time, position.status
                ))
                conn.commit()
                return True
            except Exception as e:
                print(f"❌ Error saving position: {e}")
                conn.rollback()
                return False
            finally:
                cur.close()

    @staticmethod
    def update_order_status(order_id: str, status: str, filled_at: str = None, filled_price: float = None):
        """Update order status in the database."""
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("""
                    UPDATE orders
                    SET status = %s, filled_at = %s, filled_price = %s
                    WHERE order_id = %s
                """, (status, filled_at, filled_price, order_id))
                conn.commit()
                return True
            except Exception as e:
                print(f"❌ Error updating order status: {e}")
                conn.rollback()
                return False
            finally:
                cur.close()

    @staticmethod
    def get_positions(user_id: int) -> List[dict]:
        with db_connection(read_only=True) as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT * FROM positions WHERE user_id = %s AND status = 'OPEN' ORDER BY open_time DESC", (user_id,))
                rows = cur.fetchall()
                return [{'position_id': r[0], 'order_id': r[1], 'user_id': r[2], 'symbol': r[3],
                         'action': r[4], 'lots': float(r[5]), 'entry_price': float(r[6]),
                         'stop_loss': float(r[7]) if r[7] else None, 'take_profit': float(r[8]) if r[8] else None,
                         'current_price': float(r[9]), 'pnl': float(r[10]), 'open_time': r[11],
                         'close_time': r[12], 'status': r[13]} for r in rows]
            finally:
                cur.close()

    @staticmethod
    def update_position(position_id: str, current_price: float):
        """FIXED: Uses correct PnL formula per symbol"""
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT action, entry_price, lots, symbol FROM positions WHERE position_id = %s", (position_id,))
                row = cur.fetchone()
                if not row:
                    return False
                action, entry_price, lots, symbol = row[0], float(row[1]), float(row[2]), row[3]
                current_price = float(current_price)
                try:
                    pnl = calc_pnl(action, entry_price, current_price, lots, symbol, exit_price=current_price)
                except ValueError as exc:
                    print(exc)
                    conn.rollback()
                    return False
                cur.execute("UPDATE positions SET current_price = %s, pnl = %s WHERE position_id = %s",
                            (current_price, pnl, position_id))
                conn.commit()
                return True
            except Exception as e:
                print(f"❌ Error updating position: {e}")
                conn.rollback()
                return False
            finally:
                cur.close()

    @staticmethod
    def close_position(position_id: str, exit_price: float, reason: str = "manual") -> bool:
        user_id = None
        pnl = 0
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT user_id, action, entry_price, lots, symbol FROM positions WHERE position_id = %s", (position_id,))
                row = cur.fetchone()
                if not row:
                    return False
                user_id, action, entry_price, lots, symbol = row[0], row[1], float(row[2]), float(row[3]), row[4]
                try:
                    pnl = calc_pnl(action, entry_price, float(exit_price), lots, symbol, exit_price=float(exit_price))
                except ValueError as exc:
                    print(exc)
                    conn.rollback()
                    return False
                # only an OPEN position can close: two closers (monitor, bot, button)
                # can't both book the same P&L into the balance
                cur.execute("UPDATE positions SET status='CLOSED', close_time=NOW(), current_price=%s, pnl=%s "
                            "WHERE position_id=%s AND status='OPEN'",
                            (exit_price, pnl, position_id))
                if getattr(cur, "rowcount", 1) == 0:
                    conn.rollback()
                    return False
                conn.commit()
            finally:
                cur.close()

        if user_id is not None:
            PaperAccountManager.update_balance(user_id, pnl)
        return True