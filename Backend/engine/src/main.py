from fastapi import FastAPI, Query, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field
from market_hours import MarketHours
from database import create_bots_table, create_paper_accounts_table, get_market_data
from market_data import get_or_fetch_market_data
from strategies import analyze_symbol, get_strategy_signal
from database import get_user_by_username, get_user_by_email, create_user,create_users_table
from auth import(
    verify_password,
    get_password_hash,
    create_access_token,
    get_current_user,
    get_current_user_from_token
)
from fastapi.middleware.cors import CORSMiddleware
from database import create_trading_tables, create_bots_table, create_users_table, create_tables, tables_ready, warm_up
from mt_bridge import mt_bridge



app = FastAPI(title="TradeForge Trading Engine", version="2.0.0")

import slow_log  # writes requests that take longer than a second to the log
app.add_middleware(slow_log.SlowLog)

import hub_api  # Forge Hub (Telegram) routes, localhost + FORGE_HUB_KEY only
app.include_router(hub_api.router)

import day_desk  # Day Desk: daily goal, lot size, journal, strategy lab (reads MT5, never trades)
app.include_router(day_desk.router)

import replay  # Replay page: old candles and practice trades (never touches the account)
app.include_router(replay.router)

# CORS - Allow frontend to talk to backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://192.168.1.109:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


if not tables_ready():
    create_users_table()
    create_tables()               # candles
    create_trading_tables()
    create_bots_table()
    create_paper_accounts_table()
    day_desk.create_desk_tables()

# Start scheduler on app startup
@app.on_event("startup")
async def startup_event():
    """Start the bot scheduler on app startup."""
    # Load saved bots and start the 60s loop. Before this, the loop exited at
    # once (running was still False) and no bots were loaded, so after a
    # restart Start/Stop answered "Bot not found" and RUNNING bots never ran.
    day_desk.park_classic_once()  # the old bots start switched off (Classic page)
    bot_scheduler.start_scheduler()
    print("🤖 Bot scheduler ready.")

    # ForgeHub: answer /status /pause /resume /today in Telegram (one listener per PC, shared with SignalForge)
    app.state.forgehub = hub_api.start_listener()

    # Reprice open paper positions (manual ones too), check SL/TP, keep equity right
    import paper_monitor
    app.state.paper_monitor_running = True
    app.state.freeze_watch = asyncio.create_task(slow_log.watch_freezes())
    asyncio.create_task(paper_monitor.run_forever(lambda: not app.state.paper_monitor_running))
    print(f"📈 Paper position monitor every {paper_monitor.INTERVAL:.0f}s.")

    # The first page shouldn't have to wait for new database connections
    asyncio.create_task(asyncio.to_thread(warm_up))

    # Day Desk: journal sync and Telegram alerts for the daily goal and loss limit
    asyncio.create_task(day_desk.run_forever(lambda: not app.state.paper_monitor_running))

    # The old WebSocket MT bridge (mt_bridge.py) is no longer started: live
    # orders now go through mt5_executor (official MetaTrader5 package).

@app.on_event("shutdown")
async def shutdown_event():
    """Stop the bot scheduler and MT bridge on app shutdown."""
    bot_scheduler.running = False
    app.state.paper_monitor_running = False
    if getattr(app.state, "forgehub", None):
        app.state.forgehub.stop()
    print("🤖 Bot scheduler stopped.")
    await mt_bridge.stop()



#===================================================================
#PYDANTIC MODELS (Request/Response)
#===================================================================

class RegisterRequest(BaseModel):
    username:str = Field(..., min_length= 3, max_length= 50)
    email:str
    password:str = Field(..., min_length=6 , max_length=100)
    full_name:str = None

class LoginRequest(BaseModel):
    username:str
    password:str

class TokenResponse(BaseModel):
    access_token:str
    token_type:str
    username:str
    email:str

class UserResponse(BaseModel):
    id: int
    username:str
    email:str
    full_name:Optional[str] = None      # optional when you register, so it can be empty here too
    is_active:bool = True

_pool = ThreadPoolExecutor(8, thread_name_prefix="ask")


def together(*jobs):
    """Run a few database questions side by side: the waiting is for the distance, so four take as long as one."""
    return [f.result() for f in [_pool.submit(j) for j in jobs]]


# ============================================
# AUTH ENDPOINTS
# ============================================

@app.post("/api/v1/auth/register", response_model=UserResponse)
def register(request: RegisterRequest):
    """Register a new user."""
    # Check if username exists
    if get_user_by_username(request.username):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already taken"
        )
    
    # Check if email exists
    if get_user_by_email(request.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered"
        )
    
    # Hash password
    password_hash = get_password_hash(request.password)
    
    # Create user
    user = create_user(
        username=request.username,
        email=request.email,
        password_hash=password_hash,
        full_name=request.full_name
    )
    
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create user"
        )
    
    return user


@app.post("/api/v1/auth/login", response_model=TokenResponse)
def login(request: LoginRequest):
    """Login and get JWT token."""
    # Get user
    user = get_user_by_username(request.username)
    
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )
    
    # Verify password
    if not verify_password(request.password, user['password_hash']):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )
    
    # Check if user is active
    if not user.get('is_active', True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive"
        )
    
    # Create access token
    access_token = create_access_token(
        data={"sub": user['username']}
    )
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "username": user['username'],
        "email": user['email']
    }


@app.get("/api/v1/auth/me", response_model=UserResponse)
def get_current_user_info(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get current user information (protected route)."""
    return {
        'id': current_user['id'],
        'username': current_user['username'],
        'email': current_user['email'],
        'full_name': current_user.get('full_name'),
        'is_active': current_user.get('is_active', True)
    }


@app.get("/api/v1/auth/protected")
def protected_route(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Example protected route."""
    return {
        "message": f"Hello {current_user['username']}! You are authenticated.",
        "user": {k: v for k, v in current_user.items() if k != "password_hash"}
    }

#----------------------------------------------------------------------------------------
@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}

@app.get("/api/v1/market-data/{symbol}", dependencies=[Depends(get_current_user_from_token)])
def get_market_data_endpoint(
    symbol: str,
    interval: str = Query("1h", description="Timeframe: 1h, 4h, 1d, etc."),
    limit: int = Query(100, description="Number of candles", ge=1, le=1000)
):
    data = get_or_fetch_market_data(symbol, interval, limit)
    if data is None:
        return {"error": "Failed to retrieve market data."}
    return data

@app.get("/api/v1/market-data/{symbol}/latest", dependencies=[Depends(get_current_user_from_token)])
def get_latest_price_endpoint(symbol: str):
    """Live MT5 bid/ask when MT5 is the data source, else the last stored 1h close."""
    from market_data import live_quote
    q = live_quote(symbol)
    if q:
        return {"symbol": symbol, "latest_price": q["bid"], "bid": q["bid"], "ask": q["ask"],
                "timestamp": q["timestamp"], "source": "mt5_tick"}
    data = get_market_data(symbol, "1h", limit=1)
    if data is None or len(data) == 0:
        return {"error": "Failed to retrieve latest price."}
    latest_price = data[0]['close']
    timestamp = data[0]['timestamp']
    return {"symbol": symbol, "latest_price": latest_price, "timestamp": timestamp,
            "source": "last_1h_close"}

# ============================================
# ✅ CRITICAL FIX: Multi endpoint MUST come BEFORE the dynamic {symbol} endpoint
# ============================================

@app.get("/api/v1/signals/multi", dependencies=[Depends(get_current_user_from_token)])  # <-- STATIC route FIRST!
def get_multi_signals_endpoint(
    symbols: str = Query(..., description="Comma-separated symbols: EURUSD,GBPUSD"),
    timeframe: str = Query("1h", description="Timeframe: 1h, 4h, 1d, etc.")
):
    """Get trading signals for multiple symbols at once."""
    symbol_list = [s.strip().upper() for s in symbols.split(',')]
    results = {}
    errors = {}
    
    for symbol in symbol_list:
        try:
            result = analyze_symbol(symbol, timeframe, 100)
            if isinstance(result, dict) and 'error' in result:
                errors[symbol] = result['error']
            else:
                results[symbol] = result
        except Exception as e:
            errors[symbol] = str(e)
    
    return {
        "timestamp": datetime.utcnow().isoformat(),
        "timeframe": timeframe,
        "results": results,
        "errors": errors if errors else None
    }

@app.get("/api/v1/signals/{symbol}", dependencies=[Depends(get_current_user_from_token)])  # <-- DYNAMIC route AFTER static routes!
def get_signal_endpoint(
    symbol: str,
    timeframe: str = Query("1h", description="Timeframe: 1h, 4h, 1d, etc."),
    limit: int = Query(100, description="Number of candles", ge=20, le=500)
):
    try:
        result = analyze_symbol(symbol, timeframe, limit)
        if 'error' in result:
            raise HTTPException(status_code=404, detail=result['error'])
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
# =================================================
# UPDATE
# =================================================

from indicators import (
    calculate_rsi,
    calculate_macd,
    calculate_bollinger_bands,
    calculate_sma,
    calculate_ema
)
from market_data import get_or_fetch_market_data
import pandas as pd

# ============================================
# INDICATOR ENDPOINTS
# ============================================

@app.get("/api/v1/indicators/rsi/{symbol}", dependencies=[Depends(get_current_user_from_token)])
def get_rsi_endpoint(
    symbol: str,
    interval: str = Query("1h"),
    period: int = Query(14),
    limit: int = Query(100, ge=20, le=500)
):
    """Get RSI data for a symbol."""
    try:
        # Fetch market data
        df = get_or_fetch_market_data(symbol, interval, limit)
        
        if not df or len(df) < period:
            return {"error": "Insufficient data"}
        
        # Convert to DataFrame if needed
        if isinstance(df, list):
            df = pd.DataFrame(df)
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df.set_index('timestamp', inplace=True)
            df.sort_index(inplace=True)
        
        # Calculate RSI
        rsi = calculate_rsi(df['close'], period)
        
        # Format response
        data = []
        for idx, value in rsi.items():
            data.append({
                'timestamp': idx.isoformat() if hasattr(idx, 'isoformat') else str(idx),
                'value': float(value) if not pd.isna(value) else None
            })
        
        return {
            "symbol": symbol,
            "interval": interval,
            "period": period,
            "data": data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/indicators/macd/{symbol}", dependencies=[Depends(get_current_user_from_token)])
def get_macd_endpoint(
    symbol: str,
    interval: str = Query("1h"),
    fast: int = Query(12),
    slow: int = Query(26),
    signal: int = Query(9),
    limit: int = Query(100, ge=20, le=500)
):
    """Get MACD data for a symbol."""
    try:
        # Fetch market data
        df = get_or_fetch_market_data(symbol, interval, limit)
        
        if not df or len(df) < slow:
            return {"error": "Insufficient data"}
        
        # Convert to DataFrame if needed
        if isinstance(df, list):
            df = pd.DataFrame(df)
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df.set_index('timestamp', inplace=True)
            df.sort_index(inplace=True)
        
        # Calculate MACD
        macd_line, signal_line, histogram = calculate_macd(df['close'], fast, slow, signal)
        
        # Format response
        data = []
        for idx in df.index:
            data.append({
                'timestamp': idx.isoformat() if hasattr(idx, 'isoformat') else str(idx),
                'macd': float(macd_line.loc[idx]) if idx in macd_line.index and not pd.isna(macd_line.loc[idx]) else None,
                'signal': float(signal_line.loc[idx]) if idx in signal_line.index and not pd.isna(signal_line.loc[idx]) else None,
                'histogram': float(histogram.loc[idx]) if idx in histogram.index and not pd.isna(histogram.loc[idx]) else None
            })
        
        return {
            "symbol": symbol,
            "interval": interval,
            "fast": fast,
            "slow": slow,
            "signal": signal,
            "data": data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/v1/indicators/bollinger/{symbol}", dependencies=[Depends(get_current_user_from_token)])
def get_bollinger_endpoint(
    symbol: str,
    interval: str = Query("1h"),
    window: int = Query(20),
    num_std: int = Query(2),
    limit: int = Query(100, ge=20, le=500)
):
    """Get Bollinger Bands for a symbol."""
    try:
        # Fetch market data
        df = get_or_fetch_market_data(symbol, interval, limit)
        
        if not df or len(df) < window:
            return {"error": "Insufficient data"}
        
        # Convert to DataFrame if needed
        if isinstance(df, list):
            df = pd.DataFrame(df)
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df.set_index('timestamp', inplace=True)
            df.sort_index(inplace=True)
        
        # Calculate Bollinger Bands
        upper, middle, lower = calculate_bollinger_bands(df['close'], window, num_std)
        
        # Format response
        data = []
        for idx in df.index:
            data.append({
                'timestamp': idx.isoformat() if hasattr(idx, 'isoformat') else str(idx),
                'upper': float(upper.loc[idx]) if idx in upper.index and not pd.isna(upper.loc[idx]) else None,
                'middle': float(middle.loc[idx]) if idx in middle.index and not pd.isna(middle.loc[idx]) else None,
                'lower': float(lower.loc[idx]) if idx in lower.index and not pd.isna(lower.loc[idx]) else None
            })
        
        return {
            "symbol": symbol,
            "interval": interval,
            "window": window,
            "num_std": num_std,
            "data": data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/v1/strategies")
def get_strategies(current_user: dict = Depends(get_current_user_from_token)):
    """Strategies with their real status (your running bots) and held-out results in R.

    Numbers come only from Docs/strategy-holdout.csv (holdout_strategies.py);
    nothing is typed in. Strategies 1-4 were never held-out tested.
    """
    import strategy_catalog
    from bot_scheduler import bot_scheduler
    return strategy_catalog.strategies_for_user(bot_scheduler.get_all_bots(current_user['id']))

# ============================================
# BACKTESTING ENDPOINT
# ============================================

from datetime import timedelta
import backtest as backtest_engine


class BacktestRequest(BaseModel):
    strategy_id: int = Field(..., ge=1, le=8)
    symbol: str
    timeframe: Literal["5m", "15m", "1h", "4h", "1d"] = "1h"
    start_date: str = None
    end_date: str = None
    initial_balance: float = Field(10000, gt=0)
    lot_size: float = Field(0.1, gt=0, le=100)
    stop_loss_pips: int = Field(50, gt=0)
    take_profit_pips: int = Field(100, gt=0)
    min_confidence: float = Field(0.6, ge=0, le=1)
    spread_pips: float = Field(None, ge=0)
    stop_mode: Literal["PIPS", "ATR"] = "PIPS"
    atr_mult: float = Field(2.5, gt=0, le=10)
    risk_reward: float = Field(2.0, gt=0, le=10)
    # optional filters and exits (off when null)
    session: Optional[Literal["london", "newyork", "london_ny"]] = None
    max_spread_atr: Optional[float] = Field(None, gt=0, le=1)
    breakeven_r: Optional[float] = Field(None, gt=0, le=10)
    trail_atr: Optional[float] = Field(None, gt=0, le=10)
    partial_r: Optional[float] = Field(None, gt=0, le=10)
    # charge MT5's recorded spread per candle when the history has it (MT5 data)
    recorded_spread: bool = True
    # judge only the newest 30% of the available history (like holdout_strategies.py)
    held_out: bool = False


HELD_OUT_SHARE = 0.30


@app.post("/api/v1/backtest")
def run_backtest(
    request: BacktestRequest,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Backtest one of the bot strategies on real history (see backtest.py for assumptions)."""
    start_date = request.start_date or (datetime.utcnow() - timedelta(days=180)).strftime("%Y-%m-%d")
    end_date = request.end_date or datetime.utcnow().strftime("%Y-%m-%d")
    held_out_from = None
    try:
        if request.held_out:
            history = backtest_engine.load_history(request.symbol.upper(), request.timeframe)
            if history is None or history.empty:
                raise HTTPException(status_code=400, detail="No market data returned for backtesting")
            split = history.index[int(len(history) * (1 - HELD_OUT_SHARE))]
            held_out_from = split.strftime("%Y-%m-%d")
            # the chosen dates are ignored: the test is the newest 30% to the end of history
            start_date = held_out_from
            end_date = history.index[-1].strftime("%Y-%m-%d")
        result = backtest_engine.run_backtest(
            symbol=request.symbol,
            strategy_id=request.strategy_id,
            timeframe=request.timeframe,
            start_date=start_date,
            end_date=end_date,
            initial_balance=request.initial_balance,
            lot_size=request.lot_size,
            stop_loss_pips=request.stop_loss_pips,
            take_profit_pips=request.take_profit_pips,
            min_confidence=request.min_confidence,
            spread_pips=request.spread_pips,
            stop_mode=request.stop_mode,
            atr_mult=request.atr_mult,
            risk_reward=request.risk_reward,
            session=request.session,
            max_spread_atr=request.max_spread_atr,
            breakeven_r=request.breakeven_r,
            trail_atr=request.trail_atr,
            partial_r=request.partial_r,
            use_recorded_spread=request.recorded_spread,
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Backtest failed: {e}")

    if result.get('error'):
        raise HTTPException(status_code=400, detail=result['error'])
    result["held_out_from"] = held_out_from
    return result


# ============================================
# TRADING ENDPOINTS
# ============================================

from orders import OrderManager
from pydantic import BaseModel, Field

class OrderRequest(BaseModel):
    symbol: str
    action: str # BUY or SELL
    lot_size: float = Field(..., gt=0, description="Lot size must be greater than 0")
    stop_loss: float = None
    take_profit: float = None

@app.get("/api/v1/market-status")
def get_market_status():
    """Get current market hours status."""
    return MarketHours.get_status()


@app.post("/api/v1/trade/order")
def place_order(

    request: OrderRequest,
    current_user: dict = Depends(get_current_user_from_token)

):
    """Place Order."""
    try:
        # Check if market is open
        if not MarketHours.is_symbol_tradable(request.symbol):
            status = MarketHours.get_status()
            raise HTTPException(status_code=400, detail=f"Market for {request.symbol} is currently closed. {status['next_event']}")


        # Convert to float to be safe
        lot_size = float(request.lot_size)
        
        #Validate action
        if request.action not in ['BUY','SELL']:
            raise HTTPException(400, "Action must be BUY or SELL")

        #Validate lot size
        if lot_size <=0:
            raise HTTPException(400 , "Lot size must be greater than 0")

        order_manager = OrderManager(current_user['id'])
        order = order_manager.place_order(
            symbol= request.symbol,
            action=request.action,
            lot_size=request.lot_size,
            stop_loss=request.stop_loss,
            take_profit=request.take_profit
        )

        if not order:
            raise HTTPException(500 , "Failed to place order")

        return {
            "order_id":order.order_id,
            "symbol":order.symbol,
            "action":order.action,
            "lot_size":order.lot_size,
            "status": order.status,
            "filled_price":order.filled_price,
            "created_at":order.created_at
        }
    
    except HTTPException:
        raise                       # "market is closed" and the like, not a server error
    except ValueError:
        raise HTTPException(400, "Lot size must be a valid number")
    
    except Exception as e:
        raise HTTPException(500, str(e))

@app.get("/api/v1/trade/orders")
def get_orders(
    status: str = None,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get user's orders."""
    try:
        orders = OrderManager.get_orders(current_user['id'], status)
        return {"orders": orders}
        
    except Exception as e:
        raise HTTPException(500, str(e))


@app.get("/api/v1/trade/positions")
def get_positions(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get user's open positions."""
    try:
        import paper_monitor
        positions = paper_monitor.positions_now(current_user['id'])   # live prices, SL/TP, equity
        return {"positions": positions}
        
    except Exception as e:
        raise HTTPException(500, str(e))

# ============================================
# BOT SCHEDULER ENDPOINTS
# ============================================

from bot_scheduler import bot_scheduler

class CreateBotRequest(BaseModel):
    symbol: str
    lot_size: float = 0.01
    risk_percent: float = 1.0
    stop_loss_pips: int = 50
    take_profit_pips: int = 100
    min_confidence: float = 0.6
    # PAPER = simulated (default). MT5 = real orders on the MT5 DEMO account,
    # owner only, and still blocked unless LIVE_TRADING_ENABLED=true.
    execution_mode: Literal["PAPER", "MT5"] = "PAPER"
    # PIPS = fixed stop_loss_pips/take_profit_pips. ATR = atr_mult x ATR14 stop
    # (SMC uses its structure stop), take profit = risk_reward x stop.
    stop_mode: Literal["PIPS", "ATR"] = "PIPS"
    atr_mult: float = Field(2.5, gt=0, le=10)
    risk_reward: float = Field(2.0, gt=0, le=10)
    # skip entries when spread > this fraction of ATR14 (0.10 = 10%); null = off
    max_spread_atr: Optional[float] = Field(None, gt=0, le=1)
    timeframe: Literal["5m", "15m", "1h", "4h", "1d"] = "1h"
    strategy_id: int = Field(..., ge=1, le=8)

@app.post("/api/v1/bots/create")
def create_bot(
    request: CreateBotRequest,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Create a new trading bot."""
    if request.execution_mode == "MT5":
        owner = os.getenv("MT5_OWNER_USERNAME", "").strip()
        if not owner or current_user.get("username") != owner:
            raise HTTPException(403, "Only the MT5_OWNER_USERNAME account can create MT5 bots")
    result = bot_scheduler.create_bot(
        user_id=current_user['id'],
        strategy_id=request.strategy_id,
        symbol=request.symbol,
        timeframe=request.timeframe,
        lot_size=request.lot_size,
        risk_percent=request.risk_percent,
        stop_loss_pips=request.stop_loss_pips,
        take_profit_pips=request.take_profit_pips,
        min_confidence=request.min_confidence,
        execution_mode=request.execution_mode,
        stop_mode=request.stop_mode,
        atr_mult=request.atr_mult,
        risk_reward=request.risk_reward,
        max_spread_atr=request.max_spread_atr
    )
    
    if 'error' in result:
        raise HTTPException(400, result['error'])
    
    return result


@app.post("/api/v1/bots/{bot_id}/start")
async def start_bot(
    bot_id: int,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Start a bot."""
    if not bot_scheduler.running:
        bot_scheduler.start_scheduler()          # needs the event loop, so not in the thread
    result = await asyncio.to_thread(bot_scheduler.start_bot, bot_id, current_user['id'])
    
    if 'error' in result:
        raise HTTPException(404, result['error'])
    
    return result


@app.post("/api/v1/bots/{bot_id}/stop")
def stop_bot(
    bot_id: int,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Stop a bot."""
    result = bot_scheduler.stop_bot(bot_id, current_user['id'])
    
    if 'error' in result:
        raise HTTPException(404, result['error'])
    
    return result


@app.get("/api/v1/bots")
def get_bots(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get user's bots."""
    bots = bot_scheduler.get_all_bots(current_user['id'])
    return {"bots": bots}

@app.delete("/api/v1/bots/{bot_id}")
def delete_bot(
    bot_id: int,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Delete a bot permanently."""
    result = bot_scheduler.delete_bot(bot_id, current_user['id'])
    
    if 'error' in result:
        if 'not found' in result['error'].lower():
            raise HTTPException(404, result['error'])
        elif 'permission' in result['error'].lower():
            raise HTTPException(403, result['error'])
        else:
            raise HTTPException(400, result['error'])
    
    return result

@app.post("/api/v1/trade/close/{position_id}")
def close_position_endpoint(
    position_id: str,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Close a position manually at current market price."""
    from market_data import get_or_fetch_market_data
    from orders import OrderManager
    
    # Verify ownership
    positions = OrderManager.get_positions(current_user['id'])
    position = next((p for p in positions if p['position_id'] == position_id), None)
    
    if not position:
        raise HTTPException(404, "Position not found or already closed")
    
    # Live MT5 price when available (BUY closes at bid, SELL at ask), else last 1h close
    from market_data import current_price as price_now
    current_price, _, _ = price_now(position['symbol'], position.get('action'))
    if current_price is None:
        raise HTTPException(500, "Could not fetch current price")
    
    success = OrderManager.close_position(
        position_id=position_id,
        exit_price=current_price,
        reason="manual"
    )
    
    if not success:
        raise HTTPException(500, "Failed to close position")
    
    return {
        "position_id": position_id,
        "status": "CLOSED",
        "exit_price": current_price
    }

@app.post("/api/v1/trade/cleanup")
def cleanup_positions(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Close all open positions for the current user."""
    from market_data import get_or_fetch_market_data
    from orders import OrderManager
    
    positions = OrderManager.get_positions(current_user['id'])
    closed_count = 0
    errors = []
    
    for position in positions:
        try:
            from market_data import current_price as price_now
            current_price, _, _ = price_now(position['symbol'], position.get('action'))
            if current_price is None:
                errors.append(f"No price for {position['symbol']}")
                continue
            
            success = OrderManager.close_position(
                position_id=position['position_id'],
                exit_price=current_price,
                reason="cleanup"
            )
            
            if success:
                closed_count += 1
        except Exception as e:
            errors.append(f"{position['symbol']}: {str(e)}")
    
    return {
        "closed": closed_count,
        "total": len(positions),
        "errors": errors if errors else None
    }

# ============================================
# DASHBOARD SUMMARY
# ============================================

@app.get("/api/v1/dashboard")
def get_dashboard(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get all dashboard data in one call."""
    from orders import OrderManager
    from bot_scheduler import bot_scheduler
    from paper_account import PaperAccountManager
    
    try:
        # Paper account: real balance and closed-trade stats
        # (orders.close_position -> PaperAccountManager.update_balance keeps these)
        uid = current_user['id']
        positions, orders, bots, account = together(
            lambda: OrderManager.get_positions(uid), lambda: OrderManager.get_orders(uid),
            lambda: bot_scheduler.get_all_bots(uid), lambda: PaperAccountManager.get_or_create(uid))

        open_pnl = sum(float(p['pnl'] or 0) for p in positions)
        realized_pnl = account['balance'] - account['starting_balance']
        open_positions = len(positions)
        active_bots = len([b for b in bots if b['status'] == 'RUNNING'])

        # Win rate over CLOSED trades only (open positions don't count yet)
        closed_trades = account['total_trades'] or 0
        winning = account['winning_trades'] or 0
        win_rate = (winning / closed_trades * 100) if closed_trades > 0 else 0

        return {
            "portfolio": {
                "total_pnl": realized_pnl + open_pnl,
                "realized_pnl": realized_pnl,
                "open_pnl": open_pnl,
                "open_positions": open_positions,
                "active_bots": active_bots,
                "total_trades": closed_trades,
                "winning_trades": winning,
                "win_rate": win_rate,
                "balance": account['balance'],
                "equity": account['balance'] + open_pnl,
            },
            "positions": positions[:5],  # top 5
            "bots": bots,
            "orders": orders[:5],  # last 5
        }
    
    except Exception as e:
        raise HTTPException(500, str(e))

# ============================================
# MARKET OVERVIEW
# ============================================

@app.get("/api/v1/market-overview")
def get_market_overview(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get live market data + signals for key symbols."""
    from market_data import get_or_fetch_market_data
    from strategies import analyze_symbol
    
    # Your symbols (set OVERVIEW_SYMBOLS in .env to change; BTC only if your broker offers it)
    symbols = [s.strip().upper() for s in
               os.getenv("OVERVIEW_SYMBOLS", "EURUSD,GBPUSD,USDJPY,XAUUSD").split(",") if s.strip()]

    def one(symbol):
        try:
            # Get latest price
            data = get_or_fetch_market_data(symbol, "1h", 100)       # the same candles the signal reads
            
            if not data or len(data) < 2:
                return None
            
            from market_data import live_quote
            latest = data[0]
            quote = live_quote(symbol)
            # live MT5 bid vs the last closed hour; without MT5, last two 1h closes
            if quote:
                current_price = quote["bid"]
                previous_price = float(latest['close'])
                price_time, price_source = quote["timestamp"], "mt5_tick"
            else:
                current_price = float(latest['close'])
                previous_price = float(data[1]['close'])
                price_time, price_source = latest['timestamp'], "last_1h_close"
            
            # Calculate change
            change = current_price - previous_price
            change_pct = (change / previous_price * 100) if previous_price else 0
            
            # Get signal
            signal_data = analyze_symbol(symbol, "1h", 100)
            
            return {
                "symbol": symbol,
                "price": current_price,
                "change": change,
                "change_pct": change_pct,
                "timestamp": price_time,
                "price_source": price_source,
                "signal": {
                    "action": signal_data.get('action', 'HOLD') if signal_data else 'HOLD',
                    "confidence": signal_data.get('confidence', 0.0) if signal_data else 0.0,
                    "reasons": signal_data.get('reasons', []) if signal_data else []
                }
            }
        except Exception as e:
            print(f"❌ Error for {symbol}: {e}")
            return None
    
    return {"markets": [m for m in together(*(lambda s=s: one(s) for s in symbols)) if m]}

# ============================================
# MT5 BRIDGE
# ============================================

@app.get("/api/v1/mt-bridge/status", dependencies=[Depends(get_current_user_from_token)])
def mt_bridge_status():
    """Check MT5 bridge connection status."""
    return {
        "connected": mt_bridge.connected,
        "clients": len(mt_bridge.clients),
        "balance": mt_bridge.latest_balance,
        "equity": mt_bridge.latest_equity,
        "positions": len(mt_bridge.latest_positions),
    }


@app.get("/api/v1/mt-bridge/account", dependencies=[Depends(get_current_user_from_token)])
async def mt_bridge_account():
    """Get live account info from MT5."""
    result = await mt_bridge.get_account_info()
    if not result:
        raise HTTPException(503, "MT5 not connected")
    return result


@app.get("/api/v1/mt-bridge/positions", dependencies=[Depends(get_current_user_from_token)])
async def mt_bridge_positions():
    """Get live positions from MT5."""
    result = await mt_bridge.get_positions()
    if not result:
        raise HTTPException(503, "MT5 not connected")
    return result

# ============================================
# MT5 LIVE TRADING (DEMO ONLY) - official MetaTrader5 package
# ============================================
# Talks to the MT5 terminal open on this PC. Every order passes risk_guard
# (kill switch, DEMO only, lot cap, max positions, daily loss limit, SL).
# Only the user named in MT5_OWNER_USERNAME may use these routes, because
# there is one terminal and it is that person's account.

import os
import mt5_executor
import risk_guard


def require_mt5_owner(current_user: dict = Depends(get_current_user_from_token)):
    owner = os.getenv("MT5_OWNER_USERNAME", "").strip()
    if not owner or current_user.get("username") != owner:
        raise HTTPException(403, "Live MT5 trading is limited to the MT5_OWNER_USERNAME account")
    return current_user


class MT5OrderRequest(BaseModel):
    symbol: str
    action: str
    lot_size: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0, description="Required for every live order")
    take_profit: float = Field(None, gt=0)


@app.get("/api/v1/mt5/status")
def mt5_status(current_user: dict = Depends(require_mt5_owner)):
    """Connection, account (must be DEMO), TradeForge positions and the active limits."""
    limits = risk_guard.RiskLimits.from_env()
    try:
        account = mt5_executor.connect()
        positions = mt5_executor.positions(only_tradeforge=True)
    except RuntimeError as e:
        return {"connected": False, "error": str(e), "limits": limits.__dict__}
    return {"connected": True, "account": account, "positions": positions, "limits": limits.__dict__}


@app.post("/api/v1/mt5/order")
def mt5_order(request: MT5OrderRequest, current_user: dict = Depends(require_mt5_owner)):
    """Send one market order to MT5 after the risk guard approves it."""
    try:
        mt5_executor.connect()
        result = mt5_executor.place_order(request.symbol, request.action, request.lot_size,
                                          request.stop_loss, request.take_profit)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    if not result.get("success"):
        raise HTTPException(400, result.get("reason", "Order refused"))
    return result


@app.get("/api/v1/mt5/symbols")
def mt5_symbols(search: str = "", current_user: dict = Depends(require_mt5_owner)):
    """List the broker's symbol names, e.g. ?search=BTC, to set MT5_SYMBOL_MAP."""
    try:
        return {"symbols": mt5_executor.find_symbols(search)}
    except RuntimeError as e:
        raise HTTPException(503, str(e))


@app.get("/api/v1/chart/trades/{symbol}")
def chart_trades(symbol: str, days: int = Query(90, ge=1, le=730),
                       current_user: dict = Depends(get_current_user_from_token)):
    """Everything the Chart page marks on the candles for one symbol.

    mt5_open / mt5_deals: TradeForge's own MT5 positions and deals (MT5 owner only;
    empty with a note when MT5 can't be read). paper_open / paper_orders: your
    paper trades. Prices and times are as recorded (times in UTC).
    """
    from orders import OrderManager
    symbol = symbol.upper()
    out = {"symbol": symbol, "mt5_open": [], "mt5_deals": [], "paper_open": [], "paper_orders": [],
           "mt5_note": None}
    owner = os.getenv("MT5_OWNER_USERNAME", "").strip()
    if owner and current_user.get("username") == owner:
        try:
            mt5_executor.connect()
            sym = mt5_executor.broker_symbol(symbol)
            out["mt5_open"] = [p for p in mt5_executor.positions(only_tradeforge=True) if p["symbol"] == sym]
            out["mt5_deals"] = mt5_executor.trade_history(symbol, days)
        except Exception as e:  # MT5 closed, not installed, etc.
            out["mt5_note"] = str(e)
    else:
        out["mt5_note"] = "MT5 trades are shown to the MT5 owner account only"
    try:
        out["paper_open"] = [p for p in OrderManager.get_positions(current_user['id'])
                             if p["symbol"] == symbol]
        cutoff = datetime.utcnow() - timedelta(days=days)
        out["paper_orders"] = [
            {"time": o["filled_at"] or o["created_at"], "side": o["action"],
             "price": o["filled_price"] or o["entry_price"], "status": o["status"]}
            for o in OrderManager.get_orders(current_user['id'])
            if o["symbol"] == symbol and (o["filled_at"] or o["created_at"])
            and (o["filled_at"] or o["created_at"]) >= cutoff
        ]
    except Exception as e:
        print(f"⚠️  chart trades (paper) for {symbol}: {e}")
    return out


@app.post("/api/v1/mt5/close-all")
def mt5_close_all(current_user: dict = Depends(require_mt5_owner)):
    """Emergency stop: close every open TradeForge position in MT5 (manual trades untouched)."""
    try:
        mt5_executor.connect()
        return mt5_executor.close_all()
    except RuntimeError as e:
        raise HTTPException(503, str(e))

# ============================================
# PAPER ACCOUNT ENDPOINTS
# ============================================

from paper_account import PaperAccountManager


@app.get("/api/v1/account")
def get_account(
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get the user's paper trading account."""
    try:
        import paper_monitor
        account, positions = together(lambda: PaperAccountManager.get_or_create(current_user['id']),
                                      lambda: OrderManager.get_positions(current_user['id']))
        equity = account['balance'] + sum(float(p.get('pnl') or 0) for p in positions)
        if abs(equity - account['equity']) >= 0.01 or (not positions and account['used_margin']):
            paper_monitor.refresh_equity(current_user['id'])   # equity = balance + open P&L
            account = PaperAccountManager.get_or_create(current_user['id'])
        return account
    except Exception as e:
        raise HTTPException(500, str(e))


@app.post("/api/v1/account/reset")
def reset_account(
    new_balance: float = Query(10000.00, gt=0, le=10_000_000),
    current_user: dict = Depends(get_current_user_from_token)
):
    """Reset the paper account to a starting balance."""
    try:
        result = PaperAccountManager.reset(current_user['id'], new_balance)
        return result
    except Exception as e:
        raise HTTPException(500, str(e))

# ============================================
# NEWS & ECONOMIC CALENDAR
# ============================================

from news_calendar import  MarketNews


@app.get("/api/v1/news")
def get_news(
    category: str = "general",
    limit: int = 10,
    current_user: dict = Depends(get_current_user_from_token)
):
    """Get market news."""
    try:
        if category == "forex":
            news = MarketNews.get_merged_news(limit)
        elif category == "crypto":
            news = MarketNews.get_crypto_news(limit)
        else:
            news = MarketNews.get_general_news(limit)
        
        return {
            "news": news,
            "count": len(news),
            "category": category,
        }
    except Exception as e:
        raise HTTPException(500, str(e))



#============"_MAIN ENTRY BLOCK"=========================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000)
#=========================================================