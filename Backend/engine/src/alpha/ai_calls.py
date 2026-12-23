"""
The calls an AI helper gives the core after each Fed statement: packets out, checked replies in.

    python -m alpha.ai_calls packets FOLDER        one file per call: the instructions and its packet
    python -m alpha.ai_calls save FOLDER FILE      save replies from a JSON file {packet name: reply}
    python -m alpha.ai_calls seal                  hash every call once both passes are complete

Each call is its own file in Alpha/results/ai_replay/<pass>, saved as it comes back and never
overwritten. A reply that fails the check is asked for once more; after that it counts as hold.
Packet files have shuffled names, so a name doesn't say when its statement was released.
"""

import hashlib
import json
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from alpha import account, fed, prices, system
from alpha import settings as cfg
from alpha.fed_redact import redact

FOLDER = cfg.HOME / "results" / "ai_replay"
SEAL = FOLDER / "sealed.json"
PROMPT = Path(__file__).parent / "fed_call_prompt.txt"
PASSES = ("dated", "hidden")
DAYS = (5, 10, 20)
MODEL = "Claude Sonnet 5.6"


def instructions(core: dict) -> str:
    text = PROMPT.read_text(encoding="utf-8").strip()
    if f"holds {core['engine']} when" not in text or f"{core['line_days']}-day" not in text or core["safe"] not in text:
        raise ValueError("fed_call_prompt.txt names another core than system.yaml")
    return text


def held(day: str, plan: pd.Series) -> str:
    """What the core held at that day's close, from its hold column."""
    now = plan.shift(1).loc[:day].iloc[-1]
    return "cash" if now == cfg.CASH else now


def packets(rules=None) -> dict:
    """{(pass, date): packet text} for every statement from the training start on."""
    s, rules = cfg.load(), rules or system.load()
    texts = fed.saved()
    days = list(texts)
    plan = account.core_plan({**rules, "ai_layer": False}, prices.bars(account.tickers({**rules, "sleeves": []})))["hold"]
    out = {}
    for before, day in zip(days, days[1:]):
        if not s.train[0] <= day <= s.data_end:
            continue
        for p in PASSES:
            show = (lambda d: f" ({d})") if p == "dated" else (lambda d: "")
            clean = (lambda t: t) if p == "dated" else redact
            out[p, day] = (f"CURRENT STATEMENT{show(day)}:\n{clean(texts[day]).strip()}\n\n"
                           f"PREVIOUS STATEMENT{show(before)}:\n{clean(texts[before]).strip()}\n\n"
                           f"THE CORE HOLDS NOW: {held(day, plan)}\n")
    return out


def packet_names(keys) -> dict:
    """{(pass, date): file name}, shuffled the same way every time."""
    keys = sorted(keys)
    numbers = list(range(1, len(keys) + 1))
    random.Random(7).shuffle(numbers)
    return {k: f"packet_{n:03d}" for k, n in zip(keys, numbers)}


def check(reply: str, core: dict) -> dict:
    """The call inside a reply, or ValueError saying what is wrong with it."""
    found = re.search(r"\{.*\}", reply, re.S)
    if not found:
        raise ValueError("no JSON")
    try:
        call = json.loads(found[0])
    except json.JSONDecodeError as e:
        raise ValueError("not valid JSON") from e
    if not isinstance(call, dict) or set(call) != {"action", "days", "reason"}:
        raise ValueError("needs exactly action, days and reason")
    actions = {"hold": "hold", "cash": cfg.CASH, **{core[k].lower(): core[k] for k in ("engine", "safe")}}
    action = actions.get(str(call["action"]).strip().lower())
    if action is None:
        raise ValueError(f"unknown action {call['action']!r}")
    if type(call["days"]) is not int or call["days"] not in ((0,) if action == "hold" else DAYS):
        raise ValueError(f"{action} can't last {call['days']!r} days")
    reason = str(call["reason"]).strip()
    if not reason or re.search(r"[.!?]['\")\]]*\s+[A-Z\[]", reason.replace("U.S.", "US")):
        raise ValueError("the reason isn't one sentence")
    return {"action": action, "days": call["days"], "reason": reason}


def save(which: str, day: str, reply: str, packet: str, core: dict, again: bool = False) -> str:
    """Save one call. Returns 'saved', 'ask again' or 'failed'."""
    f = FOLDER / which / f"{day}.json"
    if f.exists() or SEAL.exists():
        raise FileExistsError(f"{which} {day}: calls are never overwritten")
    try:
        call, state = check(reply, core), "saved"
    except ValueError as e:
        if not again:
            return "ask again"
        call, state = {"action": "hold", "days": 0, "reason": f"Failed call: {e}."}, "failed"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"statement": day, "pass": which, "model": MODEL, **call, "failed": state == "failed", "asked_again": again,
                             "reply": reply, "packet_hash": digest(packet.encode()),
                             "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=1) + "\n",
                 encoding="utf-8", newline="\n")
    return state


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def seal():
    want = packets()
    missing = [f"{p} {d}" for p, d in want if not (FOLDER / p / f"{d}.json").exists()]
    if missing:
        raise SystemExit(f"{len(missing)} calls missing: {', '.join(missing[:5])}")
    if SEAL.exists():
        raise SystemExit("already sealed")
    files = {f"{p}/{d}.json": digest((FOLDER / p / f"{d}.json").read_bytes().replace(b"\r\n", b"\n")) for p, d in sorted(want)}
    SEAL.write_text(json.dumps({"sealed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": MODEL, "files": files},
                               indent=1) + "\n", encoding="utf-8", newline="\n")


def sealed_calls() -> dict:
    """{pass: DataFrame by statement date}, only when nothing changed since the seal."""
    if not SEAL.exists():
        raise SystemExit("The calls aren't sealed yet, so nothing gets scored. Run: python -m alpha.ai_calls seal")
    rows = {p: [] for p in PASSES}
    for name, want in json.loads(SEAL.read_text(encoding="utf-8"))["files"].items():
        data = (FOLDER / name).read_bytes().replace(b"\r\n", b"\n")
        if digest(data) != want:
            raise SystemExit(f"{name} changed after it was sealed")
        rows[name.split("/")[0]].append(json.loads(data))
    return {p: pd.DataFrame(r).assign(date=lambda d: pd.to_datetime(d["statement"])).set_index("date").sort_index() for p, r in rows.items()}


def main():
    what, core = sys.argv[1], system.load()["core"]
    if what == "seal":
        seal()
        print("sealed")
        return
    folder, texts = Path(sys.argv[2]), packets()
    files = packet_names(texts)
    if what == "packets":
        folder.mkdir(parents=True, exist_ok=True)
        for key, name in files.items():
            (folder / f"{name}.txt").write_text(f"{instructions(core)}\n\n{texts[key]}", encoding="utf-8", newline="\n")
        print(f"{len(files)} packets")
    elif what == "save":
        keys = {n: k for k, n in files.items()}
        for name, reply in json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")).items():
            again = name.endswith("+")
            key = keys[name.rstrip("+")]
            print(name, save(*key, reply, texts[key], core, again))


if __name__ == "__main__":
    main()
