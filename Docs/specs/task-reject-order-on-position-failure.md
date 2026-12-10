### Task: Mark order REJECTED when save_position fails
**Goal:** If save_position fails after the order has been saved and marked FILLED, the order must be marked REJECTED and place_order must return None. The database must never show a FILLED order without a matching position.
**Branch:** feature/reject-order-on-position-failure (from feature/15m-timeframe)

**Files allowed to change:**
- Backend/engine/src/orders.py
- Backend/engine/src/test_orders.py

**Out of scope:**
- save_order, save_position, update_order_status, get_orders, close_position, update_position, and the P&L helpers. Do not change their bodies.
- main.py (it already returns HTTP 500 when place_order returns None)
- The case where update_order_status(FILLED) fails. That is a separate gap, recorded in the summary, not fixed here.
- The stashes and any integration test

**Steps:**
1. In place_order, find these lines inside the `if order_type == "MARKET":` block:
   ```python
           self.positions[position.position_id] = position
           self.save_position(position)
   ```
   Replace them with:
   ```python
           self.positions[position.position_id] = position
           if not self.save_position(position):
               self.positions.pop(position.position_id, None)
               self.orders.pop(order.order_id, None)
               self.update_order_status(order_id=order.order_id, status="REJECTED")
               return None
   ```
   Keep every other line unchanged.
2. In test_orders.py, add one new test named `test_place_order_rejects_order_when_save_position_fails`. It must:
   - set `env.conn.fail_on = ["INSERT INTO positions"]`
   - call `place_order("EURUSD", "BUY", 0.5)` on a new OrderManager(7)
   - assert the return value is None
   - assert some executed statement starts with `UPDATE orders`, and its params contain the string "REJECTED"
   - assert no statement starts with `INSERT INTO positions` as a success (the failure is expected, so assert the insert was attempted and rolled back: `env.conn.rolled_back is True`)
   - assert `mgr.positions == {}` and `mgr.orders == {}`
   Leave all other tests unchanged.

**Acceptance:**
- `python -m pytest` (no flags, DATABASE_URL and TWELVE_DATA_API_KEY unset) reports 36 passed, 7 deselected.
- `git diff` on orders.py shows one removed line and six added lines in the MARKET block, and nothing else.
- The new test file ends with a newline.

**Commit after each step** with a message naming the step.

**Stop and report** if any other test fails, or if the change requires editing a file outside the allowed list.

**Done when:** acceptance checks pass on feature/reject-order-on-position-failure and the diff is posted for review.