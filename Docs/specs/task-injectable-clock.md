\### Task: Injectable clock and no forming-candle refetch loop

\*\*Goal:\*\* Every time-dependent test controls the clock it depends on, and a forming candle does not cause a refetch on every call.

\*\*Branch:\*\* feature/weekly-closed-bars (continue on the current branch)



\*\*Files allowed to change:\*\* Backend/engine/src/market\_data.py, Backend/engine/src/test\_utc\_timestamps.py, Backend/engine/src/test\_freshness.py (delete the stale cache test only, or rewrite it to inject the clock)



\*\*Out of scope:\*\* database writes, strategies.py, bot\_scheduler.py, orders.py, main.py



\*\*Steps:\*\*

1\. Add `\_utc\_now()` in market\_data.py returning a naive UTC pd.Timestamp. Replace every direct call to pd.Timestamp.now or utcnow in that file with `\_utc\_now()`.

2\. In tests, replace the utcnow patch with `monkeypatch.setattr(market\_data, "\_utc\_now", lambda: fixed\_now)`. Assert the test fails if the code reads any other clock.

3\. In get\_or\_fetch\_market\_data, read `limit + 1` rows from the database, filter closed candles, then trim to `limit`. Apply the same trim to fetched rows.

4\. Add a test: 100 stored rows, one of them forming, limit 100 → no fetch call.

5\. Run the full suite with DATABASE\_URL and TWELVE\_DATA\_API\_KEY unset.



\*\*Acceptance:\*\* full suite passes with no failures; git diff touches only the allowed files; test count reported.



\*\*Stop and report\*\* if the stale cache test cannot be made deterministic without changing other files.

