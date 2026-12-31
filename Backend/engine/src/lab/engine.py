"""One honest day-trade simulator for every recipe.

BUY fills at the ask and exits at the bid, SELL the reverse. Market fills (entry, stop, time exit) also pay
slippage, a take profit does not. If one candle touches both stop and target, the stop counts. A stop order
can be stopped out inside its entry candle but can't hit its target there. Results are in R, the money risked.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class Order:
    start: int                       # bar in which the entry fills
    side: int                        # +1 BUY, -1 SELL
    sl: float                        # stop price (chart price)
    exit_idx: int                    # closed at this bar's open at the latest
    level: Optional[float] = None    # stop-order level; None = market order at the bar's open
    tp_r: Optional[float] = None     # target in R; None = no target
    tp: Optional[float] = None       # target as a chart price (used instead of tp_r)
    be_r: Optional[float] = None     # stop to entry after this many R (from the next bar on)
    parts: tuple = ()                # split exit instead of one target: ((share, R or None), ...), nearest first


def fill(B, q: Order):
    """Simulate one order. dict(r, i_in, i_out, side, why) or None if it isn't worth taking or can't fill."""
    s, d = q.start, q.side
    if s >= B.n or q.exit_idx <= s:
        return None
    raw = B.o[s] if q.level is None else (max(B.o[s], q.level) if d > 0 else min(B.o[s], q.level))
    entry = raw + (B.sp[s] if d > 0 else 0.0) + d * B.slip
    risk = d * (entry - q.sl)
    if risk < 2 * (B.sp[s] + 2 * B.slip):         # costs would eat over half the risk: skip, known at entry
        return None
    sl, armed = q.sl, False
    one = q.tp if q.tp is not None else (entry + d * q.tp_r * risk if q.tp_r else None)
    left = [(w, None if r is None else entry + d * r * risk) for w, r in q.parts] or [(1.0, one)]
    banked = 0.0

    def done(px, j, why):                          # everything still open leaves at px
        return {"r": banked + sum(w for w, _ in left) * d * (px - entry) / risk, "i_in": s, "i_out": j, "side": d, "why": why}

    for j in range(s, B.n):
        add = 0.0 if d > 0 else B.sp[j]            # price a position closes at: bid for BUY, ask for SELL
        o, h, l = B.o[j] + add, B.h[j] + add, B.l[j] + add
        first = j == s
        if j >= q.exit_idx and not first:
            return done(o - d * B.slip, j, "time")
        worst, best = (l, h) if d > 0 else (h, l)
        if not first and d * (o - sl) <= 0:
            return done(o - d * B.slip, j, "stop")
        if d * (worst - sl) <= 0:
            return done(sl - d * B.slip, j, "stop")
        while left and left[0][1] is not None and d * (best - left[0][1]) >= 0 and not (first and q.level is not None):
            w, tp = left.pop(0)
            if not left:
                left.append((w, tp))
                return done(tp, j, "target")
            banked += w * d * (tp - entry) / risk
        if q.be_r and not armed and d * (best - entry) >= q.be_r * risk:
            sl, armed = entry, True
    return None                                    # history ends with the trade open


def run(B, orders):
    """Take the orders in time order, one position at a time."""
    out, busy = [], -1
    for q in sorted(orders, key=lambda x: x.start):
        if q.start < busy:
            continue
        tr = fill(B, q)
        if tr:
            out.append(tr)
            busy = tr["i_out"]
    return out
