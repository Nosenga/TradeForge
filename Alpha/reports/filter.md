# A market filter: fear jump

When the VIX goes from not high to high, the core holds CASH for 5 trading days from the next open. High means above the median of its values in the 365 calendar days before, and a value counts from the first trading day after its date. If it turns high again while the filter is on, the 5 days start over. Otherwise the core holds USA100 above its 200-day line and XAUUSD below it. Sleeves aren't affected.

It passed.

## Training

- Without it: +8.2% a year, worst drop 28.6%, return per drawdown 0.287, 11.4 trades a year
- With it: +11.8% a year, worst drop 25.4%, return per drawdown 0.463, 16.3 trades a year
- The filter was on for 111 days in 18 stretches

Days it was on: 2022-01-07 to 2022-01-13, 2022-01-17 to 2022-01-21, 2022-04-07 to 2022-04-13, 2022-08-03 to 2022-08-09, 2022-08-24 to 2022-09-05, 2022-09-14 to 2022-09-20, 2022-11-11 to 2022-11-17, 2023-03-14 to 2023-03-27, 2023-09-28 to 2023-10-11, 2023-10-17 to 2023-10-26, 2024-02-15 to 2024-02-28, 2024-03-12 to 2024-03-18, 2024-04-04 to 2024-04-12, 2024-05-31 to 2024-06-06, 2024-07-19 to 2024-07-25, 2024-11-18 to 2024-11-22, 2024-12-18 to 2024-12-24, 2024-12-30 to 2024-12-31

## Locked test

- Without it: +2.0% a year, worst drop 26.4%, return per drawdown 0.076, 16.5 trades a year
- With it: +2.1% a year, worst drop 21.6%, return per drawdown 0.099, 22.5 trades a year
- The filter was on for 118 days in 16 stretches

Days it was on: 2025-01-02 to 2025-01-06, 2025-01-29 to 2025-02-04, 2025-02-24 to 2025-02-28, 2025-06-16 to 2025-06-20, 2025-08-05 to 2025-08-13, 2025-10-09 to 2025-10-20, 2025-10-31 to 2025-11-06, 2025-12-19 to 2025-12-26, 2026-01-21 to 2026-01-27, 2026-02-03 to 2026-02-11, 2026-05-06 to 2026-05-25, 2026-06-09 to 2026-06-15, 2026-06-19 to 2026-06-30, 2026-07-21 to 2026-07-31, 2026-09-14 to 2026-09-23, 2026-10-20 to 2026-11-13
