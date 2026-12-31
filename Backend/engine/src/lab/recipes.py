"""The lab's recipes: published day-trading ideas written as TradeForge code, each with a link to its source.

A recipe is a function (bars, settings) -> orders. `grid` lists the settings the lab may rework; the first row is
the published version. Every order may only use candles that closed before its entry. Nothing is downloaded and
run: a new idea from the internet is either rewritten here by hand, or turned into the fixed rule format of lab/rules.py by the finder.
"""
import numpy as np
import pandas as pd

from lab import candle_range
from lab.engine import Order

OPEN, CLOSE = 9 * 60 + 30, 16 * 60          # New York cash session


def _break(B, i0, i1, hi, lo):
    """First bar in [i0, i1) trading beyond hi or lo: (index, side, level).

    If one bar breaks both sides, the side nearer its open fills first and the engine then stops it out: a loss."""
    for j in range(i0, i1):
        up, dn = B.h[j] > hi, B.l[j] < lo
        if up and dn:
            up = hi - B.o[j] <= B.o[j] - lo
        if up:
            return j, 1, hi
        if dn:
            return j, -1, lo
    return None


def first_candle(B, s):
    """Trade in the direction of the first 15 minutes after the New York open."""
    out = []
    for a, b in B.days:
        k = B.at(a, b, OPEN)
        if k is None or k + 1 >= b or B.c[k] == B.o[k]:
            continue
        side = 1 if B.c[k] > B.o[k] else -1
        out.append(Order(k + 1, side, B.l[k] if side > 0 else B.h[k], B.last_bar(a, b, CLOSE), tp_r=s["tp"]))
    return out


def opening_range(B, s):
    """Break of the high or low made in the first minutes after the New York open."""
    out, bars = [], s["mins"] // 15
    for a, b in B.days:
        k = B.at(a, b, OPEN)
        if k is None or k + bars >= b:
            continue
        hi, lo, last = B.h[k:k + bars].max(), B.l[k:k + bars].min(), B.last_bar(a, b, CLOSE)
        hit = _break(B, k + bars, min(last, k + 16), hi, lo)
        if hit:
            j, side, lv = hit
            out.append(Order(j, side, lo if side > 0 else hi, last, level=lv, tp_r=s["tp"]))
    return out


def noise_area(B, s):
    """Trend day: price leaves the zone it normally moves in by that time of day (last 14 days)."""
    out, hist, prev_close = [], {}, None
    for a, b in B.days:
        k = B.at(a, b, OPEN)
        last = B.last_bar(a, b, CLOSE)
        if k is None or last <= k + 2:
            continue
        op = B.o[k]
        if prev_close is not None:
            top, bot, i = max(op, prev_close), min(op, prev_close), k + 1
            pos = None                                    # (side, entry bar, stop)
            for i in range(k + 1, last):
                if (B.m[i] + 15) % 30:                    # decide on the half hour only
                    continue
                past = hist.get(B.m[i], [])
                if len(past) < 14:
                    continue
                w = s["width"] * float(np.mean(past[-14:]))
                up, dn, avg = top * (1 + w), bot * (1 - w), float(np.mean(B.c[k:i + 1]))
                c = B.c[i]
                if pos:
                    side, start, sl = pos
                    if (side > 0 and c < max(up, avg)) or (side < 0 and c > min(dn, avg)):
                        out.append(Order(start, side, sl, i + 1))
                        pos = None
                if pos is None and i + 1 < last:
                    if c > up:
                        pos = (1, i + 1, dn)
                    elif c < dn:
                        pos = (-1, i + 1, up)
            if pos:
                out.append(Order(pos[1], pos[0], pos[2], last))
        for i in range(k, last):
            hist.setdefault(B.m[i], []).append(abs(B.c[i] / op - 1))
        prev_close = B.c[last - 1]
    return out


def london_break(B, s):
    """Break of the Asian-hours range when London wakes up (03:00-08:00 HFM time range, one trade a day)."""
    out = []
    for a, b in B.days:
        i0, i1 = B.at(a, b, 20 * 60), B.at(a, b, 60)
        if i0 is None or i1 is None or i1 - i0 < 3 * B.per_hour:
            continue
        hi, lo = B.h[i0:i1].max(), B.l[i0:i1].min()
        width = (hi - lo) / lo * 100
        if s["filter"] and not 0.30 <= width <= 1.60:
            continue
        last = B.last_bar(a, b, 14 * 60)
        hit = _break(B, i1, last, hi, lo)
        if hit:
            j, side, lv = hit
            cap = lv * 0.006
            sl = max(lo, lv - cap) if side > 0 else min(hi, lv + cap)
            out.append(Order(j, side, sl, last, level=lv, tp_r=s["tp"], be_r=1.5))
    return out


def quiet_day(B, s):
    """After a quiet day (inside day, or the narrowest of 7), trade the break of its high or low."""
    out, hl = [], []
    for a, b in B.days:
        hi, lo = B.h[a:b].max(), B.l[a:b].min()
        if b - a < 10 * B.per_hour:                                    # weekend stubs and half days are not a "day"
            continue
        if len(hl) >= 7:
            (h1, l1), (h2, l2) = hl[-1], hl[-2]
            inside = h1 < h2 and l1 > l2
            nr7 = (h1 - l1) <= min(x - y for x, y in hl[-7:])
            if inside if s["kind"] == "inside" else nr7:
                last = B.last_bar(a, b)
                hit = _break(B, a + 1, last, h1, l1)
                if hit:
                    j, side, lv = hit
                    dist = s["stop"] * (h1 - l1)
                    out.append(Order(j, side, lv - side * dist, last, level=lv, tp_r=s["tp"]))
        hl.append((hi, lo))
    return out


def late_momentum(B, s):
    """If the first half hour went up, the last half hour tends to go up too (and the reverse)."""
    out, prev_close = [], None
    for a, b in B.days:
        k, e, x = B.at(a, b, OPEN), B.at(a, b, CLOSE - s["last"]), B.at(a, b, CLOSE)
        if None in (k, e, x) or k + 2 >= e:
            continue
        if prev_close is not None and not np.isnan(B.atr[e - 1]):
            move = B.c[k + 1] - prev_close
            if move and (not s["agree"] or move * (B.c[e - 1] - B.o[k]) > 0):
                side = 1 if move > 0 else -1
                out.append(Order(e, side, B.o[e] - side * 3 * B.atr[e - 1], x))
        prev_close = B.c[x - 1]
    return out


def _day_end(B):
    end = np.zeros(B.n, int)
    for a, b in B.days:
        end[a:b] = B.last_bar(a, b)
    return end


def _in_session(B, name):
    return {"all": np.ones(B.n, bool),
            "london_ny": (B.m >= 2 * 60) & (B.m < 15 * 60),
            "ny": (B.m >= 8 * 60) & (B.m < 15 * 60)}[name]


def _market(B, idx, side, s, end):
    """Market orders at the bar after each signal, stop in ATR, closed the same day."""
    out = []
    for i in idx:
        if i + 1 < B.n and end[i] - i > 4 and B.day[i + 1] == B.day[i] and not np.isnan(B.atr[i]):
            out.append(Order(i + 1, side, B.o[i + 1] - side * s["stop"] * B.atr[i], int(end[i]), tp_r=s["tp"]))
    return out


def donchian(B, s):
    """SignalForge's gold breakout as a day trade: close beyond the last 20 candles, with the trend."""
    hh = pd.Series(B.h).rolling(20).max().shift(1).to_numpy()
    ll = pd.Series(B.l).rolling(20).min().shift(1).to_numpy()
    ok, end = _in_session(B, s["session"]), _day_end(B)
    up = (B.c > hh) & (B.c > B.ema200) & ok
    dn = (B.c < ll) & (B.c < B.ema200) & ok
    up &= ~np.r_[False, (B.c > hh)[:-1]]
    dn &= ~np.r_[False, (B.c < ll)[:-1]]
    return _market(B, np.flatnonzero(up), 1, s, end) + _market(B, np.flatnonzero(dn), -1, s, end)


def rsi2_dip(B, s):
    """Buy a sharp dip in an uptrend, sell a sharp pop in a downtrend (2-candle RSI)."""
    d = pd.Series(B.c).diff()
    g = d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean()
    x = (-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean()
    r = (100 * g / (g + x)).fillna(50).to_numpy()
    p, ok, end = np.r_[50, r[:-1]], _in_session(B, s["session"]), _day_end(B)
    up = (B.c > B.ema200) & (r < s["low"]) & (p >= s["low"]) & ok
    dn = (B.c < B.ema200) & (r > 100 - s["low"]) & (p <= 100 - s["low"]) & ok
    return _market(B, np.flatnonzero(up), 1, s, end) + _market(B, np.flatnonzero(dn), -1, s, end)


def day_sweep(B, s):
    """Price pokes past yesterday's high or low, fails, and closes back inside: trade the reversal."""
    out, prev = [], None
    for a, b in B.days:
        if prev and b - a >= 10 * B.per_hour:
            last, done = B.last_bar(a, b), set()
            for i in range(a + 4, last - 4):
                if np.isnan(B.atr[i]) or not 2 * 60 <= B.m[i] < 15 * 60:
                    continue
                for side, lv in ((-1, prev[0]), (1, prev[1])):
                    if side in done:
                        continue
                    hit = (B.h[i] > lv > B.c[i]) if side < 0 else (B.l[i] < lv < B.c[i])
                    if hit:
                        ext = B.h[i] if side < 0 else B.l[i]
                        done.add(side)
                        out.append(Order(i + 1, side, ext - side * s["pad"] * B.atr[i], last, tp_r=s["tp"]))
        if b - a >= 10 * B.per_hour:
            prev = (B.h[a:b].max(), B.l[a:b].min())
    return out


def ny_sweep(B, s):
    """In the first 90 minutes of New York, price spikes past yesterday's or the pre-market high or low, then closes back inside."""
    out, prev = [], None
    for a, b in B.days:
        k = B.at(a, b, OPEN)
        full = b - a >= 10 * B.per_hour
        if prev and k is not None:
            pre = [i for i in range(a, k) if 4 * 60 <= B.m[i] < OPEN]
            ups = [prev[0]] + ([B.h[pre].max()] if pre else [])
            dns = [prev[1]] + ([B.l[pre].min()] if pre else [])
            last, end = B.last_bar(a, b, CLOSE), min(k + 6, b - 1)
            for side, levels in ((-1, ups), (1, dns)):
                hit = None
                for i in range(k, end):
                    for lv in levels:
                        spike = B.h[i] > lv >= B.h[i - 1] if side < 0 else B.l[i] < lv <= B.l[i - 1]
                        if not spike or np.isnan(B.atr[i]):
                            continue
                        ref = B.l[i - 2:i].min() if side < 0 else B.h[i - 2:i].max()
                        for j in range(i, min(end, i + 2)):               # this candle or the next one closes back
                            c = B.c[j]
                            if side * (c - lv) > 0 and side * (c - ref) > 0:
                                ext = B.h[i:j + 1].max() if side < 0 else B.l[i:j + 1].min()
                                hit = Order(j + 1, side, ext - side * 0.1 * B.atr[j], last, tp_r=s["tp"])
                                break
                        if hit:
                            break
                    if hit:
                        break
                if hit and hit.start < last:
                    out.append(hit)
        if full:
            prev = (B.h[a:b].max(), B.l[a:b].min())
    return out


def _g(*rows):
    return list(rows)


def _crt(fast, session, trend):
    return dict(hours=4, fast=fast, session=session, trend=trend)


RECIPES = {
    "candle_range": dict(
        fn=candle_range.orders, name="Candle Range (4h sweep, target the other side)",
        source="Your method. The classic rules were tested on 30 December; these are day-trade reworks", url=None,
        grid=_g(_crt(False, "all", False), _crt(False, "all", True), _crt(False, "ny", False), _crt(False, "ny", True),
                _crt(True, "all", False), _crt(True, "all", True), _crt(True, "ny", False), _crt(True, "ny", True))),
    "first_candle": dict(
        fn=first_candle, name="First candle after the New York open",
        source="Zarattini & Aziz, Can Day Trading Really Be Profitable?", url="https://papers.ssrn.com/abstract=4416622",
        grid=_g(dict(tp=10), dict(tp=None), dict(tp=3), dict(tp=2))),
    "opening_range": dict(
        fn=opening_range, name="Opening range breakout",
        source="Crabel's idea, tested by Unger Academy", url="https://ungeracademy.com/?p=7020",
        grid=_g(dict(mins=30, tp=None), dict(mins=15, tp=None), dict(mins=60, tp=None),
                dict(mins=30, tp=2), dict(mins=15, tp=2), dict(mins=60, tp=2))),
    "noise_area": dict(
        fn=noise_area, name="Trend day (leaves its normal zone)",
        source="Zarattini, Aziz & Barbon, Beat the Market",
        url="https://www.cxoadvisory.com/momentum-investing/complex-intraday-time-series-momentum-strategy-applied-to-spy/",
        grid=_g(dict(width=1.0), dict(width=0.75), dict(width=1.25), dict(width=1.5))),
    "london_break": dict(
        fn=london_break, name="London breakout of the Asian range",
        source="MQL5 blog: London Breakout on Gold, 3.7 years", url="https://www.mql5.com/en/blogs/post/777540",
        grid=_g(dict(filter=True, tp=2.5), dict(filter=False, tp=2.5), dict(filter=True, tp=1.5),
                dict(filter=True, tp=None))),
    "quiet_day": dict(
        fn=quiet_day, name="Breakout after a quiet day",
        source="MQL5 blog: Inside days and NR7 on gold", url="https://www.mql5.com/en/blogs/post/785451",
        grid=_g(dict(kind="inside", stop=1.0, tp=None), dict(kind="nr7", stop=1.0, tp=None),
                dict(kind="inside", stop=0.5, tp=None), dict(kind="nr7", stop=0.5, tp=None),
                dict(kind="inside", stop=0.5, tp=2), dict(kind="nr7", stop=0.5, tp=2))),
    "late_momentum": dict(
        fn=late_momentum, name="First half hour predicts the last",
        source="Gao, Han, Li & Zhou, Market Intraday Momentum",
        url="https://profiles.wustl.edu/en/publications/market-intraday-momentum/",
        grid=_g(dict(last=30, agree=False), dict(last=30, agree=True), dict(last=60, agree=False),
                dict(last=60, agree=True))),
    "donchian": dict(
        fn=donchian, name="20-candle breakout, closed the same day",
        source="SignalForge's live gold setup", url=None,
        grid=_g(dict(stop=2.5, tp=2, session="all"), dict(stop=2.5, tp=2, session="london_ny"),
                dict(stop=2.5, tp=None, session="all"), dict(stop=2.5, tp=None, session="london_ny"),
                dict(stop=2.5, tp=1, session="all"), dict(stop=2.5, tp=2, session="ny"))),
    "rsi2_dip": dict(
        fn=rsi2_dip, name="Buy the dip with RSI(2)",
        source="Connors & Alvarez RSI(2), moved to M15", url=None,
        grid=_g(dict(low=10, stop=2.5, tp=2, session="all"), dict(low=5, stop=2.5, tp=2, session="all"),
                dict(low=5, stop=2.5, tp=1, session="all"), dict(low=5, stop=2.5, tp=2, session="ny"))),
    "ny_sweep": dict(
        fn=ny_sweep, name="New York open sweep",
        source="ScalpForge's NAS100 setup, moved from 5 to 15-minute candles", url=None,
        grid=_g(dict(tp=1.5), dict(tp=2), dict(tp=3), dict(tp=None))),
    "day_sweep": dict(
        fn=day_sweep, name="Failed break of yesterday's high or low",
        source="The classic candle-range / false-break idea", url=None,
        grid=_g(dict(pad=0.1, tp=2), dict(pad=0.5, tp=2), dict(pad=0.5, tp=None), dict(pad=0.5, tp=1))),
}

# The Forge family's own setups go on paper whatever the exam says, so the lab can see how they do from here on.
SEEDLINGS = {("donchian", "XAUUSD"): ("SignalForge", 0), ("ny_sweep", "USA100"): ("ScalpForge", 0)}
