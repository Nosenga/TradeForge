"""
Prompt 9: Windows starts this every 30 minutes. It decides from HFM's clock whether there is anything to do.

    python -m alpha.tick --dry-run     say what it would do now, and do nothing
    python -m alpha.tick               do it. Between 01:05 and 06:30 HFM time that is a REAL run

HFM's clock is New York time + 7 hours all year, so this PC's time zone and clock changes don't matter:
- 01:05 to 06:30, Monday to Friday: the run, if this session's hasn't happened. If it stopped, it tries again.
- from 06:30: one missed-run alert, if there was still no run.
- 16:35 to 18:00 (9:35 to 11:00 am in New York): the check of positions and stops, if it hasn't happened.
- Saturday from 10:00, and Sunday: the reviews (alpha/review.py), if this week's haven't happened.
"""

import argparse
import csv
import json
import sys

import pandas as pd

from alpha import alerts, bot, morning, review
from alpha import settings as cfg

LATE = pd.Timedelta(hours=6, minutes=30)
CHECK = pd.Timedelta(hours=16, minutes=35), pd.Timedelta(hours=18)
REVIEW = pd.Timedelta(hours=10)
SCHEDULER_LOG = cfg.HOME / "logs" / "scheduler.log"


def decide(now, ran, checked, warned, reviewed=None) -> str:
    """run, check, missed, review or nothing. The others say for which day each last happened."""
    day, clock = f"{now:%Y-%m-%d}", now - now.normalize()
    if now.dayofweek > 4:
        saturday = now.normalize() - pd.Timedelta(days=now.dayofweek - 5)
        return "review" if ran and now >= saturday + REVIEW and (not reviewed or pd.Timestamp(reviewed) < saturday) else "nothing"
    if ran != day:
        if bot.OPENS <= clock < LATE:
            return "run"
        return "missed" if clock >= LATE and warned != day else "nothing"
    return "check" if CHECK[0] <= clock < CHECK[1] and checked != day else "nothing"


def known() -> dict:
    """What decide() needs, from the bot's own files."""
    state, path = bot.read_state() or {}, bot.LOGS / "runs.csv"
    checked = None
    if path.exists():
        with open(path, encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                if (row["result"] or "").startswith("check: "):
                    checked = row["session"]
    path = bot.LOGS / "tick.json"
    memory = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {"ran": state.get("session"), "checked": checked, "warned": memory.get("warned"), "reviewed": review.read_state().get("weekly")}


def market_open(session) -> bool:
    """False on a holiday. True when MT5 can't be asked, because then the run or the alert has to say so."""
    from alpha import system
    try:
        return bot.connect().trades_today(system.load()["core"]["engine"], session)
    except RuntimeError as e:
        print(f"MT5: {e}")
        return True


def tick(dry: bool = False) -> str:
    from alpha.broker import server_now
    now = server_now()
    do, day = decide(now, **known()), f"{now:%Y-%m-%d}"
    if do in ("run", "missed") and not market_open(now.normalize()):
        do = "holiday"
    print(f"{bot.now()} HFM {now:%a %Y-%m-%d %H:%M}: {do}{' (not done, this is a dry run)' if dry else ''}")
    if dry:
        return do
    if do == "run":
        bot.real_run()
    elif do == "check":
        morning.main()
    elif do == "review":
        review.run(now.normalize())
    elif do == "missed":
        bot.alert(f"no finished run for {now:%a %d %b}. The PC may have been off or asleep, or the run stopped")
        bot.write_json("tick.json", {"warned": day})
    return do


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--log", action="store_true", help="write to Alpha/logs/scheduler.log. The scheduler uses this")
    args = ap.parse_args()
    if args.log:                                 # the scheduler has no window to print to
        SCHEDULER_LOG.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(SCHEDULER_LOG, "a", encoding="utf-8", buffering=1)
    try:
        tick(args.dry_run)
    except Exception as e:
        if args.dry_run:
            raise
        bot.alert(f"the scheduler's step crashed ({type(e).__name__}: {e})")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
