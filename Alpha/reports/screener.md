# Prompt 4C: Tesla and Netflix

**Not tested yet.** HFM's prices have to be downloaded on the PC with MT5 first: `python -m alpha.stocks`, from Backend/engine/src. The rule below was written down before any price was downloaded, and it doesn't change afterwards.

## The rule

- Buy at the next open after RSI(2) closes below 10 while the stock is above its 200-day average.
- Sell at the next open after a close above the 5-day average, or after 10 days. The stop is 8% below the entry.
- One slot in two equal halves, one for each stock. A stock that doesn't bounce after quick drops in training is left out.
- Gates: profitable, at least 30 trades for both together, profit factor 1.3, ten neighbors that each move one number up or down (RSI 5 and 15, average 3 and 10, days 5 and 15, stop 6% and 10%, line 150 and 250), then the locked test once.
- Costs: 0.10% commission plus at least 0.05% on every buy and sell, and at least 7.48% a year overnight.

## What HFM offers

HFM's page of December 2026 lists #Tesla and #Netflix, up to 1:5 leverage, an overnight charge on longs of 7.48% a year, and trading from 16:35 to 22:55 server time. It gives no commission for them. The 0.10% is what a review site gives for HFM's stocks on MT4, so it is an assumption.

## Bias

Tesla and Netflix were picked in December 2026, when everybody knows that they became winners. Nobody could have been sure of that in January 2022. A rule that only buys drops in stocks that later recovered looks better than it would on stocks picked back then. Two stocks also can't show whether the rule works on stocks in general. So a pass here is weaker evidence than a pass on an index, and a fail is strong evidence against it.
