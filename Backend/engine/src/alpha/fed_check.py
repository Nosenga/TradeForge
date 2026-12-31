"""
Prompt 10: one AI call on every new Fed statement, saved before anyone knows what the market does next.

    python -m alpha.fed_check                      look for a new statement and write its packet
    python -m alpha.fed_check --save REPLY         check and save the helper's reply, from a text file
    python -m alpha.fed_check --practice           the same packet, even for an old statement
    python -m alpha.fed_check --practice --save REPLY

.claude/skills/fed-check/SKILL.md runs these and asks the helper in between. Real calls are in
Alpha/calls/fed, one file for each statement, never overwritten. Practice calls are in
Alpha/calls/practice, and the bot never reads those. This file changes no rules and sends no orders.
"""

import argparse
import csv
import html
import json
from pathlib import Path

import numpy as np
import pandas as pd

from alpha import account, ai_calls, alerts, bot, fed, prices, signals, system
from alpha import settings as cfg
from alpha.fed_redact import redact

REAL = cfg.HOME / "calls" / "fed"
PRACTICE = cfg.HOME / "calls" / "practice"
WORK = cfg.HOME / "data" / "fed_check"
TOO_OLD = 5                     # weekdays


def clock() -> pd.Timestamp:
    return pd.Timestamp.now("America/New_York").floor("s")


def newest(today: str) -> list:
    """[(date, address, text)] of the newest statement on or before `today` and the one before it."""
    out, found = [], fed.links(fed.get(fed.CALENDAR))
    fed.FOLDER.mkdir(parents=True, exist_ok=True)
    for day in sorted((d for d in found if d <= today), reverse=True):
        f = fed.FOLDER / f"{day}.txt"
        if not f.exists():
            page = fed.get(found[day])
            if not fed.is_statement(page):
                continue
            f.write_text(fed.text_of(page) + "\n", encoding="utf-8", newline="\n")
        out.append((day, found[day], f.read_text(encoding="utf-8").strip()))
        if len(out) == 2:
            return out
    raise RuntimeError("the Fed's calendar page doesn't list two statements")


def core_now(rules: dict) -> str:
    """What the bot's core holds, or before its first run, what the rules held on the last research day."""
    state = bot.read_state()
    if state and state["session"]:
        return ", ".join(p["ticker"] for p in state["core"]) or "cash"
    plan = account.core_plan({**rules, "ai_layer": False}, prices.bars(account.tickers({**rules, "sleeves": []})))["hold"]
    return ai_calls.held(cfg.load().data_end, plan)


def missed() -> list:
    path = REAL / "missed.csv"
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def look(practice: bool = False) -> str:
    """nothing, missed or ask. After ask, the helper's whole text is in packet.txt."""
    now, rules = clock(), system.load()
    (day, url, text), (_, _, before) = newest(f"{now:%Y-%m-%d}")
    if not practice:
        if (REAL / f"{day}.json").exists() or any(m["statement_date"] == day for m in missed()):
            print(f"The statement of {day} was already handled. Nothing to do.")
            return "nothing"
        age = int(np.busday_count(day, f"{now:%Y-%m-%d}"))
        if age > TOO_OLD:
            bot.add_row(REAL / "missed.csv", ["statement_date", "noticed_at", "weekdays_late"],
                        {"statement_date": day, "noticed_at": now.isoformat(), "weekdays_late": age})
            bot.alert(f"no AI call was saved for the Fed statement of {day}. It's {age} weekdays old now, so it counts as missed")
            page()
            return "missed"
    packet = f"CURRENT STATEMENT:\n{redact(text)}\n\nPREVIOUS STATEMENT:\n{redact(before)}\n\nTHE CORE HOLDS NOW: {core_now(rules)}\n"
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / "packet.txt").write_text(f"{ai_calls.instructions(rules['core'])}\n\n{packet}", encoding="utf-8", newline="\n")
    (WORK / "asked.json").write_text(json.dumps({"statement_date": day, "source_url": url, "practice": practice}), encoding="utf-8")
    print(f"New packet for the statement of {day}{' (practice)' if practice else ''}: {WORK / 'packet.txt'}\nModel: {ai_calls.MODEL}")
    return "ask"


def save(reply: str, practice: bool = False, again: bool = False, model: str = ai_calls.MODEL) -> str:
    """saved, or ask again. A second reply that fails the check is saved as a hold, like in the replay."""
    asked, rules = json.loads((WORK / "asked.json").read_text(encoding="utf-8")), system.load()
    if asked["practice"] != practice:
        raise SystemExit("The packet was made for the other mode. Look first, then save.")
    day = asked["statement_date"]
    f = (PRACTICE if practice else REAL) / f"{day}.json"
    if f.exists() and not practice:
        raise SystemExit(f"{day} already has a call, and calls are never overwritten.")
    try:
        call = ai_calls.check(reply, rules["core"])
    except ValueError as e:
        if not again:
            print(f"The reply can't be used: {e}. Ask a new helper once more, then save with --again.")
            return "ask again"
        call = {"action": "hold", "days": 0, "reason": f"Failed call: {e}."}
    now = clock()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"statement_date": day, "saved_at": now.isoformat(), **call, "model": model, "pass": "hidden",
                             "source_url": asked["source_url"]}, indent=1) + "\n", encoding="utf-8", newline="\n")
    if not practice:
        (REAL / f"{day}.reply.txt").write_text(reply.strip() + "\n", encoding="utf-8", newline="\n")
    text = (f"{'PRACTICE. ' if practice else ''}Fed statement of {day}\nCall: {say(call)}\n{call['reason']}\n"
            + ("The bot never reads practice calls." if practice else
               f"The AI layer is {'on, so the bot follows this call' if rules.get('ai_layer') else 'off, so the bot only writes this call down'}."))
    print(text)
    wrong = alerts.send(text)
    if wrong:
        print(f"Phone: {wrong}")
    page()
    return "saved"


def say(call: dict) -> str:
    return "hold, no change" if call["action"] == "hold" else f"{alerts.held(call['action'])} for {call['days']} trading days"


def saved(folder: Path) -> list:
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(folder.glob("*.json"), reverse=True)]


def next_session(now: pd.Timestamp) -> pd.Timestamp:
    """The next one to open. HFM's session for a weekday opens at 18:00 New York time the evening before."""
    return (now.tz_localize(None) + pd.Timedelta(hours=6)).normalize() + pd.offsets.BDay(1)


def section(calls: list, practice: list, gone: list, on: bool, now: pd.Timestamp) -> list:
    from alpha.live_page import table
    session = next_session(now)
    # weekdays stand in for trading days here. The bot counts real ones
    active = signals.live_call(calls, pd.bdate_range(session - pd.Timedelta(days=60), session), session)
    esc = lambda x: html.escape(str(x))
    head = ["Statement", "Call", "Reason", "Model", "Saved, New York time"]
    rows = lambda cs: [[c["statement_date"], say(c), c["reason"], c["model"], c["saved_at"][:16].replace("T", " ")] for c in cs]
    wide = lambda t: t.replace("<table>", '<table class="settings calls">')
    top = [("Newest call", f"{say(calls[0])}, on the statement of {calls[0]['statement_date']}" if calls else "None yet"),
           (f"Active for {session:%A %d %B}", say(active) if active else "No"),
           ("AI layer", "On. The bot follows an active call, unless the market filter is on." if on else "Off. The bot writes calls down and doesn't follow them.")]
    top += [("Missed", f"The statement of {m['statement_date']}, noticed {m['weekdays_late']} weekdays later") for m in gone]
    return ['<section class="panel"><h2>Fed check</h2><p class="sub">One AI call on every new Fed statement, with dates and names hidden. '
            'Each is saved once, before the market has answered it, so together they become the clean test that the replay wasn\'t.</p>'
            '<table class="settings"><tbody>', *(f"<tr><td>{esc(a)}</td><td>{esc(b)}</td></tr>" for a, b in top), "</tbody></table>",
            '<p class="sub small">Every call</p>', wide(table(head, rows(calls), "No calls yet.")),
            '<p class="sub small">Practice calls, which the bot never reads</p>', wide(table(head, rows(practice), "None.")), "</section>"]


def save_page():
    from alpha.overview import save_section
    save_section("10_fed", section(saved(REAL), saved(PRACTICE), missed(), bool(system.load().get("ai_layer")), clock()))


def page():
    from alpha import live_page
    live_page.refresh()                          # it saves this section too


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--practice", action="store_true")
    ap.add_argument("--save", metavar="REPLY", help="a text file with the helper's reply")
    ap.add_argument("--again", action="store_true", help="this is the second try")
    ap.add_argument("--model", default=ai_calls.MODEL, help="the model that really answered")
    args = ap.parse_args()
    if args.save:
        save(Path(args.save).read_text(encoding="utf-8-sig"), args.practice, args.again, args.model)
    else:
        look(args.practice)


if __name__ == "__main__":
    main()
