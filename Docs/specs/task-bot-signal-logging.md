### Task: Fix bot signal logging so bots can place orders
**Goal:** _process_bot reaches order placement when a signal is actionable. Today a TypeError aborts every tick that has a signal dict.
**Branch:** feature/bot-signal-logging (from feature/15m-timeframe)

**Files allowed to change:**
- Backend/engine/src/bot_scheduler.py (two changes only)
- Backend/engine/src/test_bot_logging.py (new)

**Out of scope:** the margin block in _manage_open_positions, analyze_symbol, pip sizes, main.py, orders.py, paper_account.py. Do not start any bot.

**Steps:**
1. Add @staticmethod directly above `def log_bot_event(...)`. Do not change its body or any call site.
2. Change `if signal and 'error' is not signal:` to `if signal and 'error' not in signal:`.
3. Write test_bot_logging.py, fully offline. Stub every module bot_scheduler imports that touches the database or network (database, market_data, strategies) with sys.modules before importing it, the same way test_orders.py does. Tests:
   - `log_bot_event(1, 7, "SIGNAL", "msg", symbol="EURUSD", details={"a": 1})` raises nothing and executes an INSERT INTO bot_logs whose params are (1, 7, "SIGNAL", "EURUSD", "msg", '{"a": 1}').
   - `log_bot_event(1, 7, "INFO", "msg")` with four positional arguments works.
   - Calling `_process_bot` with analyze_symbol stubbed to return {"error": "x"} writes no SIGNAL row.
   - Calling `_process_bot` with analyze_symbol stubbed to return a BUY dict above confidence reaches place_order (stub it and assert it is called once).
4. Change nothing else.

**Acceptance:**
- python -m pytest (no flags, DATABASE_URL and TWELVE_DATA_API_KEY unset) passes. Report the count: previous 48 plus the new tests.
- git diff on bot_scheduler.py shows exactly the two changes.
- Pasting the failing output of the new test on the unmodified code is required, so we know it caught the bug.

**Stop and report** if a call site would need changing, or if the test cannot run offline.