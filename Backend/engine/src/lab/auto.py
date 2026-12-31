"""The lab's own routine, no Claude needed: python -m lab.auto [--link URL] [--text FILE] [--no-search] [--no-combine] [--saved]

Once a week TradeForge runs this by itself: find new strategies, test them on every market, look for better
combinations, update the paper results and the weights, then send one Telegram message.
"""
import argparse
import os
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

from lab import combine, data, find, judge, library, rules, teach
from lab.run import Lab, full, load_env, now


def test_ideas(lab, ids):
    lab.known = library.everything()
    out = []
    for id_ in ids:
        for sym in data.SYMBOLS:
            out.append(lab.test(id_, sym))
    return out


def combinations(lab):
    """One new combination per market takes the exam. Search details in lab/combine.py."""
    out = []
    for sym in data.SYMBOLS:
        got = combine.search(data.Bars(sym, lab.frames(sym)), lab.known)
        if not got:
            continue
        mix, base = got
        id_ = "mix_" + rules.rules_id(mix)
        if (id_, sym) in lab.tests:
            continue
        items = library.ideas()
        if id_ not in {x["id"] for x in items}:
            items.append({"id": id_, "kind": "mix", "name": combine.title(mix, lab.known[base]["name"]), "rules": mix, "url": lab.known[base]["url"],
                          "source": "Combined by the lab from: " + lab.known[base]["name"], "found": now(), "missing": []})
            library.save(items)
        lab.known = library.everything()
        out.append(lab.test(id_, sym))
    return out


def learn(job):
    """Lessons are an extra: whatever goes wrong there never spoils the strategy round."""
    try:
        return job()[0]
    except Exception as e:  # noqa: BLE001
        print(f"Lessons skipped: {type(e).__name__}: {e}")
        return None


def report(lab, note, results, before):
    """The weekly message. Plain numbers, bad news included."""
    name = lambda t: escape(f"{lab.known[t['recipe']]['name']} on {t['symbol']}")       # noqa: E731
    lines = [f"🔬 <b>Strategy lab, weekly round</b>\n{escape(note)}."]
    good = [t for t in results if t["verdict"] != "FAIL"]
    lines.append(f"Tested {len(results)} strategy and market pairs: {sum(t['verdict'] == 'PASS' for t in good)} passed, "
                 f"{sum(t['verdict'] == 'CLOSE' for t in good)} came close.")
    lines += [f"• {name(t)}: {t['verdict'].lower()}, {t['exam']['avg']:+.2f}R over {t['exam']['n']} exam trades" for t in good[:5]]
    for f in lab.frozen:
        if f["status"] != before.get((f["recipe"], f["symbol"]), "PAPER"):
            lines.append(f"• {name(f)} is now <b>{f['status'].lower()}</b> on paper: {f['forward']['avg']:+.2f}R over {f['forward']['n']} trades")
    share = judge.lean(lab.frozen)
    lines.append("Leaning on: " + ", ".join(f"{name({'recipe': r, 'symbol': s})} {w:.0%}" for (r, s), w in sorted(share.items(), key=lambda x: -x[1]))
                 if share else "No strategy has earned any weight on paper yet.")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--link")
    p.add_argument("--text")
    p.add_argument("--no-search", action="store_true")
    p.add_argument("--no-combine", action="store_true")
    p.add_argument("--saved", action="store_true")
    a = p.parse_args(argv)
    load_env()
    if a.link or a.text:
        text = None
        if a.text:
            text = Path(a.text).read_text(encoding="utf-8")
        new, note = find.one(url=a.link, text=text)
        if new:
            lab = Lab(a.saved)
            test_ideas(lab, [i for i, _ in new])
            lab.forward()
            lab.save()
        print(note)
        if text or find.KEPT.get(a.link or ""):
            title = next((x["title"] for x in find.Diary().log if x["url"] == (a.link or "")), "Your own text")
            print(learn(lambda: teach.one(title, text or find.KEPT[a.link], a.link or "")))
        return
    new, note = ([], "Searching was off") if a.no_search else find.hunt()
    lab = Lab(a.saved)
    before = {(f["recipe"], f["symbol"]): f["status"] for f in lab.frozen}
    waiting = [k for k, v in lab.known.items() if v["kind"] == "web" and not any((k, s) in lab.tests for s in data.SYMBOLS)]
    results = test_ideas(lab, waiting)
    if not a.no_combine:
        results += combinations(lab)
    lab.forward()
    lab.save()
    # A round that couldn't read anything (no internet, AI service down) is tried again tomorrow, with one message a week.
    failed = not a.no_search and not note.startswith(("Read", "No AI key"))
    told = data.read_json("auto.json", {}).get("told")
    quiet = failed and not results and told and datetime.now(timezone.utc) - datetime.fromisoformat(told) < timedelta(days=7)
    data.write_json("auto.json", {"last": now(), "retry": failed, "note": note, "tested": len(results), "told": told if quiet else now()})
    text = report(lab, note, results, before)
    if not a.no_search:
        fresh = learn(teach.round_)
        if isinstance(fresh, list) and fresh:
            text += "\n📘 New on the Learn page: " + "; ".join(escape(t) for t in fresh)
    print(text)
    if os.getenv("TELEGRAM_BOT_TOKEN", "").strip() and not quiet:
        try:
            import notifier
            if notifier.send(text, "lab"):
                notifier._q.join()                 # wait: this program ends here
        except Exception as e:  # noqa: BLE001
            print(f"Telegram message not sent: {type(e).__name__}")


if __name__ == "__main__":
    main()
