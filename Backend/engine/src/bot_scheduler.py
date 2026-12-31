"""
Bot Scheduler
Runs trading bots automatically based on signals.
"""

import asyncio
import json
import os
from datetime import datetime
from typing import Dict, Optional
from database import db_connection
from orders import OrderManager
from strategies import analyze_symbol
from paper_account import PaperAccountManager
from market_hours import MarketHours
import news_guard
import notifier

# Pause set from the Forge Hub (Telegram). Kept in a file so it survives a restart.
HUB_STATE_FILE = os.getenv("FORGE_HUB_STATE_FILE") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub_state.json")


def _load_paused() -> bool:
    try:
        with open(HUB_STATE_FILE, encoding="utf-8") as f:
            return bool(json.load(f).get("paused"))
    except (OSError, ValueError):
        return False


BOT_CANDLES = 500   # closed candles per signal check (MT5 history is free)


def pip_size(symbol: str) -> float:
    symbol = symbol.upper()
    if symbol.startswith("BTC"):
        return 1.0          # $1 per "pip" for Bitcoin: 50 pips SL = $50
    if symbol == "XAUUSD" or "JPY" in symbol:
        return 0.01
    return 0.0001


def stop_distances(bot, signal: dict) -> Optional[tuple]:
    """(sl_distance, tp_distance) in price units for ATR mode, or None for fixed pips.

    ATR mode: SMC Sweep (7) keeps its structure stop; every other strategy uses
    bot.atr_mult x ATR14. Take profit = bot.risk_reward x the stop distance.
    """
    if getattr(bot, "stop_mode", "PIPS") != "ATR":
        return None
    sl = None
    if bot.strategy_id == 7 and signal.get("sl_distance"):
        sl = float(signal["sl_distance"])
    elif signal.get("atr"):
        sl = float(bot.atr_mult) * float(signal["atr"])
    if not sl or sl <= 0:
        return None
    return sl, float(bot.risk_reward) * sl


def current_spread(symbol: str) -> Optional[float]:
    """Live spread (ask - bid) in price units from MT5, or None if MT5 can't be read."""
    try:
        import mt5_executor
        mt5 = mt5_executor.ensure_connected()
        tick = mt5.symbol_info_tick(mt5_executor.broker_symbol(symbol))
        if tick is None or not tick.ask or not tick.bid:
            return None
        return float(tick.ask) - float(tick.bid)
    except Exception:
        return None


def spread_too_wide(bot, signal: dict, spread: Optional[float] = None) -> Optional[str]:
    """Spread filter (the one filter that helped in the held-out test).

    Returns a reason to skip the trade when spread > bot.max_spread_atr x ATR14,
    else None. Off when max_spread_atr is not set. If the live spread can't be
    read, the typical spread from backtest.DEFAULT_SPREAD_PIPS is used.
    """
    limit = getattr(bot, "max_spread_atr", None)
    atr_now = signal.get("atr")
    if not limit or not atr_now:
        return None
    if spread is None:
        spread = current_spread(bot.symbol)
    if spread is None:
        from backtest import DEFAULT_SPREAD_PIPS   # lazy: backtest imports this module
        spread = DEFAULT_SPREAD_PIPS.get(bot.symbol.upper(), 2.0) * pip_size(bot.symbol)
    if spread > float(limit) * float(atr_now):
        return (f"spread {spread / pip_size(bot.symbol):.1f} pips is more than "
                f"{float(limit) * 100:.0f}% of ATR ({float(atr_now) / pip_size(bot.symbol):.1f} pips)")
    return None


def compute_stop_and_target(action: str, price: float, symbol: str,
                            stop_loss_pips: int,
                            take_profit_pips: int) -> tuple:
    distance_per_pip = pip_size(symbol)
    if action == "BUY":
        return (
            price - stop_loss_pips * distance_per_pip,
            price + take_profit_pips * distance_per_pip,
        )
    return (
        price + stop_loss_pips * distance_per_pip,
        price - take_profit_pips * distance_per_pip,
    )



#======================================================
class TradingBot:
    """Represents a single trading bot instance."""
    
    def __init__(self, bot_id: int, user_id: int, strategy_id: int, symbol: str,
                 timeframe: str, lot_size: float, risk_percent: float = 1.0,
                 stop_loss_pips: int = 50, take_profit_pips: int = 100,
                 min_confidence: float = 0.6, execution_mode: str = "PAPER",
                 stop_mode: str = "PIPS", atr_mult: float = 2.5, risk_reward: float = 2.0,
                 max_spread_atr: Optional[float] = None):
        self.bot_id = bot_id
        self.user_id = user_id
        self.strategy_id = strategy_id
        self.symbol = symbol
        self.timeframe = timeframe
        self.lot_size = lot_size
        self.risk_percent = risk_percent
        self.stop_loss_pips = stop_loss_pips
        self.take_profit_pips = take_profit_pips
        self.min_confidence = min_confidence
        # PAPER (simulated, default) or MT5 (demo account via mt5_executor)
        self.execution_mode = (execution_mode or "PAPER").upper()
        # PIPS: fixed stop_loss_pips/take_profit_pips. ATR: atr_mult x ATR14, TP = risk_reward x SL
        self.stop_mode = (stop_mode or "PIPS").upper()
        self.atr_mult = float(atr_mult or 2.5)
        self.risk_reward = float(risk_reward or 2.0)
        # skip entries when spread > this fraction of ATR14 (None = off)
        self.max_spread_atr = float(max_spread_atr) if max_spread_atr else None
        # candle timestamp of the last MT5 order, so one signal = one order
        self.last_traded_candle = None
        
        self.is_running = False
        self.last_signal_time = None
        self.last_signal_action = None
        self.trades_today = 0
        self.pnl_today = 0.0
        self.daily_loss = 0.0
        self.max_daily_loss = 300.0  # $300 = 3% of $10k
        self.daily_reset_date = datetime.utcnow().date()
        
        self.last_check = None
        self.status = "STOPPED"
        self.error = None

#======================================================
class BotScheduler:
    """Manages all trading bots."""
    
    def __init__(self):
        self.bots: Dict[int, TradingBot] = {}
        self.running = False
        self.task: Optional[asyncio.Task] = None
        self.check_interval = 60
        self.paused = _load_paused()   # Forge Hub pause: no new entries, open trades still managed
    
    def create_bot(self, user_id: int, strategy_id: int, symbol: str,
                   timeframe: str = "1h", lot_size: float = 0.01,
                   risk_percent: float = 1.0, stop_loss_pips: int = 50,
                   take_profit_pips: int = 100, min_confidence: float = 0.6,
                   execution_mode: str = "PAPER", stop_mode: str = "PIPS",
                   atr_mult: float = 2.5, risk_reward: float = 2.0,
                   max_spread_atr: Optional[float] = None) -> dict:
        """Create and save a new bot."""
        stop_mode = (stop_mode or "PIPS").upper()
        if stop_mode not in ("PIPS", "ATR"):
            return {"error": f"Unknown stop mode {stop_mode}"}
        execution_mode = (execution_mode or "PAPER").upper()
        if execution_mode not in ("PAPER", "MT5"):
            return {"error": f"Unknown execution mode {execution_mode}"}
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("""
                    INSERT INTO bots (
                        user_id, strategy_id, symbol, timeframe,
                        lot_size, risk_percent, stop_loss_pips,
                        take_profit_pips, min_confidence, status, execution_mode,
                        stop_mode, atr_mult, risk_reward, max_spread_atr
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                """, (
                    user_id, strategy_id, symbol, timeframe,
                    lot_size, risk_percent, stop_loss_pips,
                    take_profit_pips, min_confidence, "STOPPED", execution_mode,
                    stop_mode, atr_mult, risk_reward, max_spread_atr
                ))
                
                bot_id = cur.fetchone()[0]
                conn.commit()
                
                # Create in-memory instance
                bot = TradingBot(
                    bot_id=bot_id,
                    user_id=user_id,
                    strategy_id=strategy_id,
                    symbol=symbol,
                    timeframe=timeframe,
                    lot_size=lot_size,
                    risk_percent=risk_percent,
                    stop_loss_pips=stop_loss_pips,
                    take_profit_pips=take_profit_pips,
                    min_confidence=min_confidence,
                    execution_mode=execution_mode,
                    stop_mode=stop_mode,
                    atr_mult=atr_mult,
                    risk_reward=risk_reward,
                    max_spread_atr=max_spread_atr
                )
                self.bots[bot_id] = bot
                
                return {
                    "bot_id": bot_id,
                    "status": "CREATED",
                    "symbol": symbol,
                    "strategy_id": strategy_id,
                    "execution_mode": execution_mode
                }
                
            except Exception as e:
                conn.rollback()
                return {"error": str(e)}
            finally:
                cur.close()
    
    def start_bot(self, bot_id: int, user_id: int = None) -> dict:
        """Start a bot. When user_id is given, only that user's bot can be started."""
        bot = self.bots.get(bot_id)
        # Same message for 'missing' and 'not yours' so ids can't be probed
        if bot is None or (user_id is not None and bot.user_id != user_id):
            return {"error": f"Bot {bot_id} not found"}
        bot.is_running = True
        bot.status = "RUNNING"
        
        self._update_bot_status(bot_id, "RUNNING")
        
        # Ensure scheduler loop is running
        if not self.running:
            self.start_scheduler()
        
        return {
            "bot_id": bot_id,
            "status": "RUNNING",
            "symbol": bot.symbol
        }
    
    def stop_bot(self, bot_id: int, user_id: int = None) -> dict:
        """Stop a bot. When user_id is given, only that user's bot can be stopped."""
        bot = self.bots.get(bot_id)
        if bot is None or (user_id is not None and bot.user_id != user_id):
            return {"error": f"Bot {bot_id} not found"}
        bot.is_running = False
        bot.status = "STOPPED"
        
        self._update_bot_status(bot_id, "STOPPED")
        
        return {
            "bot_id": bot_id,
            "status": "STOPPED"
        }

    def delete_bot(self, bot_id: int, user_id: int) -> dict:
        """Delete a bot permanently."""
        # Stop it first if running
        if bot_id in self.bots:
            bot = self.bots[bot_id]
            # Verify ownership
            if bot.user_id != user_id:
                return {"error": "You don't have permission to delete this bot"}

            bot.is_running = False
            # Remove from memory
            del self.bots[bot_id]

        # Delete from database
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                # Verify ownership in DB before deleting
                cur.execute("SELECT user_id FROM bots WHERE id = %s", (bot_id,))
                row = cur.fetchone()

                if not row:
                    return {"error": f"Bot {bot_id} not found"}

                if row[0] != user_id:
                    return {"error": "You don't have permission to delete this bot"}

                cur.execute("DELETE FROM bots WHERE id = %s", (bot_id,))
                conn.commit()

                return {
                    "bot_id": bot_id,
                    "status": "DELETED"
                }
            except Exception as e:
                conn.rollback()
                return {"error": str(e)}
            finally:
                cur.close()
    
    def _update_bot_status(self, bot_id: int, status: str):
        """Update bot status in database."""
        with db_connection() as conn:
            cur = conn.cursor()
            try:
                cur.execute("""
                    UPDATE bots SET status = %s, updated_at = NOW()
                    WHERE id = %s
                """, (status, bot_id))
                conn.commit()
            except Exception as e:
                print(f"❌ Error updating bot status: {e}")
                conn.rollback()
            finally:
                cur.close()
    
    def start_scheduler(self):
        """Start the scheduler background task."""
        if self.running:
            return

        # Load existing bots from database
        self.load_bots_from_db()
        
        self.running = True
        
        # ✅ Actually create the async task
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                self.task = loop.create_task(self.run_scheduler_loop())
            else:
                # Will be started by FastAPI's startup event
                pass
        except RuntimeError:
            # No event loop yet — startup event will handle it
            pass
        
        print("🤖 Bot Scheduler started")
    
    async def run_scheduler_loop(self):
        """Main scheduler loop - runs every 60 seconds."""
        print("🔄 Scheduler loop running")
        while self.running:
            try:
                # In its own thread: a check reads MT5 and the database, and the site would stand still meanwhile
                await asyncio.to_thread(lambda: asyncio.run(self._check_all_bots()))
                await asyncio.sleep(self.check_interval)
            except Exception as e:
                print(f"❌ Scheduler error: {e}")
                await asyncio.sleep(self.check_interval)
    
    def set_paused(self, paused: bool):
        self.paused = bool(paused)
        try:
            with open(HUB_STATE_FILE, "w", encoding="utf-8") as f:
                json.dump({"paused": self.paused, "at": datetime.utcnow().isoformat()}, f)
        except OSError as e:
            print(f"⚠️  Could not save the pause state: {e}")
        print("⏸ Bots paused from the Forge Hub" if self.paused else "▶️ Bots resumed from the Forge Hub")

    async def _check_all_bots(self):
        """Check all running bots and execute signals."""
        active_bots = [b for b in list(self.bots.values()) if b.is_running]
        
        if not active_bots:
            return
        
        print(f"🔍 [{datetime.utcnow().strftime('%H:%M:%S')}] Checking {len(active_bots)} active bots...")
        
        for bot in active_bots:
            try:
                await self._process_bot(bot)
            except Exception as e:
                print(f"❌ Error processing bot {bot.bot_id}: {e}")
                bot.error = str(e)
    def _reset_daily_loss_if_needed(self, bot: TradingBot):
        """Reset daily loss counter at UTC midnight."""
        today = datetime.utcnow().date()
        if bot.daily_reset_date != today:
            print(f"🌅 Bot {bot.bot_id}: New day — resetting daily loss counter")
            bot.daily_loss = 0.0
            bot.daily_reset_date = today
    
    async def _process_bot(self, bot: TradingBot):
        """Process a single bot - check signal and manage positions."""
        bot.last_check = datetime.utcnow().isoformat()

        is_mt5 = bot.execution_mode == "MT5"

        # Step 0: Manage open paper positions first. MT5 positions are managed
        # by the broker (SL/TP sit on the order itself).
        if not is_mt5:
            await self._manage_open_positions(bot)

        # Paused from the Forge Hub: open trades were managed above, but no new entries
        if self.paused:
            return

        # Step 1.1: Check if market is open for this symbol
        if not MarketHours.is_symbol_tradable(bot.symbol):
            print(f"⚠️  Bot {bot.bot_id}: Market for {bot.symbol} is currently closed.")
            return

        # ✅ Check kill-switch before any new activity
        self._reset_daily_loss_if_needed(bot)

        if not is_mt5 and bot.daily_loss <= -bot.max_daily_loss:
            print(f"🛑 Bot {bot.bot_id}: Daily loss limit hit (${bot.daily_loss:.2f}). Stopping.")
            bot.is_running = False
            bot.status = "STOPPED"
            self._update_bot_status(bot.bot_id, "STOPPED")
            self.log_bot_event(
                bot.bot_id, bot.user_id, "KILL_SWITCH",
                f"Daily loss limit reached: ${bot.daily_loss:.2f}",
                details={'daily_loss': bot.daily_loss, 'max_daily_loss': bot.max_daily_loss}
            )
            return
        
        # Step 1.2: Get current signal
        signal = analyze_symbol(bot.symbol, bot.timeframe, BOT_CANDLES, strategy_id=bot.strategy_id)

        if signal and 'error' not in signal:
            self.log_bot_event(
                bot.bot_id, bot.user_id, "SIGNAL",
                f"{signal.get('action')} @ {signal.get('price')} ({signal.get('confidence', 0)*100:.0f}%)",
                symbol=bot.symbol,
                details={
                    'action': signal.get('action'),
                    'price': signal.get('price'),
                    'confidence': signal.get('confidence'),
                    'reason': signal.get('reasons', [])
                }
            )
        
        if not signal or 'error' in signal:
            return
        
        action = signal.get('action', 'HOLD')
        confidence = signal.get('confidence', 0.0)
        
        # Step 2: Check if signal is actionable
        if action not in ['BUY', 'SELL']:
            return
        
        if confidence < bot.min_confidence:
            print(f"⚠️  Bot {bot.bot_id}: Signal {action} below confidence threshold ({confidence:.2f} < {bot.min_confidence})")
            return

        too_wide = spread_too_wide(bot, signal)
        if too_wide:
            self.log_bot_event(bot.bot_id, bot.user_id, "INFO", f"{action} skipped: {too_wide}",
                               symbol=bot.symbol)
            return

        # No new entries around high-impact news (NEWS_GUARD=hold in .env; off by default)
        news = news_guard.calendar.check(bot.symbol)
        if news["blocked"]:
            self.log_bot_event(bot.bot_id, bot.user_id, "INFO", f"{action} skipped: {news['reason']}",
                               symbol=bot.symbol)
            return
        if news["reason"]:
            print(f"⚠️  Bot {bot.bot_id}: {news['reason']}")

        if is_mt5:
            self._execute_mt5(bot, signal, action)
            return
        
        # Step 3: Check if we already have a position for this symbol
        positions = OrderManager.get_positions(bot.user_id)
        existing_position = next(
            (p for p in positions if p['symbol'] == bot.symbol and p['status'] == 'OPEN'),
            None
        )
        
        if existing_position:
            print(f"ℹ️  Bot {bot.bot_id}: Position already open for {bot.symbol}")
            return
        
        # Step 4: Place order
        order_manager = OrderManager(bot.user_id)
        
        current_price = signal.get('price', 0)
        if not current_price:
            return
        
        dists = stop_distances(bot, signal)
        if dists:
            sign = 1 if action == "BUY" else -1
            stop_loss = current_price - sign * dists[0]
            take_profit = current_price + sign * dists[1]
        else:
            stop_loss, take_profit = compute_stop_and_target(
                action, current_price, bot.symbol,
                bot.stop_loss_pips, bot.take_profit_pips
            )
        
        order = order_manager.place_order(
            symbol=bot.symbol,
            action=action,
            lot_size=bot.lot_size,
            stop_loss=stop_loss,
            take_profit=take_profit
        )
        
        if order:
            bot.last_signal_time = datetime.utcnow().isoformat()
            bot.last_signal_action = action
            bot.trades_today += 1
            print(f"✅ Bot {bot.bot_id}: {action} {bot.symbol} @ {current_price}")
            notifier.send(notifier.paper_open(bot.bot_id, action, bot.symbol, current_price,
                                              stop_loss, take_profit))
        else:
            print(f"❌ Bot {bot.bot_id}: Failed to place order")
    
    def get_all_bots(self, user_id: int = None) -> list:
        """Get all bots, optionally filtered by user."""
        with db_connection(read_only=True) as conn:
            cur = conn.cursor()
            try:
                if user_id:
                    cur.execute("SELECT id, user_id, strategy_id, symbol, timeframe, lot_size, risk_percent, stop_loss_pips, take_profit_pips, min_confidence, status, created_at, updated_at, execution_mode, stop_mode, atr_mult, risk_reward, max_spread_atr FROM bots WHERE user_id = %s ORDER BY created_at DESC", (user_id,))
                else:
                    cur.execute("SELECT id, user_id, strategy_id, symbol, timeframe, lot_size, risk_percent, stop_loss_pips, take_profit_pips, min_confidence, status, created_at, updated_at, execution_mode, stop_mode, atr_mult, risk_reward, max_spread_atr FROM bots ORDER BY created_at DESC")
                
                rows = cur.fetchall()
                return [{
                    'bot_id': row[0],
                    'user_id': row[1],
                    'strategy_id': row[2],
                    'symbol': row[3],
                    'timeframe': row[4],
                    'lot_size': float(row[5]),
                    'risk_percent': float(row[6]),
                    'stop_loss_pips': row[7],
                    'take_profit_pips': row[8],
                    'min_confidence': float(row[9]),
                    'status': row[10],
                    'created_at': row[11],
                    'updated_at': row[12],
                    'execution_mode': row[13] or 'PAPER',
                    'stop_mode': row[14] or 'PIPS',
                    'atr_mult': float(row[15] or 2.5),
                    'risk_reward': float(row[16] or 2.0),
                    'max_spread_atr': float(row[17]) if row[17] is not None else None,
                } for row in rows]
            except Exception as e:
                print(f"❌ Error getting bots: {e}")
                return []
            finally:
                cur.close()

    def load_bots_from_db(self):
        """Load existing bots from database into memory."""
        with db_connection(read_only=True) as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT id, user_id, strategy_id, symbol, timeframe, lot_size, risk_percent, stop_loss_pips, take_profit_pips, min_confidence, status, created_at, updated_at, execution_mode, stop_mode, atr_mult, risk_reward, max_spread_atr FROM bots")
                rows = cur.fetchall()

                for row in rows:
                    bot = TradingBot(
                        bot_id=row[0],
                        user_id=row[1],
                        strategy_id=row[2],
                        symbol=row[3],
                        timeframe=row[4],
                        lot_size=float(row[5]),
                        risk_percent=float(row[6]),
                        stop_loss_pips=row[7],
                        take_profit_pips=row[8],
                        min_confidence=float(row[9]),
                        execution_mode=row[13] or "PAPER",
                        stop_mode=row[14] or "PIPS",
                        atr_mult=float(row[15] or 2.5),
                        risk_reward=float(row[16] or 2.0),
                        max_spread_atr=row[17]
                    )
                    bot.status = row[10]

                    # Only mark as running if it was RUNNING in DB
                    if row[10] == "RUNNING":
                        bot.is_running = True

                    self.bots[row[0]] = bot

                print(f"✅ Loaded {len(rows)} bots from database")
            except Exception as e:
                print(f"❌ Error loading bots: {e}")
            finally:
                cur.close()

    async def _manage_open_positions(self, bot: TradingBot):

        """Manage open positions for a bot - check SL/TP and update P&L."""
        from market_data import get_or_fetch_market_data
        
        positions = OrderManager.get_positions(bot.user_id)
        
        if not positions:
            return
        
        print(f"📊 Bot {bot.bot_id}: Managing {len(positions)} open positions")
        
        for position in positions:
            try:
                # Live MT5 price when available (a BUY exits at bid, a SELL at ask),
                # otherwise the last closed 1h candle
                from market_data import current_price as price_now
                current_price, _, _ = price_now(position['symbol'], position.get('action'))
                if current_price is None:
                    continue
                
                # ✅ Update P&L in DB
                OrderManager.update_position(position['position_id'], current_price)
                
                # Check SL/TP
                entry = float(position['entry_price'])
                sl = float(position['stop_loss']) if position['stop_loss'] else None
                tp = float(position['take_profit']) if position['take_profit'] else None
                action = position['action']
                
                should_close = False
                close_reason = ""
                
                if action == "BUY":
                    if sl and current_price <= sl:
                        should_close = True
                        close_reason = f"SL hit @ {current_price}"
                    elif tp and current_price >= tp:
                        should_close = True
                        close_reason = f"TP hit @ {current_price}"
                else:  # SELL
                    if sl and current_price >= sl:
                        should_close = True
                        close_reason = f"SL hit @ {current_price}"
                    elif tp and current_price <= tp:
                        should_close = True
                        close_reason = f"TP hit @ {current_price}"
                
                if should_close:
                    closed = OrderManager.close_position(
                        position_id=position['position_id'],
                        exit_price=current_price,
                        reason=close_reason
                    )
                    if not closed:
                        print(f"❌ Bot {bot.bot_id}: close failed for {position['position_id']}, will retry next tick")
                        continue
                    print(f"💰 Bot {bot.bot_id}: Closed {position['symbol']} — {close_reason}")

                    with db_connection() as conn:
                        cur = conn.cursor()
                        try:
                            cur.execute("""
                                SELECT pnl FROM positions WHERE position_id = %s
                            """, (position['position_id'],))
                            row = cur.fetchone()
                            if row and row[0] is not None:
                                pnl = float(row[0])
                                bot.daily_loss += pnl
                                print(f"📊 Bot {bot.bot_id}: P&L {pnl:+.2f} | Daily: {bot.daily_loss:+.2f}")
                                self.log_bot_event(
                                    bot.bot_id, bot.user_id, "INFO",
                                    f"Trade closed: P&L {pnl:+.2f}, daily total {bot.daily_loss:+.2f}",
                                    symbol=position['symbol'],
                                    details={'trade_pnl': pnl, 'daily_loss': bot.daily_loss}
                                )
                        finally:
                            cur.close()

            except Exception as e:
                print(f"❌ Error managing position {position['position_id']}: {e}")

        # Update equity/margin ONCE per bot tick, after all positions have
        # been processed -- not once per position, and using update_equity
        # (which accepts open_pnl + used_margin), not update_balance (which
        # only takes a single realized pnl and was being called with the
        # wrong number of arguments here).
        try:
            positions_after = OrderManager.get_positions(bot.user_id)
            open_pnl = sum(float(p.get('pnl', 0) or 0) for p in positions_after)

            # Calculate used margin from each position's symbol, price, and leverage.
            used_margin = OrderManager.total_used_margin(positions_after)
            PaperAccountManager.update_equity(bot.user_id, open_pnl, used_margin)
        except Exception as e:
            print(f"❌ Error updating paper account for bot {bot.bot_id}: {e}")

    def _execute_mt5(self, bot: TradingBot, signal: dict, action: str):
        """Send a bot signal to the MT5 demo account.

        Everything goes through mt5_executor.place_order, which runs the risk
        guard first (kill switch, DEMO only, lot cap, max positions, daily
        loss, stop loss). A refusal is logged, never retried on the same candle.
        """
        candle = signal.get("timestamp")
        if candle and candle == bot.last_traded_candle:
            return  # this candle's signal was already handled
        bot.last_traded_candle = candle

        try:
            import mt5_executor
            mt5_executor.connect()
            dists = stop_distances(bot, signal)
            if dists:
                result = mt5_executor.place_order(
                    bot.symbol, action, bot.lot_size,
                    stop_loss=None, take_profit=None,
                    stop_loss_distance=dists[0], take_profit_distance=dists[1],
                )
            else:
                result = mt5_executor.place_order(
                    bot.symbol, action, bot.lot_size,
                    stop_loss=None, take_profit=None,
                    stop_loss_pips=bot.stop_loss_pips,
                    take_profit_pips=bot.take_profit_pips,
                )
        except Exception as e:
            result = {"success": False, "reason": f"MT5 unavailable: {e}"}

        if result.get("success"):
            bot.last_signal_time = datetime.utcnow().isoformat()
            bot.last_signal_action = action
            bot.trades_today += 1
            print(f"✅ Bot {bot.bot_id}: MT5 {action} {bot.symbol} ticket {result.get('ticket')}")
            self.log_bot_event(bot.bot_id, bot.user_id, "MT5_ORDER",
                               f"{action} {bot.lot_size} {bot.symbol} @ {result.get('price')} "
                               f"(ticket {result.get('ticket')})",
                               symbol=bot.symbol, details=result)
        else:
            print(f"🛑 Bot {bot.bot_id}: MT5 order refused: {result.get('reason')}")
            self.log_bot_event(bot.bot_id, bot.user_id, "MT5_REFUSED",
                               result.get("reason", "refused"), symbol=bot.symbol,
                               details={"action": action, **result})
        return result

    @staticmethod
    def log_bot_event(bot_id, user_id, log_type, message, symbol=None, details=None):
        """Write a bot event to the bot_logs table."""
        try:
            with db_connection() as conn:
                cur = conn.cursor()
                try:
                    cur.execute("""
                    INSERT INTO bot_logs (bot_id, user_id, log_type, symbol, message, details)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """, (bot_id, user_id, log_type, symbol, message,
                      json.dumps(details) if details else None))
                    conn.commit()
                finally:
                    cur.close()
        except Exception as e:
            print(f"❌ Failed to log bot event: {e}")
        alert = notifier.bot_event(bot_id, log_type, message, symbol)
        if alert:
            notifier.send(alert, notifier.event_kind(log_type))

    


# Global scheduler instance
bot_scheduler = BotScheduler()