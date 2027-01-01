# ⚡ TradeForge 2.0

**The home of the TradeForge family.** TradeForge is the umbrella platform for four self-hosted trading projects, and the biggest of them: a full-stack app with trading bots, signals on closed candles, backtesting and a Learn section. Its bots trade on paper or on an MT5 **demo** account. Built from scratch with Python (FastAPI), React (TypeScript) and PostgreSQL (Supabase).

![TradeForge family](https://img.shields.io/badge/family-TradeForge-blueviolet)
![Version](https://img.shields.io/badge/version-2.0-8b5cf6)
![Status](https://img.shields.io/badge/status-active-brightgreen)
![Python](https://img.shields.io/badge/python-3.14-blue)
![React](https://img.shields.io/badge/react-19-blue)
![License](https://img.shields.io/badge/license-private-red)

> ⚠️ **No profit is promised.** Bots run on paper or on MT5 demo accounts only, and no strategy has a proven edge yet. Past results don't predict future ones, so test everything on demo first and only risk money you can afford to lose.

---

## 📋 Table of Contents

- [The TradeForge Family](#-the-tradeforge-family)
- [What is TradeForge?](#-what-is-tradeforge)
- [Features](#-features)
- [Tech Stack](#️-tech-stack)
- [Architecture](#️-architecture)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Environment Variables](#-environment-variables)
- [API Endpoints](#-api-endpoints)
- [Trading Strategies](#-trading-strategies)
- [How the Bot Works](#-how-the-bot-works)
- [Roadmap](#️-roadmap)
- [Security Notes](#-security-notes)

---

## 🧩 The TradeForge Family

TradeForge is one environment made of four projects. Each lives in its own repo and runs on its own, but they share a look (the TradeForge theme), the same safety rule (paper, demo or testnet before any real money) and the same honesty rule (a win rate is only shown if a real backtest produced it).

| Project | Role | Markets | Stack | Local address | Status |
|---|---|---|---|---|---|
| [**TradeForge**](https://github.com/Nosenga/TradeForge) | Umbrella platform: bots, signals, backtesting, Learn | Forex, gold, BTC (MT5 or Twelve Data) | FastAPI + React + Supabase | API `:8001`, UI `:5173` | Paper and MT5 demo bots |
| [**SignalForge**](https://github.com/Nosenga/SignalForge) | Signals you copy into MetaTrader by hand | XAUUSD, EURUSD, USDJPY | FastAPI + SQLite | `:8000` | Live signals + Telegram alerts |
| [**ScalpForge**](https://github.com/Nosenga/ScalpForge) | Scalping bot for MT5 | Forex, gold, BTC (MT5 demo) | Python + MetaTrader5 | `:8765` | Watch-only: backtest found no edge |
| [**CryptoForge**](https://github.com/Nosenga/CryptoForge) | Binance Spot bot with exchange-side OCO | BTCUSDT, ETHUSDT | ASP.NET Core 8 + SQLite | `:5021` | Testnet validation, edge not proven |

```
                         ┌───────────────────────────┐
                         │        TRADEFORGE         │
                         │  bots · signals · backtest│
                         │  learn · shared theme     │
                         └─────────────┬─────────────┘
          ┌────────────────────────────┼────────────────────────────┐
          ▼                            ▼                            ▼
┌───────────────────┐       ┌───────────────────┐       ┌───────────────────┐
│    SIGNALFORGE    │       │    SCALPFORGE     │       │    CRYPTOFORGE    │
│ manual MT5 signals│       │ MT5 demo scalping │       │ Binance Spot bot  │
│ + Telegram alerts │       │ + safety layer    │       │ + OCO protection  │
└───────────────────┘       └───────────────────┘       └───────────────────┘
```

**How they fit together**

- **TradeForge** is the main platform and the place the family's ideas are tested. SignalForge's strategies (EMA Trend, EMA Pullback, SMC Sweep) were ported into it, so its backtester can judge them.
- **SignalForge** is the lighter "you press the button" version: it only produces signals with entry, stop loss and take profit, and you enter them in MetaTrader yourself.
- **ScalpForge** tries short-timeframe scalping on MT5. It uses its own magic number (880088) so it never touches TradeForge's orders (770077) or your manual trades, and it shares SignalForge's Telegram bot.
- **CryptoForge** is the crypto branch: a separate C# app that trades Binance Spot inside hard safety limits.

**Running them side by side.** Each project has its own port, so all four can run at once on one PC: SignalForge on `8000`, the TradeForge API on `8001` (its frontend reads `VITE_API_URL`), ScalpForge on `8765` and CryptoForge on `5021`. TradeForge and ScalpForge can both read the same MT5 terminal.

---

## 🎯 What is TradeForge?

TradeForge is a complete, self-hosted algorithmic trading platform that:

- **Fetches** market data from the MT5 terminal on your PC (free) or the Twelve Data API
- **Analyzes** price action with 6 technical indicators (RSI, MACD, SMA, EMA, Bollinger Bands, ATR)
- **Generates** BUY/SELL/HOLD signals with confidence scoring
- **Backtests** strategies on historical data, with held-out tests to catch overfitting
- **Runs** trading bots on a paper account or, if you switch it on, an MT5 **demo** account (real accounts are always refused)
- **Manages** positions with automatic stop loss and take profit
- **Tracks** P&L, refreshed every 60 seconds
- **Stores** everything in a Supabase cloud PostgreSQL database

Built for traders who want full control over their automation without paying monthly SaaS fees.

---

## ✨ Features

### 🚀 New in 2.0
- **Day Desk**: your plan for the day, lot sizes with three targets, and a clear stop at your goal, loss limit or number of trades. It never places trades.
- **Funded account practice**: The5ers' $2,500 challenge on your own demo, with its limits, phases and Telegram warnings
- **Candle Range setups and order flow** for gold, silver, Bitcoin, NAS100 and USDJPY (order flow is real for Bitcoin, an estimate elsewhere)
- **Strategy lab**: finds ideas on the internet, tests and combines them, and only keeps what passes on prices it hasn't seen
- **Journal**, new **Charts** (drawing tools, full screen, likely sweeps) and an in-depth **Learn** page
- **Replay** page: go back in time, move candle by candle and practise trades with HFM's spread and slippage
- The older pages and bots are under **Classic**

### 📊 Market Data
- **MT5 candles** from the terminal open on your PC (free), or **Twelve Data** as an alternative
- **Multi-timeframe** support (5m, 15m, 1h, 4h, 1d)
- **Multi-symbol** support (EURUSD, GBPUSD, USDJPY, XAUUSD, BTCUSD)
- **Smart caching** in PostgreSQL with freshness checks
- **Automatic retries** on connection failures

### 📈 Technical Analysis
- **6 built-in indicators**: RSI, MACD, SMA, EMA, Bollinger Bands, ATR
- **Voting-based signal generation** with weighted confidence scoring

### 🎯 Trading Strategies
- **8 strategies**:
  - RSI Oversold/Overbought, MACD Crossover, Bollinger Bands, SMA Crossover (20/50)
  - EMA Trend, EMA Pullback, SMC Sweep (ported from SignalForge, H4 trend filter on M5/M15/H1)
  - Auto (regime): ADX picks trend setups in trending markets and RSI/Bollinger in ranges
- **Configurable parameters** per bot (lot size, fixed-pip or ATR stops, reward:risk, min confidence, spread filter)
- **Timeframes**: 5m, 15m, 1h, 4h, 1d; bots read the last 500 candles

### 🤖 Automated Trading Bots
- **Create multiple bots** with different strategies and symbols
- **Paper or MT5 demo** per bot; MT5 orders pass a risk guard first (kill switch, demo only, lot cap, max positions, daily loss limit, stop loss required)
- **Start/Stop/Delete** bots from the UI
- **Position management** with automatic SL/TP checks every 60 seconds
- **Persistence** across server restarts

### 💼 Position Management
- **Live P&L tracking** updated every 60 seconds
- **Auto-close** on stop loss or take profit
- **Manual close** button per position
- **Bulk cleanup** to close all positions

### 📉 Backtesting
- **Historical backtest** of the same strategy code the bots run
- **Realistic fills**: next-bar open, spread charged, SL/TP checked on candle highs and lows, per-symbol P&L
- **Performance metrics**: total return, win rate, profit factor, max drawdown
- **Equity curve** and **trade-by-trade history**
- **Strategy comparison** and **held-out testing** scripts (see [Comparing strategies](#comparing-strategies))

### 📚 Learn Section
- **5 educational modules** covering trading fundamentals
- **Searchable lessons** and a **glossary** of trading terms

### 🔐 Authentication
- **JWT-based** login and registration
- **Protected routes** for signed-in users
- **Bcrypt** password hashing (sha256_crypt fallback only if bcrypt can't be installed)

### 🎨 TradeForge Theme
- **Dark theme** with glass-morphism cards, bento grid layouts and gradient buttons
- **Toast notifications** and **loading skeletons**
- The same look is reused by SignalForge, ScalpForge and CryptoForge

---

## 🛠️ Tech Stack

### Backend
| Technology | Purpose |
|------------|---------|
| **Python 3.14** | Core language |
| **FastAPI** | REST API framework |
| **PostgreSQL (Supabase)** | Cloud database |
| **psycopg2** | PostgreSQL driver with connection pooling |
| **Pandas / NumPy** | Data manipulation and calculations |
| **MetaTrader5** | Candles and demo orders from the MT5 terminal (Windows) |
| **python-jose** | JWT tokens |
| **passlib** | Password hashing |
| **Twelve Data API** | Alternative market data provider |

### Frontend
| Technology | Purpose |
|------------|---------|
| **React 19** | UI framework |
| **TypeScript** | Type-safe JavaScript |
| **Vite** | Build tool and dev server |
| **Tailwind CSS** | Utility-first styling |
| **Lightweight Charts** | TradingView charting library |
| **React Router DOM** | Client-side routing |
| **Axios** | HTTP client |
| **react-hot-toast** | Toast notifications |
| **lucide-react** | Icon library |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                   REACT FRONTEND (TypeScript)                   │
│  Dashboard | Charts | Strategies | Backtest | Trading | Learn   │
└────────────────────────────────┬────────────────────────────────┘
                                 │ HTTP + JWT
                                 ▼
┌─────────────────────────────────────────────────────────────────┐
│                     PYTHON FASTAPI BACKEND                      │
│                                                                 │
│  ┌─────────────┐   ┌──────────────┐   ┌───────────────────────┐ │
│  │ Auth        │   │ Market Data  │   │ Signal Generator      │ │
│  │ (JWT)       │   │ (MT5 / 12D)  │   │ (8 strategies)        │ │
│  └─────────────┘   └──────────────┘   └───────────────────────┘ │
│                                                                 │
│  ┌─────────────┐   ┌──────────────┐   ┌───────────────────────┐ │
│  │ Order Mgmt  │   │ Risk Guard + │   │ Bot Scheduler         │ │
│  │ (paper)     │   │ MT5 executor │   │ (60 s loop)           │ │
│  └─────────────┘   └──────────────┘   └───────────────────────┘ │
│                                                                 │
│  ┌───────────────────────────────────────────────────────────┐  │
│  │ Backtesting Engine (+ comparison and held-out scripts)    │  │
│  └───────────────────────────────────────────────────────────┘  │
└────────────────────────────────┬────────────────────────────────┘
                 ┌───────────────┼────────────────┐
                 ▼               ▼                ▼
          ┌────────────┐  ┌─────────────┐  ┌──────────────┐
          │ Supabase   │  │ Twelve Data │  │ MetaTrader 5 │
          │ PostgreSQL │  │ API         │  │ (demo only)  │
          └────────────┘  └─────────────┘  └──────────────┘
```

---

## 📂 Project Structure

```
TradeForge/
├── Backend/
│   └── engine/
│       ├── requirements.txt
│       ├── .env.example
│       └── src/
│           ├── main.py                # FastAPI app + endpoints
│           ├── config.py              # Environment configuration
│           ├── auth.py                # JWT auth, password hashing
│           ├── database.py            # PostgreSQL operations, pool
│           ├── market_data.py         # Twelve Data integration
│           ├── mt5_data.py            # Candles from the MT5 terminal
│           ├── indicators.py          # 6 technical indicators
│           ├── signals.py             # Signal generation
│           ├── strategies.py          # Strategy engine
│           ├── pro_strategies.py      # EMA Trend, EMA Pullback, SMC Sweep, Auto
│           ├── backtest.py            # Backtesting engine
│           ├── orders.py              # OrderManager, Position models
│           ├── paper_account.py       # Simulated account
│           ├── risk_guard.py          # Hard safety rules for MT5 orders
│           ├── mt5_executor.py        # MT5 demo orders (magic 770077)
│           ├── bot_scheduler.py       # Bot loop, position management
│           ├── compare_strategies.py  # Every strategy × symbol × timeframe
│           ├── holdout_strategies.py  # Held-out filter and exit test
│           └── test_*.py              # Tests
│
├── Frontend/
│   └── src/
│       ├── api/                       # Axios client + endpoints
│       ├── components/                # Layout, ProtectedRoute, IndicatorChart, Skeleton
│       ├── context/AuthContext.tsx    # Auth state
│       ├── pages/                     # Login, Register, Dashboard, Chart, Strategies,
│       │                              # Backtest, Trading, Learn
│       ├── App.tsx
│       ├── main.tsx
│       └── index.css                  # Global styles + TradeForge theme
│
├── Docs/
│   ├── decisions.md                   # Architecture decisions
│   ├── tasks.md                       # Task tracker
│   ├── learnings.md                   # Personal learnings
│   ├── bugs.md                        # Bug tracker
│   ├── api-contract.md                # API documentation
│   ├── strategy-comparison.md         # Output of compare_strategies.py
│   └── strategy-holdout.md            # Output of holdout_strategies.py
│
├── start_tradeforge.bat              # Starts backend + frontend together
├── start_tradeforge.py               # What the .bat runs
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.14+** and **Node.js 18+**
- **PostgreSQL 15+** (or a free Supabase account)
- **MetaTrader 5** open and logged in to a demo account (free data source), or a **Twelve Data API key** (free tier: https://twelvedata.com)

### Backend Setup (Windows PowerShell)

```powershell
git clone https://github.com/Nosenga/TradeForge.git
cd TradeForge\Backend\engine

# Create the virtual environment and install dependencies
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt

# Create your .env from the example, then fill it in
copy .env.example .env
notepad .env

# Start the backend on port 8001 (SignalForge uses 8000)
cd src
..\venv\Scripts\python.exe -m uvicorn main:app --reload --port 8001
```

### Frontend Setup

```powershell
cd Frontend
copy .env.example .env.local    # points the UI at http://127.0.0.1:8001
npm install
npm run dev
```

### Start Everything Together

Once both parts are set up, one command starts the backend and the frontend and opens the site when they are ready:

```powershell
.\start_tradeforge.bat
```

You can also double-click `start_tradeforge.bat`. It uses the `python` on your PATH, so that Python needs the packages from `requirements.txt`. If you installed them in the virtual environment above, run `Backend\engine\venv\Scripts\python.exe start_tradeforge.py` instead. Press **Ctrl+C** to stop both. If a part stops by itself, the window starts it again, and it restarts the backend a few seconds after its code changes. The reason for a stop is in `logs/tradeforge.log`. Starting the backend also starts any bots that were left running.

The frontend is at **http://localhost:5173** and the interactive API docs at **http://127.0.0.1:8001/docs**.

> Running TradeForge on its own? Port 8000 also works: start uvicorn without `--port 8001` and leave `VITE_API_URL` unset.

---

## 🔧 Environment Variables

### `Backend/engine/.env`

Copy `Backend/engine/.env.example` to `Backend/engine/.env` and fill it in. Never commit `.env`.

**Market data**
```
MARKET_DATA_PROVIDER=mt5            # mt5 (free, the MT5 terminal on this PC) | twelvedata
TWELVE_DATA_API_KEY=your_api_key    # only needed for twelvedata
TWELVE_DATA_MAX_PER_MINUTE=8        # optional; free plan limit, shared by every API call
TWELVE_DATA_MAX_PER_DAY=800         # optional
```

**PostgreSQL (Supabase)**
```
DATABASE_URL=postgresql://postgres.xxxx:password@aws-0-region.pooler.supabase.com:5432/postgres
```

**JWT (required; the server refuses to start without it)**
```
JWT_SECRET_KEY=                     # python -c "import secrets; print(secrets.token_urlsafe(64))"
```

**MT5 demo trading (off by default; real accounts are always refused)**
```
LIVE_TRADING_ENABLED=false          # kill switch: nothing reaches MT5 unless true
MT5_OWNER_USERNAME=                 # TradeForge user allowed to use /api/v1/mt5
LIVE_ALLOWED_SYMBOLS=EURUSD,USDJPY,XAUUSD,BTCUSD
LIVE_MAX_LOT_SIZE=0.10
LIVE_MAX_OPEN_POSITIONS=3
LIVE_MAX_DAILY_LOSS_PERCENT=2.0
```

### `Frontend/.env.local`

```
VITE_API_URL=http://127.0.0.1:8001
```

---

## 📡 API Endpoints

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/auth/register` | Register a new user |
| POST | `/api/v1/auth/login` | Log in and get a JWT |
| GET | `/api/v1/auth/me` | Current user info |

### Market Data

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/market-data/{symbol}?interval=1h&limit=100` | OHLCV candles |
| GET | `/api/v1/market-data/{symbol}/latest` | Latest price |

### Indicators

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/indicators/rsi/{symbol}?interval=1h&period=14` | RSI values |
| GET | `/api/v1/indicators/macd/{symbol}?interval=1h` | MACD values |
| GET | `/api/v1/indicators/bollinger/{symbol}?interval=1h` | Bollinger Bands |

### Signals

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/signals/{symbol}?timeframe=1h` | Signal for one symbol |
| GET | `/api/v1/signals/multi?symbols=EURUSD,GBPUSD&timeframe=1h` | Multiple signals |

### Strategies & Backtesting

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/strategies` | List all strategies |
| POST | `/api/v1/backtest` | Run a backtest |

### Trading

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/trade/order` | Place a manual order |
| GET | `/api/v1/trade/orders` | Order history |
| GET | `/api/v1/trade/positions` | Open positions |
| POST | `/api/v1/trade/close/{position_id}` | Close a position |
| POST | `/api/v1/trade/cleanup` | Close all positions |

### Bots

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/bots/create` | Create a new bot |
| GET | `/api/v1/bots` | List your bots |
| POST | `/api/v1/bots/{bot_id}/start` | Start a bot |
| POST | `/api/v1/bots/{bot_id}/stop` | Stop a bot |
| DELETE | `/api/v1/bots/{bot_id}` | Delete a bot |

MT5 routes live under `/api/v1/mt5` (owner only). Full list: `http://127.0.0.1:8001/docs`

---

## 📈 Trading Strategies

> **No win rates are listed on purpose.** Earlier versions of this README showed 56 to 65% win rates that were never produced by a backtest. Run the Backtest page (or `POST /api/v1/backtest`) for real numbers on your symbol and timeframe, and remember past results don't predict future ones.

### 1. RSI Oversold/Overbought
- Buy when RSI(14) crosses below 30, sell when it crosses above 70

### 2. MACD Crossover
- Buy when MACD crosses above its signal line, sell when it crosses below

### 3. Bollinger Bands Breakout
- Buy when price crosses below the lower band, sell when it crosses above the upper band

### 4. SMA Crossover (20/50)
- Buy when SMA(20) crosses above SMA(50), sell when it crosses below

### 5. EMA Trend
- EMA20 crosses EMA50 on the same side of EMA200, RSI(14) above 50 for buys (below for sells)

### 6. EMA Pullback
- In an EMA20 > EMA50 > EMA200 trend, a candle dips to EMA20 and closes back above it (mirror for sells)

### 7. SMC Sweep
- Price sweeps a swing low/high, breaks structure, then retests the fair value gap. The stop sits 0.25 ATR beyond the sweep (1 to 4 ATR)

### 8. Auto (regime)
- ADX(14) 25 or more: trend market, uses EMA Trend / EMA Pullback
- ADX(14) 20 or less: range market, uses RSI / Bollinger
- In between: no trade

Strategies 5 to 8 need 220+ candles and, on 5m/15m/1h, only trade in the direction of the H4 trend (close and EMA50 vs EMA200 on the last closed H4 candle).

### Stops
- **Fixed pips** (default): the bot's SL/TP pips
- **ATR**: SL = ATR multiple × ATR(14) (2.5 by default), TP = reward:risk × SL (2R by default). SMC Sweep keeps its structure stop

### Comparing strategies
With MT5 open, run `python compare_strategies.py` from `Backend/engine/src`. It backtests every strategy on every symbol and timeframe from MT5 history (no orders) and writes `Docs/strategy-comparison.md`, with results in R and split into two halves so lucky runs stand out.

`python holdout_strategies.py` (add `--all` for every symbol and timeframe) is the stricter test. It tries optional filters and exits (London/New York session, spread vs ATR, breakeven at 1R, ATR trailing stop, half off at 1R) on the older 70% of history, picks per strategy, and reports only on the newest 30% that played no part in the choice. Output: `Docs/strategy-holdout.md`. On the first run only the spread filter helped out of sample (breakeven, trailing and partial exits made results worse), so only the spread filter is available to live bots ("Spread filter" in the bot form).

---

## 🤖 How the Bot Works

### The Scheduler Loop (every 60 seconds)

```
┌──────────────────────────────────────────────────────────┐
│                                                          │
│  1. For each RUNNING bot:                                │
│                                                          │
│  2. MANAGE OPEN POSITIONS                                │
│     - Get current price for each open position           │
│     - Update P&L in database                             │
│     - Check if SL or TP hit                              │
│     - Close position if hit                              │
│                                                          │
│  3. CHECK FOR NEW SIGNALS                                │
│     - Analyze symbol with strategy indicators            │
│     - If action = BUY/SELL and confidence >= threshold:  │
│       - Skip if position already open for this symbol    │
│       - Calculate SL and TP (pips or ATR)                │
│       - Paper: fill in the simulated account             │
│       - MT5: pass the risk guard, then send to demo      │
│                                                          │
│  4. SLEEP 60 SECONDS                                     │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

### Position Lifecycle

```
1. Signal fires (BUY EURUSD)
   ↓
2. Bot places order (paper or MT5 demo)
   ↓
3. Order FILLED → Position OPENED
   - Entry price recorded
   - SL and TP set
   - P&L starts at $0.00
   ↓
4. Every 60 s:
   - Current price updated
   - P&L recalculated
   - SL/TP checked
   ↓
5. SL or TP hit → Position CLOSED
   - Exit price recorded
   - Final P&L logged
```

---

## 🗺️ Roadmap

```
[x] Phase 1: Data Layer — Market data + caching
[x] Phase 2: Indicators & Signals — 6 indicators + voting engine
[x] Phase 3: Authentication — JWT login/registration
[x] Phase 4: Frontend Dashboard — React + TradingView charts
[x] Phase 5: Backtesting Engine — Test strategies historically
[x] Phase 6: Order Management — Place/close orders
[x] Phase 7: Bot Scheduler — Automated trading loop
[x] Phase 8: Position Management — SL/TP auto-close + P&L
[x] Phase 9: Supabase Migration — Cloud database
[x] Phase 10: UI Overhaul — Dark + Glass + Bento theme (shared by the family)
[~] Phase 11: MetaTrader Bridge — MT5 candles and demo orders done; real accounts still refused by design
[x] Phase 12: Strategy Upgrade — SignalForge strategies, Auto regime, ATR stops, held-out tests
[ ] Phase 13: Family hub — show SignalForge, ScalpForge and CryptoForge status in TradeForge
[ ] Phase 14: Notifications — Email/push alerts
[ ] Phase 15: Mobile Responsive — Phone-friendly UI
[ ] Phase 16: Custom Strategy Builder — User-created strategies
[ ] Phase 17: Deployment — Cloud hosting
```

---

## 🔒 Security Notes

- `.env` is gitignored, so API keys and database URLs are never committed
- JWT tokens expire after 24 hours
- Bcrypt (or sha256_crypt fallback) password hashing
- Parameterized SQL queries prevent injection
- MT5 orders only go to **demo** accounts, only with `LIVE_TRADING_ENABLED=true`, and only through the risk guard
- TradeForge never sees or stores your MT5 password: it talks to the terminal that is already logged in
- CORS is restricted to localhost during development

---

## 📝 License

Private - Personal Project

---

## 🙏 Acknowledgments

- MetaQuotes — MetaTrader5 Python package
- Twelve Data — free market data API
- TradingView — Lightweight Charts library
- Supabase — free PostgreSQL hosting
- FastAPI and Vite — backend and frontend tooling

---

### Built because I am way too lazy to be physically analyzing the market all the GAWD DAMN TIME ✌️🫩 by Godfrey Nosenga

**The TradeForge family:** [TradeForge](https://github.com/Nosenga/TradeForge) · [SignalForge](https://github.com/Nosenga/SignalForge) · [ScalpForge](https://github.com/Nosenga/ScalpForge) · [CryptoForge](https://github.com/Nosenga/CryptoForge)

**Last Updated**: 2026-12-11
