"""Candle Range practice on real old candles: one random moment, the reader decides, then the next day is shown."""
import random

import numpy as np

from lab import candle_range, data

_bars = {}
BEFORE, AFTER = 5, 96                      # range candles shown before the question; M15 candles shown after it


def bars(symbol):
    if symbol not in _bars:
        df = data.load(symbol, use_mt5=False).tail(20000).reset_index(drop=True)
        _bars[symbol] = data.Bars(symbol, df)
    return _bars[symbol]


def judge(B, c1, a, b):
    """The rules' answer when candle C2 (bars a..b-1) has closed: (side or None, why, stop, high, low)."""
    side, sl, hi, lo = candle_range.sweep(B, c1, a, b)
    top, bot, c, e = B.h[a:b].max(), B.l[a:b].min(), B.c[b - 1], B.o[b]
    if side is None:
        return None, ("It took both sides of the range, so there is no trade." if top > hi and bot < lo
                      else "It stayed inside the range. Nothing was swept, so there is no trade."), None, hi, lo
    if not lo < c < hi:
        return None, f"It swept the {'high' if side < 0 else 'low'} but closed outside the range. That is a breakout, not a sweep.", None, hi, lo
    risk, tp = side * (e - sl), lo if side < 0 else hi
    if risk <= 0 or side * (tp - e) < 0.5 * risk:
        return None, "It was a sweep, but the target is too close for the size of the stop. Skip it.", None, hi, lo
    return side, (f"It swept the {'high' if side < 0 else 'low'} and closed back inside, so the rules say {'sell' if side < 0 else 'buy'}: "
                  f"stop beyond the sweep, target the {'low' if side < 0 else 'high'}."), sl, hi, lo


def outcome(B, side, entry, sl, tp, start):
    """Result in R after the spread, closed after 24 hours at the latest. The stop counts first when one candle touches both."""
    risk, end, out, why = side * (entry - sl), min(start + AFTER, B.n), None, "time"
    for j in range(start, end):
        if side * ((B.l[j] if side > 0 else B.h[j]) - sl) <= 0:
            out, why = sl, "stop"
            break
        if side * ((B.h[j] if side > 0 else B.l[j]) - tp) >= 0:
            out, why = tp, "target"
            break
    out, j = (B.c[end - 1], end - 1) if out is None else (out, j)
    return round(float((side * (out - entry) - B.sp[start] - 2 * B.slip) / risk), 2), why, j - start


def question(symbol, hours, rng=random):
    B = bars(symbol)
    bl = candle_range.blocks(B, hours)
    full = 60 * hours // 15
    want = rng.choice(["trade", "trade", "none"])                          # a third of the questions have no setup
    for _ in range(400):
        k = rng.randrange(BEFORE + 20, len(bl) - 1)
        (a, b), c1 = bl[k], bl[k - 1]
        if b - a != full or c1[1] - c1[0] != full or b + AFTER >= B.n or np.isnan(B.atr[b - 1]):
            continue
        side, why, sl, hi, lo = judge(B, c1, a, b)
        if (side is None) != (want == "none"):
            continue
        first = bl[k - BEFORE][0]
        rows = lambda x, y: [[int(B.t[i]), *(float(v[i]) for v in (B.o, B.h, B.l, B.c))] for i in range(x, y)]      # noqa: E731
        entry, plan = float(B.o[b]), {}
        # Their own choice is played out too, with the same kind of stop, so a wrong side shows its real cost.
        for name, s in (("BUY", 1), ("SELL", -1)):
            pad = candle_range.PAD * float(B.atr[b - 1])
            stop = float(sl) if s == side else float(B.l[a:b].min() - pad if s > 0 else B.h[a:b].max() + pad)
            goal = float(hi if s > 0 else lo)
            if s * (entry - stop) > 0 and s * (goal - entry) > 0:
                r, end, at = outcome(B, s, entry, stop, goal, b)
                plan[name] = {"stop": round(stop, 5), "target": goal, "r": r, "end": end, "at": at}
        return {"symbol": symbol, "hours": hours, "before": rows(first, b), "after": rows(b, b + AFTER), "range_from": int(B.t[c1[0]]), "sweep_from": int(B.t[a]),
                "high": float(hi), "low": float(lo), "entry": entry, "answer": None if side is None else "BUY" if side > 0 else "SELL", "why": why, "plan": plan}
    raise LookupError("No example found")
