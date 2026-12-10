### Task: Verify and harden automatic stop-loss and take-profit closing
**Goal:** Open bot positions close exactly once when price crosses their stop or target, at the observed price, and a failed close is never reported as successful.
**Branch:** feature/sl-tp-close (from feature/15m-timeframe)

**Rules to test (existing behaviour, must be preserved):**
- BUY closes when price <= stop_loss (reason starts "SL hit") or price >= take_profit (reason starts "TP hit"). Stop is checked first.
- SELL closes when price >= stop_loss ("SL hit") or price <= take_profit ("TP hit"). Stop is checked first.
- Equal to the stop or target level counts as hit.
- Exit price is the observed current price, not the stop or target level. A gap through the stop fills at the observed price. This is intentional and must be documented in a test.
- A position with no stop_loss or no take_profit is never closed by that side.
- If no price data is returned for the symbol, the position is skipped: no update, no close.
- After a close, the realised pnl read from the database is added to bot.daily_loss.
- update_equity is called once per tick, after the position loop.

**Files allowed to change:**
- Backend/engine/src/bot_scheduler.py: only inside _manage_open_positions, only the block that calls OrderManager.close_position and the code after it
- Backend/engine/src/test_sl_tp_close.py (new)

**Required code change:**
Replace the unchecked call with:
```python
closed = OrderManager.close_position(
    position_id=position['position_id'],
    exit_price=current_price,
    reason=close_reason
)
if not closed:
    print(f"❌ Bot {bot.bot_id}: close failed for {position['position_id']}, will retry next tick")
    continue
print(f"💰 Bot {bot.bot_id}: Closed {position['symbol']} — {close_reason}")
```
Keep the existing pnl read and daily_loss update after it, unchanged. The `continue` is inside the per-position loop; confirm it sits in that loop before editing.

**Out of scope:**
- Stop and target placement (compute_stop_and_target), pip sizes, margin, log_bot_event, the signal check, the kill switch
- OrderManager methods, paper_account.py, main.py, database.py
- Any change to what counts as a hit

**Steps:**
1. Read _manage_open_positions and confirm the loop structure before editing.
2. Make the required change above. Nothing else in the file changes.
3. Write test_sl_tp_close.py, fully offline, stubbing database, market_data and strategies the same way test_bot_logging.py does. Monkeypatch OrderManager.get_positions, update_position and close_position with recording fakes, and monkeypatch bot_scheduler.db_connection with a fake returning a pnl row where needed. Tests:
   - BUY entry 1.1000, sl 1.0950, tp 1.1100, price 1.0940 → one close, reason starts "SL hit", exit_price 1.0940
   - BUY same position, price 1.1110 → one close, reason starts "TP hit"
   - BUY same position, price 1.1000 → no close; update_position called once with 1.1000
   - BUY price exactly 1.0950 (equals sl) → closes as SL
   - SELL entry 1.1000, sl 1.1050, tp 1.0900, price 1.1060 → one close, "SL hit"
   - SELL same position, price 1.0890 → one close, "TP hit"
   - BUY sl 1.0950, price 1.0900 (gap through stop) → exit_price is 1.0900, not 1.0950
   - Position with stop_loss None and take_profit None, price far outside range → no close
   - No price data (get_or_fetch returns []) → no update_position, no close
   - close_position returns False → no daily_loss change, no "Closed" line printed, loop continues to the next position
   - Closed trade with pnl -50.0 → bot.daily_loss == -50.0 after the tick
   - update_equity called exactly once per tick, with used_margin equal to OrderManager.total_used_margin of the positions left open
4. Do not call any database, network or server.

**Acceptance:**
- python -m pytest (no flags, DATABASE_URL and TWELVE_DATA_API_KEY unset) passes. Report the count: previous 69 plus the new tests.
- git diff on bot_scheduler.py touches only the close block in _manage_open_positions.
- Paste the output of the new tests run against the unmodified code first, so we know which ones catch the close-result bug (expect the close_position False test to fail before the fix).

**Stop and report** if the loop structure differs from what's described, or if any test needs a real database.