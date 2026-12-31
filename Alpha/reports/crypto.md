# BTC and SOL as sleeves

Neither earns a place. Four candidates were tested with Prompt 4's gates and HFM's crypto costs. Two passed training, and both lost money in the locked test.

| Candidate | Training, a year | Worst drop | Trades | Locked test, a year | Worst drop | Trades | Stopped at |
|---|---|---|---|---|---|---|---|
| BTC breakout | +37.2% | 20.9% | 10 | -11.4% | 27.3% | 7 | locked test |
| SOL breakout | +44.6% | 39.7% | 9 | -12.8% | 34.0% | 6 | locked test |
| BTC dip-buy | +1.0% | 26.8% | 32 | not run | | | profit factor (1.05, needs 1.30) |
| SOL dip-buy | -21.3% | 55.0% | 29 | not run | | | fits (SOL doesn't bounce after quick drops) |

## Things to know

- BTC wasn't among the 62 candidates of Prompt 4. My settings list it as studied but never traded, so its locked test was unused. The locked tests of both breakouts are now used up.
- Cost for every buy and sell: 0.06% for BTC and 0.60% for SOL, half of HFM's usual spread in 2026 (plus slippage for BTC). Overnight: 7.6% a year for BTC and 10% for SOL. HFM's saved spreads before 2025 are mostly zero, so they weren't used.
- SOL's saved prices start in April 2020, so it had a 200-day line for the whole training window. HFM's daily closes are typically within 0.04% of Binance's, except around the FTX collapse in November 2022, when they were up to 20% apart.
- SOL's training profit is one trade, +273% from October 2023 to January 2024. The other eight lose money together.
- Buying and holding lost 52% on BTC and 73% on SOL over the locked test, before overnight costs. The breakouts lost 21% and 23%.
- The step inside the whole account wasn't run, because only candidates that pass every gate get there.

To run the training part again, from Backend/engine/src: `python -m alpha.crypto_study FOLDER`, where FOLDER is SignalForge's backend/research_data.
