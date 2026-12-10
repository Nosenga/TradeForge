### Task: Per-symbol margin for open positions
**Goal:** Used margin = notional in USD / leverage, per symbol. Replaces the flat 100,000 per lot in bot_scheduler and removes the unused calc_used_margin.
**Branch:** feature/margin-per-symbol (from feature/bot-signal-logging)

**Margin rules (use exactly):**
- Units per lot: EURUSD, AUDUSD, GBPUSD, USDJPY, USDCAD = 100000. XAUUSD = 100. BTCUSD = 1.
- If the base currency is USD (USDJPY, USDCAD): notional = lots × units.
- Otherwise (EURUSD, AUDUSD, GBPUSD, XAUUSD, BTCUSD): notional = lots × units × price.
- margin = notional / LEVERAGE, where LEVERAGE is the existing constant in orders.py (100).
- Any other symbol: ValueError("Unsupported symbol for margin: <symbol>").

**Files allowed to change:**
- Backend/engine/src/orders.py: add calc_margin and OrderManager.total_used_margin
- Backend/engine/src/bot_scheduler.py: only the margin block at the end of _manage_open_positions
- Backend/engine/src/paper_account.py: delete calc_used_margin only
- Backend/engine/src/verify_fixes.py: delete the file (stale: asserts the old formula and crashes on GBPJPY)
- Backend/engine/src/test_margin.py (new)

**Out of scope:** P&L functions, update_equity, update_balance, log_bot_event, the signal logic, pip sizes, main.py.

**Steps:**
1. In orders.py, below calc_pnl, add calc_margin(symbol, lots, price, leverage=LEVERAGE) implementing the rules above.
2. Add a staticmethod OrderManager.total_used_margin(positions) that sums calc_margin over each position, using current_price, falling back to entry_price when current_price is None. Let ValueError propagate.
3. In bot_scheduler._manage_open_positions, replace the MARGIN_PER_STANDARD_LOT calculation with a call to OrderManager.total_used_margin(positions_after). Keep the update_equity call and its try/except. Update the comment. Change nothing else.
4. Delete calc_used_margin from paper_account.py.
5. Delete verify_fixes.py.
6. Run `git grep -n "calc_used_margin\|MARGIN_PER_STANDARD_LOT" -- Backend/engine/src`. Expect no output.
7. test_margin.py, offline, with these expected values (tolerance 0.01):
   - EURUSD 1 lot @1.10 → 1100.00
   - EURUSD 0.01 lot @1.10 → 11.00
   - XAUUSD 1 lot @2000 → 2000.00
   - AUDUSD 1 lot @0.66 → 660.00
   - GBPUSD 1 lot @1.35 → 1350.00
   - USDJPY 1 lot @150 → 1000.00
   - USDCAD 1 lot @1.35 → 1000.00
   - BTCUSD 0.01 lot @50000 → 5.00
   - EURUSD 1 lot @1.10 with leverage=50 → 2200.00
   - GBPJPY → ValueError
   - total_used_margin of EURUSD 0.1 @1.10 plus XAUUSD 0.01 @2000 → 130.00

**Acceptance:**
- python -m pytest passes with no flags. Report the count.
- git diff shows only the listed changes. The bot_scheduler diff touches only the margin block.
- The grep in step 6 is empty.

**Stop and report** if a position is missing both current_price and entry_price.