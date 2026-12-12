# SignalForge findings on TradeForge's backtester

Generated 2026-12-12 16:07 UTC by `signalforge_findings_test.py`. No orders, MT5 not touched (reads SignalForge's saved MT5 history). Live bot settings: ATR stop 2.5 x ATR14, TP 2R, skip when spread > 10% of ATR14. Win = R above +0.05 (a break-even exit is not a win). Nothing below was picked on the newest 30%.

News proxies: NFP = first Friday 08:30 New York; broad = every weekday 08:30 New York plus Wednesday 14:00 New York. Window 30 min before to 60 min after.

## XAUUSD 4h EMA Pullback

Data 2017-10-11 to 2026-12-11; older 70% to 2024-03-15, newest 30% after. Median recorded spread 19 pips (floor 34).

| Variant | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | Total R | t | Max DD R | Entries skipped (spread / news) |
|---|---|---|---|---|---|---|---|---|
| Current exit (TP 2R) | 151 / +0.097 | 71 | 47.9 | +0.437 | +31.0 | 2.44 | 5.0 | 0 / 0 |
| Scale-out (half at 1R, BE, rest 2R) | 185 / -0.036 | 79 | 59.5 | +0.282 | +22.3 | 2.22 | 5.7 | 0 / 0 |
| Current exit, recorded spread | 151 / +0.097 | 71 | 47.9 | +0.437 | +31.0 | 2.44 | 5.0 | 0 / 0 |
| Scale-out, recorded spread | 185 / -0.036 | 79 | 59.5 | +0.282 | +22.3 | 2.22 | 5.7 | 0 / 0 |
| Current exit + news guard (NFP proxy) | 153 / +0.024 | 71 | 49.3 | +0.479 | +34.0 | 2.67 | 5.0 | 0 / 1 |
| Current exit + news guard (broad proxy) | 131 / +0.029 | 66 | 47.0 | +0.409 | +27.0 | 2.20 | 5.0 | 0 / 16 |

## XAUUSD 4h Auto (regime)

Data 2017-10-11 to 2026-12-11; older 70% to 2024-03-15, newest 30% after. Median recorded spread 19 pips (floor 34).

| Variant | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | Total R | t | Max DD R | Entries skipped (spread / news) |
|---|---|---|---|---|---|---|---|---|
| Current exit (TP 2R) | 179 / +0.211 | 82 | 41.5 | +0.243 | +20.0 | 1.48 | 8.0 | 0 / 0 |
| Scale-out (half at 1R, BE, rest 2R) | 219 / -0.047 | 100 | 53.0 | +0.103 | +10.3 | 0.93 | 8.7 | 0 / 0 |
| Current exit, recorded spread | 179 / +0.211 | 82 | 41.5 | +0.243 | +20.0 | 1.48 | 8.0 | 0 / 0 |
| Scale-out, recorded spread | 219 / -0.047 | 100 | 53.0 | +0.103 | +10.3 | 0.93 | 8.7 | 0 / 0 |
| Current exit + news guard (NFP proxy) | 177 / +0.174 | 81 | 42.0 | +0.259 | +21.0 | 1.56 | 7.0 | 0 / 1 |
| Current exit + news guard (broad proxy) | 158 / +0.175 | 70 | 42.9 | +0.285 | +20.0 | 1.59 | 6.0 | 0 / 16 |

## XAUUSD 15m Auto (regime)

Data 2024-10-29 to 2026-12-11; older 70% to 2026-04-28, newest 30% after. Median recorded spread 34 pips (floor 34).

| Variant | Older 70%: trades / avg R | Newest 30%: trades | Win % | Avg R | Total R | t | Max DD R | Entries skipped (spread / news) |
|---|---|---|---|---|---|---|---|---|
| Flat 34-pip spread (old test) | 314 / +0.095 | 174 | 39.1 | +0.164 | +28.6 | 1.47 | 12.8 | 0 / 0 |
| Recorded spread per candle | 313 / +0.098 | 174 | 39.1 | +0.164 | +28.6 | 1.47 | 12.8 | 0 / 0 |
| Spread x1.5 (51 pips) | 209 / +0.070 | 175 | 38.3 | +0.140 | +24.6 | 1.26 | 12.8 | 1 / 0 |
| Recorded spread + news (NFP proxy) | 311 / +0.105 | 173 | 39.3 | +0.171 | +29.6 | 1.52 | 10.8 | 0 / 3 |
| Recorded spread + news (broad proxy) | 271 / +0.047 | 163 | 38.0 | +0.134 | +21.8 | 1.16 | 15.0 | 0 / 29 |
| Recorded spread, no spread filter | 394 / +0.032 | 174 | 39.1 | +0.164 | +28.6 | 1.47 | 12.8 | 0 / 0 |

