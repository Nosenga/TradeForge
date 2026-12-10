### Task: Weekly freshness fix and closed-bar-only data
**Goal:** The freshness check works for every timeframe, including 1w, and callers only ever receive closed candles.
**Branch:** feature/weekly-closed-bars (from feature/utc-candle-timestamps)

**Files allowed to change:** Backend/engine/src/market_data.py, Backend/engine/src/test_utc_timestamps.py

**Out of scope:** any database write, strategies.py, bot_scheduler.py, orders.py, main.py

**Steps:**
1. In _is_data_fresh, stop calling now.floor("1w") and now.floor("1d"). Use "D" for daily. For 1w, compute the start of the current week manually, using Monday 00:00 UTC, then subtract one week for expected_open. Do not guess the week boundary: first verify it by calling the Twelve Data time_series endpoint for EUR/USD with interval 1week, outputsize 3, timezone UTC, and paste the three datetime values. If they don't fall on Mondays, use the boundary they show, and say so in the summary.
2. In get_or_fetch_market_data, return only closed candles. A candle is closed when timestamp + bar length <= now (UTC, naive). Apply this filter to rows from the database and to rows just fetched. Keep the freshness check on the stored rows as it is.
3. Tests, offline, with a fixed now:
   - 1h at 14:48 UTC: the 14:00 candle is excluded; the 13:00 candle is returned
   - 15m at 14:48 UTC: the 14:45 candle is excluded
   - 1w: no exception, and freshness returns True for a candle at the verified week boundary
   - 1d: no exception
4. Run the suite with no flags and env vars unset. Report the count.

**Acceptance:** diff touches only the two allowed files; pytest passes; the step 1 API output is pasted.

**Stop and report** if the weekly labels don't match any simple boundary.