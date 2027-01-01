# Running TradeForge without Claude

Everything here is free and runs on your PC. Claude isn't needed for any of it.

## Set it up once
1. Get a free AI key. One is enough, two is safer because the second takes over if the first stops:
   - Gemini: https://aistudio.google.com/apikey
   - Groq: https://console.groq.com/keys
2. Open `Backend/engine/.env` and add the line or lines:
   ```
   GEMINI_API_KEY=your key
   GROQ_API_KEY=your key
   ```
3. Save the file and refresh the **Strategy lab** page. It now says which service reads the pages, and the first search starts by itself. You don't need to restart.

Never add a card to these accounts. On a free plan they simply stop when the daily limit is used up. The AI only gets the text of public web pages, never your account, balance or trades. Free plans may use that text to improve their products.

## What happens by itself
This only happens while TradeForge and MT5 are open. If the PC was off, it catches up at the next start.

| When | What |
|---|---|
| Every day | New paper trades are added for the strategies being followed |
| Every week | It searches the web, reads up to 12 new pages, tests what it finds on your 5 markets, tries new combinations and sends one Telegram message |
| Every 30 days | Everything still in the race is tested again with the newest prices |

It never places a trade.

## Order flow on the Day Desk
- **Bitcoin** shows real buying and selling from Binance's free public data. No key needed.
- **Gold, silver, NAS100 and USDJPY** show an estimate, because nobody gives their real numbers away for free. It is worked out from how far the price moves each minute in MT5. In the first check it picked the right side 66% of the time, the candle's colour alone 65%, so don't lean on it. Once a day TradeForge scores the same estimate against the real Bitcoin numbers and shows the result under the chart.
- "Agrees" and "against" are there to help you read the chart. On Bitcoin from 2022 to 2026, Candle Range trades that agreed with order flow did no better than the others. Your journal shows if your own reading does.

## Practising a funded account
- Press **Start phase 1** on the Day Desk. You begin with a pretend $2,500 and every trade you place by hand after that counts, with the rules of The5ers' High Stakes challenge: 10% profit in phase 1, 5% in phase 2, never 5% down in a day or 10% in total, and 3 days of at least 0.5% profit in each phase.
- While it runs, the lots, daily limit and goal are worked out for $2,500 instead of your demo's balance. Always use those lots, or the result says nothing.
- Telegram warns you when half of the day's limit is used, when less than a quarter is left, and when a phase is passed or lost. A lost challenge stays lost, also if the price comes back.
- Keep TradeForge open while you have a trade open. When it is closed it only sees how trades ended, not how deep they went.
- It only watches: it can't close a trade. If you buy a real one, log in to it in MT5, press **Stop the challenge** and then **Start phase 1** again. The firm's own dashboard has the last word.
- The rules were read on 31 December 2026 from comparison sites. Check them on the5ers.com before you pay. To change them: `RULES` at the top of `Backend/engine/src/challenge.py`.

## Telegram alerts
- Sent: new 4-hour Candle Range setups, and a message when your goal, loss limit or number of trades is reached. Also order flow marks (absorption or divergence) at the high or low of the 4-hour range, once per candle: a heads-up, not an entry. Under Change plan you can switch each kind off, or add the 1-hour ranges.
- Not sent: setups with a target under half the stop, setups after your day is finished, and anything that is only history on the Charts page.
- TradeForge and MT5 have to be open. A 4-hour setup that formed while they were closed is still sent for 2 hours, marked as late, if there is enough room left.
- The Telegram card on the Day Desk shows the last alerts, why one wasn't sent, and has a test button.

## The Charts page
Switch layers on and off above the chart. Your choice is remembered.
- **Sweep levels:** prices where stops are probably waiting. The % is how often price travelled that far within 8 hours in the past. It was checked: gold's hourly levels said 23%, and price got there 22% of the time.
- **Market lean:** describes the market, it doesn't predict. On old prices it was right 47 to 52% of the time, a coin flip.
- **Past setups:** the last finished 4-hour Candle Range setups, losses included.
- The old chart with bot trades and RSI is under Classic, Bot chart.
- **Drawing tools:** trend line, path (click point after point, click the last one again to finish), parallel channel, horizontal line and ray, vertical line, rectangle, Fibonacci, ruler, text note, and a buy or sell position with stop, target and R. Rectangles and channels have an optional middle line: click the drawing and tick **Middle line**. Click a drawing to move, colour or delete it. The magnet snaps to candle prices, Ctrl+Z undoes. Drawings are kept per market in this browser only, and they never place a trade.
- **Full screen:** the button beside the timeframes. Esc closes it.

## The Replay page
Go back to a day in the past, move candle by candle and practise trades. It never touches your account, your journal or the funded account practice. TradeForge does learn from your trades there, see below.
- **Start:** "Surprise me" picks a random 4-hour close and can hide the date. "Pick a day" goes where you want.
- **Move:** Play, or the space bar. The right arrow is the next candle. "Next 4h setup" runs on until a 4-hour Candle Range setup is complete. Tick "Watch candles form" to see a big candle grow. You can't go back a candle, or the result would mean nothing.
- **Trade:** type a stop and a target, or draw a Buy or Sell position and press "Use my Buy drawing". Leave Entry empty to get in now, or type a price to wait for it. One trade at a time.
- **Costs:** the spread of that candle and the usual slippage are in every result. If a candle touches your stop and your target, the stop counts. The overnight fee isn't counted.
- **Candles:** 5-minute steps as far back as MT5 has them, 15-minute steps before that. The first visit reads them from MT5 in the background, which can take a few minutes. After that MT5 may be closed. They refresh every 3 days when you open the page.
- Everything is in `Lab/data/replay.json`. Delete that file to start over, or copy it to keep a backup. Drawings stay in your browser.

## What TradeForge learns from you
It reads your closed MT5 trades from the last year and every closed trade on the Replay page. It runs on this PC, without AI, and sends nothing anywhere.
- **Facts** it sees by itself: market, buy or sell, time of day, trading within an hour of a loss, and going over your daily maximum.
- **Your words:** the setup, order flow, followed the plan, and the note. It recognises phrases such as "chased it" or "moved my stop". Pick one from **+ Habit**, or make your own with a hashtag, such as `#asian-range`. Remove a habit it read wrongly with the small x.
- **When it trusts a pattern:** at least 30 trades, in the older and the newer half, and too far from zero for luck. A pattern that works also needs 10 MT5 trades, because practice has no nerves. In a test, 6% of made-up traders with no pattern at all still got a false lesson in 200 trades. A trader losing 0.5R a trade was caught 73% of the time, one losing 0.3R 34%.
- **What it does then:** it halves the lot size for a fact that costs you money, says so under the lots, adds a line to Telegram setups, and sends one message per new lesson. Setups and habits only give a reminder, because you often write them down after you know the result. It never makes a lot bigger, hides a setup or places a trade.
- **Switch it off:** Day Desk, Change plan, "Halve the lot size".
- Replaying days you already played doesn't count, and neither does a trade without a stop loss.

## If it feels slow
Open `logs/tradeforge.log`. A turtle (🐢) marks each request that took over a second. "Timeout (0:00:08)!" means everything stood still, and the lines under it say where.

## The Learn page
- **Lessons** and **Basics** are part of TradeForge and need no internet and no AI.
- **Practice** uses the real candles in `Lab/data`. Your score stays in your browser.
- **From the web:** after each weekly round a free AI reads up to 8 of the pages again, as a teacher, and keeps at most 4 lessons. Each point must rest on a sentence of the page, and a second check compares them. Mistakes still happen, so open the source. "Not useful" hides a lesson and teaches the AI what to skip.
- The lessons are in `Lab/lessons.json`. "Find new lessons" on the page, or `python -m lab.teach`, starts a round by hand.
- A link or text you paste on the Strategy lab page can become a lesson too.

## How to use the results
- **Failed:** forget it.
- **Close:** interesting, not good enough. Don't trade it.
- **Passed:** promising. It goes on paper first, because some ideas pass by luck.
- **Proven on paper:** 50 or more new trades, with a profit. Only now is it worth trying on your demo, by hand, at normal risk.
- **Weight:** how much of your attention a strategy has earned on new trades. It moves slowly on purpose. Switching after a loss made results worse in your own SignalForge test (-0.57R a trade against -0.34R).

Most ideas will fail. That is the lab doing its job.

## Things you can change
- **What it searches for:** edit `Lab/sources.json` (it appears after the first round). `searches` holds the search phrases; 4 are used each week. `feeds` holds blog feeds.
- **Test one strategy now:** paste a link, or a video's transcript, in the box on the Strategy lab page. Reading a transcript works better than a link to the video.
- **Remove a found strategy:** delete its block in `Lab/ideas.json`.
- **Web search:** add a free key from https://tavily.com as `TAVILY_API_KEY` (no card). Without it the search is often full. The blogs, MQL5 and arXiv are read either way.
- **Pick the AI model yourself:** `LAB_GEMINI_MODEL=` or `LAB_GROQ_MODEL=` in `.env`. Normally leave this out: it picks the newest free model by itself.
- **A model on your own PC:** install Ollama, download a model, add `LAB_OLLAMA=true`. Slower, but no key and no limit.

## When something goes wrong
| You see | Do this |
|---|---|
| "No AI key is set" | Add a key to `Backend/engine/.env` and save it |
| "the key was refused" | Make a new key on the same page and replace the old one |
| "No AI service answered" | The free limit is probably used up. It tries again tomorrow by itself |
| "None of the sources could be reached" | Check your internet. It tries again tomorrow by itself |
| "The last run stopped with an error" | Read the red text in the backend window, then see below |
| "web search has no room" | Add the free `TAVILY_API_KEY`, see above |
| MT5 can't be read | Open MT5, check `MT5_LOGIN`, `MT5_PASSWORD` and `MT5_SERVER` in `.env`. HFM demos can expire: open a new one and update these three lines |
| "Skipped a damaged idea" | A block in `Lab/ideas.json` was edited wrongly. Fix or delete it |

Run a part by hand to see its full messages. Open PowerShell in `Backend\engine\src`:
```
..\..\..\.venv\Scripts\python.exe -m lab.auto                 the whole weekly round
..\..\..\.venv\Scripts\python.exe -m lab.auto --no-search     only test and combine
..\..\..\.venv\Scripts\python.exe -m lab.run                  test everything again
..\..\..\.venv\Scripts\python.exe -m lab.run --forward        only the paper results
..\..\..\.venv\Scripts\python.exe -m pytest test_lab.py test_lab_auto.py test_day_desk.py     check that the code is healthy
```

**Asking another free AI for help:** give it the red error text and the one file it names. Never paste your `.env`. After any change run the `pytest` line above. If it doesn't say "passed", undo the change with `git checkout -- path\to\file`.

**Going back to a version that worked:** `git log --oneline` lists the versions, `git switch --detach <code>` opens one, `git switch -` returns.

## Adding a market
In `Backend/engine/src/lab/data.py`, add its name to `SYMBOLS` and its costs to `COSTS` (`spread_factor` 1.1 and a realistic `slip` in price units), then run `python -m lab.run --symbol NAME`.
