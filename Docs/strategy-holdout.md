# Held-out strategy test on MT5 history

Generated 2026-12-11 18:51 UTC by `holdout_strategies.py` in 18.4 min. No orders were placed.

Method: each history is split by time. Variants are chosen on the older 70% (tuning) and judged only on the newest 30% (test), which played no part in the choice. ATR stop 2.5 x ATR14, entry at the next candle's open, spread charged, stop first if a candle touches several levels, no commission or swap. Results in R (multiples of the amount risked).

How to read it: **t** is average R divided by its standard error. Around 2 or more is unlikely to be pure luck for ONE test, but 80 combinations were tested here, so about 2 could reach t 2 by chance alone. Under 30 trades means nothing; under 100 is a weak sign. **Market move %** is the price change over the test period: trend strategies on a market that rose strongly mostly made money from buys (see Buy R / Sell R).

## Summary

- Picked variants on the held-out data: 4203 trades, **-117.1R** (-0.028R per trade)
- Plain baseline on the same data: 4028 trades, **+14.9R** (+0.004R per trade)
- Combinations positive in both tuning and test with 30+ test trades: **14 of 80**, of which 3 have t >= 2

## Does each filter or exit help? (all combinations, no picking)

| Variant | Tuning avg R | Test trades | Test avg R | Test total R | Runs positive on test |
|---|---|---|---|---|---|
| base | -0.071 | 4028 | +0.004 | +14.9 | 41 of 80 |
| session | -0.060 | 2906 | +0.004 | +10.6 | 37 of 80 |
| spread | -0.006 | 2030 | +0.063 | +127.0 | 30 of 80 |
| be1 | -0.079 | 4643 | -0.019 | -89.6 | 35 of 80 |
| trail | -0.056 | 6325 | -0.050 | -313.6 | 32 of 80 |
| partial_be | -0.085 | 4643 | -0.031 | -142.5 | 33 of 80 |
| ses_spr | -0.021 | 1472 | +0.022 | +31.8 | 25 of 80 |
| ses_spr_be1 | -0.023 | 1648 | -0.022 | -35.5 | 15 of 80 |
| ses_spr_trail | +0.009 | 2019 | -0.015 | -29.5 | 19 of 80 |
| ses_spr_partial | -0.015 | 1648 | -0.030 | -48.9 | 17 of 80 |

## Held up out of sample (30+ test trades, positive in tuning and test)

| Strategy | Symbol | TF | Picked on tuning | Tuning avg R | Test period | Test trades | Win % | PF (R) | Test total R | Test avg R | t | Max DD (R) | Buy R / Sell R | Baseline test avg R | Market move % | Note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EMA Pullback | XAUUSD | 4h | spread | 0.058 | 2023-09-15 to 2026-12-11 | 81 | 48.1 | 1.86 | 36.0 | 0.444 | 2.65 | 5.0 | 36.0 / 0.0 | 0.444 | 94.6 | small sample |
| EMA Pullback | XAUUSD | 5m | base | 0.108 | 2026-11-11 to 2026-12-11 | 57 | 49.1 | 1.93 | 27.0 | 0.474 | 2.36 | 9.0 | 0 / 27.0 | 0.474 | -6.5 | small sample |
| Auto (regime) | XAUUSD | 15m | trail | 0.003 | 2026-09-11 to 2026-12-11 | 105 | 46.7 | 1.98 | 32.1 | 0.306 | 2.31 | 4.8 | -0.3 / 32.4 | 0.262 | -14.4 |  |
| Auto (regime) | XAUUSD | 4h | spread | 0.206 | 2023-09-15 to 2026-12-11 | 95 | 43.2 | 1.52 | 28.0 | 0.294 | 1.92 | 8.0 | 33.0 / -5.0 | 0.294 | 94.6 | small sample |
| EMA Trend | XAUUSD | 4h | base | 0.194 | 2023-09-15 to 2026-12-11 | 41 | 41.5 | 1.42 | 10.0 | 0.244 | 1.04 | 7.0 | 5.0 / 5.0 | 0.244 | 94.6 | small sample |
| EMA Pullback | BTCUSD | 15m | trail | 0.038 | 2026-10-10 to 2026-12-11 | 122 | 41.8 | 1.36 | 14.8 | 0.122 | 1.02 | 13.0 | -2.0 / 16.8 | 0.336 | -43.4 |  |
| Auto (regime) | BTCUSD | 5m | session | 0.065 | 2026-11-20 to 2026-12-11 | 36 | 41.7 | 1.43 | 9.0 | 0.25 | 1.0 | 9.0 | 0 / 9.0 | 0.21 | -20.9 | small sample |
| EMA Trend | EURUSD | 15m | base | 0.219 | 2026-09-16 to 2026-12-11 | 38 | 42.1 | 1.38 | 8.3 | 0.219 | 0.92 | 6.0 | 0 / 8.3 | 0.219 | -6.7 | small sample |
| EMA Pullback | EURUSD | 5m | session | 0.063 | 2026-11-12 to 2026-12-11 | 40 | 40.0 | 1.27 | 6.4 | 0.161 | 0.7 | 6.0 | 0 / 6.4 | -0.061 | -2.5 | small sample |
| Auto (regime) | BTCUSD | 4h | base | 0.069 | 2024-03-16 to 2026-12-11 | 98 | 34.7 | 1.08 | 4.9 | 0.05 | 0.35 | 9.0 | 1.0 / 3.9 | 0.05 | -32.0 | small sample |
| EMA Pullback | XAUUSD | 1h | be1 | 0.182 | 2025-12-05 to 2026-12-11 | 82 | 29.3 | 1.09 | 4.0 | 0.049 | 0.34 | 7.0 | 3.0 / 1.0 | 0.056 | -11.6 | small sample |
| Auto (regime) | XAUUSD | 1h | ses_spr_partial | 0.076 | 2025-12-05 to 2026-12-11 | 63 | 52.4 | 1.04 | 1.4 | 0.022 | 0.16 | 7.1 | 2.0 / -0.6 | 0.114 | -11.6 | small sample |
| EMA Trend | GBPUSD | 4h | base | 0.179 | 2023-02-02 to 2026-12-11 | 53 | 34.0 | 1.03 | 1.0 | 0.019 | 0.1 | 8.0 | 7.0 / -6.0 | 0.019 | 4.9 | small sample |
| EMA Pullback | BTCUSD | 1h | trail | 0.076 | 2026-04-05 to 2026-12-11 | 111 | 34.2 | 1.03 | 1.0 | 0.009 | 0.08 | 18.7 | -12.3 / 13.3 | 0.059 | -30.2 |  |

## Every combination (picked variant on the held-out test)

| Strategy | Symbol | TF | Picked on tuning | Tuning avg R | Test period | Test trades | Win % | PF (R) | Test total R | Test avg R | t | Max DD (R) | Buy R / Sell R | Baseline test avg R | Market move % | Note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| EMA Trend | BTCUSD | 15m | trail | -0.143 | 2026-10-10 to 2026-12-11 | 38 | 18.4 | 0.18 | -15.5 | -0.407 | -4.82 | 15.5 | -2.5 / -13.0 | -0.514 | -43.4 | small sample |
| EMA Pullback | BTCUSD | 15m | trail | 0.038 | 2026-10-10 to 2026-12-11 | 122 | 41.8 | 1.36 | 14.8 | 0.122 | 1.02 | 13.0 | -2.0 / 16.8 | 0.336 | -43.4 |  |
| SMC Sweep | BTCUSD | 15m | base | -0.833 | 2026-10-10 to 2026-12-11 | 10 | 70.0 | 4.67 | 11.0 | 1.1 | 2.4 | 1.0 | 0 / 11.0 | 1.1 | -43.4 | too few trades |
| Auto (regime) | BTCUSD | 15m | trail | -0.006 | 2026-10-10 to 2026-12-11 | 114 | 43.0 | 1.02 | 0.9 | 0.008 | 0.09 | 10.1 | -3.7 / 4.6 | 0.266 | -43.4 |  |
| EMA Trend | BTCUSD | 1h | base | -0.093 | 2026-04-05 to 2026-12-11 | 34 | 41.2 | 1.32 | 6.4 | 0.187 | 0.74 | 6.0 | 1.0 / 5.4 | 0.187 | -30.2 | small sample |
| EMA Pullback | BTCUSD | 1h | trail | 0.076 | 2026-04-05 to 2026-12-11 | 111 | 34.2 | 1.03 | 1.0 | 0.009 | 0.08 | 18.7 | -12.3 / 13.3 | 0.059 | -30.2 |  |
| SMC Sweep | BTCUSD | 1h | base | -0.571 | 2026-04-05 to 2026-12-11 | 12 | 33.3 | 1.0 | 0.0 | 0.0 | 0.0 | 5.0 | -1.0 / 1.0 | 0.0 | -30.2 | too few trades |
| Auto (regime) | BTCUSD | 1h | trail | 0.046 | 2026-04-05 to 2026-12-11 | 94 | 27.7 | 0.85 | -5.3 | -0.057 | -0.52 | 21.5 | -15.5 / 10.1 | 0.007 | -30.2 | small sample |
| EMA Trend | BTCUSD | 4h | ses_spr_trail | 0.434 | 2024-03-16 to 2026-12-11 | 33 | 27.3 | 0.36 | -8.1 | -0.247 | -2.55 | 8.3 | -2.4 / -5.8 | -0.038 | -32.0 | small sample |
| EMA Pullback | BTCUSD | 4h | ses_spr_be1 | 0.146 | 2024-03-16 to 2026-12-11 | 74 | 24.3 | 0.92 | -3.1 | -0.042 | -0.29 | 10.0 | -3.0 / -0.1 | 0.113 | -32.0 | small sample |
| SMC Sweep | BTCUSD | 4h | base | 0.0 | 2024-03-16 to 2026-12-11 | 15 | 40.0 | 1.33 | 3.0 | 0.2 | 0.51 | 4.0 | -1.0 / 4.0 | 0.2 | -32.0 | too few trades |
| Auto (regime) | BTCUSD | 4h | base | 0.069 | 2024-03-16 to 2026-12-11 | 98 | 34.7 | 1.08 | 4.9 | 0.05 | 0.35 | 9.0 | 1.0 / 3.9 | 0.05 | -32.0 | small sample |
| EMA Trend | BTCUSD | 5m | session | 0.023 | 2026-11-20 to 2026-12-11 | 15 | 40.0 | 1.33 | 3.0 | 0.2 | 0.51 | 5.0 | 0 / 3.0 | 0.091 | -20.9 | too few trades |
| EMA Pullback | BTCUSD | 5m | session | -0.029 | 2026-11-20 to 2026-12-11 | 30 | 36.7 | 1.16 | 3.0 | 0.1 | 0.37 | 8.0 | 0 / 3.0 | 0.184 | -20.9 | small sample |
| SMC Sweep | BTCUSD | 5m | base | -0.125 | 2026-11-20 to 2026-12-11 | 12 | 75.0 | 6.0 | 15.0 | 1.25 | 3.19 | 1.0 | 0 / 15.0 | 1.25 | -20.9 | too few trades |
| Auto (regime) | BTCUSD | 5m | session | 0.065 | 2026-11-20 to 2026-12-11 | 36 | 41.7 | 1.43 | 9.0 | 0.25 | 1.0 | 9.0 | 0 / 9.0 | 0.21 | -20.9 | small sample |
| EMA Trend | EURUSD | 15m | base | 0.219 | 2026-09-16 to 2026-12-11 | 38 | 42.1 | 1.38 | 8.3 | 0.219 | 0.92 | 6.0 | 0 / 8.3 | 0.219 | -6.7 | small sample |
| EMA Pullback | EURUSD | 15m | session | -0.104 | 2026-09-16 to 2026-12-11 | 51 | 31.4 | 0.91 | -3.3 | -0.065 | -0.33 | 9.3 | 0 / -3.3 | -0.046 | -6.7 | small sample |
| SMC Sweep | EURUSD | 15m | base | -0.25 | 2026-09-16 to 2026-12-11 | 14 | 42.9 | 1.5 | 4.0 | 0.286 | 0.69 | 3.0 | 0 / 4.0 | 0.286 | -6.7 | too few trades |
| Auto (regime) | EURUSD | 15m | session | -0.059 | 2026-09-16 to 2026-12-11 | 57 | 31.6 | 0.88 | -4.7 | -0.082 | -0.45 | 9.0 | 0 / -4.7 | -0.02 | -6.7 | small sample |
| EMA Trend | EURUSD | 1h | trail | 0.014 | 2025-12-24 to 2026-12-11 | 41 | 39.0 | 0.97 | -0.4 | -0.01 | -0.07 | 6.8 | -0.5 / 0.1 | 0.077 | -8.6 | small sample |
| EMA Pullback | EURUSD | 1h | base | -0.008 | 2025-12-24 to 2026-12-11 | 72 | 30.6 | 0.86 | -7.2 | -0.101 | -0.62 | 19.0 | -3.0 / -4.2 | -0.101 | -8.6 | small sample |
| SMC Sweep | EURUSD | 1h | base | 0.714 | 2025-12-24 to 2026-12-11 | 9 | 33.3 | 1.0 | 0.0 | 0.0 | 0.0 | 3.0 | 1.0 / -1.0 | 0.0 | -8.6 | too few trades |
| Auto (regime) | EURUSD | 1h | ses_spr_trail | 0.048 | 2025-12-24 to 2026-12-11 | 7 | 42.9 | 0.7 | -0.7 | -0.096 | -0.36 | 1.9 | -0.7 / 0.1 | -0.147 | -8.6 | too few trades |
| EMA Trend | EURUSD | 4h | session | 0.007 | 2023-02-02 to 2026-12-11 | 29 | 27.6 | 0.76 | -5.0 | -0.172 | -0.68 | 7.0 | 0.0 / -5.0 | 0.083 | -1.6 | too few trades |
| EMA Pullback | EURUSD | 4h | trail | 0.046 | 2023-02-02 to 2026-12-11 | 187 | 39.6 | 0.84 | -11.1 | -0.059 | -0.97 | 18.3 | 3.0 / -14.1 | -0.025 | -1.6 |  |
| SMC Sweep | EURUSD | 4h | trail | 0.094 | 2023-02-02 to 2026-12-11 | 18 | 38.9 | 0.62 | -2.2 | -0.125 | -0.89 | 3.7 | -0.9 / -1.3 | -0.092 | -1.6 | too few trades |
| Auto (regime) | EURUSD | 4h | ses_spr_trail | -0.031 | 2023-02-02 to 2026-12-11 | 141 | 34.0 | 0.78 | -11.9 | -0.084 | -1.12 | 17.0 | -11.0 / -0.9 | -0.07 | -1.6 |  |
| EMA Trend | EURUSD | 5m | session | -0.199 | 2026-11-12 to 2026-12-11 | 27 | 18.5 | 0.45 | -12.0 | -0.444 | -1.94 | 13.0 | 0 / -12.0 | -0.467 | -2.5 | too few trades |
| EMA Pullback | EURUSD | 5m | session | 0.063 | 2026-11-12 to 2026-12-11 | 40 | 40.0 | 1.27 | 6.4 | 0.161 | 0.7 | 6.0 | 0 / 6.4 | -0.061 | -2.5 | small sample |
| SMC Sweep | EURUSD | 5m | base | -0.55 | 2026-11-12 to 2026-12-11 | 10 | 30.0 | 0.86 | -1.0 | -0.1 | -0.22 | 4.0 | 0 / -1.0 | -0.1 | -2.5 | too few trades |
| Auto (regime) | EURUSD | 5m | session | -0.183 | 2026-11-12 to 2026-12-11 | 44 | 52.3 | 2.19 | 25.0 | 0.568 | 2.49 | 5.0 | 0 / 25.0 | 0.119 | -2.5 | small sample |
| EMA Trend | GBPUSD | 15m | trail | -0.133 | 2026-09-16 to 2026-12-11 | 32 | 50.0 | 1.12 | 1.4 | 0.044 | 0.24 | 3.1 | 2.4 / -1.0 | -0.053 | -4.3 | small sample |
| EMA Pullback | GBPUSD | 15m | base | -0.206 | 2026-09-16 to 2026-12-11 | 45 | 28.9 | 0.81 | -6.0 | -0.133 | -0.65 | 16.0 | 1.0 / -7.0 | -0.133 | -4.3 | small sample |
| SMC Sweep | GBPUSD | 15m | base | 0.071 | 2026-09-16 to 2026-12-11 | 9 | 11.1 | 0.25 | -6.0 | -0.667 | -2.0 | 6.0 | -1.0 / -5.0 | -0.667 | -4.3 | too few trades |
| Auto (regime) | GBPUSD | 15m | be1 | -0.113 | 2026-09-16 to 2026-12-11 | 81 | 24.7 | 1.03 | 1.0 | 0.012 | 0.09 | 9.0 | 0.0 / 1.0 | -0.091 | -4.3 | small sample |
| EMA Trend | GBPUSD | 1h | base | 0.186 | 2025-12-24 to 2026-12-11 | 45 | 31.1 | 0.87 | -4.1 | -0.09 | -0.44 | 9.0 | 0.0 / -4.1 | -0.09 | -4.5 | small sample |
| EMA Pullback | GBPUSD | 1h | base | 0.044 | 2025-12-24 to 2026-12-11 | 65 | 27.7 | 0.73 | -12.8 | -0.197 | -1.18 | 21.7 | -10.7 / -2.1 | -0.197 | -4.5 | small sample |
| SMC Sweep | GBPUSD | 1h | base | -0.25 | 2025-12-24 to 2026-12-11 | 6 | 33.3 | 1.0 | 0.0 | 0.0 | 0.0 | 2.0 | -2.0 / 2.0 | 0.0 | -4.5 | too few trades |
| Auto (regime) | GBPUSD | 1h | session | 0.078 | 2025-12-24 to 2026-12-11 | 72 | 25.0 | 0.64 | -19.4 | -0.269 | -1.77 | 26.3 | -21.3 / 1.9 | -0.149 | -4.5 | small sample |
| EMA Trend | GBPUSD | 4h | base | 0.179 | 2023-02-02 to 2026-12-11 | 53 | 34.0 | 1.03 | 1.0 | 0.019 | 0.1 | 8.0 | 7.0 / -6.0 | 0.019 | 4.9 | small sample |
| EMA Pullback | GBPUSD | 4h | ses_spr_trail | 0.024 | 2023-02-02 to 2026-12-11 | 115 | 35.7 | 0.79 | -9.1 | -0.079 | -1.0 | 13.8 | -0.6 / -8.5 | 0.032 | 4.9 |  |
| SMC Sweep | GBPUSD | 4h | base | 0.375 | 2023-02-02 to 2026-12-11 | 13 | 38.5 | 1.25 | 2.0 | 0.154 | 0.37 | 5.0 | 2.0 / 0.0 | 0.154 | 4.9 | too few trades |
| Auto (regime) | GBPUSD | 4h | trail | -0.034 | 2023-02-02 to 2026-12-11 | 209 | 37.3 | 0.99 | -1.0 | -0.005 | -0.08 | 18.1 | 8.1 / -9.1 | -0.098 | 4.9 |  |
| EMA Trend | GBPUSD | 5m | session | -0.447 | 2026-11-12 to 2026-12-11 | 29 | 24.1 | 0.64 | -8.0 | -0.277 | -1.14 | 12.0 | 0 / -8.0 | -0.358 | -2.5 | too few trades |
| EMA Pullback | GBPUSD | 5m | trail | -0.29 | 2026-11-12 to 2026-12-11 | 116 | 31.0 | 0.51 | -27.6 | -0.238 | -3.01 | 31.4 | 0 / -27.6 | 0.04 | -2.5 |  |
| SMC Sweep | GBPUSD | 5m | base | 0.091 | 2026-11-12 to 2026-12-11 | 7 | 14.3 | 0.33 | -4.0 | -0.571 | -1.33 | 5.0 | 0 / -4.0 | -0.571 | -2.5 | too few trades |
| Auto (regime) | GBPUSD | 5m | trail | -0.319 | 2026-11-12 to 2026-12-11 | 129 | 37.2 | 0.71 | -17.4 | -0.135 | -1.57 | 23.1 | 0 / -17.4 | 0.273 | -2.5 |  |
| EMA Trend | USDJPY | 15m | session | -0.041 | 2026-09-16 to 2026-12-11 | 18 | 22.2 | 0.57 | -6.0 | -0.333 | -1.1 | 8.0 | -6.0 / 0.0 | -0.3 | 3.9 | too few trades |
| EMA Pullback | USDJPY | 15m | session | -0.185 | 2026-09-16 to 2026-12-11 | 40 | 20.0 | 0.5 | -16.0 | -0.4 | -2.08 | 21.0 | -9.0 / -7.0 | -0.264 | 3.9 | small sample |
| SMC Sweep | USDJPY | 15m | base | -0.348 | 2026-09-16 to 2026-12-11 | 7 | 42.9 | 1.5 | 2.0 | 0.286 | 0.47 | 2.0 | 4.0 / -2.0 | 0.286 | 3.9 | too few trades |
| Auto (regime) | USDJPY | 15m | session | -0.09 | 2026-09-16 to 2026-12-11 | 47 | 25.5 | 0.69 | -11.0 | -0.234 | -1.21 | 17.0 | 0.0 / -11.0 | -0.32 | 3.9 | small sample |
| EMA Trend | USDJPY | 1h | trail | 0.279 | 2025-12-24 to 2026-12-11 | 54 | 33.3 | 0.67 | -7.1 | -0.131 | -1.21 | 9.9 | -2.8 / -4.3 | -0.125 | 3.6 | small sample |
| EMA Pullback | USDJPY | 1h | session | 0.016 | 2025-12-24 to 2026-12-11 | 54 | 31.5 | 0.87 | -4.9 | -0.092 | -0.49 | 15.0 | 3.1 / -8.0 | -0.203 | 3.6 | small sample |
| SMC Sweep | USDJPY | 1h | base | -0.1 | 2025-12-24 to 2026-12-11 | 11 | 27.3 | 0.84 | -1.2 | -0.106 | -0.26 | 3.0 | -1.2 / 0 | -0.106 | 3.6 | too few trades |
| Auto (regime) | USDJPY | 1h | ses_spr_trail | 0.108 | 2025-12-24 to 2026-12-11 | 13 | 30.8 | 0.27 | -3.6 | -0.277 | -2.05 | 4.7 | -2.0 / -1.6 | -0.174 | 3.6 | too few trades |
| EMA Trend | USDJPY | 4h | ses_spr_trail | 0.162 | 2023-02-02 to 2026-12-11 | 42 | 33.3 | 0.39 | -9.9 | -0.237 | -2.68 | 11.1 | -6.0 / -4.0 | -0.172 | 25.7 | small sample |
| EMA Pullback | USDJPY | 4h | ses_spr | 0.047 | 2023-02-02 to 2026-12-11 | 77 | 29.9 | 0.83 | -9.0 | -0.116 | -0.75 | 19.0 | -3.0 / -6.0 | 0.028 | 25.7 | small sample |
| SMC Sweep | USDJPY | 4h | trail | -0.173 | 2023-02-02 to 2026-12-11 | 20 | 25.0 | 1.33 | 2.0 | 0.102 | 0.49 | 2.0 | 1.3 / 0.7 | 0.167 | 25.7 | too few trades |
| Auto (regime) | USDJPY | 4h | ses_spr_trail | -0.012 | 2023-02-02 to 2026-12-11 | 135 | 35.6 | 0.86 | -7.2 | -0.053 | -0.66 | 20.2 | 9.7 / -16.9 | 0.013 | 25.7 |  |
| EMA Trend | USDJPY | 5m | trail | -0.274 | 2026-11-12 to 2026-12-11 | 47 | 23.4 | 0.16 | -24.1 | -0.512 | -6.09 | 24.1 | -24.1 / 0 | -0.475 | 1.0 | small sample |
| EMA Pullback | USDJPY | 5m | trail | -0.462 | 2026-11-12 to 2026-12-11 | 111 | 21.6 | 0.4 | -37.3 | -0.336 | -3.57 | 37.3 | -37.3 / 0 | -0.244 | 1.0 |  |
| SMC Sweep | USDJPY | 5m | base | 0.091 | 2026-11-12 to 2026-12-11 | 5 | 40.0 | 1.33 | 1.0 | 0.2 | 0.27 | 2.0 | 1.0 / 0 | 0.2 | 1.0 | too few trades |
| Auto (regime) | USDJPY | 5m | trail | -0.283 | 2026-11-12 to 2026-12-11 | 119 | 23.5 | 0.42 | -38.3 | -0.322 | -3.67 | 40.5 | -38.3 / 0 | -0.294 | 1.0 |  |
| EMA Trend | XAUUSD | 15m | ses_spr_be1 | 0.14 | 2026-09-11 to 2026-12-11 | 18 | 22.2 | 1.0 | 0.0 | 0.0 | 0.0 | 4.0 | 0 / 0.0 | 0.031 | -14.4 | too few trades |
| EMA Pullback | XAUUSD | 15m | base | 0.041 | 2026-09-11 to 2026-12-11 | 57 | 31.6 | 0.92 | -3.2 | -0.057 | -0.3 | 11.0 | 0 / -3.2 | -0.057 | -14.4 | small sample |
| SMC Sweep | XAUUSD | 15m | base | 0.071 | 2026-09-11 to 2026-12-11 | 14 | 14.3 | 0.33 | -8.0 | -0.571 | -1.96 | 8.0 | 0 / -8.0 | -0.571 | -14.4 | too few trades |
| Auto (regime) | XAUUSD | 15m | trail | 0.003 | 2026-09-11 to 2026-12-11 | 105 | 46.7 | 1.98 | 32.1 | 0.306 | 2.31 | 4.8 | -0.3 / 32.4 | 0.262 | -14.4 |  |
| EMA Trend | XAUUSD | 1h | session | 0.32 | 2025-12-05 to 2026-12-11 | 29 | 37.9 | 1.19 | 3.5 | 0.122 | 0.44 | 8.5 | 3.0 / 0.5 | 0.233 | -11.6 | too few trades |
| EMA Pullback | XAUUSD | 1h | be1 | 0.182 | 2025-12-05 to 2026-12-11 | 82 | 29.3 | 1.09 | 4.0 | 0.049 | 0.34 | 7.0 | 3.0 / 1.0 | 0.056 | -11.6 | small sample |
| SMC Sweep | XAUUSD | 1h | base | 0.071 | 2025-12-05 to 2026-12-11 | 6 | 50.0 | 2.0 | 3.0 | 0.5 | 0.75 | 2.0 | -1.0 / 4.0 | 0.5 | -11.6 | too few trades |
| Auto (regime) | XAUUSD | 1h | ses_spr_partial | 0.076 | 2025-12-05 to 2026-12-11 | 63 | 52.4 | 1.04 | 1.4 | 0.022 | 0.16 | 7.1 | 2.0 / -0.6 | 0.114 | -11.6 | small sample |
| EMA Trend | XAUUSD | 4h | base | 0.194 | 2023-09-15 to 2026-12-11 | 41 | 41.5 | 1.42 | 10.0 | 0.244 | 1.04 | 7.0 | 5.0 / 5.0 | 0.244 | 94.6 | small sample |
| EMA Pullback | XAUUSD | 4h | spread | 0.058 | 2023-09-15 to 2026-12-11 | 81 | 48.1 | 1.86 | 36.0 | 0.444 | 2.65 | 5.0 | 36.0 / 0.0 | 0.444 | 94.6 | small sample |
| SMC Sweep | XAUUSD | 4h | base | 0.143 | 2023-09-15 to 2026-12-11 | 10 | 40.0 | 1.33 | 2.0 | 0.2 | 0.41 | 2.0 | 4.0 / -2.0 | 0.2 | 94.6 | too few trades |
| Auto (regime) | XAUUSD | 4h | spread | 0.206 | 2023-09-15 to 2026-12-11 | 95 | 43.2 | 1.52 | 28.0 | 0.294 | 1.92 | 8.0 | 33.0 / -5.0 | 0.294 | 94.6 | small sample |
| EMA Trend | XAUUSD | 5m | partial_be | -0.053 | 2026-11-11 to 2026-12-11 | 32 | 65.6 | 1.95 | 10.5 | 0.328 | 1.75 | 4.0 | 0 / 10.5 | 0.4 | -6.5 | small sample |
| EMA Pullback | XAUUSD | 5m | base | 0.108 | 2026-11-11 to 2026-12-11 | 57 | 49.1 | 1.93 | 27.0 | 0.474 | 2.36 | 9.0 | 0 / 27.0 | 0.474 | -6.5 | small sample |
| SMC Sweep | XAUUSD | 5m | base | -0.156 | 2026-11-11 to 2026-12-11 | 12 | 25.0 | 0.67 | -3.0 | -0.25 | -0.64 | 6.0 | 0 / -3.0 | -0.25 | -6.5 | too few trades |
| Auto (regime) | XAUUSD | 5m | session | 0.111 | 2026-11-11 to 2026-12-11 | 42 | 31.0 | 0.87 | -4.0 | -0.094 | -0.43 | 12.0 | 0 / -4.0 | 0.093 | -6.5 | small sample |

Full per-variant numbers: `Docs/strategy-holdout-variants.csv`.
