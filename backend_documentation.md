# TradeForge Backend Documentation

*Comprehensive documentation of the TradeForge algorithmic trading platform backend.*

*Last generated: 2026-01-XX*

---
## Project Structure

```
Backend/
└── engine/
    └── src/              # All Python source files
        ├── main.py       # FastAPI application entry point
        ├── indicators.py # Technical indicators library
        ├── signals.py    # Signal generation and voting system
        ├── strategies.py # Strategy engine and dispatchers
        ├── market_data.py # Twelve Data API integration with DB caching
        ├── database.py   # PostgreSQL connection pool and table management
        ├── orders.py     # Order management and position handling
        ├── paper_account.py # Paper trading account manager
        ├── auth.py       # JWT authentication and password hashing
        └── bot_scheduler.py # Automated bot trading loop
```

---
## Technology Stack Summary

- **Python 3.14** (as per README badges)
- **FastAPI** for async HTTP framework
- **psycopg2** + connection pool for PostgreSQL
- **Pandas** for data manipulation and indicators
- **Requests** for API calls to Twelve Data
- **python-jose** for JWT encoding/decoding
- **Passlib/bcrypt** for password hashing
- **python-dotenv** for environment variable loading

---
## Environment Variables Required

Create `.env` file in `Backend/engine/src/` with:

```
DATABASE_URL=postgresql://user:password@host:port/dbname
JWT_SECRET_KEY=generate_with_secrets.token_hex(32)
TWELVEDATA_API_KEY=your_twelvedata_free_tier_api_key
```

### Optional:
- `ENVIRONMENT` (development/production)
- Other settings as needed

---
## Known Issues & Bugs Fixed

### Already Fixed (per verify_fixes.py):
1. **Leverage handling** - Fixed margin calculation in paper_account.py
2. **FOR UPDATE locks** - Added row-level locking to prevent race conditions on:
   - `update_balance()` 
   - `update_equity()`
   - `close_position()` in orders.py
3. **update_balance() call at bottom of save_position()** - Removed unreachable code
4. **Connection scoping bug in get_orders()** - Fixed try/except placement
5. **update_position() only touches OPEN positions** - Prevents P/L overwrite
6. **PaperAccountManager.update_balance() now uses FOR UPDATE** - Concurrency safety

### Remaining Issues:
1. **Market data cooldown race condition** - Could allow concurrent fetches
2. **Margin calculation symbol-awareness** - Flat rate regardless of symbol
3. **Bot scheduler daily reset** - Not reset at midnight UTC
4. **Startup task supervision** - asyncio tasks without proper cancellation tracking
5. **Some return values not checked by callers** - Defensive coding opportunity
## Bot Scheduler Patch Summary

*Applied improvements to `bot_scheduler.py` to address critical trading safety issues.*

### Patch Features:

**1. Ownership Validation** (`start_bot`/`stop_bot`):
- Added `user_id` parameter to all bot operations
- Prevents ID-probing attacks - non-existent or wrong-user bots return "not found"
- Ensures users can only manage their own bots

**2. Stopped-Bot Position Protection** (`_check_all_bots`):
- **Critical**: Even stopped bots have open positions monitored for SL/TP
- No new trades for stopped bots, but existing positions still protected
- One position sweep per user per tick for efficiency

**3. Symbol-Aware Margin Calculation** (`_manage_open_positions`):
- Uses `PaperAccountManager.calc_used_margin(lots, entry_price)` instead of flat `lots * 100_000`
- **Fixes ~90x margin overstatement** for typical forex pairs
- Consistent margin formula between order placement and scheduler

**4. Atomic P&L Booking**:
- Checks `close_position()` return value - only counts P&L if close succeeded
- Prevents double-booking if concurrent close occurs
- Logs trade events with P&L and updated daily loss

### Files Impacted:
- `bot_scheduler.py` - Replace `start_bot()`, `stop_bot()`, `_check_all_bots()`, `_manage_open_positions()`

### Before vs After:

| Metric | Before | After Patch |
|--------|--------|-------------|
| Margin accuracy | Flat `lots * 100_000` | Symbol-aware `calc_used_margin()` |
| Stopped-bot SL/TP | No protection | Positions still monitored |
| Ownership check | None | Explicit `user_id` validation |
| P&L booking | Could book twice | Atomic + return-value checked |
| Margin consistency | Different formulas | Same formula everywhere |

*Patch source provided in user's comment - copy methods into `BotScheduler` class in `bot_scheduler.py`.*
#### 3. Unreachable Code (orders.py - save_position)
**Problem**: `PaperAccountManager.update_balance()` was called at the bottom of `save_position()` after the function had already returned, making it dead code that never executed.

**Solution**: Removed the unreachable `update_balance()` call at the bottom of `save_position()`.

**File affected**: `orders.py`

---

#### 4. Leverage/Margin Calculation (paper_account.py)
**Problem**: Initial implementation had incorrect margin calculations that could lead to under-collateralized positions or incorrect free_margin values.

**Solution**: 
- Fixed `calc_used_margin()` formula: `(lots * CONTRACT_SIZE * price) / LEVERAGE`
- Updated `update_equity()` to correctly calculate `free_margin = equity - used_margin`
- Added proper `FOR UPDATE` locking around balance/equity updates

**File affected**: `paper_account.py`
**Constants**: `CONTRACT_SIZE = 100000`, `LEVERAGE = 100`

---

#### 5. Position Management (orders.py - update_position)
**Problem**: `update_position()` could overwrite P/L on already-closed positions, leading to incorrect accounting.

**Solution**: Added filtering to only update positions with status='OPEN', preventing closed trade P/L from being modified.

**File affected**: `orders.py`

### Medium-Priority Issues (Documented but May Need Attention)

#### 6. Market Data Cooldown Race Condition (market_data.py)
**Problem**: The `_try_start_fetch()` cooldown mechanism may not be fully atomic, potentially allowing multiple concurrent API fetches for the same symbol+timeframe if timing overlaps.

**Current behavior**: 
- Uses in-memory cooldown tracking
- May allow 2+ simultaneous fetches before cooldown takes effect

**Risk**: API rate limit exhaustion, inconsistent data between callers

**Suggested fix**: Use Redis or database-level locking for distributed cooldown enforcement

**File affected**: `market_data.py` lines 214-229

---

#### 7. Symbol‑Agnostic Margin Calculation (paper_account.py, bot_scheduler.py)
**Problem**: Margin calculation uses flat rate `MARGIN_PER_STANDARD_LOT = 100_000` regardless of symbol:
- JPY pairs require different pip math (multiplier = 100)
- Crypto has direct price diff (multiplier = 1)  
- Some exotics have varying lot sizes

**Impact**: 
- Over/under-estimation of required margin
- Potential margin calls or missed trading opportunities

**Suggested fix**: Make margin calculation symbol-aware using `get_pnl_multiplier()` logic

**File affected**: `paper_account.py` line 146-148, `bot_scheduler.py` line 526-528

---

#### 8. Daily Loss Reset (bot_scheduler.py)
**Problem**: `daily_reset_date` is set at bot creation time and never reset:
- If bot created at 3 PM UTC, daily loss limit applies from that time
- No midnight UTC reset mechanism
- Counters accumulate indefinitely

**Impact**: 
- Bots may be incorrectly disabled after exceeding daily loss
- Unpredictable trading behavior across day boundaries

**Suggested fix**: 
- Check and reset daily counters at UTC midnight
- Or reset per-trade-day based on entry time

**File affected**: `bot_scheduler.py` lines 43-44, 497-498

---

#### 9. Startup Task Supervision (main.py)
**Problem**: `asyncio.create_task()` is used without proper task tracking:
- Tasks can outlive the FastAPI application
- No graceful cancellation on unexpected crashes
- Hard to monitor task health or collect exceptions

**Risk**: 
- Orphaned processes after deployment
- Unhandled exceptions crashing silent background loops

**Suggested fix**:
```python
# Track tasks in a set
startup_tasks = set()

@app.on_event("startup")
async def startup_event():
    task = asyncio.create_task(bot_scheduler.run_scheduler_loop())
    startup_tasks.add(task)
    task.add_done_callback(startup_tasks.discard)
    # Similarly for mt_bridge

# On shutdown
@app.on_event("shutdown")
async def shutdown_event():
    for task in startup_tasks:
        task.cancel()
    # await mt_bridge.stop()
```

**File affected**: `main.py` lines 41-58

---

#### 10. Indicator Recalculation (signals.py - generate_combined_signal)
**Problem**: `generate_combined_signal()` recalculates ALL indicators (RSI, MACD, BB, SMA) on the full DataFrame every call, even when only the last row's values are needed.

**Impact**: 
- Unnecessary computational overhead
- Slower signal generation under high-frequency scenarios
- Potential inconsistency if DataFrame changes between calls

**Suggested fix**: 
- Cache indicator values or compute only last-row values
- Or optimize indicator functions to accept pre-computed DataFrames

**File affected**: `signals.py` lines 87-126

---

#### 11. SMA Crossover Data Window (sma_crossover_strategy)
**Problem**: Strategy comment mentions "Twelve Data free tier caps at 100 candles" but uses SMA(20/50). If `limit < 50`, strategy cannot compute.

**Impact**: 
- Strategy returns HOLD error when insufficient data
- Users may not understand why signals aren't generating

**Suggested fix**: 
- Ensure `limit >= 50` when fetching data for SMA strategies
- Or add validation: `if limit < 50: adjust limit to 50`

**File affected**: `signals.py` line 401, `strategies.py` line 11

---

#### 12. Close Position Return Value Handling (orders.py - close_position)
**Problem**: `close_position()` returns `False` when position doesn't exist/is already closed/belongs to other user, but some callers may not check the return value, leading to silent failures.

**Impact**: 
- Trades may appear to succeed when they didn't
- P/L may not be credited to account

**Suggested fix**: 
- Ensure all callers check `if result: ... else: ...`
- Or add logging/error-raising for False returns

**File affected**: `orders.py` lines 355-421, all call sites
---
## Detailed Bug Fixes & Issues

### Critical Fixes (Already Applied)

#### 1. FOR UPDATE Locks (orders.py, paper_account.py)
**Problem**: Race conditions when multiple concurrent processes attempt to close positions or update account balances simultaneously. Without row-level locking, P/L could be booked twice or balances could become inconsistent.

**Solution**: 
- Added `SELECT ... FOR UPDATE` in `close_position()` (orders.py line 363) to lock the position row
- Added `SELECT ... FOR UPDATE` in `update_balance()` (paper_account.py line 69) to lock the account row  
- Added `SELECT ... FOR UPDATE` in `update_equity()` (paper_account.py line 108) to lock the account row
- Single `conn.commit()` ensures atomicity of position close + P/L credit

**Files affected**: `orders.py`, `paper_account.py`

---

#### 2. Connection Scoping Bug (orders.py - get_orders)
**Problem**: The `try/except` block was outside the `with db_connection()` context manager, meaning database resources could be improperly released or left in an inconsistent state if an exception occurred.

**Solution**: Moved the `try/except` block inside the `with db_connection()` block, ensuring proper connection cleanup on both success and failure.

**File affected**: `orders.py` line 10

**Before**:
```python
with db_connection() as conn:
    cur = conn.cursor()
try:
    # ... queries ...
except Exception as e:
    # ... handling ...
# conn not properly rolled back on error
```

**After**:
```python
with db_connection() as conn:
    cur = conn.cursor()
    try:
        # ... queries ...
    except Exception as e:
        # ... handling ...
    # conn automatically rolled back/committed in finally
```
---

---
## API Endpoint Summary Table

| Endpoint | Method | Description | Auth Required |
|----------|--------|-------------|--------------|
| `/api/v1/auth/register` | POST | Register new user | No |
| `/api/v1/auth/login` | POST | Login & get JWT token | No |
| `/api/v1/auth/me` | GET | Get current user info | Yes |
| `/api/v1/markets/live` | GET | Live prices & signals | Yes |
| `/api/v1/signals/{symbol}` | GET | Trading signal for symbol | Yes |
| `/api/v1/strategies` | GET | List strategies | Yes |
| `/api/v1/account` | GET | Paper trading account | Yes |
| `/api/v1/order` | POST | Place new order | Yes |
| `/api/v1/bots` | GET | List user's bots | Yes |
| `/api/v1/bots` | POST | Create new bot | Yes |
| `/api/v1/mt-bridge/status` | GET | MT5 bridge status | Yes |
| `/api/v1/mt-bridge/account` | GET | MT5 account info | Yes |

---
## 9. `bot_scheduler.py` - Automated Trading Bot Loop

### Overview
Runs trading bots automatically based on signals every 60 seconds.

### Classes:

#### `TradingBot`
Represents a single bot instance with:
- bot_id, user_id, strategy_id, symbol, timeframe
- lot_size, risk_percent, stop_loss_pips, take_profit_pips
- min_confidence threshold (default 0.6)
- Running state, timing tracking
- Daily loss limit: $300 (3% of $10k starting balance)
- Daily reset date tracking

#### `BotScheduler`
Manages all trading bots.

### Bot Creation: `create_bot(user_id, strategy_id, symbol, ...)`
- Saves bot to database with status "STOPPED"
- Creates in-memory TradingBot instance
- Returns bot dict with id and config

### Scheduler Loop: `run_scheduler_loop()`
- Runs while `self.running = True`
- **Every 60 seconds** (`check_interval = 60`):
  1. Fetches all bots from database
  2. For each bot:
     - Checks daily loss limit (if `daily_loss > max_daily_loss` ($300), skip bot)
     - Fetches market data via `get_or_fetch_market_data()`
     - Calls `analyze_symbol()` with strategy
     - **If signal action != HOLD and confidence >= min_confidence**:
       - Checks margin via `OrderManager`
       - **If margin sufficient**: Places order
       - Records trade in bot_logs
     - **Position management**: Iterates open positions
       - Checks SL/TP every 60 seconds
       - Closes position if SL or TP hit
       - Updates bot daily P&L tracking
     - **Update equity**: Once per bot tick (after all positions processed)
       - Calls `PaperAccountManager.update_equity(bot.user_id, open_pnl, used_margin)`
       - Uses `MARGIN_PER_STANDARD_LOT = 100_000` (flat rate per 0.01 lot)

### Daily Loss Protection:
- `max_daily_loss = 300.0` ($300 = 3% of $10k)
- `daily_reset_date` set at bot creation
- **Issue**: Daily counters not reset at midnight UTC
- Bot skips if daily loss exceeded

### Position Close Logic:
- For each open position:
  - Gets current price
  - Checks if SL hit: `(entry - current) * pips_conversion for SELL, (current - entry) * pips_conversion for BUY`
  - Checks if TP hit similarly
  - Closes position if condition met
  - Updates bot's daily_loss tracking

### Event Logging: `log_bot_event(bot_id, user_id, log_type, message, ...)`
- Writes to `bot_logs` table
- Includes JSON details (trade_pnl, daily_loss, etc.)

---
## 8. `auth.py` - Authentication & Authorization

### Overview
JWT-based authentication with password hashing fallback (bcrypt → sha256_crypt).

### JWT Configuration:
- `SECRET_KEY`: From environment variable (required)
- `ALGORITHM = "HS256"`
- `ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24` (24 hours)

### Password Functions:

#### Try bcrypt first:
- `verify_password(plain, hashed)` → bcrypt.checkpw
- `get_password_hash(password)` → bcrypt.hashpw

#### Fallback to sha256_crypt (passlib):
- `verify_password(plain, hashed)` → pwd_context.verify
- `get_password_hash(password)` → pwd_context.hash

### JWT Functions:

#### `create_access_token(data, expires_delta=None)`
- Encodes payload with expiration
- Default: 24 hours from UTC now

#### `decode_token(token)`
- Decodes JWT, returns payload or None on JWTError

#### `get_current_user(token)`
- Decodes token, extracts username ("sub" claim)
- Looks up user in database
- Returns user dict or None

#### `get_current_user_from_token(credentials: HTTPAuthorizationCredentials)`
- **FastAPI dependency** for protected routes
- Extracts token from Bearer header
- Validates user is active (checks `is_active` flag)
- Raises 401 if invalid, 403 if inactive

### Test Block:
- Demonstrates password hashing and verification
- Shows JWT creation, decoding
- Prints bcrypt availability status

---
## 7. `paper_account.py` - Paper Trading Account Manager

### Overview
Manages paper trading accounts with proper concurrency handling and margin calculation.

### Constants:
- `CONTRACT_SIZE = 100000`
- `LEVERAGE = 100` (Match HFM demo leverage)

### Core Class: `PaperAccountManager`

#### `get_or_create(user_id)`
- Gets existing account or creates new one
- Uses `db_connection()` context manager
- Generates account number: `PAPER-{uuid.uuid4().hex[:8].upper()}`
- Returns dict with all account fields

#### `_row_to_dict(row)`
- Converts DB row to dict with proper type conversion
- Handles None values, converts timestamps to ISO format

#### `update_balance(user_id, pnl)`
- **FIXED**: Now uses `FOR UPDATE` lock
- Reads balance with `FOR UPDATE` to prevent race conditions
- Adds P/L to balance, increments total_trades
- Updates winning/losing trade counts
- Updates largest_win/largest_loss
- **Single commit** at end

#### `update_equity(user_id, open_pnl, used_margin=0)`
- **FIXED**: `FOR UPDATE` + correct equity calculation
- Equity = balance + open_pnl
- free_margin = equity - used_margin
- Updates equity, used_margin, free_margin in single update

#### `reset(user_id, new_balance=10000.00)`
- Resets account to starting balance
- Resets: starting_balance, balance, equity, used_margin, free_margin
- Resets trade counters: total_trades, winning/losing, largest_win/loss

#### `calc_used_margin(lots, price)`
- Formula: `(lots * CONTRACT_SIZE * price) / LEVERAGE`
- Example: 0.01 lot EURUSD at 1.16529 = `(0.01 * 100000 * 1.16529) / 100 = 1.16529`

---
## 6. `orders.py` - Order Management

### Overview
Complete order management with position tracking, SL/TP management, and P&L calculation.

### Constants:
- `CONTRACT_SIZE = 100000` (standard lot size)
- `LEVERAGE = 100` (1:100 leverage matching HFM demo)

### P&L Calculation:

#### `get_pnl_multiplier(symbol)`
- JPY pairs → 100.0 (different pip math)
- Crypto (BTC/ETH) → 1.0 (direct price diff)
- Forex → 100000.0

#### `calc_pnl(action, entry, current, lots, symbol)`
- BUY: `(current - entry) * lots * multiplier`
- SELL: `(entry - current) * lots * multiplier`

### Classes:

#### `Order` (dataclass)
- order_id, user_id, symbol, action, lot_size, order_type
- entry_price, stop_loss, take_profit, status, timestamps

#### `Position` (dataclass)
- position_id, order_id, user_id, symbol, action, lots
- entry_price, stop_loss, take_profit, current_price, pnl, timestamps, status

### Validation: `_validate_levels(action, price, stop_loss, take_profit)`
- Ensures SL/TP are on correct side of entry price
- BUY: SL < price, TP > price
- SELL: SL > price, TP < price
- Returns error message or None

### OrderManager Class:

#### `__init__(user_id)`
- Initializes with user_id
- Gets paper account, caches balance

#### `place_order(symbol, action, lot_size, price, sl, tp)`
- Validates margin requirements
- Checks SL/TP levels are correct
- Creates order and position in DB
- Returns order dict on success

#### `close_position(position_id, exit_price, reason="manual", user_id=None)`
- **Key fix**: Single transaction that:
  1. Locks position row with `FOR UPDATE`
  2. Updates status to 'CLOSED', sets close_time, current_price, pnl
  3. Reads paper account with `FOR UPDATE`
  4. Credits P/L to balance, updates trade stats (winning/losing counts)
  5. Single `conn.commit()` at end
- Returns True if position was closed, False if missing/already closed/belongs to other user

#### `get_orders(user_id)`
- **Bug fix**: try/except scoping - was outside `with` block, now inside

#### `update_position(position_id, **kwargs)`
- Only touches OPEN positions
- Prevents closed trade P/L from being overwritten

#### `get_positions(user_id)`
- Returns list of user's positions (open and closed)

### Margin Checking:
- Before order placement, reads fresh account balance (not cached init value)
- Calculates needed margin vs used margin
- Rejects order if insufficient margin

---
## 5. `database.py` - PostgreSQL Operations

### Overview
Database connection management with connection pooling and table creation.

### Connection Pool:
- `ThreadedConnectionPool(1, 20, _database_url)`
- 1 minimum, 20 maximum connections
- Database URL required from environment variable

### Core Functions:

#### `get_database_connection(max_retries=3)`
- Borrows connection from pool with retry logic
- Executes `SELECT 1` health check
- Rolls back health-check transaction
- Returns connection or raises RuntimeError

#### `release_connection(conn)`
- Returns connection to pool
- Handles broken connections (closes if closed)

#### `db_connection()` context manager
- Explicit transaction scope
- Always releases connection in `finally` block
- **Does NOT auto-commit** - caller must commit

#### Table Creation Functions:

##### `create_users_table()`
- Creates `users` table with: id, username, email, password_hash, is_active, etc.

##### `create_tables()` 
- Creates `market_data` table with UNIQUE constraint on (symbol, timeframe, timestamp)

##### `create_trading_tables()`
- Creates `positions`, `orders`, `bot_logs` tables
- Positions table tracks open/closed trades with P&L

##### `create_bots_table()`
- Creates `bots` table linking bots to users and strategies

##### `create_paper_accounts_table()`
- Creates `paper_accounts` table per user
- Columns: balance, equity, used_margin, free_margin, trade stats

#### `insert_market_data(symbol, timeframe, df)`
- Inserts OHLCV data row by row
- Uses `ON CONFLICT DO NOTHING` (via unique constraint)
- Commits transaction

#### User lookup functions:
- `get_user_by_username(username)`
- `get_user_by_email(email)`

#### `create_users_table()` - Creates users table if not exists

---
## 4. `market_data.py` - Market Data Fetching & Caching

### Overview
Integrates with Twelve Data API with intelligent DB caching and cooldown logic.

### Key Constants:
- `TWELVEDATA_INTERVAL_MAP`: Maps intervals ("1h", "4h", "1d") to API format
- `COOLDOWN_SECONDS`: Per-symbol+timeframe cooldown to prevent fetch storms

### Core Functions:

#### `format_symbol_for_api(symbol)`
- Converts symbol formats for Twelve Data API
- EURUSD → EUR/USD, BTCUSD → BTC/USD
- Handles crypto pairs and forex pairs

#### `fetch_ohlcv(symbol, interval="1h", outputsize=100)`
- Fetches OHLCV data from Twelve Data API
- Returns pandas DataFrame with columns: timestamp, open, high, low, close, volume
- Handles error cases: timeout, HTTP errors, missing columns

#### `save_market_data(symbol, timeframe, df)`
- Saves DataFrame to database using `insert_market_data`
- Uses `ON CONFLICT DO NOTHING` for idempotent inserts
- **Important**: Historical data must persist across fetches for backtesting

#### `is_data_fresh(db_data, timeframe)`
- Checks if DB data age is within acceptable threshold
- Based on `MAX_DATA_AGE_SECONDS` configurable parameter
- Daily data: 24h freshness, hourly: shorter thresholds

#### `get_or_fetch_market_data(symbol, timeframe="1h", limit=100)`
**Main entry point** with 3-step logic:

1. **Check DB first**: Fetch from database if data exists and is fresh
2. **Cooldown check**: If DB data insufficient, check per-symbol+timeframe cooldown
   - If cooldown active, return cached DB data (possibly stale)
   - If cooldown not active, start API fetch
3. **API fetch**: Call Twelve Data API, save to DB, return data

**Cooldown mechanism:**
- Key format: `_cooldown_key(symbol, timeframe)`
- `_try_start_fetch(key)`: Atomically claims cooldown slot
- If fetch fails (rate limit, network error): Cooldown still reserved to prevent retry storm
- Returns cached data if available, empty list otherwise

**Limit adjustments:**
- Daily timeframe: auto-adjusts limit from user-requested to max 90 candles

---
## 3. `signals.py` - Signal Generation

### Overview
Combines multiple indicators to generate BUY/SELL/HOLD signals using a **weighted voting system**.

### Individual Indicator Signals:

#### `get_rsi_signal(rsi_value, oversold=30, overbought=70)`
- RSI < 30 → BUY (confidence 0.8)
- RSI > 70 → SELL (confidence 0.8)
- 30-70 → HOLD (confidence 0.0)

#### `get_macd_signal(macd_line, signal_line)`
- MACD > signal → BUY (confidence 0.7)
- MACD < signal → SELL (confidence 0.7)
- Equal → HOLD (confidence 0.0)

#### `get_bb_signal(price, upper_band, lower_band)`
- Price < lower → BUY (confidence 0.6)
- Price > upper → SELL (confidence 0.6)
- Within bands → HOLD (confidence 0.0)

#### `get_sma_signal(price, sma)`
- Price > SMA → BUY (confidence 0.5)
- Price < SMA → SELL (confidence 0.5)
- Equal → HOLD (confidence 0.0)

### Combined Signal: `generate_combined_signal(df)`
**Weighted voting system:**
- RSI: 35% weight (strong momentum)
- MACD: 30% weight (trend confirmation)
- Bollinger Bands: 20% weight (mean reversion)
- SMA: 15% weight (trend direction)

**Returns dict with:**
- `action`: "BUY", "SELL", or "HOLD"
- `confidence`: Float 0.0-1.0
- `reasons`: List of strings explaining voting rationale
- Individual signal results from each indicator

### Strategy Functions:

#### `rsi_strategy(df)`
- RSI Oversold/Overbought strategy
- RSI < 30 → BUY, RSI > 70 → SELL
- Returns `{"action": "BUY"/"SELL", "confidence": float}`

#### `macd_strategy(df)`
- MACD Crossover strategy
- Returns action based on MACD line vs signal line

#### `bollinger_strategy(df)`
- Bollinger Bands Breakout strategy
- Price < lower band → BUY
- Price > upper band → SELL
- Price within bands → HOLD

#### `sma_crossover_strategy(df)`
- SMA(20) vs SMA(50) crossover strategy
- **Note**: Free tier Twelve Data caps at 100 candles, so uses SMA(20/50)
- BUY: SMA(20) crosses ABOVE SMA(50)
- SELL: SMA(20) crosses BELOW SMA(50)
- HOLD: No crossing

### Strategy Dispatcher: `run_strategy(strategy_id, df)`
- Maps strategy_id (1-4) to strategy function via `STRATEGY_MAP`
- Returns strategy result dict with action, confidence, reasons, strategy name

---
## 2. `indicators.py` - Technical Indicators Library

### Overview
Contains 6 technical indicators used for market analysis and signal generation. All functions use pandas for efficient computation.

### Functions:

#### `calculate_sma(data, window=20)`
- Simple Moving Average
- Uses `data.rolling(window=window).mean()`

#### `calculate_ema(data, window=20)`
- Exponential Moving Average
- Uses `data.ewm(span=window, adjust=False).mean()`

#### `calculate_rsi(data, window=14)`
- Relative Strength Index (0-100 scale)
- **Formula**: 
  - `delta = data.diff()`
  - `gain = (delta.where(delta > 0, 0)).rolling(window=window).mean()`
  - `loss = (-delta.where(delta < 0, 0)).rolling(window=window).mean()`
  - `rs = gain / loss.replace(0, pd.NA)`
  - `rsi = 100 - (100 / (1 + rs))`
  - `rsi = rsi.where(loss != 0, 100.0)`

#### `calculate_macd(data, fast=12, slow=26, signal=9)`
- Moving Average Convergence Divergence
- Returns: `(macd_line, signal_line, histogram)`
- Uses exponential moving averages

#### `calculate_bollinger_bands(data, window=20, num_std=2)`
- Returns: `(upper_band, middle_band, lower_band)`
- Middle = SMA, Upper/Lower = Middle ± (std × standard deviation)

#### `calculate_atr(high, low, close, window=14)`
- Average True Range (volatility measure)
- True Range = max(high-low, |high - prev_close|, |low - prev_close|)
- ATR = rolling mean of True Range

### Test Block
Included at bottom for manual testing with sample price data.

---
## 1. `main.py` - FastAPI Application

### Overview
The main entry point for the TradeForge backend. Initializes the FastAPI app, creates database tables, and starts background tasks.

### Key Features:
- **CORS configuration** for frontend communication (localhost:5173, 127.0.0.1:5173, 192.168.1.109:5173)
- **Startup event**: Creates all database tables and starts `bot_scheduler` + `mt_bridge` as async tasks
- **Shutdown event**: Gracefully stops bot scheduler and MT5 bridge

### Authentication Dependencies:
- `get_current_user_from_token` - Dependency for protected routes
- Validates JWT tokens, checks user active status

### Endpoints Organized by Category:

#### Auth Endpoints:
- `POST /api/v1/auth/register` - Register new user
- `POST /api/v1/auth/login` - Login (generate JWT token)
- `GET /api/v1/auth/me` - Get current user info

#### Market Data Endpoints:
- `GET /api/v1/markets/live` - Get live prices and signals for all symbols
- `GET /api/v1/market-data/{symbol}` - Get market data for specific symbol

#### Signal Endpoints:
- `GET /api/v1/signals/{symbol}` - Get trading signal for symbol
- `GET /api/v1/strategies/{symbol}` - Get strategy signal for symbol

#### Strategy Endpoints:
- `GET /api/v1/strategies` - List all available strategies
- `GET /api/v1/strategies/{symbol}/{timeframe}` - Get strategy analysis

#### Order Endpoints:
- `GET /api/v1/account` - Get user's paper trading account
- `POST /api/v1/account/reset` - Reset paper account balance
- `POST /api/v1/order` - Place a new order
- `POST /api/v1/position/close` - Close a position

#### Bot Scheduler Endpoints:
- `POST /api/v1/bots` - Create a new trading bot
- `GET /api/v1/bots` - List user's bots
- `POST /api/v1/bots/{bot_id}/start` - Start a bot
- `POST /api/v1/bots/{bot_id}/stop` - Stop a bot

#### MT5 Bridge Endpoints:
- `GET /api/v1/mt-bridge/status` - Check MT5 bridge connection status
- `GET /api/v1/mt-bridge/account` - Get live account info from MT5
- `GET /api/v1/mt-bridge/positions` - Get live positions from MT5

### Startup Tasks:
1. Create database tables (users, market_data, positions, orders, bots, paper_accounts, bot_logs)
2. Start bot scheduler loop (runs every 60 seconds)
3. Start MT5 bridge connection task

### Shutdown Tasks:
1. Set `bot_scheduler.running = False`
2. Await `mt_bridge.stop()`

---