# BTC above its 50-day average, otherwise cash

It passes every gate, including the locked test, but the locked test isn't fresh evidence for this rule. It isn't in the account: system.yaml is unchanged.

The rule, written down before its first run here: hold BTCUSD from the next open after a close above its 50-day average, and go to cash at the next open after a close at or below it. No stop. Neighbors: 40 and 60 days.

| | Training 2022 to 2024 | Locked test 2025 to Dec 2026 |
|---|---|---|
| The rule, a year | +25.2% | +6.2% |
| Worst drop | 49.1% | 24.2% |
| Trades | 29 | 23 |
| Trades won | 21% | 17% |
| Profit factor | 2.14 | 1.32 |
| Time in the market | 53% | 48% |
| BTC bought and held, a year | +16.7% | -35.7% |
| BTC bought and held, worst drop | 68.9% | 68.1% |

Both neighbors made money in training: +158% in total with 40 days and +84% with 60, against +96% with 50.

## In the whole account

BTC added as a second sleeve with the usual 20% slot, on top of the core.

| | Training now | Training with BTC | Locked now | Locked with BTC |
|---|---|---|---|---|
| Return a year | +11.8% | +18.2% | +2.1% | +4.9% |
| Worst drop | 25.4% | 30.7% | 21.6% | 22.1% |
| Return per drawdown | 0.46 | 0.59 | 0.10 | 0.22 |
| Most borrowed | 21% | 46% | 22% | 47% |

By year, without and with BTC: 2022 -14.3% and -24.1%, 2023 +33.2% and +60.1%, 2024 +23.4% and +35.4%, 2025 +20.7% and +23.1%, 2026 -12.9% and -9.9%.

## Things to know

- **The locked test isn't fresh.** The 50 days were chosen in the CryptoForge study of December 2026, which used Binance prices of the same years, 2025 and 2026 included. The gates here only add HFM's prices and costs. The first evidence nobody has seen is what happens from now on.
- About four out of five trades lose. The profit comes from a few long rises: in the account, three trades from 2023 and 2024 earned $35,000, while BTC's whole training profit was $23,000. The other 25 trades lost money together.
- BTC on its own lost about half of its money in training. In the account that is one 20% slot, but it still made 2022 much worse.
- Costs: 0.06% on every buy and sell when tested alone and 0.05% in the account, and 7.6% a year overnight. Overnight costs took about 5 points a year off training and 4 off the locked test.
- The account trades on market days, so a signal from the weekend is seen at Monday's close and traded at Tuesday's open. The live bot can't handle weekend prices yet, so it needs that change before it could trade BTC.
- The BTC breakout and dip-buy of crypto.md were tested first, so this was the third BTC rule tried on this market.

To run it again, from Backend/engine/src: `python -m alpha.btc_trend` (training only).
