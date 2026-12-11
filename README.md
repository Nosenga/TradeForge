# TradeForge

A full-stack algorithmic trading platform with paper-trading bots, signals on closed candles, and backtesting. It runs locally today. Built from scratch with Python (FastAPI), React (TypeScript), and PostgreSQL (Supabase).

![Status](https://img.shields.io/badge/status-active-brightgreen)
![Python](https://img.shields.io/badge/python-3.14-blue)
![React](https://img.shields.io/badge/react-19-blue)
![License](https://img.shields.io/badge/license-private-red)

---

## 📋 Table of Contents

- [What is TradeForge?](#what-is-tradeforge)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Getting Started](#getting-started)
- [Environment Variables](#environment-variables)
- [API Endpoints](#api-endpoints)
- [Trading Strategies](#trading-strategies)
- [How the Bot Works](#how-the-bot-works)
- [Roadmap](#roadmap)
- [Screenshots](#screenshots)
- [Contributing](#contributing)

---

## 🎯 What is TradeForge?

TradeForge is a complete, self-hosted algorithmic trading platform that:

- **Fetches** live market data from Twelve Data API
- **Analyzes** price action with 6 technical indicators (RSI, MACD, SMA, EMA, Bollinger Bands, ATR)
- **Generates** BUY/SELL/HOLD signals with confidence scoring
- **Backtests** strategies on historical data
- **Runs** paper-trading bots that place simulated orders and manage positions (no live broker yet: the MT5 bridge is a skeleton)
- **Manages** positions with automatic stop-loss and take-profit
- **Tracks** P&L, refreshed every 60 seconds
- **Stores** everything in a Supabase cloud PostgreSQL database

Built for traders who want full control over their automation without paying monthly SaaS fees.

---

## ✨ Features

### 📊 Market Data
- **Live OHLCV** from Twelve Data API
- **Multi-timeframe** support (1h, 4h, 1d)
- **Multi-symbol** support (EURUSD, GBPUSD, BTCUSD)
- **Smart caching** in PostgreSQL with freshness checks
- **Automatic retries** on connection failures

### 📈 Technical Analysis
- **6 built-in indicators**:
  - RSI (Relative Strength Index)
  - MACD (Moving Average Convergence Divergence)
  - SMA (Simple Moving Average)
  - EMA (Exponential Moving Average)
  - Bollinger Bands
  - ATR (Average True Range)
- **Voting-based signal generation** with weighted confidence scoring

### 🎯 Trading Strategies
- **8 strategies**:
  - RSI Oversold/Overbought, MACD Crossover, Bollinger Bands, SMA Crossover (20/50)
  - EMA Trend, EMA Pullback, SMC Sweep (ported from SignalForge, H4 trend filter on M5/M15/H1)
  - Auto (regime): ADX picks trend setups in trending markets and RSI/Bollinger in ranges
- **Configurable parameters** per bot (lot size, fixed-pip or ATR stops, reward:risk, min confidence)
- **Timeframes**: 5m, 15m, 1h, 4h, 1d; bots read the last 500 candles

### 🤖 Automated Trading Bots
- **Create multiple bots** with different strategies/symbols
- **Start/Stop/Delete** bots from the UI
- **Auto-execute** paper trades when signals fire
- **Position management** with automatic SL/TP checks every 60 seconds
- **Persistence** across server restarts
- **Real-time P&L** calculation

### 💼 Position Management
- **Live P&L tracking** updated every 60 seconds
- **Auto-close** on stop-loss or take-profit hit
- **Manual close** button per position
- **Bulk cleanup** to close all positions

### 📉 Backtesting
- **Historical backtest** of the same strategy code the bots run, on up to 5,000 recent candles (free Twelve Data limit)
- **Realistic fills**: next-bar open, spread charged, SL/TP checked on candle highs and lows, per-symbol P&L
- **Performance metrics**: total return, win rate, profit factor, max drawdown
- **Equity curve** visualization
- **Trade-by-trade history**

### 📚 Learn Section
- **5 educational modules** covering trading fundamentals
- **Interactive lessons** with searchable content
- **Glossary** of trading terms

### 🔐 Authentication
- **JWT-based** login/registration
- **Protected routes** for authenticated users
- **Bcrypt** password hashing (sha256_crypt fallback only if bcrypt can't be installed)

### 🎨 Modern UI
- **Dark theme** with glass-morphism cards
- **Bento grid** layouts
- **Gradient buttons** with glow effects
- **Toast notifications** for all actions
- **Loading skeletons** for smooth UX
- **Responsive** layout (desktop-optimized)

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
| **python-jose** | JWT tokens |
| **passlib** | Password hashing |
| **Twelve Data API** | Market data provider |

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
│ REACT FRONTEND (TypeScript) │
│ Dashboard | Charts | Strategies | Backtest | Trading | Learn │
└─────────────────────────────┬───────────────────────────────────┘
│ HTTPS + JWT
▼
┌─────────────────────────────────────────────────────────────────┐
│ PYTHON FASTAPI BACKEND │
│ │
│ ┌─────────────┐ ┌──────────────┐ ┌───────────────────────┐ │
│ │ Auth │ │ Market Data │ │ Signal Generator │ │
│ │ (JWT) │ │ (12 Data) │ │ (RSI/MACD/BB/SMA) │ │
│ └─────────────┘ └──────────────┘ └───────────────────────┘ │
│ │
│ ┌─────────────┐ ┌──────────────┐ ┌───────────────────────┐ │
│ │ Order Mgmt │ │ Position │ │ Bot Scheduler │ │
│ │ (Orders) │ │ Manager │ │ (60s loop) │ │
│ └─────────────┘ └──────────────┘ └───────────────────────┘ │
│ │
│ ┌─────────────────────────────────────────────────────────┐ │
│ │ Backtesting Engine │ │
│ └─────────────────────────────────────────────────────────┘ │
└─────────────────────────────┬───────────────────────────────────┘
│
┌───────────────┼───────────────┐
▼ ▼ ▼
┌────────────┐ ┌────────────┐ ┌────────────┐
│ Supabase │ │ Twelve Data│ │ (Future) │
│ PostgreSQL │ │ API │ │ MetaTrader │
└────────────┘ └────────────┘ └────────────┘

```

---

## 📂 Project Structure

```
TradeForge/
├── Backend/
│ └── engine/
│ └── src/
│ ├── init.py
│ ├── auth.py # JWT auth, password hashing
│ ├── bot_scheduler.py # Bot loop, position management
│ ├── config.py # Environment configuration
│ ├── database.py # PostgreSQL operations, pool
│ ├── indicators.py # 6 technical indicators
│ ├── main.py # FastAPI app + endpoints
│ ├── market_data.py # Twelve Data integration
│ ├── orders.py # OrderManager, Position models
│ ├── signals.py # Signal generation
│ └── strategies.py # Strategy engine
│
├── Frontend/
│ └── src/
│ ├── api/
│ │ ├── client.ts # Axios config + endpoints
│ │ └── indicators.ts # Indicator API client
│ ├── components/
│ │ ├── Layout.tsx # Navbar + outlet
│ │ ├── ProtectedRoute.tsx # Auth guard
│ │ ├── IndicatorChart.tsx # Advanced chart
│ │ └── Skeleton.tsx # Loading skeletons
│ ├── context/
│ │ └── AuthContext.tsx # Auth state
│ ├── pages/
│ │ ├── Login.tsx
│ │ ├── Register.tsx
│ │ ├── Dashboard.tsx
│ │ ├── Chart.tsx
│ │ ├── Strategies.tsx
│ │ ├── Backtest.tsx
│ │ ├── Trading.tsx # Bot + position management
│ │ └── Learn.tsx
│ ├── App.tsx
│ ├── main.tsx
│ └── index.css # Global styles + utilities
│
├── docs/
│ ├── decisions.md # Architecture decisions
│ ├── tasks.md # Task tracker
│ ├── learnings.md # Personal learnings
│ ├── bugs.md # Bug tracker
│ └── api-contract.md # API documentation
│
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- **Python 3.14+**
- **Node.js 18+**
- **PostgreSQL 15+** (or a Supabase account)
- **Twelve Data API key** (free tier: https://twelvedata.com)

### Backend Setup

```bash
# Clone the repo
git clone https://github.com/yourusername/tradeforge.git
cd tradeforge/Backend/engine

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env
# Edit .env with your API keys and database URL

# Start the backend
cd src
python -m uvicorn main:app --reload --port 8000
```
# Frontend Setup

```bash
cd Frontend

# Install dependencies
npm install

# Start the dev server
npm run dev
```
Frontend will be available at https://localhost:5173

---

## 🔧 Environment Variables

### Backend/engine/.env

Copy `Backend/engine/.env.example` to `Backend/engine/.env` and fill it in. Never commit `.env`.

**Market data**
MARKET_DATA_PROVIDER=mt5 (free: candles from the MT5 terminal open on this PC) or twelvedata
TWELVE_DATA_API_KEY=your_api_key_here (only needed for twelvedata)
TWELVE_DATA_MAX_PER_MINUTE=8 (optional; free plan limit, shared by every API call)
TWELVE_DATA_MAX_PER_DAY=800 (optional)

**PostgreSQL (Supabase)**
DATABASE_URL=postgresql://postgres.xxxx:password@aws-0-region.pooler.supabase.com:5432/postgres

**JWT (required; the server refuses to start without it)**
JWT_SECRET_KEY=generate with: python -c "import secrets; print(secrets.token_urlsafe(64))"

### Frontend/ .env

```
VITE_API_URL=http://localhost:8000
```

---

## 📡API Endpoints

### Authetication

|Method|Endpoint|Description|
|------|--------|-----------|
|POST|/api/v1/auth/register|Register a new user|
|POST|/api/v1/auth/login|Login and get JWT token|
|GET|/api/v1/auth/me|Get current user info|

### Market Data

|Method|Endpoint|Description|
|------|--------|-----------|
|GET|/api/v1/market-data/{symbol}?interval=1h&limit=100|Get OHLCV candles|
|GET|/api/v1/market-data/{symbol}/latest|Get latest price|

### Indicators

|Method|Endpoint|Description|
|------|--------|-----------|
|GET|/api/v1/indicators/rsi/{symbol}?interval=1h&period=14|RSI values|
|GET|/api/v1/indicators/macd/{symbol}?interval=1h|MACD values|
|GET|/api/v1/indicators/bollinger/{symbol}?interval=1h|Bollinger Bands|

### Signals

|Method|Endpoint|Description|
|------|--------|-----------|
|GET|/api/v1/signals/{symbol}?timeframe=1h|Signal for one symbol|
|GET|/api/v1/signals/multi?symbols=EURUSD,GBPUSD&timeframe=1h|Multiple signals|

### Strategies & Backtesting

|Method|Endpoint|Description|
|------|--------|-----------|
|GET|/api/v1/strategies|List all strategies|
|POST|/api/v1/backtest|Run a backtest|

### Trading

|Method|Endpoint|Description|
|------|--------|-----------|
|POST|/api/v1/trade/order|Place a manual order|
|GET|/api/v1/trade/orders|Get order history|
|GET|/api/v1/trade/positions|Get open positions|
|POST|/api/v1/trade/close/{position_id}|Close a position|
|POST|/api/v1/trade/cleanup|Close all positions|

### Bots

|Method|Endpoint|Description|
|------|--------|-----------|
|POST|/api/v1/bots/create|Create a new bot|
|GET|/api/v1/bots|List all user bots|
|POST|/api/v1/bots/{bot_id}/start|Start a bot|
|POST|/api/v1/bots/{bot_id}/stop|Stop a bot|
|DELETE|/api/v1/bots/{bot_id}|Delete a bot|

Interactive docs: ```https://localhost:8000/docs```

---

## 📈 Trading Strategies

> **No win rates are listed on purpose.** Earlier versions of this README showed 56 to 65% win rates that were never produced by a backtest. Run the Backtest page (or `POST /api/v1/backtest`) for real numbers on your symbol and timeframe, and remember past results don't predict future ones.

### 1. RSI Oversold/Overbought
- Entry: Buy when RSI(14) crosses below 30, Sell when it crosses above 70

### 2. MACD Crossover
- Entry: Buy when MACD crosses above its signal line, Sell when it crosses below

### 3. Bollinger Bands Breakout
- Entry: Buy when price crosses below the lower band, Sell when it crosses above the upper band

### 4. SMA Crossover (20/50)
- Entry: Buy when SMA(20) crosses above SMA(50), Sell when it crosses below

### 5. EMA Trend
- Entry: EMA20 crosses EMA50 on the same side of EMA200, RSI(14) above 50 for buys (below for sells)

### 6. EMA Pullback
- Entry: in an EMA20 > EMA50 > EMA200 trend, a candle dips to EMA20 and closes back above it (mirror for sells)

### 7. SMC Sweep
- Entry: price sweeps a swing low/high, breaks structure, then retests the fair value gap. Stop sits 0.25 ATR beyond the sweep (1 to 4 ATR)

### 8. Auto (regime)
- ADX(14) 25 or more: trend market, uses EMA Trend / EMA Pullback
- ADX(14) 20 or less: range market, uses RSI / Bollinger
- In between: no trade

Strategies 5 to 8 need 220+ candles and, on 5m/15m/1h, only trade in the direction of the H4 trend (close and EMA50 vs EMA200 on the last closed H4 candle).

### Stops
- **Fixed pips** (default): the bot's SL/TP pips
- **ATR**: SL = ATR multiple x ATR(14) (2.5 by default), TP = reward:risk x SL (2R by default). SMC Sweep keeps its structure stop

### Comparing strategies
With MT5 open, run `python compare_strategies.py` from `Backend/engine/src`. It backtests every strategy on every symbol and timeframe from MT5 history (no orders), and writes `Docs/strategy-comparison.md`, with results in R and split into two halves so lucky runs stand out.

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
│       - Place market order                               │
│                                                          │
│  4. SLEEP 60 SECONDS                                     │
│                                                          │
└──────────────────────────────────────────────────────────┘
```
### Position Lifecycle

```
1. Signal fires (BUY EURUSD)
   ↓
2. Bot places order
   ↓
3. Order FILLED → Position OPENED
   - Entry price recorded
   - SL and TP set (bot's pips)
   - P&L starts at $0.00
   ↓
4. Every 60s:
   - Current price updated
   - P&L recalculated
   - SL/TP checked
   ↓
5. SL or TP hit → Position CLOSED
   - Exit price recorded
   - Final P&L logged
   - Removed from open positions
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
[x] Phase 10: UI Overhaul — Dark + Glass + Bento theme
[] Phase 11: MetaTrader Bridge — Real broker execution (XM, HFM, IC Markets)
[] Phase 12: Notifications — Email/push alerts
[] Phase 13: Mobile Responsive — Phone-friendly UI
[] Phase 14: Custom Strategy Builder — User-created strategies
[] Phase 15: Deployment — AWS/DigitalOcean production
```
---
## 🖼️ Screenshots

### Dashboard
*Live signals for EURUSD, GBPUSD, BTCUSD with confidence scoring*

### Trading
*Bot management, open positions with P&L, manual trade form, order history*

### Charts
*Interactive candlestick chart with RSI, MACD, and Bollinger Bands overlays*

### Strategies
*Browse all 4 strategies with timeframe and indicators (win rates appear only from real backtests)*

### Backtesting
*Run backtests with equity curve and trade-by-trade history*

### Learn
*5 educational modules covering trading fundamentals*

---
## 🔒 Security Notes

- .env is gitignored — API keys and DB URLs never committed
- JWT tokens expire after 24 hours
- Bcrypt/sha256_crypt password hashing
- Parameterized SQL queries prevent injection
- CORS restricted to localhost during dev

---
## 🤝 Contributing

This is a personal project, but suggestions are welcome. Open an issue if you spot a bug or have an idea.

---
## 📝 License

Private - Personal Project

---
## 🙏 Acknowledgments

- Twelve Data — Free market data API
- TradingView — Lightweight Charts library
- Supabase — Free PostgreSQL hosting
- FastAPI — Modern Python backend
- Vite — Fast frontend tooling

---
### Built because I am way to lazy to be physically analyzing the market all the GAWD DAMN TIME ✌️🫩 by Godfrey Nosenga

**Last Updated**: 2026-09-11
