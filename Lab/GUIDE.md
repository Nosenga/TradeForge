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

## The Charts page
Switch layers on and off above the chart. Your choice is remembered.
- **Sweep levels:** prices where stops are probably waiting. The % is how often price travelled that far within 8 hours in the past. It was checked: gold's hourly levels said 23%, and price got there 22% of the time.
- **Market lean:** describes the market, it doesn't predict. On old prices it was right 47 to 52% of the time, a coin flip.
- **Past setups:** the last finished 4-hour Candle Range setups, losses included.
- The old chart with bot trades and RSI is under Classic, Bot chart.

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
