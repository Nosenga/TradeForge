"""How the lab decides. The rules are fixed here, before any result is seen.

1. Settings are chosen on the oldest 70% of the history only (best average R with 40+ trades).
2. The newest 30% is the exam, taken with those settings.
3. PASS needs all of: 50+ exam trades, exam t of 2 or more, 3 of 4 time windows positive, still positive in the exam
   when the spread is 1.5x, and the other settings positive on average too (no lucky single setting).
4. A pass is not proof. With many exams some pass by luck, so a pass is frozen and paper-tested on candles that did
   not exist yet. A CLOSE one that was positive in all 4 periods and with its other settings is paper-tested too: that
   costs nothing, but it is not a pass and it never trades real or demo money from here.
5. On paper: PROVEN needs 50+ new trades, a positive average and t of 1.5 or more. RETIRED after 30 trades below
   -0.15R on average, or 100 trades at or below zero. Anything else stays on paper.
"""
import math

import numpy as np

TRAIN, MIN_BUILD, MIN_EXAM, T_BAR = 0.7, 40, 50, 2.0
FORWARD_TRADES, FORWARD_T, RETIRE_AFTER, RETIRE_AVG, GIVE_UP = 50, 1.5, 30, -0.15, 100


def stats(rs):
    n = len(rs)
    if n == 0:
        return {"n": 0, "avg": 0.0, "t": 0.0, "win": 0.0, "total": 0.0, "dd": 0.0}
    r = np.asarray(rs, float)
    sd = r.std(ddof=1) if n > 1 else 0.0
    eq = np.r_[0, r.cumsum()]
    return {"n": n, "avg": round(float(r.mean()), 3), "t": round(float(r.mean() / (sd / math.sqrt(n))), 2) if sd else 0.0,
            "win": round(float((r > 0).mean() * 100), 1), "total": round(float(r.sum()), 1),
            "dd": round(float((np.maximum.accumulate(eq) - eq).max()), 1)}


def decide(build, exam, windows, exam_stress, neighbours_avg):
    """(verdict, [reasons it failed])."""
    why = []
    if exam["n"] < MIN_EXAM:
        why.append(f"only {exam['n']} exam trades")
    if exam["t"] < T_BAR:
        why.append(f"exam result could be luck (t {exam['t']:.1f}, needs {T_BAR:.0f})")
    if exam["avg"] <= 0:
        why.append("loses in the exam")
    if sum(w["avg"] > 0 for w in windows) < 3:
        why.append(f"positive in only {sum(w['avg'] > 0 for w in windows)} of 4 periods")
    if exam_stress["avg"] <= 0:
        why.append("loses when the spread widens")
    if neighbours_avg <= 0:
        why.append("only works with one exact setting")
    if not why:
        return "PASS", why
    if build["avg"] > 0 and exam["avg"] > 0 and exam_stress["avg"] > 0:
        return "CLOSE", why
    return "FAIL", why


def paper_worthy(verdict, windows, neighbours_avg):
    return verdict == "PASS" or (verdict == "CLOSE" and len(windows) == 4 and all(w["avg"] > 0 for w in windows)
                                 and neighbours_avg > 0)


def forward_status(s):
    if s["n"] >= FORWARD_TRADES and s["avg"] > 0 and s["t"] >= FORWARD_T:
        return "PROVEN"
    if (s["n"] >= RETIRE_AFTER and s["avg"] < RETIRE_AVG) or (s["n"] >= GIVE_UP and s["avg"] <= 0):
        return "RETIRED"
    return "PAPER"
