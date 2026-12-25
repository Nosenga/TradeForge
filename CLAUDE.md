# TradeForge house rules

These rules apply to every prompt and every change. They come from Prompt 0 of the ALPHA course, rewritten for HFM and MetaTrader 5 and for the TradeForge code that already exists. AGENTS.md is an exact copy: change both together.

## My settings
These are the lines to change for a different market. Every prompt reads them from here (`alpha/settings.py` parses them).
- Bar size: daily. A "day" in these rules means one bar, so with hourly bars the 200-day line is the 200-bar line.
- Data: from 2020-07-01 through 2026-12-11, from the HFM MetaTrader 5 terminal. Days are HFM server days, which close at 17:00 New York time.
- Training: 2022-01-03 to 2024-12-31. Locked test: 2025-01-02 to 2026-12-11.
- Study tickers: USA500 USA100 USA30 GER40 UK100 JP225 FRA40 AUS200 XLK XLF XLE XLV XLY XLP XLU XLB US10YR EUBUND XAUUSD XAGUSD PLATINUM COPPER USOIL UKOIL EURUSD GBPUSD USDJPY AUDUSD USDCAD USDCHF NZDUSD BTCUSD.
- Market ticker: USA30. Its uptrend and downtrend days stand for the whole market.
- Engine candidates: USA500 USA100 USA30.
- Safe candidates: CASH US10YR EUBUND XAUUSD.
- Cash ticker: CASH. HFM has no cash fund, so idle money stays in the account and earns 0%. Every safe candidate has to beat it.
- Studied but never traded: BTCUSD.
- Sleeve tickers: every study ticker except the cash ticker and the ones never traded.
- Cost: 0.05% of the traded value on every buy and every sell.
- Overnight cost: HFM's swap for every night a position is held, as the yearly share of its value in Alpha/config/instruments.json.
- Starting money: $100,000.

Why USA30 is the market ticker and not USA500: HFM has no USA500 prices from 2020-06-17 to 2021-07-30, so USA500 has no 200-day line until May 2022.

## Where things live
The course's prompts name folders from an empty project. In TradeForge they mean:
- `src/` is `Backend/engine/src/alpha/`, so the bots and the API can import it (`from alpha import labels`).
- `tests/` is `Backend/engine/src/test_alpha_*.py`, next to the other tests.
- `data/`, `results/`, `reports/`, `config/`, `logs/`, `calls/`, `reviews/` and `dashboard/` are inside `Alpha/`.
- `data/prices.parquet` is `Alpha/data/prices.csv`, and `data/live_prices.parquet` is `Alpha/data/live_prices.csv`. CSV needs no extra package.
- Alpaca is the HFM MT5 demo account, through `mt5_executor.py` and `risk_guard.py`. The bot (`alpha/bot.py`) uses the same demo account and `MT5_` login in `.env` as the rest of TradeForge. It knows its own trades by their magic number and leaves all others alone.
- The opening auction is a market order just after HFM's session opens at 18:00 New York time, and the evening run is 01:05 to 07:00 on HFM's clock (New York time + 7 hours). A stop order is the stop attached to the MT5 position.
- "The project folder" for files the bot reads or writes, such as PAUSE, is `Alpha/`.
- `.env` is `Backend/engine/.env`, and `.env.example` is next to it.

## Data
- Research data lives in Alpha/data/prices.csv and stops at the end date in my settings, so results never change. Reuse it and only download tickers it doesn't have yet. After every download, print the rows, first date, last date and any missing days for each ticker.
- If the bar size is shorter than a day, check how much history the source has at that size before using the dates, and tell me if it falls short.
- The live bot downloads the same kind of bars through the latest close into Alpha/data/live_prices.csv. It never writes to Alpha/data/prices.csv.
- HFM prices are not adjusted for splits or dividends. Check any one-day jump above 20% before trusting it.

## Windows
- Every choice is made on the training window. The locked test runs once, after the choice is made, and nothing gets changed because of it.
- Data from before the training window only warms up the indicators.

## Backtests
- Signals use data up to and including that day's close. Every buy and every sell fills at the next day's open and pays the cost in my settings. Every night held pays the overnight cost.
- Start with the starting money and mark equity at every close. Fractional sizes are fine. Long only. Sleeve trades can be bought on top of the core with borrowed money, as Alpha/config/system.yaml sets out, and borrowed money pays the margin rate in that file. On HFM that rate is 0, because the overnight cost already charges interest on every position.
- Each window is its own run: start flat, act at the window's first open on the signal from the close before it, and value anything still open at the window's last close.
- A stop held at the broker fills at the stop price, or at the open if the day opens below it.
- Nothing gets tested until the backtester has passed its checks on fake data, which Alpha/results/engine_check.json records.
- Every test reports total return, return per year, max drawdown, return per drawdown, trades, win rate, average win, average loss, profit factor, average days held and time in market. Results are judged on return per drawdown.

## What words mean
- Bars per year: the number of bars in 252 trading days at my bar size, so 252 for daily bars. BTCUSD trades every day, so its own numbers use 365.
- Return per year: (ending equity / starting equity) to the power of (bars per year / the run's bars), minus 1. Max drawdown: the largest fall from a peak in equity, using closes. Return per drawdown: return per year divided by the size of the max drawdown.
- Profit factor: the total profit of the winning trades divided by the total loss of the losing trades.
- Annualized return of a set of days: the average return of those days, close to close, times bars per year.
- 200-day line: the 200-day simple moving average of the close. A ticker is above its line when that day's close is above that day's line. Signals use this.
- Uptrend day: a day whose previous close was above the previous day's line. Every other day is a downtrend day. Return measures use this, so a day's own move never decides its label. Days before a ticker has a line are neither.
- RSI(2): the 2-period RSI with Wilder's smoothing.
- Wild day: its 20-day volatility (the standard deviation of the last 20 returns times the square root of bars per year) is above its own median over the previous 252 days. Every other day is calm.

## The system
- The rules the bot trades live in Alpha/config/system.yaml. The core is whatever that file names: an engine, a safe asset and a line length. Cash means the cash ticker.
- The backtest and the bot import the same signal code from alpha/signals.py. Signal logic never lives in two places.
- The rules do the trading. AI judgment can only give the core a call of hold, the engine, the safe asset or cash, for 5, 10 or 20 days, and never touches the sleeves. Every call is saved the moment it comes back and never edited, and a live call only counts from the first open after it was saved.
- The bot has three risk limits on top of the rules, in `alpha/limits.py`: a pause, a bad-day stop and a borrowing stop. They can only make it do less. When I say "pause the bot", "sell everything", "resume the bot" or "let it borrow again", run `python -m alpha.limits` with `pause`, `sell`, `resume` or `borrow`, and tell me what the next run will do. The pause is the file `Alpha/PAUSE`.
- `Alpha/config/kill_rules.yaml` says when a sleeve is switched off, and the bot does that by itself. `Alpha/config/review_rules.yaml` says when one needs a second look. Only I change those two files. `python -m alpha.rotate` checks a swap with a sleeve from the bench. Only run it with `--yes` after I said yes to that swap.
- `alpha/tick.py` is what the schedule starts every 30 minutes, and `python -m alpha.schedule on` or `off` switches the schedule. Only I switch it on. On Saturdays it also runs the reviews (`alpha/review.py`), which only read and report. Phone alerts go through `alpha/alerts.py` and TradeForge's Telegram bot.
- Skills are in `.claude/skills/`, with an exact copy in `.agents/skills/`. Change both together.
- Demo trading only. `risk_guard.py` refuses real accounts, and that stays.
- Never open, print or log the .env file or any key.
- The bots TradeForge already runs (strategies 1 to 8 in `signals.py` and `pro_strategies.py`) are separate from this system. A prompt doesn't change them unless I say so.

## How we work
- One job per prompt. If a prompt needs something from an earlier prompt that's missing, stop and tell me which prompt to run.
- A prompt that names a dashboard section writes it to Alpha/dashboard/sections, reruns Alpha/dashboard/build.py and opens Alpha/dashboard/index.html. Every prompt ends with a short plain-English summary and its FINGERPRINT line, with percentages to one decimal and ratios to two.
- Alpha/config/system.yaml only changes when a prompt says to write it, when the kill check switches a sleeve off, or when I say yes.
- No rule changes because of recent results. A change goes back through the full test process first.
- Scheduled reviews can fix code. They never change rules.
- Every idea that gets tested is counted, including the ones that fail.
- Free tools and services only.
- I commit and push to git myself. Give me the commands.
