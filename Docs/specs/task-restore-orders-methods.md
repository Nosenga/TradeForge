**Files allowed to change:**
- Backend/engine/src/orders.py
- Backend/engine/src/test_orders.py (new)

**Out of scope:**
- save_order, update_position, get_positions, close_position: keep exactly as they are on main
- The module-level constants and helpers (CONTRACT_SIZE, LEVERAGE, get_pnl_multiplier, calc_pnl) on main. Do not restore older versions of them.
- main.py, bot_scheduler.py, database.py, paper_account.py, market_data.py, signals.py, strategies.py
- The git stashes. Do not pop, apply, or drop any stash.

**Steps:**
1. Read the pre-regression source: `git show cb224ec^:Backend/engine/src/orders.py`
2. Restore the `Order` and `Position` class definitions verbatim, in the position where the placeholder comment `#... Keep your Order and Position classes exactly as they are...` currently sits. Use the pre-regression definitions unchanged.
3. Restore `get_orders`, `save_position`, and `place_order` from the pre-regression source, verbatim, replacing the placeholder comment `# get_orders and save_position stay same as yours...`.
4. `place_order` must return an Order with the attributes main.py reads: order_id, symbol, action, lot_size, status, filled_price, created_at. Confirm this by reading main.py lines 787 to 840.
5. If the restored code calls a helper, constant, or method with a signature that differs from main's, change only the call inside the restored method, and list each change in the summary. Do not change the helper.
6. Check `git diff main -- Backend/engine/src/orders.py`. Expected: the placeholder comments removed, the Order and Position classes added, and the three methods added. No other lines changed.
7. Write test_orders.py with offline tests. Stub `database` and `paper_account` with `sys.modules` before importing `orders`, the same way test_15m_timeframe.py isolates imports. Do not import main.py, which runs table creation at import time.

**Acceptance:**
- `python -m pytest` (no flags) passes with DATABASE_URL and TWELVE_DATA_API_KEY unset. The new tests make no database or network calls.
- `git diff main -- Backend/engine/src/orders.py` shows only the additions and placeholder removals listed above.
- The `get_orders`, `save_position`, and `place_order` names appear in OrderManager, and `Order` and `Position` are defined at module level.
- Do not run the import check `from orders import OrderManager` outside pytest. Importing `database` can open a connection pool.