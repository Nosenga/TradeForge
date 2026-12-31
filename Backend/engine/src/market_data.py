import os
import time
import threading
import requests
import pandas as pd
from dotenv import load_dotenv
from database import get_market_data, insert_market_data
from fastapi import HTTPException

TWELVEDATA_INTERVAL_MAP = {
    "1h" : "1h",
    "4h" : "4h",
    "1d" : "1day",
    "1w" : "1week",
    "15m": "15min",
    "5m": "5min",
}

load_dotenv()

def format_symbol_for_api(symbol):
    """
    Convert symbol to Twelve Data format.
    
    Examples:
    EURUSD → EUR/USD
    BTCUSD → BTC/USD
    ETHUSD → ETH/USD
    AAPL → AAPL (stocks stay the same)
    """
    if '/' in symbol:
        return symbol
    
    crypto_pairs = ['BTC', 'ETH', 'XRP', 'LTC', 'ADA', 'DOT', 'LINK', 'BNB', 'SOL', 'DOGE']
    if symbol[:3] in crypto_pairs and symbol[3:] == 'USD':
        return f"{symbol[:3]}/{symbol[3:]}"
    
    if symbol.upper() == 'XAUUSD':
        return 'XAU/USD'

    forex_pairs = ['EUR', 'GBP', 'USD', 'AUD', 'NZD', 'JPY', 'CHF', 'CAD']
    if len(symbol) == 6 and symbol[:3] in forex_pairs:
        return f"{symbol[:3]}/{symbol[3:]}"
    
    return symbol

API_KEY = os.getenv("TWELVE_DATA_API_KEY")
BASE_URL = "https://api.twelvedata.com"


# ---------------------------------------------------------------------------
# Global Twelve Data budget (free tier: 8 credits per minute, 800 per day).
#
# The per-symbol cooldown further down stops repeat calls for ONE
# symbol+timeframe, but with several symbols/timeframes active their sum can
# still pass 8/min. This limiter counts EVERY real API call, from every caller,
# in one place. It never waits (that would freeze the server): when the budget
# is used up it raises, and callers fall back to cached data.
# ---------------------------------------------------------------------------

class RateLimitExceeded(Exception):
    """Raised instead of calling Twelve Data when the free budget is used up."""


class GlobalRateLimiter:
    def __init__(self, per_minute: int, per_day: int):
        self.per_minute = per_minute
        self.per_day = per_day
        self._calls = []          # timestamps of calls in the last 60 s
        self._day = None          # UTC date the daily count belongs to
        self._day_count = 0
        self._lock = threading.Lock()

    def try_acquire(self, now: float = None) -> bool:
        """Reserve one call. False if it would break the minute or day limit."""
        now = time.time() if now is None else now
        today = time.strftime("%Y-%m-%d", time.gmtime(now))
        with self._lock:
            if today != self._day:
                self._day, self._day_count = today, 0
            self._calls = [t for t in self._calls if now - t < 60]
            if len(self._calls) >= self.per_minute or self._day_count >= self.per_day:
                return False
            self._calls.append(now)
            self._day_count += 1
            return True

    def seconds_until_free(self, now: float = None) -> float:
        now = time.time() if now is None else now
        with self._lock:
            today = time.strftime("%Y-%m-%d", time.gmtime(now))
            if today == self._day and self._day_count >= self.per_day:
                return 86400 - (now % 86400)          # until UTC midnight
            recent = [t for t in self._calls if now - t < 60]
            if len(recent) < self.per_minute:
                return 0.0
            if not recent:                             # per_minute <= 0
                return 60.0
            return max(0.0, 60 - (now - min(recent)))


# A sliding 60 s window of 8 can never put more than 8 calls in one calendar minute.
twelve_data_limiter = GlobalRateLimiter(
    per_minute=int(os.getenv("TWELVE_DATA_MAX_PER_MINUTE", "8")),
    per_day=int(os.getenv("TWELVE_DATA_MAX_PER_DAY", "800")),
)

def data_provider() -> str:
    """'twelvedata' (default) or 'mt5', from MARKET_DATA_PROVIDER in .env."""
    return os.getenv("MARKET_DATA_PROVIDER", "twelvedata").strip().lower()


def fetch_ohlcv(symbol, interval="1h", outputsize=100):
    """Candles, newest first, naive-UTC timestamps, from the configured provider."""
    if data_provider() == "mt5":
        import mt5_data  # free: reads the MT5 terminal open on this PC
        return mt5_data.fetch_ohlcv(symbol, interval, outputsize)
    return fetch_twelvedata(symbol, interval, outputsize)


def live_quote(symbol):
    """Live bid/ask from MT5 when MARKET_DATA_PROVIDER=mt5, else None."""
    if data_provider() != "mt5":
        return None
    try:
        import mt5_data
        return mt5_data.live_quote(symbol)
    except Exception as e:
        print(f"⚠️  No live MT5 quote for {symbol}: {e}")
        return None


def current_price(symbol, closing_side=None):
    """Best available price now: (price, timestamp, source).

    With MT5 this is the live tick: closing a BUY sells at the bid, closing a
    SELL buys back at the ask, no side = bid (what MT5 charts show). Without
    MT5 (or when it can't be read) it falls back to the last closed 1h candle,
    which can be up to an hour old. Returns (None, None, None) if neither works.
    """
    q = live_quote(symbol)
    if q:
        price = q["ask"] if (closing_side or "").upper() == "SELL" else q["bid"]
        return price, q["timestamp"], "mt5_tick"
    data = get_or_fetch_market_data(symbol, "1h", 1)
    if data:
        return float(data[0]["close"]), data[0]["timestamp"], "last_1h_close"
    return None, None, None


def fetch_twelvedata(symbol, interval="1h", outputsize=100):
    """Fetch OHLCV data from Twelve Data API."""
    if not twelve_data_limiter.try_acquire():
        wait = twelve_data_limiter.seconds_until_free()
        raise RateLimitExceeded(
            f"Twelve Data free budget used up; try again in {wait:.0f}s "
            f"(limit {twelve_data_limiter.per_minute}/min, {twelve_data_limiter.per_day}/day)"
        )

    td_interval = TWELVEDATA_INTERVAL_MAP.get(interval, interval)
    formatted_symbol = format_symbol_for_api(symbol)
    
    url = f"{BASE_URL}/time_series"
    params = {
        "symbol": formatted_symbol,
        "interval": td_interval,
        "outputsize": outputsize,
        "timezone": "UTC",
        "apikey": API_KEY,
    }
    
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
        
        if data.get('status') == 'error':
            raise Exception(data.get('message', 'API Error'))
        
        df = pd.DataFrame(data['values'])
        
        required_columns = {'datetime', 'open', 'high', 'low', 'close'}
        for col in required_columns:
            if col not in df.columns:
                raise Exception(f"Missing required column: {col}")
        
        if 'volume' not in df.columns:
            df['volume'] = 0.0
        
        df.rename(columns={'datetime': 'timestamp'}, inplace=True)
        
        df['timestamp'] = pd.to_datetime(df['timestamp'], utc=True).dt.tz_localize(None)
        df['open'] = df['open'].astype(float)
        df['high'] = df['high'].astype(float)
        df['low'] = df['low'].astype(float)
        df['close'] = df['close'].astype(float)
        df['volume'] = df['volume'].astype(float)
        
        return df
        
    except requests.exceptions.Timeout:
        raise Exception("API request timed out")
    except requests.exceptions.HTTPError as e:
        raise Exception(f"API HTTP error: {e}")
    except requests.exceptions.RequestException as e:
        raise Exception(f"API request failed: {e}")
    except Exception as e:
        raise Exception(f"Error processing data: {e}")

def save_market_data(symbol, timeframe, df):
    """Save DataFrame to database.
    
    Relies on insert_market_data's ON CONFLICT DO NOTHING to handle
    overlapping candles safely. No deletion -- historical data must
    persist across fetches for backtesting.
    """
    if df is None or len(df) == 0:
        print(f"⚠️  No data to save for {symbol} ({timeframe})")
        return
    
    inserted = insert_market_data(symbol, timeframe, df)
    print(f"✅ Inserted {inserted} rows for {symbol} ({timeframe})")

TIMEFRAME_SECONDS = {
    "1h": 3600,
    "4h": 4 * 3600,
    "1d": 24 * 3600,
    "1w": 7 * 24 * 3600,
    "15m": 900,
    "5m": 300,
}

DEFAULT_CANDLE_LIMITS = {
    "15m": 500,
    "5m": 500,
    "1h": 200,
    "4h": 200,
    "1d": 90,
    "1w": 200,
}

# ---------------------------------------------------------------------------
# Per-symbol+timeframe fetch cooldown.
#
# analyze_symbol() (in strategies.py) now routes through
# get_or_fetch_market_data() instead of reading the DB directly, so that
# trading SIGNALS get the same freshness guarantee that order placement and
# position management already had. But that means every bot's signal check
# (once per 60s scheduler tick, per bot) can now trigger a real API call --
# and with multiple bots watching the same symbol/timeframe, or a bot
# ticking faster than a bar closes, that adds up fast against Twelve Data's
# free-tier limit of 8 requests/minute.
#
# This cooldown makes sure we never call the API for the same
# "symbol:timeframe" key more than once every COOLDOWN_SECONDS, regardless
# of how many callers ask for it in that window. It's in-memory (a plain
# dict), which is fine here: worst case on a process restart is one extra
# "cold" fetch per symbol/timeframe, not a correctness problem.
# ---------------------------------------------------------------------------

COOLDOWN_SECONDS = 30  # allows up to 2 fetches/min per symbol+timeframe,
                       # comfortably under the free tier's 8 req/min cap
                       # even with several symbols/timeframes in play.

_last_fetch_times: dict[str, float] = {}
_fetch_lock = threading.Lock()


def _cooldown_key(symbol: str, timeframe: str) -> str:
    return f"{symbol}:{timeframe}"


def _seconds_since_last_fetch(key: str) -> float:
    """Read-only check, does not mark a fetch. Used for logging/testing."""
    last = _last_fetch_times.get(key)
    if last is None:
        return float("inf")
    return time.time() - last


def _try_start_fetch(key: str) -> bool:
    """Atomically check-and-mark: returns True (and reserves the slot) if
    we're allowed to fetch now, False if we're still in cooldown.

    The check and the timestamp update happen under the same lock so two
    near-simultaneous callers (e.g. two bots on the same symbol ticking at
    the same moment) can't both slip through before either one records
    that a fetch has started.
    """
    with _fetch_lock:
        now = time.time()
        last = _last_fetch_times.get(key, 0.0)
        if now - last < COOLDOWN_SECONDS:
            return False
        _last_fetch_times[key] = now
        return True


def _utc_now():
    return pd.Timestamp.now(tz="UTC").tz_localize(None)


def _as_utc_naive(ts):
    ts = pd.Timestamp(ts)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC")
        return ts.tz_localize(None)
    return ts


def _is_data_fresh(db_data, timeframe, now=None):
    """Return True when the newest row is a valid, non-future UTC candle.

    The database query orders rows newest-first, so latest_ts is always the
    row at index 0. A bar is stale when it is older than the expected open of
    the most recent closed candle or when it is set in the future by more than
    one minute. This rejects stale cache entries without preventing a fresh
    candle from being used before the next bar is due.
    """
    if not db_data:
        return False

    latest_ts = _as_utc_naive(db_data[0]['timestamp'])
    if now is None:
        now = _utc_now()
    else:
        now = _as_utc_naive(now)

    bar_seconds = TIMEFRAME_SECONDS.get(timeframe, 3600)
    if timeframe == "1w":
        monday = now - pd.Timedelta(days=now.weekday())
        monday = monday.replace(hour=0, minute=0, second=0, microsecond=0)
        expected_open = monday - pd.Timedelta(weeks=1)
    elif timeframe == "1d":
        expected_open = now.floor("D") - pd.Timedelta(days=1)
    else:
        freq = {
            "15m": "15min",
            "5m": "5min",
            "1h": "1h",
            "4h": "4h",
        }.get(timeframe, "1h")
        expected_open = now.floor(freq) - pd.Timedelta(seconds=bar_seconds)

    if latest_ts < expected_open:
        return False
    if latest_ts > now + pd.Timedelta(minutes=1):
        return False
    return True


def _filter_closed_candles(rows, timeframe, now=None):
    """Keep only candles whose close time is already behind the current UTC time."""
    if not rows:
        return []
    if now is None:
        now = _utc_now()
    else:
        now = _as_utc_naive(now)

    bar_seconds = TIMEFRAME_SECONDS.get(timeframe, 3600)
    closed = []
    for row in rows:
        ts = _as_utc_naive(row['timestamp'])
        if ts + pd.Timedelta(seconds=bar_seconds) <= now:
            closed.append(row)
    return closed


# Longest normal break between two candles (weekends, holidays). A bigger
# hole means the cache is missing candles and must be backfilled.
MAX_NORMAL_GAP = {
    "15m": pd.Timedelta(days=4),
    "5m": pd.Timedelta(days=4),
    "1h": pd.Timedelta(days=4),
    "4h": pd.Timedelta(days=4),
    "1d": pd.Timedelta(days=6),
    "1w": pd.Timedelta(days=21),
}
MAX_BACKFILL = 5000


def _has_gap(rows, timeframe):
    """True if consecutive cached candles (newest first) are further apart than a weekend."""
    limit_gap = MAX_NORMAL_GAP.get(timeframe, pd.Timedelta(days=4))
    stamps = [_as_utc_naive(r['timestamp']) for r in rows]
    return any(a - b > limit_gap for a, b in zip(stamps, stamps[1:]))


def _backfill_size(rows, timeframe, requested, now=None):
    """How many candles to fetch so the whole requested window is covered.

    Fetching only `requested` candles after a long pause leaves a hole between
    the new candles and the old cache, so ask for enough bars to reach back to
    the oldest cached candle in the window (calendar bars, so a bit generous).
    Only used for MT5, where history is free.
    """
    if data_provider() != "mt5":
        return requested            # keep Twelve Data requests exactly as before
    size = max(requested, DEFAULT_CANDLE_LIMITS.get(timeframe, 100))
    if rows:
        now = _utc_now() if now is None else _as_utc_naive(now)
        oldest = _as_utc_naive(rows[-1]['timestamp'])
        bar = TIMEFRAME_SECONDS.get(timeframe, 3600)
        size = max(size, int((now - oldest).total_seconds() // bar) + 5)
    return min(size, MAX_BACKFILL)


_known_candles: dict = {}                 # (symbol, timeframe, limit) -> (good until, rows)


def _remember_candles(symbol, timeframe, limit, rows):
    """Keep a complete, fresh answer until the next candle closes."""
    bar = TIMEFRAME_SECONDS.get(timeframe, 3600)
    if bar <= 4 * 3600:                    # daily and weekly candles don't close on round UTC times everywhere
        _known_candles[(symbol, timeframe, limit)] = (time.time() // bar + 1) * bar, [dict(r) for r in rows]


def get_or_fetch_market_data(symbol, timeframe="1h", limit=None):
    """Get from DB or fetch from API if not enough data, or if what we
    have is stale -- subject to a per-symbol+timeframe cooldown so repeated
    callers (multiple bots, multiple ticks) can't each trigger their own
    API call within the same short window.
    """

    # Use default limit lookup when caller does not pass an explicit limit.
    # Callers that pass an explicit limit keep their own value.
    if limit is None:
        limit = DEFAULT_CANDLE_LIMITS.get(timeframe, 100)

    if timeframe == "1d":
        api_limit = min(limit, 90)
        print(f"📊 Daily timeframe: adjusting limit from {limit} to {api_limit}")
    else:
        api_limit = limit

    key = _cooldown_key(symbol, timeframe)

    # Closed candles don't change, so until the next one closes the last answer is still right.
    known = _known_candles.get((symbol, timeframe, limit))
    if known and time.time() < known[0]:
        return [dict(r) for r in known[1]]

    # A few extra rows so a stray unclosed/future row can't leave us short.
    db_data = _filter_closed_candles(get_market_data(symbol, timeframe, limit + 10), timeframe)
    db_data = db_data[:limit]

    if (db_data and len(db_data) >= limit and _is_data_fresh(db_data, timeframe)
            and not _has_gap(db_data, timeframe)):
        print(f"✅ Found {len(db_data)} fresh records in database for {symbol} ({timeframe})")
        _remember_candles(symbol, timeframe, limit, db_data)
        return db_data

    if not _try_start_fetch(key):
        remaining = COOLDOWN_SECONDS - _seconds_since_last_fetch(key)
        print(
            f"⏳ Cooldown active for {key} ({max(remaining, 0):.0f}s remaining) — "
            f"skipping API fetch, serving cached data "
            f"({len(db_data) if db_data else 0} row(s), possibly stale/insufficient)."
        )
        return db_data if db_data else []

    api_limit = _backfill_size(db_data, timeframe, api_limit)
    print(f"🔄 Fetching {api_limit} candles from API for {symbol} ({timeframe})...")
    try:
        df = fetch_ohlcv(symbol, timeframe, api_limit)
    except Exception as e:
        # The cooldown slot is already reserved even though this fetch
        # failed (e.g. rate limit, network error) -- that's intentional:
        # it prevents a retry storm from every caller in the next few
        # seconds. Worst case, we wait out the rest of the cooldown before
        # trying again, serving stale/cached data in the meantime.
        print(f"❌ Fetch failed for {key}: {e}. Serving cached data if available.")
        return db_data if db_data else []

    now = _utc_now()
    bar_seconds = TIMEFRAME_SECONDS.get(timeframe, 3600)
    df = df[df["timestamp"].map(lambda ts: _as_utc_naive(ts) + pd.Timedelta(seconds=bar_seconds) <= now)].copy()

    save_market_data(symbol, timeframe, df)   # save everything fetched (fills gaps)
    df = df.head(limit)
    
    data = []
    for _, row in df.iterrows():
        data.append({
            'open': float(row['open']),
            'high': float(row['high']),
            'low': float(row['low']),
            'close': float(row['close']),
            'volume': float(row['volume']),
            'timestamp': row['timestamp'].isoformat()
        })
    
    return data


if __name__ == "__main__":
    symbol = "EURUSD"
    timeframe = "1h"
    limit = 10
    
    print(f"Testing fetch for {symbol}...")
    data = get_or_fetch_market_data(symbol, timeframe, limit)
    
    if data:
        print(f"✅ Retrieved {len(data)} records")
        print(f"Latest price: {data[0]['close']} at {data[0]['timestamp']}")
    else:
        print("❌ No data retrieved")

    print("\nCalling again immediately -- should hit cooldown if a fetch just happened...")
    data2 = get_or_fetch_market_data(symbol, timeframe, limit)
    print(f"Second call returned {len(data2) if data2 else 0} records")

class MarketProvider:
    def fetch_ohlcv(self, symbol,interval,outputsize):
        pass

class TwelveDataProvider(MarketProvider):
    def fetch_ohlcv(self, symbol, interval, outputsize):
        pass

class TraderMadeProvider(MarketProvider):
    def fetch_ohlcv(self, symbol, interval, outputsize):
        pass

class MetaTraderProvider(MarketProvider):
    def fetch_ohlcv(self, symbol, interval, outputsize):
        pass