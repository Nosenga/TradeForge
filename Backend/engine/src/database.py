import psycopg2
from psycopg2 import pool
from psycopg2.extras import execute_values
import os
from contextlib import contextmanager
from dotenv import load_dotenv
import time
import weakref

load_dotenv()

# ============================================
# CONNECTION POOL
# ============================================

# The database is far away (each round trip costs a good part of a second), so connections are kept and reused.
# Without the timeouts a lost network could leave a request waiting for ever.
CONNECT = dict(connect_timeout=10, keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=3)
KEEP_OPEN = 6                      # idle connections that stay open; psycopg2 closes the rest
PING_AFTER = 45                    # seconds of rest after which a connection is tested before use

try:
    connection_pool = pool.ThreadedConnectionPool(      # used from several threads at once
        1,    # min connections
        20,   # max connections (increased from 10)
        os.getenv("DATABASE_URL"),
        **CONNECT
    )
    connection_pool.minconn = KEEP_OPEN                 # open one now, keep more once they are needed
    print("✅ Connection pool created")
except Exception as e:
    print(f"❌ Failed to create connection pool: {e}")
    connection_pool = None


_last_used = weakref.WeakKeyDictionary()


def get_database_connection(max_retries=3):
    """Get a connection from the pool with retry logic."""
    if not connection_pool:
        print("❌ Connection pool is None")
        return None

    failed = 0
    while True:
        try:
            conn = connection_pool.getconn()
        except Exception as e:
            failed += 1
            if failed < max_retries:
                time.sleep(0.5 * failed)
                continue
            print(f"❌ Failed to get connection after {max_retries} attempts: {e}")
            return None

        # Used a moment ago: it is alive. Testing it every time cost two extra round trips per query.
        rested = time.monotonic() - _last_used.get(conn, float("-inf"))
        if not conn.closed and rested < PING_AFTER:
            return conn

        # Test the connection is alive
        try:
            conn.autocommit = True                 # one round trip instead of three
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.close()
            conn.autocommit = False
            return conn
        except Exception as e:
            # Dead: throw it away and take the next one. After the PC slept every kept connection can be dead,
            # so only a brand new one that doesn't work counts as a failure.
            try:
                connection_pool.putconn(conn, close=True)
            except Exception:
                pass
            if rested == float("inf"):
                failed += 1
                if failed >= max_retries:
                    print(f"❌ Connection failed health check after {max_retries} attempts: {e}")
                    return None
                time.sleep(0.5 * failed)


def warm_up(count=3):
    """Open a few connections before the first page asks for them: a new one takes several round trips."""
    if not connection_pool:
        return
    held = [c for c in (get_database_connection(1) for _ in range(count)) if c is not None]
    for conn in held:
        _last_used[conn] = time.monotonic()
        release_connection(conn)


def release_connection(conn):
    """Return connection to pool."""
    if connection_pool and conn:
        try:
            if not conn.closed:
                connection_pool.putconn(conn)
        except Exception:
            pass


@contextmanager
def db_connection(read_only=False):
    """Context manager that guarantees connection release.

    read_only=True is for a single SELECT: without a transaction around it, it is one round trip instead of three."""
    conn = get_database_connection()
    if conn is None:
        raise Exception("❌ Failed to get database connection")
    try:
        if read_only:
            conn.autocommit = True
        yield conn
        _last_used[conn] = time.monotonic()
    except (psycopg2.InterfaceError, psycopg2.OperationalError) as e:

        print(f"❌ Database connection error: {e}")
        try:
            connection_pool.putconn(conn, close=True)
        except Exception:
            pass
        raise
    finally:
        try:
            if not conn.closed:
                if read_only:
                    conn.autocommit = False
                connection_pool.putconn(conn)
        except Exception:
            try:
                connection_pool.putconn(conn, close=True)      # never lose a place in the pool
            except Exception:
                pass


# Newest table and columns of every part of TradeForge. All there = nothing to create.
NEEDED = {"users": "id", "market_data": "volume", "orders": "order_id", "positions": "position_id", "bots": "max_spread_atr", "paper_accounts": "id",
          "desk_settings": "alerted", "desk_journal": "followed_plan"}


def tables_ready():
    """True when every table is there already. One question instead of 25 round trips at every start."""
    try:
        with db_connection(read_only=True) as conn:
            cur = conn.cursor()
            try:
                cur.execute("SELECT table_name, column_name FROM information_schema.columns "
                            "WHERE table_schema = ANY(current_schemas(false)) AND table_name = ANY(%s)", (list(NEEDED),))
                have = set(cur.fetchall())
            finally:
                cur.close()
        return all(pair in have for pair in NEEDED.items())
    except Exception as e:
        print(f"⚠️  Could not check the tables, creating them instead: {e}")
        return False


# ============================================
# MARKET DATA
# ============================================

def create_tables():
    """Create market_data table."""
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS market_data (
                    id SERIAL PRIMARY KEY,
                    symbol VARCHAR(20) NOT NULL,
                    timeframe VARCHAR(10) NOT NULL,
                    open FLOAT NOT NULL,
                    high FLOAT NOT NULL,
                    low FLOAT NOT NULL,
                    close FLOAT NOT NULL,
                    volume FLOAT NOT NULL DEFAULT 0.0,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (symbol, timeframe, timestamp)
                )
            """)
            conn.commit()
            print("✅ Market data table created")
        finally:
            cur.close()


def insert_market_data(symbol, timeframe, df):
    """Insert market data."""
    with db_connection() as conn:
        cur = conn.cursor()
        inserted_count = 0
        try:
            # One round trip for all rows (row-by-row inserts to Supabase took
            # seconds for a few hundred candles and blocked the server).
            rows = [(symbol, timeframe, float(r['open']), float(r['high']), float(r['low']),
                     float(r['close']), float(r['volume']), r['timestamp'])
                    for _, r in df.iterrows()]
            if rows:
                inserted = execute_values(cur, """
                    INSERT INTO market_data (symbol, timeframe, open, high, low, close, volume, timestamp)
                    VALUES %s
                    ON CONFLICT (symbol, timeframe, timestamp) DO NOTHING
                    RETURNING 1
                """, rows, page_size=1000, fetch=True)
                inserted_count = len(inserted)
            conn.commit()
            return inserted_count
        except Exception as e:
            conn.rollback()
            print(f"❌ Error inserting market data: {e}")
            return 0
        finally:
            cur.close()


def get_market_data(symbol, timeframe, limit=100):
    """Get market data from database."""
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                SELECT open, high, low, close, volume, timestamp FROM market_data
                WHERE symbol = %s AND timeframe = %s
                ORDER BY timestamp DESC
                LIMIT %s
            """, (symbol, timeframe, limit))
            rows = cur.fetchall()
            return [{
                'open': float(row[0]),
                'high': float(row[1]),
                'low': float(row[2]),
                'close': float(row[3]),
                'volume': float(row[4]) if row[4] else 0,
                'timestamp': row[5].isoformat()
            } for row in rows]
        except Exception as e:
            print(f"❌ Error retrieving market data: {e}")
            return []
        finally:
            cur.close()


def get_latest_price(symbol):
    """Get latest price."""
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                SELECT close, timestamp FROM market_data
                WHERE symbol = %s
                ORDER BY timestamp DESC
                LIMIT 1
            """, (symbol,))
            row = cur.fetchone()
            if row:
                return {
                    'symbol': symbol,
                    'latest_price': float(row[0]),
                    'timestamp': row[1].isoformat()
                }
            return None
        except Exception as e:
            print(f"❌ Error retrieving latest price: {e}")
            return None
        finally:
            cur.close()


# ============================================
# USERS
# ============================================

def create_users_table():
    """Create users table."""
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    username VARCHAR(50) UNIQUE NOT NULL,
                    email VARCHAR(100) UNIQUE NOT NULL,
                    password_hash VARCHAR(255) NOT NULL,
                    full_name VARCHAR(100),
                    is_active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.commit()
            print("✅ Users table created successfully")
        finally:
            cur.close()


def get_user_by_username(username):
    """Get user by username."""
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                SELECT id, username, email, password_hash, full_name, is_active
                FROM users WHERE username = %s
            """, (username,))
            row = cur.fetchone()
            if row:
                return {
                    'id': row[0],
                    'username': row[1],
                    'email': row[2],
                    'password_hash': row[3],
                    'full_name': row[4],
                    'is_active': row[5]
                }
            return None
        finally:
            cur.close()


def get_user_by_email(email):
    """Get user by email."""
    with db_connection(read_only=True) as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                SELECT id, username, email, password_hash, full_name, is_active
                FROM users WHERE email = %s
            """, (email,))
            row = cur.fetchone()
            if row:
                return {
                    'id': row[0],
                    'username': row[1],
                    'email': row[2],
                    'password_hash': row[3],
                    'full_name': row[4],
                    'is_active': row[5]
                }
            return None
        finally:
            cur.close()


def create_user(username, email, password_hash, full_name=None):
    """Create a new user."""
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                INSERT INTO users (username, email, password_hash, full_name)
                VALUES (%s, %s, %s, %s)
                RETURNING id, username, email, full_name, is_active
            """, (username, email, password_hash, full_name))
            row = cur.fetchone()
            conn.commit()
            return {
                'id': row[0],
                'username': row[1],
                'email': row[2],
                'full_name': row[3],
                'is_active': row[4]
            }
        except Exception as e:
            conn.rollback()
            print(f"❌ Error creating user: {e}")
            return None
        finally:
            cur.close()


# ============================================
# TRADING TABLES
# ============================================

def create_trading_tables():
    """Create orders and positions tables."""
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS orders (
                    order_id VARCHAR(50) PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    symbol VARCHAR(20) NOT NULL,
                    action VARCHAR(10) NOT NULL,
                    lot_size DECIMAL(10,2) NOT NULL,
                    order_type VARCHAR(10) DEFAULT 'MARKET',
                    entry_price DECIMAL(20,8),
                    stop_loss DECIMAL(20,8),
                    take_profit DECIMAL(20,8),
                    status VARCHAR(20) DEFAULT 'PENDING',
                    created_at TIMESTAMP DEFAULT NOW(),
                    filled_at TIMESTAMP,
                    filled_price DECIMAL(20,8)
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS positions (
                    position_id VARCHAR(50) PRIMARY KEY,
                    order_id VARCHAR(50) REFERENCES orders(order_id),
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    symbol VARCHAR(20) NOT NULL,
                    action VARCHAR(10) NOT NULL,
                    lots DECIMAL(10,2) NOT NULL,
                    entry_price DECIMAL(20,8) NOT NULL,
                    stop_loss DECIMAL(20,8),
                    take_profit DECIMAL(20,8),
                    current_price DECIMAL(20,8),
                    pnl DECIMAL(20,2) DEFAULT 0,
                    open_time TIMESTAMP DEFAULT NOW(),
                    close_time TIMESTAMP,
                    status VARCHAR(20) DEFAULT 'OPEN'
                )
            """)
            conn.commit()
            print("✅ Trading tables created successfully")
        finally:
            cur.close()


def create_bots_table():
    """Create bots table."""
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS bots (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
                    strategy_id INTEGER NOT NULL,
                    symbol VARCHAR(20) NOT NULL,
                    timeframe VARCHAR(10) NOT NULL,
                    lot_size DECIMAL(10,2) DEFAULT 0.01,
                    risk_percent DECIMAL(5,2) DEFAULT 1.0,
                    stop_loss_pips INTEGER DEFAULT 50,
                    take_profit_pips INTEGER DEFAULT 100,
                    min_confidence DECIMAL(3,2) DEFAULT 0.6,
                    status VARCHAR(20) DEFAULT 'STOPPED',
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )
            """)
            # PAPER (simulated) or MT5 (demo account). Added later, so it is the last column.
            cur.execute("""
                ALTER TABLE bots
                ADD COLUMN IF NOT EXISTS execution_mode VARCHAR(10) NOT NULL DEFAULT 'PAPER'
            """)
            # Stops: PIPS (fixed) or ATR (atr_mult x ATR14, TP = risk_reward x SL)
            cur.execute("""
                ALTER TABLE bots
                ADD COLUMN IF NOT EXISTS stop_mode VARCHAR(10) NOT NULL DEFAULT 'PIPS',
                ADD COLUMN IF NOT EXISTS atr_mult DECIMAL(4,2) NOT NULL DEFAULT 2.5,
                ADD COLUMN IF NOT EXISTS risk_reward DECIMAL(4,2) NOT NULL DEFAULT 2.0,
                ADD COLUMN IF NOT EXISTS max_spread_atr DECIMAL(4,3)
            """)
            conn.commit()
            print("✅ Bots table created successfully")
        finally:
            cur.close()

def create_paper_accounts_table():
    """Create paper_accounts table if it doesn't exist."""
    with db_connection() as conn:
        cur = conn.cursor()
        try:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS paper_accounts (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE UNIQUE,
                    account_number VARCHAR(50) UNIQUE NOT NULL,
                    starting_balance DECIMAL(20,2) NOT NULL DEFAULT 10000.00,
                    balance DECIMAL(20,2) NOT NULL DEFAULT 10000.00,
                    equity DECIMAL(20,2) NOT NULL DEFAULT 10000.00,
                    used_margin DECIMAL(20,2) DEFAULT 0,
                    free_margin DECIMAL(20,2) DEFAULT 10000.00,
                    total_trades INTEGER DEFAULT 0,
                    winning_trades INTEGER DEFAULT 0,
                    losing_trades INTEGER DEFAULT 0,
                    largest_win DECIMAL(20,2) DEFAULT 0,
                    largest_loss DECIMAL(20,2) DEFAULT 0,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )
            """)
            conn.commit()
            print("✅ Paper accounts table created successfully")
        finally:
            cur.close()


if __name__ == "__main__":
    create_users_table()
    create_tables()
    create_trading_tables()
    create_bots_table()
    print("✅ Database setup complete!!")