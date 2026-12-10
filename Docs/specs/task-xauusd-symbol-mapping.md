### Task: Map XAUUSD to XAU/USD for Twelve Data
**Goal:** format_symbol_for_api converts XAUUSD to XAU/USD. No other symbol changes.
**Branch:** feature/15m-timeframe (commit directly, as with the previous task)

**Files allowed to change:**
- Backend/engine/src/market_data.py (format_symbol_for_api only)
- Backend/engine/src/test_utc_timestamps.py (add one test function)

**Out of scope:** everything else in market_data.py, the database, the bot, the API, the .env file.

**Steps:**
1. Read format_symbol_for_api. Confirm XAU is not in the forex list, so XAUUSD currently falls through and is returned unchanged.
2. Add an explicit rule: if the symbol is XAUUSD, return XAU/USD. Place it before the forex check. Do not add XAU to the forex list.
3. Add test_format_symbol_for_api_maps_gold_and_leaves_others_alone with these asserts:
   - "XAUUSD" -> "XAU/USD"
   - "xauusd" -> "XAU/USD"
   - "EURUSD" -> "EUR/USD"
   - "USDJPY" -> "USD/JPY"
   - "BTCUSD" -> "BTC/USD"
4. Run the full suite with DATABASE_URL and TWELVE_DATA_API_KEY unset.

**Acceptance:**
- git --no-pager diff --stat touches only market_data.py and test_utc_timestamps.py.
- Full suite passes. Report the count (expected 96 passed, 7 deselected).
- Paste the new function body.

**Stop and report** if XAU/USD is already handled somewhere else in the file, or if any existing test fails.