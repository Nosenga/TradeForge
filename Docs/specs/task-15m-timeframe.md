# Task: Add 15m timeframe

**Goal:** Support 15m candles end to end in the data layer, with per-timeframe candle limits.

**Branch:** feature/15m-timeframe

**Files allowed to change:**
- Backend/engine/src/market_data.py
- Backend/engine/src/config.py (only if a default limit table belongs there)
- Backend/engine/src/test_files_py/ (new or updated test files only)

**Out of scope:**
- orders.py, paper_account.py, any risk or stop logic
- strategies.py and signals.py logic (no behaviour change)
- API schema, frontend, .env (never read or edit .env)

**Steps:**
1. In TWELVEDATA_INTERVAL_MAP, add "15m": "15min".
2. In TIMEFRAME_SECONDS, add "15m": 900.
3. Add a default candle-limit lookup: 15m: 500, 1h: 200, 4h: 200, 1d: 90, 1w: 200. Keep the existing 1d cap of 90 unchanged.
4. Use this lookup only when the caller does not pass an explicit limit. Do not change existing call sites.
5. Add tests:
   - interval mapping returns "15min" for 15m
   - freshness check treats a 15m candle older than about two bars as stale
   - default limit selection returns the values above
   - an unknown timeframe still falls back to current behaviour

**Acceptance:**
- All existing tests pass.
- The new tests pass.
- `git diff` touches only the allowed files.
- No change to order code.

**Done when:** the acceptance checks pass on feature/15m-timeframe, and the diff summary is posted for review before merging.

**Notes for the executor:**
- Do not call the Twelve Data API from tests. Mock the HTTP call.
- Commit after each numbered step so a stopped run can resume.
- If a step needs a file outside the allowed list, stop and report instead of editing it.
