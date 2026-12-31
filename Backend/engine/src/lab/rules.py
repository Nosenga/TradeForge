"""The lab's rule format: a strategy as plain data, built only from the blocks below.

The strategy finder turns what it reads on a web page into this format and nothing else. validate() refuses every
word and number that isn't listed here, so a web page can never make this PC run code. Every block looks only at
candles that have closed; the trade opens at the next candle. Times are New York time ("09:30").
"""
import copy
import hashlib
import json
import re

import numpy as np
import pandas as pd

from lab.engine import Order

N, X, T, TF = "whole", "number", "time", "tf"        # kinds of settings

# name: (what it does, written for a BUY; a SELL is the mirror image), {setting: (kind, low, high, default)}
TRIGGERS = {
    "breakout": ("closes above the highest high of the last n candles", {"n": (N, 5, 200, 20)}),
    "failed_breakout": ("trades below the lowest low of the last n candles but closes back above it", {"n": (N, 5, 200, 20)}),
    "yesterday_break": ("first close above yesterday's high", {}),
    "yesterday_sweep": ("trades below yesterday's low but closes back above it", {}),
    "window_break": ("first close above the high of a time window, e.g. an opening range or the Asian session", {"start": (T, None, None, "09:30"), "end": (T, None, None, "10:00")}),
    "window_sweep": ("after that time window, trades below its low but closes back above it", {"start": (T, None, None, "20:00"), "end": (T, None, None, "02:00")}),
    "candle_range": ("Candle Range: the last 4-hour candle swept the low of the one before it and closed back inside", {}),
    "ma_cross": ("the fast average crosses above the slow one", {"fast": (N, 2, 100, 9), "slow": (N, 5, 250, 21)}),
    "ma_pullback": ("dips to the average of n candles and closes back above it", {"n": (N, 5, 200, 20)}),
    "rsi_extreme": ("RSI(n) drops below low", {"n": (N, 2, 30, 14), "low": (X, 2, 45, 30)}),
    "rsi_turn": ("RSI(n) climbs back above low", {"n": (N, 2, 30, 14), "low": (X, 2, 45, 30)}),
    "macd_cross": ("MACD(12,26,9) crosses above its signal line", {}),
    "band_break": ("closes above the upper Bollinger Band", {"n": (N, 5, 100, 20), "k": (X, 0.5, 4, 2)}),
    "band_fade": ("closes back above the lower Bollinger Band after closing below it", {"n": (N, 5, 100, 20), "k": (X, 0.5, 4, 2)}),
    "engulfing": ("a rising candle whose body covers the falling candle before it", {}),
    "pin_bar": ("a long lower wick, at least x times the body, with the close near the top", {"x": (X, 1, 6, 2)}),
    "inside_break": ("closes above an inside candle's mother candle", {}),
    "run": ("n rising candles in a row", {"n": (N, 2, 8, 3)}),
    "big_candle": ("a rising candle bigger than x times the normal range (ATR 14)", {"x": (X, 1, 5, 2)}),
    "big_candle_fade": ("a FALLING candle bigger than x times the normal range: buy against it", {"x": (X, 1, 5, 2)}),
    "day_average_cross": ("closes above today's average price (stands in for VWAP, there is no real volume)", {}),
    "move_at_time": ("at `at`, price is higher than it was at `since`: follow the move", {"since": (T, None, None, "09:30"), "at": (T, None, None, "10:00")}),
    "fade_at_time": ("at `at`, price is LOWER than it was at `since`: buy against the move", {"since": (T, None, None, "09:30"), "at": (T, None, None, "11:00")}),
}
FILTERS = {
    "trend": ("price is above the average of n candles", {"n": (N, 10, 250, 200), "tf": (TF, None, None, 15)}),
    "against_trend": ("price is below the average of n candles", {"n": (N, 10, 250, 200), "tf": (TF, None, None, 15)}),
    "hours": ("only between two times", {"start": (T, None, None, "03:00"), "end": (T, None, None, "12:00")}),
    "trending": ("the market moves in a line: efficiency ratio of n candles is at least x", {"n": (N, 8, 200, 48), "x": (X, 0.05, 0.9, 0.3)}),
    "ranging": ("the market goes nowhere: efficiency ratio of n candles is at most x", {"n": (N, 8, 200, 48), "x": (X, 0.05, 0.9, 0.2)}),
    "volatile": ("candles are at least x times their usual size", {"x": (X, 0.5, 3, 1.2)}),
    "calm": ("candles are at most x times their usual size", {"x": (X, 0.3, 2, 0.8)}),
    "day_direction": ("price is above today's open", {}),
    "yesterday_direction": ("yesterday closed up", {}),
    "quiet_yesterday": ("yesterday had the smallest range of the last n days", {"n": (N, 2, 10, 4)}),
    "rsi_side": ("RSI(n) is above 50", {"n": (N, 2, 50, 14)}),
    "cheap_half": ("price is in the lower half of yesterday's range", {}),
    "weekdays": ("only on these days (1 = Monday to 5 = Friday)", {"days": ("days", None, None, [1, 2, 3, 4, 5])}),
}
STOPS = {
    "atr": ("x times the normal candle range (ATR 14)", {"x": (X, 0.5, 8, 2)}),
    "candle": ("just beyond the signal candle", {}),
    "swing": ("just beyond the lowest low of the last n candles", {"n": (N, 2, 60, 10)}),
}
TARGETS = {"r": ("x times the risk", {"x": (X, 0.5, 10, 2)}), "none": ("no target, closed at the end of the day", {})}
TIMEFRAMES = (15, 30, 60, 240)
TF_TRIGGERS = {"breakout", "failed_breakout", "ma_cross", "ma_pullback", "rsi_extreme", "rsi_turn", "macd_cross", "band_break",
               "band_fade", "engulfing", "pin_bar", "inside_break", "run", "big_candle", "big_candle_fade"}


class BadRules(ValueError):
    pass


# ------------------------------------------------------------------ checking

def minutes(hhmm):
    try:
        h, m = str(hhmm).split(":")
        h, m = int(h), int(m)
    except ValueError:
        raise BadRules(f"'{hhmm}' is not a time like 09:30") from None
    if not (0 <= h < 24 and 0 <= m < 60):
        raise BadRules(f"'{hhmm}' is not a time of day")
    return h * 60 + m // 15 * 15


def _value(kind, lo, hi, v, where):
    if kind == T:
        m = minutes(v)
        return f"{m // 60:02d}:{m % 60:02d}"
    if kind == "days":
        if not isinstance(v, list) or not v or any(type(d) is not int or not 1 <= d <= 5 for d in v):
            raise BadRules(f"{where}: days must be a list of 1 to 5")
        return sorted(set(v))
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        raise BadRules(f"{where} must be a number")
    if kind == TF:
        if v not in TIMEFRAMES:
            raise BadRules(f"{where} must be one of {TIMEFRAMES}")
        return int(v)
    if not lo <= v <= hi:
        raise BadRules(f"{where} must be between {lo} and {hi}, not {v}")
    return int(round(v)) if kind == N else round(float(v), 3)


def _spelled_out(x):
    """AI readers sometimes write {"type": "failed_breakout{n:60}"}. The settings inside the name are moved out."""
    m = re.fullmatch(r"(\w+)\s*[{(]([^{}()]*)[)}]", x["type"].strip())
    if not m:
        return x
    pairs = re.findall(r"[\"']?(\w+)[\"']?\s*[:=]\s*[\"']?([\w:.-]+)", m[2])
    return {**{k: float(v) if re.fullmatch(r"-?\d+(\.\d+)?", v) else v for k, v in pairs}, **x, "type": m[1]}


def _block(x, menu, where, extra=None):
    if isinstance(x, dict) and isinstance(x.get("type"), str):
        x = _spelled_out(x)
    if not isinstance(x, dict) or not isinstance(x.get("type"), str) or x["type"] not in menu:
        raise BadRules(f"{where}: unknown type {str(x.get('type') if isinstance(x, dict) else x)[:40]!r}")
    wants = {**menu[x["type"]][1], **(extra or {})}
    odd = set(x) - set(wants) - {"type"}
    if odd:
        raise BadRules(f"{where} {x['type']}: unknown setting {sorted(map(str, odd))[0][:40]!r}")
    return {"type": x["type"], **{k: _value(kind, lo, hi, x.get(k, d), f"{where} {x['type']}.{k}") for k, (kind, lo, hi, d) in wants.items()}}


def _trigger(x, where, extra=None):
    more = dict(extra or {})
    if isinstance(x, dict) and isinstance(x.get("type"), str):
        x = _spelled_out(x)
    if isinstance(x, dict) and isinstance(x.get("type"), str) and x["type"] in TF_TRIGGERS:
        more["tf"] = (TF, None, None, 15)
    out = _block(x, TRIGGERS, where, more)
    if out["type"] == "ma_cross" and out["fast"] >= out["slow"]:
        raise BadRules("ma_cross: fast must be smaller than slow")
    if "start" in out and out["start"] == out["end"]:
        raise BadRules(f"{out['type']}: start and end are the same")
    if "since" in out and out["since"] == out["at"]:
        raise BadRules(f"{out['type']}: since and at are the same")
    return out


def validate(x, allow_recipe=False):
    """A clean copy of the rules, or BadRules. allow_recipe: only TradeForge's own combiner may build on a recipe."""
    if not isinstance(x, dict):
        raise BadRules("rules must be an object")
    odd = set(x) - {"entry", "direction", "filters", "confirm", "stop", "target", "breakeven", "exit", "per_day"}
    if odd:
        raise BadRules(f"unknown part {sorted(map(str, odd))[0][:40]!r}")
    fl = x.get("filters") or []
    if not isinstance(fl, list) or len(fl) > 4:
        raise BadRules("filters must be a list of at most 4")
    out = {"filters": sorted((_block(f, FILTERS, "filter") for f in fl), key=lambda f: json.dumps(f, sort_keys=True))}
    if len({f["type"] for f in out["filters"]}) < len(fl):
        raise BadRules("the same filter twice")
    if x.get("confirm"):
        out["confirm"] = _trigger(x["confirm"], "confirm", {"within": (N, 1, 48, 8)})
    if allow_recipe and isinstance(x.get("entry"), dict) and x["entry"].get("type") == "recipe":
        from lab.recipes import RECIPES
        if x["entry"].get("recipe") not in RECIPES or x["entry"].get("settings") not in RECIPES[x["entry"]["recipe"]]["grid"]:
            raise BadRules("unknown recipe")
        return {"entry": copy.deepcopy(x["entry"]), **out}
    out["entry"] = _trigger(x.get("entry"), "entry")
    out["direction"] = x.get("direction") or "both"
    if out["direction"] not in ("both", "long", "short"):
        raise BadRules("direction must be both, long or short")
    out["stop"] = _block(x.get("stop") or {"type": "atr"}, STOPS, "stop")
    out["target"] = _block(x.get("target") or {"type": "r"}, TARGETS, "target")
    out["breakeven"] = None if x.get("breakeven") is None else _value(X, 0.5, 5, x["breakeven"], "breakeven")
    out["exit"] = _value(T, None, None, x.get("exit") or "16:45", "exit")
    out["per_day"] = _value(N, 1, 10, 2 if x.get("per_day") is None else x["per_day"], "per_day")
    return out


def rules_id(rules):
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:10]


# ------------------------------------------------------------------ candles

class View:
    """Candles of 15, 30, 60 or 240 minutes on HFM's clock. `last` = index of the M15 bar that completes each one."""

    def __init__(self, B, tf):
        if tf == 15:
            self.o, self.h, self.l, self.c, self.last = B.o, B.h, B.l, B.c, np.arange(B.n)
        else:
            key = B.day * 1440 + ((B.m + 420) % 1440) // tf * tf
            a = np.r_[0, np.flatnonzero(np.diff(key)) + 1]
            e = np.r_[a[1:], B.n]
            self.o, self.c, self.last = B.o[a], B.c[e - 1], e - 1
            self.h, self.l = np.maximum.reduceat(B.h, a), np.minimum.reduceat(B.l, a)
        self.n = len(self.c)

    def spread(self, x, B):
        """Value per candle -> value per M15 bar, using the last candle that has closed."""
        k = np.searchsorted(self.last, np.arange(B.n), side="right") - 1
        out = np.full(B.n, np.nan)
        out[k >= 0] = np.asarray(x, float)[k[k >= 0]]
        return out


def _ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def _rsi(c, n):
    d = pd.Series(c).diff()
    g = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    x = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return (100 * g / (g + x)).to_numpy()


def _prev(x, k=1):
    x = np.asarray(x, float)
    return np.r_[np.full(k, np.nan), x[:-k]]


def _days(B):
    """Per M15 bar: today's index, today's open, and yesterday's open/high/low/close (stub days don't count)."""
    if not hasattr(B, "_rules_days"):
        k, dopen = np.zeros(B.n, int), np.zeros(B.n)
        y = np.full((B.n, 4), np.nan)
        rng, prev = [], None
        quiet = np.full(B.n, np.inf)                                      # how many days back yesterday's range was the smallest
        for i, (a, b) in enumerate(B.days):
            k[a:b], dopen[a:b] = i, B.o[a]
            if prev is not None:
                y[a:b] = prev
                r = rng[-1]
                back = next((j for j, v in enumerate(reversed(rng[:-1]), 1) if v <= r), len(rng))
                quiet[a:b] = back
            if b - a >= 10 * B.per_hour:
                prev = (B.o[a], B.h[a:b].max(), B.l[a:b].min(), B.c[b - 1])
                rng.append(prev[1] - prev[2])
        B._rules_days = (k, dopen, y, quiet)
    return B._rules_days


def _first_of_day(B, up, dn):
    """Only the first BUY and the first SELL of each day."""
    k = _days(B)[0]
    out = np.zeros(B.n, int)
    for arr, side in ((up, 1), (dn, -1)):
        idx = np.flatnonzero(arr)
        _, first = np.unique(k[idx], return_index=True)
        out[idx[first]] = side
    return out


def _window(B, start, end):
    """High and low made between two times, for every bar after the window closed on the same HFM day."""
    hi, lo = np.full(B.n, np.nan), np.full(B.n, np.nan)
    s, e = ((minutes(v) + 420) % 1440 for v in (start, end))
    if e == 0:
        e = 1440
    if e <= s:
        return hi, lo
    clock = (B.m + 420) % 1440
    for a, b in B.days:
        inside = np.flatnonzero((clock[a:b] >= s) & (clock[a:b] < e))
        if len(inside) < max(1, (e - s) // 15 // 2):                      # most of the window has to be there
            continue
        z = a + inside[-1] + 1
        hi[z:b], lo[z:b] = B.h[a + inside].max(), B.l[a + inside].min()
    return hi, lo


def _view_signal(v, t):
    """+1 / -1 / 0 at the close of every candle of view v."""
    o, h, l, c, kind = v.o, v.h, v.l, v.c, t["type"]
    pc, po = _prev(c), _prev(o)
    if kind in ("breakout", "failed_breakout"):
        hh = pd.Series(h).rolling(t["n"]).max().shift(1).to_numpy()
        ll = pd.Series(l).rolling(t["n"]).min().shift(1).to_numpy()
        if kind == "breakout":
            up, dn = c > hh, c < ll
            up, dn = up & ~np.r_[False, up[:-1]], dn & ~np.r_[False, dn[:-1]]
        else:
            up, dn = (l < ll) & (c > ll), (h > hh) & (c < hh)
    elif kind == "ma_cross":
        d = _ema(c, t["fast"]) - _ema(c, t["slow"])
        up, dn = (d > 0) & (_prev(d) <= 0), (d < 0) & (_prev(d) >= 0)
    elif kind == "macd_cross":
        m = _ema(c, 12) - _ema(c, 26)
        d = m - pd.Series(m).ewm(span=9, adjust=False, min_periods=9).mean().to_numpy()
        up, dn = (d > 0) & (_prev(d) <= 0), (d < 0) & (_prev(d) >= 0)
    elif kind == "ma_pullback":
        e = _ema(c, t["n"])
        up, dn = (_prev(l) > _prev(e)) & (l <= e) & (c > e), (_prev(h) < _prev(e)) & (h >= e) & (c < e)
    elif kind in ("rsi_extreme", "rsi_turn"):
        r, lo = _rsi(c, t["n"]), t["low"]
        p, hi = _prev(r), 100 - lo
        up, dn = ((r < lo) & (p >= lo), (r > hi) & (p <= hi)) if kind == "rsi_extreme" else ((r > lo) & (p <= lo), (r < hi) & (p >= hi))
    elif kind in ("band_break", "band_fade"):
        s = pd.Series(c)
        mid, sd = s.rolling(t["n"]).mean().to_numpy(), s.rolling(t["n"]).std(ddof=0).to_numpy()
        top, bot = mid + t["k"] * sd, mid - t["k"] * sd
        above, below = c > top, c < bot
        was_above, was_below = np.r_[False, above[:-1]], np.r_[False, below[:-1]]
        up, dn = (above & ~was_above, below & ~was_below) if kind == "band_break" else (was_below & (c > bot), was_above & (c < top))
    elif kind == "engulfing":
        up, dn = (pc < po) & (c > o) & (c >= po) & (o <= pc), (pc > po) & (c < o) & (c <= po) & (o >= pc)
    elif kind == "pin_bar":
        body, full = np.maximum(abs(c - o), 1e-12), h - l
        up = (np.minimum(o, c) - l >= t["x"] * body) & (h - c <= full / 3) & (full > 0)
        dn = (h - np.maximum(o, c) >= t["x"] * body) & (c - l <= full / 3) & (full > 0)
        up, dn = up & ~dn, dn & ~up
    elif kind == "inside_break":
        mh, ml = _prev(h, 2), _prev(l, 2)
        inside = (_prev(h) < mh) & (_prev(l) > ml)
        up, dn = inside & (c > mh), inside & (c < ml)
    elif kind == "run":
        g, r = c > o, c < o
        up = pd.Series(g.astype(int)).rolling(t["n"]).sum().to_numpy() == t["n"]
        dn = pd.Series(r.astype(int)).rolling(t["n"]).sum().to_numpy() == t["n"]
        up, dn = up & ~np.r_[False, up[:-1]], dn & ~np.r_[False, dn[:-1]]
    else:                                                                 # big_candle, big_candle_fade
        tr = np.maximum(h - l, np.maximum(abs(h - np.nan_to_num(pc, nan=c[0])), abs(l - np.nan_to_num(pc, nan=c[0]))))
        atr = _prev(pd.Series(tr).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean().to_numpy())
        big = (h - l) > t["x"] * atr
        up, dn = big & (c > o), big & (c < o)
        if kind == "big_candle_fade":
            up, dn = dn, up
    return np.where(up, 1, np.where(dn, -1, 0))


def signal(B, t):
    """The trigger as +1 / -1 / 0 at every M15 close."""
    kind = t["type"]
    with np.errstate(invalid="ignore", divide="ignore"):
        if kind in TF_TRIGGERS:
            v = View(B, t.get("tf", 15))
            out = np.zeros(B.n, int)
            out[v.last] = _view_signal(v, t)
            return out
        k, _, y, _ = _days(B)
        c = B.c
        if kind == "yesterday_break":
            return _first_of_day(B, c > y[:, 1], c < y[:, 2])
        if kind == "yesterday_sweep":
            return _first_of_day(B, (B.l < y[:, 2]) & (c > y[:, 2]), (B.h > y[:, 1]) & (c < y[:, 1]))
        if kind in ("window_break", "window_sweep"):
            hi, lo = _window(B, t["start"], t["end"])
            return _first_of_day(B, c > hi, c < lo) if kind == "window_break" else _first_of_day(B, (B.l < lo) & (c > lo), (B.h > hi) & (c < hi))
        if kind == "candle_range":
            from lab.candle_range import blocks, sweep
            out, bl = np.zeros(B.n, int), blocks(B, 4)
            for i in range(1, len(bl)):
                a, e = bl[i]
                side, _, hi, lo = sweep(B, bl[i - 1], a, e)
                if side and lo < c[e - 1] < hi:
                    out[e - 1] = side
            return out
        if kind == "day_average_cross":
            typ, avg = (B.h + B.l + c) / 3, np.zeros(B.n)
            for a, b in B.days:
                avg[a:b] = np.cumsum(typ[a:b]) / np.arange(1, b - a + 1)
            d = c - avg
            same = np.r_[False, k[1:] == k[:-1]]
            return np.where(same & (d > 0) & (_prev(d) <= 0), 1, np.where(same & (d < 0) & (_prev(d) >= 0), -1, 0))
        since, at = minutes(t["since"]), minutes(t["at"])                 # move_at_time, fade_at_time
        out = np.zeros(B.n, int)
        for a, b in B.days:
            i, j = B.at(a, b, since), B.at(a, b, at)
            if i is not None and j is not None and j > i:
                out[j - 1] = int(np.sign(c[j - 1] - B.o[i]))              # the candle that closes at `at`
        return out if kind == "move_at_time" else -out


def allowed(B, f):
    """The filter for BUY trades and for SELL trades: two True/False arrays, one value per M15 close."""
    kind, c = f["type"], B.c
    k, dopen, y, quiet = _days(B)
    with np.errstate(invalid="ignore", divide="ignore"):
        if kind in ("trend", "against_trend"):
            v = View(B, f["tf"])
            e = v.spread(_ema(v.c, f["n"]), B)
            return (c > e, c < e) if kind == "trend" else (c < e, c > e)
        if kind == "day_direction":
            return c > dopen, c < dopen
        if kind == "yesterday_direction":
            return y[:, 3] > y[:, 0], y[:, 3] < y[:, 0]
        if kind == "rsi_side":
            r = _rsi(c, f["n"])
            return r > 50, r < 50
        if kind == "cheap_half":
            mid = (y[:, 1] + y[:, 2]) / 2
            return c < mid, c > mid
        if kind == "hours":
            s, e, m = minutes(f["start"]), minutes(f["end"]), (B.m + 15) % 1440       # the entry comes one candle later
            ok = (m >= s) & (m < e) if s < e else (m >= s) | (m < e)
        elif kind in ("trending", "ranging"):
            s = pd.Series(c)
            er = (s.diff(f["n"]).abs() / s.diff().abs().rolling(f["n"]).sum()).to_numpy()
            ok = er >= f["x"] if kind == "trending" else er <= f["x"]
        elif kind in ("volatile", "calm"):
            ratio = B.atr / pd.Series(B.atr).rolling(20 * 92, min_periods=5 * 92).median().to_numpy()
            ok = ratio >= f["x"] if kind == "volatile" else ratio <= f["x"]
        elif kind == "quiet_yesterday":
            ok = np.isfinite(quiet) & (quiet >= f["n"])
        else:                                                             # weekdays, on HFM's clock (0 = Thursday 1 Jan 1970)
            ok = np.isin((B.day + 3) % 7 + 1, f["days"])
    return ok, ok


def confirmed(B, t):
    """The second signal agreed within the last `within` candles (this one included)."""
    s = pd.Series(signal(B, t))
    return ((s > 0).rolling(t["within"], min_periods=1).max().to_numpy() > 0,
            (s < 0).rolling(t["within"], min_periods=1).max().to_numpy() > 0)


def gates(B, rules):
    up, dn = np.ones(B.n, bool), np.ones(B.n, bool)
    for a, b in [allowed(B, f) for f in rules["filters"]] + ([confirmed(B, rules["confirm"])] if rules.get("confirm") else []):
        up, dn = up & a, dn & b
    return up, dn


def orders(B, rules):
    """Turn validated rules into orders. Used by the lab like any other recipe."""
    up, dn = gates(B, rules)
    if rules["entry"]["type"] == "recipe":
        from lab.recipes import RECIPES
        base = RECIPES[rules["entry"]["recipe"]]["fn"](B, rules["entry"]["settings"])
        return [q for q in base if q.start and (up if q.side > 0 else dn)[q.start - 1]]        # judged on the last closed candle
    s = signal(B, rules["entry"])
    ok = ((s > 0) & up & (rules["direction"] != "short")) | ((s < 0) & dn & (rules["direction"] != "long"))
    st, end, out, count = rules["stop"], minutes(rules["exit"]), [], {}
    if st["type"] == "swing":
        lows = pd.Series(B.l).rolling(st["n"]).min().to_numpy()
        highs = pd.Series(B.h).rolling(st["n"]).max().to_numpy()
    last = np.zeros(B.n, int)
    for a, b in B.days:
        last[a:b] = min(B.last_bar(a, b, end), B.last_bar(a, b))
    for i in np.flatnonzero(ok):
        side, d = int(s[i]), int(B.day[i])
        if i + 1 >= B.n or B.day[i + 1] != d or last[i] - i <= 4 or np.isnan(B.atr[i]) or count.get(d, 0) >= rules["per_day"]:
            continue
        if st["type"] == "atr":
            sl = B.o[i + 1] - side * st["x"] * B.atr[i]
        else:
            lo, hi = (B.l[i], B.h[i]) if st["type"] == "candle" else (lows[i], highs[i])
            sl = (lo if side > 0 else hi) - side * 0.1 * B.atr[i]
        if np.isnan(sl) or side * (B.o[i + 1] - sl) <= 0:
            continue
        count[d] = count.get(d, 0) + 1
        out.append(Order(int(i) + 1, side, float(sl), int(last[i]), be_r=rules["breakeven"],
                         tp_r=rules["target"].get("x") if rules["target"]["type"] == "r" else None))
    return out


def variants(rules):
    """The settings the lab may try: the rules as found first, then small reworks. Never a different idea."""
    out = [rules]

    def add(**kw):
        new = {**copy.deepcopy(rules), **kw}
        if new not in out:
            out.append(new)

    if rules["entry"]["type"] == "recipe":
        return out
    x = rules["target"].get("x")
    for alt in (2.0, 3.0, None) if x is None or x < 2 else (1.5, 3.0, None):
        if alt != x:
            add(target={"type": "none"} if alt is None else {"type": "r", "x": alt})
    st = rules["stop"]
    if st["type"] == "atr":
        add(stop={"type": "atr", "x": min(8.0, round(st["x"] * 1.5, 3))})
    else:
        add(stop={"type": "atr", "x": 2.0})
    if not {"trend", "against_trend"} & {f["type"] for f in rules["filters"]} and len(rules["filters"]) < 4:
        add(filters=rules["filters"] + [{"type": "trend", "n": 200, "tf": 15}])
    return out


# ------------------------------------------------------------------ words

def _words(x, menu):
    """A block's description with its own numbers filled in."""
    txt = menu[x["type"]][0]
    for k in ("n", "x", "k"):
        if k in x:
            txt = re.sub(rf"\b{k}\b", f"{x[k]:g}", txt)
    if x["type"].startswith("rsi_") and "low" in x:
        txt = txt.replace("below low", f"below {x['low']:g}").replace("above low", f"above {x['low']:g}")
    for k in ("since", "at"):
        txt = txt.replace(f"`{k}`", str(x.get(k)))
    more = []
    if "start" in x:
        more.append(f"{x['start']} to {x['end']}")
    if "fast" in x:
        more.append(f"{x['fast']} and {x['slow']} candles")
    if "days" in x:
        more.append(", ".join(("Mon", "Tue", "Wed", "Thu", "Fri")[d - 1] for d in x["days"]))
    if x.get("tf", 15) != 15:
        more.append(f"on {x['tf']}-minute candles")
    return txt + (f" ({'; '.join(more)})" if more else "")


def describe(rules):
    """The rules in plain English, for the page. Written for a BUY; a SELL is the mirror image."""
    if rules["entry"]["type"] == "recipe":
        from lab.recipes import RECIPES
        out = [f"Starts from: {RECIPES[rules['entry']['recipe']]['name']}"]
    else:
        out = [{"both": "Buy signal", "long": "Buy signal (never sells)", "short": "Sell signal only, the mirror image of"}[rules["direction"]]
               + ": " + _words(rules["entry"], TRIGGERS)]
    out += ["Only if: " + _words(f, FILTERS) for f in rules["filters"]]
    if rules.get("confirm"):
        out.append(f"Confirmed within {rules['confirm']['within']} candles by: " + _words(rules["confirm"], TRIGGERS))
    if "stop" in rules:
        out.append("Stop: " + _words(rules["stop"], STOPS))
        out.append("Target: " + _words(rules["target"], TARGETS))
        out.append(f"Closed by {rules['exit']} New York")
    return ". ".join(out) + (". Sells are the mirror image." if rules.get("direction") == "both" else ".")


def menu():
    """The format explained to the AI model that reads the web pages."""
    def rows(m):
        return "\n".join(f'- {k}{{{", ".join(f"{s}:{v[0]}" + (f" {v[1]}-{v[2]}" if v[1] is not None else "") for s, v in st.items())}}}: {txt}'
                         for k, (txt, st) in m.items())
    return (f"ENTRY (pick one)\n{rows(TRIGGERS)}\n"
            f"These entries also take tf (candle minutes: 15, 30, 60 or 240): {', '.join(sorted(TF_TRIGGERS))}\n\n"
            f"FILTERS (0 to 4)\n{rows(FILTERS)}\n\nSTOP (pick one)\n{rows(STOPS)}\n\nTARGET (pick one)\n{rows(TARGETS)}")
