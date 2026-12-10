### Task: Clean up test suite
**Goal:** Make `pytest` run a fast, offline unit suite by default. Server-dependent and live-API tests are marked and skipped unless requested.
**Branch:** feature/test-cleanup (from feature/15m-timeframe)

**Files allowed to change:**
- Backend/engine/pytest.ini (new)
- Backend/engine/src/test_auth.py
- Backend/engine/src/test_cooldown.py
- Backend/engine/src/test_cooldown_v2.py
- Backend/engine/src/test_freshness.py
- Backend/engine/src/test_strategies.py
- Backend/engine/src/test_bot.py
- Backend/engine/src/test_news.py
- Backend/engine/src/test_paper_trading.py
- Backend/engine/src/test_trade.py
- Backend/engine/src/test_env.py
- Backend/engine/src/test_crossings.py (markers only)
- Backend/engine/src/test_15m_timeframe.py (markers only)

**Out of scope:**
- Any non-test source file (market_data.py, orders.py, database.py, bot_scheduler.py, main.py, strategies.py, signals.py)
- .env and any file containing secrets
- The stash (executor changes) stays untouched
- Do not add new features

**Steps:**
1. Create pytest.ini in Backend/engine:
   [pytest]
   pythonpath = src
   testpaths = src
   markers =
       integration: needs a running server or live API/DB credentials
   addopts = -m "not integration"
2. Rewrite these as pytest test functions with no import-time side effects:
   - test_cooldown.py, test_cooldown_v2.py: mock fetch_ohlcv and time.time; assert the cooldown blocks a second fetch within COOLDOWN_SECONDS and allows one after.
   - test_freshness.py: mock fetch_ohlcv and get_market_data; assert fresh and stale cases.
   - test_strategies.py: mock get_or_fetch_market_data with fixed candles; assert analyze_symbol returns the expected structure.
   - test_auth.py: unit-test password hashing and token creation without the database. Any test that needs the database goes in step 3.
3. Mark as integration (@pytest.mark.integration) and skip gracefully when the server or credentials are absent:
   - test_bot.py, test_news.py, test_paper_trading.py, test_trade.py (they call localhost:8000)
   - test_env.py (needs DATABASE_URL)
   Use pytest.skip with a clear reason when the required env var or server is missing.
4. Do not call the Twelve Data, Finnhub, or FMP APIs from any unit test. Mock every HTTP call.
5. Remove module-level print and network calls from every file.

**Acceptance:**
- `python -m pytest` (from Backend/engine, with no flags) runs offline, passes, and finishes in under 30 seconds.
- `python -m pytest -m integration` runs the integration tests; skipped tests are reported, not errors.
- All 15 tests from baseline_unit.txt still pass.
- git diff touches only the allowed files.

**Commit after each step** with a message naming the step.

**Stop and report** if a step needs a file outside the allowed list. Do not edit it.

**Done when:** acceptance checks pass on feature/test-cleanup and the diff summary is posted for review.