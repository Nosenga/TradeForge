# TradeForge — Architecture Decision Log

> **Purpose:** Record important architectural decisions, their context, and rationale. This prevents "why did we do this?" confusion later.

---

## Decision: Service Ownership

**Date:** 2026-08-21  
**Status:** ✅ Accepted

**Context:** We need to decide which service owns trading domain logic (strategies, signals, bots, execution).

**Decision:** Python owns the entire trading domain end-to-end. ASP.NET Core is a thin gateway handling only auth, billing, and read-only views.

**Rationale:**
- Broker connections, order state, and execution failures are the riskiest pieces
- Keeping them in one service reduces sync bugs
- Python has better numerical/indicator libraries (pandas, numpy, TA-Lib)
- ASP.NET Core is better for user management, payments, and serving web APIs

**Implications:**
- Python and ASP.NET communicate via REST/gRPC
- ASP.NET never writes to bot/trade tables — only reads for display
- Python is the single source of truth for trading state

---

## Decision: Market Data Provider

**Date:** 2026-08-21 (updated 2026-12-10)  
**Status:** ✅ Accepted: MT5 terminal via the MetaTrader5 package (`MARKET_DATA_PROVIDER=mt5`), Twelve Data kept as an option. The TradeForge Twelve Data keys are dead, and the one working key belongs to SignalForge.

**Context:** We need live and historical OHLCV data for multiple symbols.

**Options Considered:**
1. Twelve Data — free tier, REST API, good coverage
2. OANDA API — free demo account, real broker data
3. MetaTrader terminal feed — via EA, free but requires MT running
4. Polygon.io — great for stocks/crypto, paid

**Decision:** (To be decided — recommend Twelve Data for development)

**Rationale:**
- (TBD)

**Implications:**
- (TBD)

---

## Decision: Bot Configuration Ownership

**Date:** 2026-08-21  
**Status:** ✅ Accepted

**Context:** Two services (ASP.NET and Python) need to access bot configuration. Who creates/updates it?

**Decision:** Python is the **only** writer of bot lifecycle and parameters. ASP.NET only reads for display.

**Rationale:**
- Bot state is tied to execution — Python must own it
- Prevents race conditions where ASP.NET thinks a bot is running but Python doesn't
- Single source of truth reduces bugs

**Implications:**
- ASP.NET calls Python's API to start/stop bots
- Python persists bot state to PostgreSQL
- ASP.NET displays whatever Python writes

---

## Decision: Live Data Path

**Date:** 2026-08-21  
**Status:** ⏳ Pending

**Context:** How does the frontend receive live signals and bot status updates?

**Options Considered:**
1. Frontend → WebSocket → Python (direct)
2. Frontend → WebSocket → ASP.NET → Redis Pub/Sub → Python

**Decision:** (Pending — recommended: frontend connects directly to Python via WebSocket)

**Rationale:**
- (TBD)

**Implications:**
- (TBD)

---

## Decision: Credential Storage

**Date:** 2026-08-21 (updated 2026-12-10)  
**Status:** ✅ Accepted: option 3. TradeForge stores no broker credentials. The MT5 terminal on the PC holds the login and Python drives it through the official MetaTrader5 package.

**Context:** We need to store broker credentials (account numbers, passwords, API keys) for users.

**Decision:** (To be decided — must be implemented before Phase 5)

**Options Considered:**
1. Azure Key Vault / AWS Secrets Manager
2. Application-level encryption with environment variable key
3. Never store credentials — require user to keep MetaTrader running

**Rationale:**
- (TBD)

**Implications:**
- (TBD)

---

## Decision: Database Choice

**Date:** 2026-08-21  
**Status:** ✅ Accepted

**Context:** We need a primary database for users, trades, bots, and signals.

**Decision:** PostgreSQL

**Rationale:**
- Reliable ACID compliance
- JSONB support for flexible strategy definitions
- Good performance for financial/time-series data
- Open source, widely supported
- We can add TimescaleDB extension later if needed

**Implications:**
- Use JSONB columns for entry_rules, parameters, etc.
- Consider indexing on frequently queried fields (user_id, symbol, timestamp)

---

## Quick Reference: Service Responsibilities

| Responsibility | ASP.NET Core | Python Engine |
|----------------|--------------|---------------|
| User Auth (JWT) | ✅ | ❌ |
| Billing (Stripe) | ✅ | ❌ |
| Strategy Metadata (CRUD) | ✅ | ❌ (reads only) |
| Strategy Logic (Entry/Exit Rules) | ❌ | ✅ |
| Signal Generation | ❌ | ✅ |
| Bot Lifecycle (Start/Stop) | ❌ (calls Python) | ✅ |
| Bot State Persistence | ❌ | ✅ |
| Order Execution | ❌ | ✅ |
| Broker Connections | ❌ | ✅ |
| Market Data Ingestion | ❌ | ✅ |
| Trade History (Display) | ✅ (reads) | ✅ (writes) |
| Admin Dashboard (Bot Health) | ✅ (reads) | ✅ (writes) |

---

## Decision: MetaTrader Connection + Live Safety

**Date:** 2026-12-10  
**Status:** ✅ Accepted (Godfrey chose option 1)

**Context:** The WebSocket bridge (`mt_bridge.py`) has no EA. We need a free way to send orders to MT5, demo accounts only.

**Options Considered:**
1. Official `MetaTrader5` Python package (free, Windows only, terminal must be open)
2. Keep the WebSocket bridge and write an MQL5 EA (needs socket auth and per-client routing)
3. MetaApi cloud SDK (rejected: paid beyond its free limits; project rule is free only)

**Decision:** Option 1 (recommended).

**Rationale:**
- Free and official, with the least code: no EA, no open port, no stored password
- Removes the "WebSocket auth" and "per-client routing" items

**Implications:**
- PC and MT5 must stay on while trading (a VPS would cost money)
- Every order passes `risk_guard.check_order` (kill switch, DEMO only, lot cap, max positions, daily loss %, SL required)
- Real-money accounts are refused in code, with no setting to override that

---

## Decision: Strategy Upgrade (regime mode, ATR stops, lower timeframes)

**Date:** 2026-12-11  
**Status:** ✅ Accepted (Godfrey chose "Full upgrade")

**Context:** Bots used 4 single-indicator strategies on 100 candles with fixed pip stops. Godfrey asked for automatic strategy choice by market condition, more candles, better strategies and M15/M5 entries.

**Decision:**
- Port SignalForge's EMA Trend, EMA Pullback and SMC Sweep (strategies 5-7) with its H4 trend filter
- Add Auto (regime), strategy 8: ADX(14) >= 25 trend setups, <= 20 range setups (RSI/Bollinger), otherwise wait
- 500 candles per bot check; strategies 5-8 need 220
- ATR stop mode (default 2.5 x ATR14, TP 2R) next to fixed pips
- 5m and 15m timeframes, always under the H4 trend filter for strategies 5-8

**Rationale:**
- Fixed pips ignore volatility (50 pips is tiny on gold, huge on EURUSD at night); ATR scales with the market
- Lower timeframes alone add noise and spread cost; the H4 filter keeps them on the bigger trend
- No strategy is recommended until `compare_strategies.py` has been run on MT5 history with spread costs
