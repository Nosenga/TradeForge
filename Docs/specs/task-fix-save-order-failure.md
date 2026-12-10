### Task: Stop place_order when save_order fails
**Goal:** place_order must not open a position when its order was not saved to the database. Today it ignores save_order's return value, so a failed INSERT still produces a FILLED order and a position with no matching row.
**Branch:** feature/fix-save-order-failure (from feature/15m-timeframe)

**Files allowed to change:**
- Backend/engine/src/orders.py
- Backend/engine/src/test_orders.py

**Out of scope:**
- main.py (it already returns HTTP 500 when place_order returns None)
- save_order, save_position, update_order_status, get_orders, close_position, update_position, and the P&L helpers
- A failed save_position after a successful save_order. That is a separate gap and is recorded in the summary, not fixed here.
- The stashes and any integration test

**Steps:**
1. In place_order, change the call `self.save_order(order)` so its return value is checked. Insert these lines in place of it, before `self.orders[order.order_id] = order`:
   ```python
   if not self.save_order(order):
       return None
   ```
   Keep every other line unchanged.
2. In test_orders.py, replace the test `test_place_order_continues_after_save_order_failure` with `test_place_order_returns_none_when_save_order_fails`. It must assert:
   - the return value is None
   - no statement starting with `INSERT INTO positions` was executed
   - no statement containing `UPDATE orders` was executed
   - the manager's `orders` and `positions` dicts are empty
   - the connection was rolled back
   Remove the comment block that describes the old behaviour.
3. Leave all other tests unchanged. The test count must stay the same.

**Acceptance:**
- `python -m pytest` (no flags, DATABASE_URL and TWELVE_DATA_API_KEY unset) reports 35 passed, 7 deselected.
- `git diff -- Backend/engine/src/orders.py` shows one changed line and two added lines, and nothing else.
- `git diff --stat` lists only orders.py and test_orders.py.

**Commit after each step** with a message naming the step.

**Stop and report** if any other test fails, or if the change requires editing a file outside the allowed list.

**Done when:** acceptance checks pass on feature/fix-save-order-failure and the diff is posted for review.