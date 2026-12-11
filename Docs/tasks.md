# TradeForge — Task Tracker

## 🎯 Overall Progress

| Phase | Status | Progress |
|-------|--------|----------|
| Phase 1: Foundations | ✅ Done | 100% |
| Phase 2: Trading Core | ✅ Done | 100% |
| Phase 3: Service Integration | ✅ Done | 100% |
| Phase 4: Frontend | ✅ Done | 100% |
| Phase 5: Broker Integration | 🟡 Partial | 40% |
| Phase 6: Bot Deployment | ✅ Done | 95% |
| Phase 7: Content + Polish | 🟡 Partial | 60% |
| Phase 8: Compliance + Monetization | ⬜ Not Started | 0% |

**Legend:** ⬜ Not Started | 🟡 In Progress | ✅ Done | ⚠️ Blocked

---

## ✅ Completed

### Phase 1: Foundations
- [x] PostgreSQL database schema
- [x] Twelve Data API integration
- [x] FastAPI project structure
- [x] JWT authentication

### Phase 2: Trading Core
- [x] 6 technical indicators (RSI, MACD, SMA, EMA, Bollinger, ATR)
- [x] Signal generation engine (voting system)
- [x] 4 pre-built strategies
- [x] Backtesting engine

### Phase 3: Service Integration
- [x] REST API endpoints
- [x] CORS configuration
- [x] API contracts documented

### Phase 4: Frontend
- [x] Login/Register with JWT
- [x] Dashboard with live signals
- [x] TradingView Lightweight Charts
- [x] Strategies library page
- [x] Backtesting UI
- [x] Trading page (bots, positions, paper account)
- [x] Learn section (5 modules)
- [x] Dark + Glass + Bento theme
- [x] Toast notifications
- [x] Loading skeletons
- [x] Market News (Finnhub)
- [x] Market Sessions display

### Phase 5: Broker Integration (Partial)
- [x] MT5 bridge skeleton (WebSocket server)
- [ ] MT5 EA (Expert Advisor)
- [ ] Real broker connection (HFM demo)
- [ ] Order execution via MT5

### Phase 6: Bot Deployment
- [x] Bot CRUD (create/start/stop/delete)
- [x] Bot scheduler (60s loop)
- [x] Position management (SL/TP auto-close)
- [x] P&L tracking
- [x] Paper trading accounts
- [x] Market hours guard
- [x] Equity/margin updates

### Phase 7: Content + Polish (Partial)
- [x] Market News feed
- [x] Market Sessions display
- [ ] Mobile responsive
- [ ] Bot detail page
- [ ] Symbol-specific news

---

## 🐛 Known Issues / TODO

### Critical (Recently Fixed ✅)
- [x] Connection pool exhaustion
- [x] `update_balance` wrong args in bot_scheduler
- [x] Connection scoping in `update_position`
- [x] Market data staleness in `get_or_fetch_market_data`
- [x] JWT secret hardcoded in `auth.py`
- [x] bcrypt downgrade (sha256_crypt → bcrypt)

### Critical (Open 🔴)
- [x] **`analyze_symbol` bypasses freshness check** — now goes through `get_or_fetch_market_data`
- [x] **Rate limit exposure** — per-symbol cooldown plus one global Twelve Data limiter (8/min, 800/day) in `market_data.py`

### Medium (Open 🟡)
- [x] Wire `strategy_id` to actual strategy logic (`signals.run_strategy`)
- [x] Signals fire on every bar (now crossings only)
- [ ] MT bridge per-client routing (currently broadcasts to all)
- [ ] Move JWT to httpOnly cookie (currently in localStorage)
- [ ] Mobile responsive layout
- [ ] Bot detail page
- [ ] Symbol-specific news

### Low (Open 🟢)
- [ ] Realistic margin formula (currently $100K per lot = 1:1 leverage)
- [ ] Equity curve chart
- [ ] Export trade history
- [ ] `get_latest_price` freshness (may not matter for cache reads)

### Scan fixes (2026-12-10)
- [x] Removed made-up strategy win rates (API returns null until a real backtest; README + Strategies page updated)
- [x] Bot start/stop now check the bot belongs to the caller
- [x] Login required on market-data, signals, indicators, backtest and MT bridge routes
- [x] Global Twelve Data limiter (8/min, 800/day, env-configurable)
- [x] Backtester rewritten (`backtest.py`): bot strategy code, next-bar fills, spread, high/low SL/TP, per-symbol P&L, up to 5,000 candles
- [x] Dashboard: real paper balance, win rate over closed trades
- [x] Favicon file name, market-status dot class, `tsc` unused-variable errors, stray "Bot created!" toast in TradingChart
- [ ] Delete `readme.txt` (junk) and unused `Frontend/src/App.css`
- [x] MT5 risk guard (`risk_guard.py`): kill switch (off by default), DEMO accounts only, symbol allow-list, SL required, lot cap, max positions, daily loss limit
- [x] MT5 executor (`mt5_executor.py`) on the official MetaTrader5 package + owner-only `/api/v1/mt5/status`, `/order`, `/close-all`
- [x] Connection chosen: official MetaTrader5 package (WebSocket bridge no longer started)
- [x] Demo test: /mt5/status connected to HFM demo (DEMO, ZAR)
- [x] Bots: per-bot mode PAPER (default) or MT5 demo; MT5 bots go through risk_guard, one order per candle, owner only
- [x] Frontend API URL configurable (VITE_API_URL in Frontend/.env.local)
- [x] Market data from MT5 (MARKET_DATA_PROVIDER=mt5): candles for bots, charts, signals and backtests; Twelve Data optional
- [ ] Watch the first MT5 demo bot trades; then consider closing MT5 positions on opposite signals

### Strategy upgrade (2026-12-11)
- [x] Bots read 500 candles (was 100)
- [x] New strategies: EMA Trend (5), EMA Pullback (6), SMC Sweep (7) ported from SignalForge; H4 trend filter on M5/M15/H1
- [x] Auto (regime) strategy (8): ADX(14) picks trend vs range setups
- [x] ATR stop mode per bot and in backtests (SL = mult x ATR14, TP = R multiple); results in R
- [x] 5m and 15m timeframes for bots, backtests and charts
- [x] `compare_strategies.py`: all strategies x symbols x timeframes on MT5 history -> Docs/strategy-comparison.md
- [x] Run the comparison on MT5 history (all strategies negative overall; only some 4h setups held up)
- [x] Backtest filters and exits: session, spread/ATR, breakeven, trailing stop, partial TP; gaps through a stop fill at the open
- [x] `holdout_strategies.py`: tune on the older 70%, report on the newest 30% -> Docs/strategy-holdout.md
- [x] Run the held-out test (picked variants overfit: -117R vs baseline +15R; only the spread filter helped, breakeven/trailing/partial hurt)
- [x] Spread filter for live bots (max_spread_atr, 10% of ATR14)
- [ ] Demo-trade from week of 2026-12-14: XAUUSD 4h EMA Pullback + XAUUSD 15m Auto (regime), 0.01 lot, ATR 2.5 / 2R, spread filter; compare live R with the backtest
- [ ] Consider risk-% lot sizing (backtests in R assume equal risk per trade; bots use a fixed lot)

### Housekeeping
- [x] requirements.txt updated
- [x] Backend startup clean
- [x] Auth verification test