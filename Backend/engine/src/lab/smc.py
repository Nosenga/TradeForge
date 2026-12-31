"""The useful part of SMC in plain words: price levels where stops are likely waiting, and which way the market leans.

Levels: yesterday's high and low, the Asian session's high and low, equal highs or lows, and hourly turning points that price
hasn't been back to. Traders put stops just beyond them, so price often "sweeps" them. The chance shown is measured, not guessed: how often
price travelled that far within 8 hours in the past, for this market, in this much movement.
Lean: three votes (last break of structure, last sweep, hourly trend). Two votes the same way and none against make a lean. score() says how often it was right.
Everything uses closed candles only, so the past is judged exactly as the present is.
"""
import numpy as np
import pandas as pd

from lab.candle_range import blocks

WING, AHEAD, EQUAL, KEEP_DAYS = 3, 32, 0.15, 5       # hours on each side of a turning point; M15 candles ahead (8 h); "equal" in hourly ATR
ASIA = (19 * 60, 2 * 60)                             # New York minutes: 19:00 to 02:00


def hours(B):
    """Hourly candles and, for each, what was known at its close: (index arrays, structure, trend, last sweep)."""
    bl = blocks(B, 1)
    s, e = np.array([x[0] for x in bl]), np.array([x[1] for x in bl])
    h = np.maximum.reduceat(B.h, s)
    l = np.minimum.reduceat(B.l, s)
    c = B.c[e - 1]
    pc = np.r_[c[0], c[:-1]]
    atr = pd.Series(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean().to_numpy()
    return {"s": s, "e": e, "h": h, "l": l, "c": c, "atr": atr, "ema": pd.Series(c).ewm(span=200, adjust=False, min_periods=200).mean().to_numpy()}


def swings(H):
    """(is a turning point high, is a turning point low) per hour. A point is only known WING hours later."""
    n, w = len(H["h"]), WING
    top, low = np.zeros(n, bool), np.zeros(n, bool)
    if n > 2 * w:
        hh = np.lib.stride_tricks.sliding_window_view(H["h"], 2 * w + 1)
        ll = np.lib.stride_tricks.sliding_window_view(H["l"], 2 * w + 1)
        top[w:n - w] = hh.argmax(1) == w
        low[w:n - w] = ll.argmin(1) == w
    return top, low


def votes(B, H):
    """Per hour, known at its close: structure (+1 up, -1 down), sweep of the last 8 hours (+1, -1, 0), trend (+1, -1, 0)."""
    top, low = swings(H)
    n = len(H["c"])
    struct, sweep, up, dn = np.zeros(n, int), np.zeros(n, int), None, None
    state, last, at = 0, 0, -99
    day = B.day[H["s"]]
    high, lows = pd.Series(H["h"]).groupby(day).max(), pd.Series(H["l"]).groupby(day).min()
    y_high, y_low = (pd.Series(day).map(x.shift(1)).to_numpy() for x in (high, lows))
    for i in range(n):
        k = i - WING
        if k >= 0:
            up = H["h"][k] if top[k] else up
            dn = H["l"][k] if low[k] else dn
        c = H["c"][i]
        for level, side in ((up, -1), (y_high[i], -1), (dn, 1), (y_low[i], 1)):        # beyond a level and closed back = a sweep
            if level is None or level != level:
                continue
            if (H["h"][i] > level > c) if side < 0 else (H["l"][i] < level < c):
                last, at = side, i
        if up is not None and c > up:
            state, up = 1, None
        elif dn is not None and c < dn:
            state, dn = -1, None
        struct[i], sweep[i] = state, last if i - at < 8 else 0
    ema = H["ema"]
    trend = np.where(np.isnan(ema), 0, np.sign(H["c"] - ema)).astype(int)
    return struct, sweep, trend


def lean_of(struct, sweep, trend):
    total = struct + sweep + trend
    against = np.minimum.reduce([struct, sweep, trend]) * np.maximum.reduce([struct, sweep, trend]) < 0
    return np.where((np.abs(total) >= 2) & ~against, np.sign(total), 0)


def score(B, H=None, lean=None):
    """How often price was higher (or lower) 8 hours after a lean, one look every 8 hours. Also how often it simply rose."""
    H = H or hours(B)
    lean = lean if lean is not None else lean_of(*votes(B, H))
    pick = np.arange(200, len(H["c"]) - 1, 8)
    j = H["e"][pick] - 1
    pick, j = pick[j + AHEAD < B.n], j[j + AHEAD < B.n]
    move = B.c[j + AHEAD] - B.c[j]
    on = lean[pick] != 0
    if on.sum() < 50:
        return None
    right = np.sign(move[on]) == lean[pick][on]
    return {"n": int(on.sum()), "right": round(float(right.mean()) * 100), "rose": round(float((move > 0).mean()) * 100),
            "from": str(B.time.iloc[int(j[0])].date())}


def reach(B):
    """How far price went up and down in the next 8 hours, in ATR: two sorted arrays for chance()."""
    n = B.n - AHEAD
    w = np.lib.stride_tricks.sliding_window_view
    a = B.atr[:n]
    ok = ~np.isnan(a) & (a > 0)
    up = (w(B.h[1:], AHEAD).max(1)[:n] - B.c[:n])[ok] / a[ok]
    dn = (B.c[:n] - w(B.l[1:], AHEAD).min(1)[:n])[ok] / a[ok]
    return np.sort(up), np.sort(dn)


def chance(far, distance_atr):
    """Share of past moments from which price got at least this far, in %."""
    return round(100 * (1 - np.searchsorted(far, distance_atr) / len(far)))


def levels(B, H, far):
    """Untouched levels around the price with the chance of a visit within 8 hours, and the ones swept in the last 8 hours."""
    c, atr, out = float(B.c[-1]), float(B.atr[-1]), []
    days = B.days
    now = B.day[-1]

    def put(kind, name, side, price, after):
        """`after` = first M15 candle that could have reached it."""
        hit = np.flatnonzero(B.h[after:] > price if side > 0 else B.l[after:] < price)
        beyond = side * (c - price) > 0
        row = {"kind": kind, "name": name, "side": "above" if side > 0 else "below", "price": float(price)}
        if not len(hit):
            out.append({**row, "swept": None, "chance": chance(far[0 if side > 0 else 1], abs(price - c) / atr)})
        elif B.n - (after + int(hit[0])) <= AHEAD and not beyond:                 # taken lately and price is back: a sweep
            out.append({**row, "swept": int(B.t[after + int(hit[0])]), "chance": None})

    if len(days) > 1:
        a, b = days[-2]
        put("day", "Yesterday's high", 1, B.h[a:b].max(), b)
        put("day", "Yesterday's low", -1, B.l[a:b].min(), b)
    a, b = days[-1]
    asia = np.flatnonzero((B.m[a:b] >= ASIA[0]) | (B.m[a:b] < ASIA[1])) + a
    asia = asia[(B.m[asia] >= ASIA[0]) | (B.m[asia] < ASIA[1])]
    if len(asia) > 8 and asia[-1] + 1 < B.n and not (B.m[-1] >= ASIA[0] or B.m[-1] < ASIA[1]):
        put("asia", "Asian session high", 1, B.h[asia].max(), int(asia[-1]) + 1)
        put("asia", "Asian session low", -1, B.l[asia].min(), int(asia[-1]) + 1)
    top, low = swings(H)
    near = EQUAL * float(H["atr"][-1])
    for side, is_, v in ((1, top, H["h"]), (-1, low, H["l"])):
        ks = [int(k) for k in np.flatnonzero(is_) if now - B.day[H["s"][k]] <= KEEP_DAYS + 2]
        fresh = [k for k in ks if not (B.h[H["e"][k]:] > v[k] + (near if side > 0 else 0)).any()] if side > 0 else \
                [k for k in ks if not (B.l[H["e"][k]:] < v[k] - near).any()]
        used = set()
        for k in reversed(fresh):                                                 # equal highs or lows: two or more turning points at one price
            if k in used:
                continue
            same = [q for q in fresh if abs(v[q] - v[k]) <= near]
            if len(same) > 1:
                used.update(same)
                price = max(v[q] for q in same) if side > 0 else min(v[q] for q in same)
                put("equal", f"{len(same)} equal {'highs' if side > 0 else 'lows'}", side, price, H["e"][max(same)])
        singles = [k for k in fresh if k not in used]
        for k in sorted(singles, key=lambda k: side * (v[k] - c) if side * (v[k] - c) > 0 else 1e18)[:2]:
            put("turn", f"Hourly {'high' if side > 0 else 'low'}", side, v[k], H["e"][k])
    # One price, one line: the stronger name wins when two levels sit on top of each other.
    rank, kept = {"day": 0, "equal": 1, "asia": 2, "turn": 3}, []
    for x in sorted(out, key=lambda x: rank[x["kind"]]):
        if not any(abs(x["price"] - y["price"]) < near and x["side"] == y["side"] for y in kept):
            kept.append(x)
    return sorted(kept, key=lambda x: -x["price"])


def view(B, far, record):
    """What the Charts page shows: levels, lean, reasons and how good that lean has been."""
    H = hours(B)
    if B.t[H["e"][-1] - 1] - B.t[H["s"][-1]] < 45 * 60:                          # the open hour doesn't vote
        H = {k: v[:-1] for k, v in H.items()}
    st, sw, tr = (int(x[-1]) for x in votes(B, H))
    lean = int(lean_of(np.array([st]), np.array([sw]), np.array([tr]))[0])
    reasons = [{"vote": st, "text": {1: "The last break was upward: an hourly candle closed above a turning point", -1: "The last break was downward: an hourly candle closed below a turning point",
                                     0: "No turning point was broken lately"}[st]},
               {"vote": sw, "text": {1: "A low was swept in the last 8 hours and price closed back above it", -1: "A high was swept in the last 8 hours and price closed back below it",
                                     0: "No sweep in the last 8 hours"}[sw]},
               {"vote": tr, "text": {1: "Price is above its hourly 200 average", -1: "Price is below its hourly 200 average", 0: "Not enough candles for the trend"}[tr]}]
    return {"levels": levels(B, H, far), "lean": {"side": {1: "UP", -1: "DOWN", 0: None}[lean], "reasons": reasons, "record": record}}
