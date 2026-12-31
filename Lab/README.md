# TradeForge strategy lab

The lab takes a day-trading idea, tests it with HFM's real spread and slippage, and keeps only what survives. See it in TradeForge under **Day Desk > Strategy lab**.

## How it decides
1. It picks an idea's settings on the oldest 70% of the price history.
2. The newest 30% is the exam, taken with those settings.
3. **Passed** needs 50+ exam trades, a t of 2 or more, 3 of 4 periods positive, a profit at 1.5x the spread, and the other settings positive too.
4. A pass, or a close one that was positive in all 4 periods, is frozen and paper-tested on prices that didn't exist yet.
5. It is **proven** after 50+ new trades with a positive average and a t of 1.5 or more. It is **retired** when it clearly loses.

The lab never places an order. While TradeForge runs, it updates the paper results once a day and tests everything again once a month.

R is the money risked on a trade: +2R means you won twice what you risked. Every trade is closed the same day.

## First results, 31 December 2026
10 ideas on gold, silver, BTC, NAS100 and USDJPY, 50 exams: **0 passed, 7 came close, 43 failed.** Prices run to 11 December 2026.

| Idea | Market | Exam average | Exam trades | What's missing |
|---|---|---|---|---|
| London breakout | Gold | +0.20R | 146 | t is 1.8, just under 2. Lost 0.04R a trade in 2018-2024 |
| Breakout after a quiet day | USDJPY | +0.45R | 31 | Too few trades. +0.04R a trade in 2018-2024 |
| Breakout after a quiet day | Gold | +0.53R | 19 | Too few trades. Lost 0.09R a trade in 2018-2024 |
| Candle Range, New York, with the trend | Gold | +0.03R | 24 | Too few trades, and only that one setting works |

The first three are on paper. Candle Range failed on silver, BTC, NAS100 and USDJPY.

## Stopping at a daily goal (`python -m lab.daily_goal`)
Random gold entries, up to 3 a day, 547 days repeated 20 times. For a trader with a small edge:

| Rule | Green days | Average per day |
|---|---|---|
| No goal | 48% | +0.21R |
| Stop at +1R | 58% | +0.14R |
| Stop at +2R | 48% | +0.18R |

A goal of about twice the risk per trade costs little. A goal of once the risk gives more green days but about 30% less money.

## Splitting over TP1, TP2 and TP3 (`python -m lab.tp_split`)
Same 15,543 entries on the 5 markets, only the exit changes. TP1/2/3 = 1/2/3R.

| Plan | Won | All 5 markets | Gold |
|---|---|---|---|
| All at TP1 | 45% | -0.086R | -0.001R |
| 50/30/20 | 38% | -0.072R | +0.028R |
| A third each | 38% | -0.066R | +0.039R |
| 20/30/50 | 37% | -0.061R | +0.049R |
| All at TP3 | 34% | -0.048R | +0.072R |

The more that runs to TP3, the better. A split doesn't turn a losing entry into a winning one.

## Adding an idea
Write it as a function in `Backend/engine/src/lab/recipes.py` with its source, add it to `RECIPES`, then run `python -m pytest test_lab.py` and `python -m lab.run --only your_idea`. Code from the internet is never downloaded and run: read it, rewrite it, test it.
