### Task: Per-symbol P&L for paper positions
**Goal:** P&L for every paper position is calculated from its symbol's contract size and quote currency, and reported in USD. Unsupported symbols fail closed instead of guessing.
**Branch:** feature/pnl-per-symbol (from feature/15m-timeframe)

**Contract rules (use exactly these):**
- EURUSD, AUDUSD: 100,000 base units per lot. Quote is USD, so P&L is already USD.
- USDJPY: 100,000 base units per lot. P&L is in JPY, so convert to USD by dividing by the exit price.
- USDCAD: 100,000 base units per lot. P&L is in CAD, so convert to USD by dividing by the exit price.
- XAUUSD: 100 troy ounces per lot. Quote is USD, so P&L is already USD.
- BTCUSD: leave unchanged for now. Current behaviour is 1 unit per lot. Do not change it in this task; it needs a decision first.
- Any other symbol: raise ValueError("Unsupported symbol for P&L: <symbol>").

**Files allowed to change:**
- Backend/engine/src/orders.py (only get_pnl_multiplier, calc_pnl, and the two P&L lines in update_position and close_position)
- Backend/engine/src/test_pnl.py (new)

**Out of scope:**
- paper_account.py, including calc_used_margin (margin is a separate Phase 1 task)
- main.py, bot_scheduler.py, market_data.py, database.py
- Any change to stored data. There are zero positions in the database, so no migration is needed.
- BTCUSD behaviour
- The stashes and integration tests

**Steps:**
1. Replace get_pnl_multiplier and calc_pnl so they implement the contract rules above. calc_pnl gains an exit_price argument used for the USD conversion. Keep the signature order (action, entry, current, lots, symbol) and add exit_price as the last keyword argument with a default of None. If a non-USD-quoted symbol is called with exit_price=None, raise ValueError.
2. In update_position and close_position, call calc_pnl with the same current or exit price. If calc_pnl raises ValueError, print the error, roll back if a transaction is open, and return False before writing anything.
3. Run `git grep -n "100000" -- Backend/engine/src` and paste the output in your summary. Do not change any line outside orders.py. Report each match.
4. Write test_pnl.py with offline tests (no database, no network). Use these hand-calculated cases, tolerance 0.01:
   - EURUSD BUY 1 lot, 1.1000 to 1.1050: +500.00
   - EURUSD SELL 1 lot, 1.1000 to 1.1050: -500.00
   - XAUUSD BUY 1 lot, 2000.00 to 2010.00: +1000.00
   - AUDUSD SELL 0.5 lot, 0.6600 to 0.6550: +250.00
   - USDJPY BUY 1 lot, 150.00 to 151.00: +662.25 (100000 / 151)
   - USDCAD SELL 1 lot, 1.3500 to 1.3450: +371.75 (500 / 1.3450)
   - Unsupported symbol "GBPJPY": ValueError
   - USDJPY with exit_price=None: ValueError
5. Confirm update_position and close_position return False and write nothing when the symbol is unsupported.

**Acceptance:**
- python -m pytest (no flags, DATABASE_URL and TWELVE_DATA_API_KEY unset) passes, with the existing 36 tests plus the new ones.
- git diff -- Backend/engine/src/orders.py touches only the functions listed in Step 1 and the two call sites in Step 2.
- The git grep output from Step 3 is included in the summary.

**Commit after each step** with a message naming the step.

**Stop and report** if any step needs a file outside the allowed list, or if the rules above conflict with what the code does.

**Done when:** acceptance checks pass on feature/pnl-per-symbol and the diff is posted for review.