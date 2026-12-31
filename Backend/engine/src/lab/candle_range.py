"""Candle Range trading: one set of rules for the lab's tests and for the live setups on the Day Desk.

C1 is the range candle. The next candle, C2, trades beyond ONE side of C1 and closes back inside: a sweep of the high
is a SELL, a sweep of the low is a BUY. The stop goes beyond the sweep, the first target is the middle of C1 and the
main target its other side. If C2 took both sides there is no trade.
"Fast" entry doesn't wait for C2 to close: it takes the first 15-minute close back inside C1.
Candles follow HFM's clock (New York + 7 hours), so they match MetaTrader.
"""
import numpy as np

from lab.engine import Order

PAD = 0.1                                  # stop sits this many ATR(14, M15) beyond the sweep


def blocks(B, hours):
    """[(start, end)] of every `hours`-long HFM candle, as slices of the M15 bars."""
    key = B.day * 24 + ((B.m + 7 * 60) % 1440) // (60 * hours)
    cut = np.flatnonzero(np.diff(key)) + 1
    return list(zip(np.r_[0, cut].tolist(), np.r_[cut, B.n].tolist()))


def sweep(B, c1, c2_start, upto):
    """What C2 (bars c2_start..upto-1) has done to C1: (side or None, stop, hi, lo)."""
    hi, lo = B.h[c1[0]:c1[1]].max(), B.l[c1[0]:c1[1]].min()
    top, bot = B.h[c2_start:upto].max(), B.l[c2_start:upto].min()
    up, dn = top > hi, bot < lo
    if up == dn:
        return None, None, hi, lo
    side = -1 if up else 1
    pad = PAD * (B.atr[upto - 1] if not np.isnan(B.atr[upto - 1]) else 0.0)
    return side, (top + pad if up else bot - pad), hi, lo


def orders(B, s):
    out, bl = [], blocks(B, s["hours"])
    for k in range(1, len(bl)):
        c1, (a, b) = bl[k - 1], bl[k]
        if s["session"] == "ny" and not 5 * 60 <= B.m[a] < 13 * 60:       # C2 opens 05:00-13:00 New York
            continue
        ends = range(a + 1, b) if s["fast"] else (b,)
        for e in ends:                                                    # bars a..e-1 have closed
            if e >= B.n or np.isnan(B.atr[e - 1]):
                continue
            side, sl, hi, lo = sweep(B, c1, a, e)
            c = B.c[e - 1]
            if side is None or not lo < c < hi:
                continue
            if s["trend"] and not side * (c - B.ema200[e - 1]) > 0:
                break
            tp = lo if side < 0 else hi
            i = int(np.searchsorted(B.day, B.day[a], side="right"))       # first bar of the next broker day
            last = B.last_bar(int(np.searchsorted(B.day, B.day[a])), i)
            risk = side * (B.o[e] - sl)
            if B.day[e] == B.day[a] and e < last and risk > 0 and side * (tp - B.o[e]) >= 0.5 * risk:
                out.append(Order(e, side, sl, last, tp=tp))
            break
    return out


def live(B, hours, now):
    """The current candle pair for the Day Desk. `now` in epoch seconds; the last bar may still be forming."""
    bl = blocks(B, hours)
    if len(bl) < 3:
        return None
    c1, c2 = bl[-2], bl[-1]
    side, sl, hi, lo = sweep(B, c1, c2[0], c2[1])
    c = float(B.c[-1])
    inside = lo < c < hi
    closes = int(B.t[c2[0]]) - int((B.m[c2[0]] + 7 * 60) % (60 * hours)) * 60 + hours * 3600
    if side is None:
        took_both = B.h[c2[0]:c2[1]].max() > hi and B.l[c2[0]:c2[1]].min() < lo
        state = "NO_TRADE" if took_both else "WAIT"
    else:
        state = "FORMING" if inside else "SWEEPING"
    # The pair before it: C2 has closed, so this one is a finished setup you may be entering now.
    ready = None
    p1, p2 = bl[-3], bl[-2]
    s0, sl0, hi0, lo0 = sweep(B, p1, *p2)
    if s0 is not None and lo0 < B.c[p2[1] - 1] < hi0:
        ready = {"side": "BUY" if s0 > 0 else "SELL", "entry": float(B.o[c2[0]]), "sl": float(sl0), "mid": float((hi0 + lo0) / 2),
                 "target": float(hi0 if s0 > 0 else lo0), "at": int(B.t[c2[0]]),
                 "began": int(B.t[p2[0]]), "level": float(lo0 if s0 > 0 else hi0)}
        t = B.h[c2[0]:c2[1]].max(), B.l[c2[0]:c2[1]].min()
        ready["done"] = bool((t[1] <= sl0 or t[0] >= hi0) if s0 > 0 else (t[0] >= sl0 or t[1] <= lo0))
    return {"hours": hours, "state": state, "side": None if side is None else ("BUY" if side > 0 else "SELL"),
            "high": float(hi), "low": float(lo), "price": c, "closes_in": max(0, closes - int(now)), "began": int(B.t[c2[0]]),
            "stop": None if sl is None else float(sl), "setup": ready}
