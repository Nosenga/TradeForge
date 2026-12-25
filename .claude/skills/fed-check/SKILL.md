---
name: fed-check
description: Checks for a new Fed policy statement and saves one AI call on it for the ALPHA bot. Use for "Fed check", for the scheduled Fed check, or with the word "practice" for a practice call.
---

# Fed check

Follow these steps in order. Python does everything except the one judgment call.

1. Work in `Backend/engine/src`. Run `python -m alpha.fed_check`, or `python -m alpha.fed_check --practice` when I said "practice". Use the same mode in every step.
2. If it says there is nothing to do, or that the statement counts as missed, stop. A scheduled run then ends without a report.
3. If it made a packet, start one fresh helper with no memory of this chat, on the model it names (Claude Sonnet 5.6). Send it the whole text of `Alpha/data/fed_check/packet.txt` and nothing else: no date, no file name, no news, no hint of what you think. It must not use any tools.
4. Write the helper's reply, unchanged, to `Alpha/data/fed_check/reply.txt`. Run `python -m alpha.fed_check --save ../../../Alpha/data/fed_check/reply.txt`, with `--practice` in practice mode.
5. If the reply can't be used, ask one new helper the same way and save with `--again`. Don't try a third time.
6. Tell me the call, its days and its reason, and whether the message reached my phone.

If this app can't run Claude Sonnet 5.6, use the model you have and add `--model "<its real name>"` when you save. Say so in your report, because only Claude Sonnet 5.6 was tested.

Never:
- write, change or delete a file in `Alpha/calls` yourself, or backdate a call
- answer the packet yourself, or ask again because you don't like the answer
- change `Alpha/config/system.yaml` or any rule file, or switch the AI layer on
- place an order or start the bot
- open, print or log the `.env` file
