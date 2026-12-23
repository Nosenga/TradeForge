# Core on US100.F instead of USA100 (checked 23 December 2026)

Training window only (2022-01-03 to 2024-12-31). The locked test was not opened for US100.F.
Same rule and dates as the saved core, after costs. Engine above its 200-day line, otherwise the safe asset.

| Version | Return per year | Worst drop |
|---|---|---|
| USA100 / gold (saved core) | +7.7% | -28.6% |
| US100.F / gold, raw chart prices | +13.2% | -28.4% |
| US100.F / gold, contract changes removed | +9.4% | -28.4% |
| USA100 / cash | +7.8% | -15.6% |
| US100.F / cash, contract changes removed | +9.5% | -15.2% |

HFM charges nothing overnight on US100.F, but the chart jumps up 0.6% to 1.4% each quarter when it
changes to the next contract. Nobody holding it earns that jump, so the raw backtest is too good.
Removing it, and paying 0.10% to sell and rebuy, costs about 4.1% a year against 7.8% on USA100.

"Contract changes removed" means: signal from USA100, trade US100.F, and every close-to-close
US100.F / USA100 ratio jump above 0.4% taken out. All six line versions stayed profitable (+3.4% to +10.3%).

Do not backtest US100.F straight from Alpha/data/prices.csv: those prices still contain the jumps.
