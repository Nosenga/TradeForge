"""
Prompt 8B: three risk limits on top of the rules. They never change system.yaml, and can only make the bot do less.

    python -m alpha.limits               show the limits
    python -m alpha.limits pause         no new sleeve trades. The core, the exits and the stops carry on
    python -m alpha.limits sell          sell everything at the next run, then stay paused
    python -m alpha.limits resume        end the pause
    python -m alpha.limits borrow        end the borrowing stop: the account's high starts again at its last equity

Pause: the file Alpha/PAUSE exists. "sell all" on its first line sells everything.
Bad-day stop: the account is more than 5% below its last run, so the bot makes Alpha/PAUSE itself.
Borrowing stop: the account is further below its high than its worst drop in training. New sleeve
trades take their slot out of the core until it's back within half of that distance.
The 3% rule of Prompt 8 is here too: no new sleeve trades for that one run.
"""

import argparse
import json
from dataclasses import dataclass

from alpha import settings as cfg

PAUSE = cfg.HOME / "PAUSE"
SELL = "sell all"
MOST_LOST, BAD_DAY = 0.03, 0.05
FORCE = ("pause", SELL, "bad day", "borrowing stop")


@dataclass
class Limits:
    pause: str = None               # the first line of the PAUSE file, or None without one
    bad_day: float = None           # the drop that sets off the bad-day stop in this run
    small_drop: float = None        # the drop that sets off the 3% rule
    no_borrowing: bool = False
    fall: float = 0.0               # how far the account is below its high
    line: float = None              # the fall that stops borrowing
    high: float = None
    core_line: bool = False         # the account crossed the core's kill line (alpha/kill.py)

    @property
    def sell_all(self) -> bool:
        return self.pause is not None and self.pause.strip().lower() == SELL

    @property
    def no_entries(self) -> bool:
        return self.pause is not None or self.small_drop is not None or self.core_line

    @property
    def names(self) -> str:
        """The limits that are on, for the order log."""
        on = [(SELL, self.sell_all), ("bad day", self.bad_day is not None),
              ("pause", self.pause is not None and not self.sell_all and self.bad_day is None),
              ("3% rule", self.small_drop is not None), ("borrowing stop", self.no_borrowing), ("core kill line", self.core_line)]
        return " + ".join(name for name, yes in on if yes)


def pause_files() -> list:
    """Notepad likes to add .txt, so PAUSE.txt counts too."""
    return [f for f in (PAUSE, PAUSE.with_name(PAUSE.name + ".txt")) if f.exists()]


def pause_line():
    """The first line of the PAUSE file. None when there's no file, "" when it's empty."""
    lines = [(f.read_text(encoding="utf-8-sig").splitlines() or [""])[0].strip() for f in pause_files()]
    return next((x for x in lines if x.lower() == SELL), lines[0] if lines else None)


def write_pause(line: str):
    PAUSE.write_text(line + "\n", encoding="utf-8", newline="\n")


def tested_fall() -> float:
    """The worst drop in training of the rules in system.yaml, as a positive share."""
    now, first = cfg.HOME / "results" / "current.json", cfg.HOME / "results" / "account.json"
    if now.exists():
        return -json.loads(now.read_text(encoding="utf-8"))["training"]["max_drawdown"]
    return -json.loads(first.read_text(encoding="utf-8"))["on_top"]["Training"]["max_drawdown"]


def check(state: dict, equity: float, line: float, paused, force: str = None) -> tuple:
    """(limits, alerts) for this run. Changes nothing. `paused` is what pause_line() returned."""
    last, high = state["equity"], max(state.get("high") or 0.0, equity)
    out = Limits(pause=paused, line=line, high=high, fall=1 - equity / high)
    alerts = []
    drop = 1 - equity / last if last else 0.0
    if force == "bad day":
        drop = 0.06
    if drop > BAD_DAY:
        out.bad_day = drop
        if out.pause is None:
            out.pause = f"bad day: the account fell {drop:.1%} since the last run"
        alerts.append(f"the account fell {drop:.1%} since the last run, so the bot is paused. No new sleeve trades until you resume it")
    elif drop > MOST_LOST:
        out.small_drop = drop
        alerts.append(f"the account is {drop:.1%} below its last run, so no new sleeve trades today")
    if force in ("pause", SELL):
        out.pause = SELL if force == SELL else "paused by hand"
    if out.sell_all:
        alerts.append("told to sell everything, so the bot sells every position it holds and stays paused")
    elif out.pause is not None and out.bad_day is None:
        alerts.append(f"the bot is paused{f' ({out.pause})' if out.pause else ''}: no new sleeve trades")
    if force == "borrowing stop":
        out.fall = line + 0.01
    was = bool(state.get("borrowing_stop"))
    out.no_borrowing = out.fall > (line / 2 if was else line)
    if out.no_borrowing and not was:
        alerts.append(f"the account is {out.fall:.1%} below its high (the limit is {line:.1%}), so new sleeve trades come out of the core")
    if was and not out.no_borrowing:
        alerts.append(f"the account is back within {line / 2:.1%} of its high, so sleeve trades can borrow again")
    return out, alerts


def rows(state, paused, line: float) -> list:
    """(limit, state) for the dashboard."""
    high, last = (state or {}).get("high"), (state or {}).get("equity")
    far = f"the account is {1 - last / high:.1%} below its high" if high and last else "no real run yet"
    pause = ("off" if paused is None else "on: sells everything at the next run, then holds nothing" if paused.lower() == SELL
             else f"on{f', {paused}' if paused else ''}: no new sleeve trades")
    return [("Pause", pause), ("Bad-day stop", f"pauses the bot after a fall of more than {BAD_DAY:.0%} between two runs"),
            ("Borrowing stop", f"{'on' if (state or {}).get('borrowing_stop') else 'off'}: {far}, and the limit is {line:.1%}")]


def next_run(paused) -> str:
    if paused is None:
        return "The next run trades normally."
    if paused.lower() == SELL:
        return "The next run sells every position the bot holds. After that it holds nothing until you resume it."
    return "The next run opens no new sleeve trades. The core follows its rule, and open trades keep their exits and stops."


def main():
    from alpha import bot, live_page
    ap = argparse.ArgumentParser()
    ap.add_argument("do", nargs="?", choices=["pause", "sell", "resume", "borrow"])
    do = ap.parse_args().do
    if do in ("pause", "sell"):
        write_pause(SELL if do == "sell" else "paused by hand")
    elif do == "resume":
        for f in pause_files():
            f.unlink()
    elif do == "borrow":
        try:
            with bot.Lock():
                state = bot.read_state()
                if not state or not state["equity"]:
                    raise bot.Stop("the bot hasn't made a real run yet, so there is no borrowing stop to end")
                state.update(high=state["equity"], borrowing_stop=False)
                bot.write_json("state.json", state)
        except bot.Stop as e:
            raise SystemExit(f"Stopped: {e}")
    for name, text in rows(bot.read_state(), pause_line(), tested_fall()):
        print(f"{name + ':':16} {text}")
    print(next_run(pause_line()))
    if do:
        live_page.refresh()


if __name__ == "__main__":
    main()
