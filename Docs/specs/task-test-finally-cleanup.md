### Task: Make test cleanup robust
**Goal:** If one close request fails during cleanup, the remaining test-created positions are still closed and the failure is reported. No test should leave a position open because an earlier close failed.
**Branch:** feature/test-finally-cleanup (from feature/test-cleanup)

**Files allowed to change:**
- Backend/engine/src/test_trade.py
- Backend/engine/src/test_paper_trading.py

**Out of scope:**
- Any non-test file, including orders.py, bot_scheduler.py, database.py, main.py, and the stashed executor changes
- .env and any file containing credentials
- Assertions in the main test body (do not weaken or remove them)
- Adding new tests or changing which orders are placed

**Steps:**
1. In both files, extract the cleanup logic from the `finally` block into a helper function named `close_test_positions(base_url, headers, initial_position_ids)`.
2. Inside the helper:
   - Fetch the current positions. If that fetch fails, record the failure and return it. Do not call close.
   - For each position not in `initial_position_ids`, attempt the close request in its own try/except.
   - Catch `requests.RequestException` and `requests.HTTPError` per position. Record the position_id and the error text. Continue to the next position.
   - Do not stop the loop on the first failure.
   - Return a list of failures, empty if all closes succeeded.
3. In the `finally` block, call the helper. If the returned list is not empty, raise `AssertionError` with the list of failed position IDs, so the test fails visibly. Do this only after every close has been attempted.
4. Do not change the order of operations in the test body.
5. Add one unit test per file, offline, that mocks `requests.get` and `requests.post` and verifies:
   - when the first close fails with HTTPError, the second position is still closed
   - a position that was open before the test is never closed
   - a fetch failure returns without calling close
   Mark these as plain unit tests, not integration.
6. Keep existing integration gating and skip logic unchanged.

**Acceptance:**
- `python -m pytest` (no flags) passes, including the new offline tests, and makes no network calls.
- `python -m pytest --co -m integration` collects the same integration tests as before.
- `git diff` touches only the two allowed files.
- Assertions in the test bodies are unchanged. Verify with `git diff` that no `assert` line was removed.

**Commit after each step** with a message naming the step.

**Stop and report** if a step needs a file outside the allowed list, or if the new unit tests need a real server to run. Do not edit those files.

**Done when:** the acceptance checks pass on feature/test-finally-cleanup and the diff summary is posted for review.