---
name: review
description: Runs the ALPHA bot's weekly, monthly and quarterly reviews, explains them and fixes code that didn't follow the rules. Use for "review", "how did the bot do" or the scheduled Reviews task.
---

# Review

Python writes the reports. Your part is to read them, find out why something went wrong, and fix code. You never change a rule.

1. Work in `Backend/engine/src`, with MT5 open. Run `python -m alpha.review`. It writes every part that's due, sends the first three lines of each to my phone and rebuilds the dashboard. A part that can't get its data stays due. Tell me why, and don't fill it in yourself.
2. Read the new reports in `Alpha/reports/weekly`, `monthly` and `quarterly`. Also read the end of `Alpha/logs/scheduler.log`, because a crash there may be missing from the report.
3. For every gap in the group "Rules", every crash and every missed run, find the cause. If the code didn't follow the rules, fix the code: write a test that shows the bug, fix it, then run `python -m pytest -q` in `Backend/engine`. One fix at a time. I commit myself, so give me one commit command for each fix, with a plain message.
4. If the cause isn't in the code (the PC was asleep, HFM refused an order, a price was late), say so and change nothing.
5. An idea for the rules goes in the report's "For later" list, in one line. It's tested through `alpha/gates.py` only if I choose to.
6. After a quarterly review, show me the proposal, its checks and the exact command. Then wait. Run a command with `--yes` only after I said yes to that swap.
7. Tell me in a few plain sentences how the bot did, what you fixed and what you need from me.

Never:
- edit `Alpha/config/system.yaml`, `kill_rules.yaml`, `review_rules.yaml`, or any setting, threshold or ticker
- take a sleeve out because of one bad week or one losing month
- start the bot, send an order, or switch the schedule on or off
- open, print or log the `.env` file
