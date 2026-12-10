### Task: Pip size for XAUUSD, and testable stop/target calculation
**Goal:** Bots convert stop-loss and take-profit pips using the correct pip size for each symbol. XAUUSD uses 0.01. JPY pairs keep 0.01. All other symbols keep 0.0001 unchanged.
**Branch:** feature/pip-size-gold (from feature/margin-per-symbol)

**Pip rules (use exactly):**
- XAUUSD: 0.01
- Any symbol containing "JPY": 0.01 (existing behaviour)
- Everything else, including BTCUSD: 0.0001 (existing behaviour, unchanged in this task)

**Files allowed to change:**
- Backend/engine/src/bot_scheduler.py: add two module-level helpers and replace the inline pip and stop/target block in _process_bot
- Backend/engine/src/test_pip_size.py (new)

**Out of scope:** margin, P&L, log_bot_event, the signal check, stop_loss_pips and take_profit_pips defaults, BTCUSD pip size, main.py, orders.py.

**Steps:**
1. Add module-level pip_size(symbol) returning 0.01 for XAUUSD and any symbol containing "JPY", otherwise 0.0001. Symbol comparison is case-insensitive.
2. Add module-level compute_stop_and_target(action, price, symbol, stop_loss_pips, take_profit_pips) returning (stop_loss, take_profit). BUY: stop below price, target above. SELL: stop above, target below. Distance = pips × pip_size(symbol).
3. In _process_bot, replace the pip_value lines and the if action == 'BUY' / else block with a single call to compute_stop_and_target. Keep the place_order call unchanged.
4. Write test_pip_size.py, offline, stubbing database, market_data and strategies the same way test_bot_logging.py does. Tests:
   - pip_size("XAUUSD") == 0.01; pip_size("USDJPY") == 0.01; pip_size("EURUSD") == 0.0001
   - BUY XAUUSD @2000.00, 50 SL pips, 100 TP pips → stop 1999.50, target 2001.00
   - SELL XAUUSD @2000.00, 50 SL pips, 100 TP pips → stop 2000.50, target 1999.00
   - BUY EURUSD @1.1000, 50 SL pips, 100 TP pips → stop 1.0950, target 1.1100
   - BUY USDJPY @150.00, 50 SL pips, 100 TP pips → stop 149.50, target 151.00
   Tolerance 0.0001.
5. Change nothing else.

**Acceptance:**
- python -m pytest passes with no flags. Report the count: previous total plus the new tests.
- git diff on bot_scheduler.py touches only the two helpers and the replaced block in _process_bot.
- git grep -n "pip_value" -- Backend/engine/src returns no output.

**Stop and report** if the stop/target block in _process_bot differs from what is described here.