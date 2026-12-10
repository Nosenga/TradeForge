### Task: UTC candle timestamps and a freshness check that rejects future or stale candles
**Goal:** Every stored candle's timestamp is its UTC open time. The freshness check refuses candles that are in the future or older than the most recent closed bar, so decisions are never made on the wrong candle.
**Branch:** feature/utc-candle-timestamps (from feature/15m-timeframe)

**Files allowed to change:**
- Backend/engine/src/market_data.py
- Backend/engine/src/test_utc_timestamps.py (new)

**Out of scope:**
- Deleting or rewriting any existing row in market_data. Repair is a separate task that needs your approval.
- bot_scheduler.py, orders.py, paper_account.py, main.py, database.py
- Weekend and market-hours handling (Phase 2 item 7)
- Any change to strategy logic

**Steps:**
1. Read-only investigation, not committed. Write a script to TEMP that calls Twelve Data time_series for EURUSD, 1h, outputsize 3, and prints: the meta block (especially exchange_timezone and any timezone field), and the first two datetime strings. Paste the output before any code change. Do not guess the timezone.
2. In fetch_ohlcv, request UTC explicitly (timezone="UTC" in the params, if the meta shows the response is not already UTC). Parse the datetime as naive UTC. The request-parameter change must be covered by a test that mocks requests.get and asserts the timezone parameter.
3. Replace the freshness check with _is_data_fresh(db_data, timeframe, now=None), where now defaults to the current UTC time. For a timeframe of length L:
   - expected_open = floor(now, L) - L (the open time of the most recent closed bar)
   - stale if latest_ts < expected_open
   - stale if latest_ts > now + 1 minute (future-dated: always an error)
   Keep the existing behaviour that the newest row is first; add a test that asserts get_market_data returns newest first, and document it in the function docstring.
4. get_or_fetch_market_data must refetch when _is_data_fresh is False, subject to the existing cooldown. Do not return cached rows that fail the check.
5. Report, do not fix: run a read-only query that counts rows per symbol and timeframe where timestamp > now() + 1 hour. Paste the counts. These rows are the repair list.

**Tests (offline, fixed clock via the now parameter, fetch_ohlcv mocked):**
- 1h, now 18:21 UTC, latest 17:00 → fresh
- 1h, now 18:21 UTC, latest 16:00 → stale
- 1h, now 18:21 UTC, latest 04:00 next day → stale (future)
- 1h, now 18:00:30 UTC, latest 17:00 → fresh (the 18:00 bar is not due yet)
- 15m, now 18:21 UTC, latest 18:00 → fresh; latest 17:30 → stale
- get_or_fetch with a stale cache calls fetch_ohlcv once; with a fresh cache it does not
- fetch_ohlcv requests timezone UTC

**Acceptance:**
- python -m pytest (no flags, DATABASE_URL and TWELVE_DATA_API_KEY unset) passes. Report the count.
- git diff touches only market_data.py and the new test file.
- The step 1 output and the step 5 counts are pasted in the summary.

**Stop and report** if the API response shows the timestamps are not in a fixed timezone, or if the investigation shows a different cause than described.