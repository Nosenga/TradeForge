"""Combining strategies: which extra condition makes an entry better?

The search only ever sees the oldest 70% of the history. It takes every strategy the lab knows, adds one condition at a
time (a filter, or a second strategy that has to agree) and keeps an addition only when the result improves in a way
that shows up in each third of that history. Only the best one per market then takes the exam on the newest 30%, so
thousands of tries cost one exam, not thousands.
"""
import numpy as np

from lab import engine, judge, rules

FILTERS = [
    {"type": "trend", "n": 200, "tf": 15}, {"type": "trend", "n": 50, "tf": 60}, {"type": "trend", "n": 50, "tf": 240},
    {"type": "against_trend", "n": 50, "tf": 60}, {"type": "hours", "start": "02:00", "end": "08:00"},
    {"type": "hours", "start": "08:00", "end": "12:00"}, {"type": "hours", "start": "02:00", "end": "12:00"},
    {"type": "trending", "n": 48, "x": 0.3}, {"type": "ranging", "n": 48, "x": 0.2}, {"type": "volatile", "x": 1.2},
    {"type": "calm", "x": 0.8}, {"type": "day_direction"}, {"type": "yesterday_direction"}, {"type": "quiet_yesterday", "n": 4},
    {"type": "rsi_side", "n": 14}, {"type": "cheap_half"},
]
CONFIRMS = [
    {"type": "candle_range", "within": 16}, {"type": "yesterday_sweep", "within": 16}, {"type": "failed_breakout", "n": 20, "within": 8},
    {"type": "window_sweep", "start": "20:00", "end": "02:00", "within": 24}, {"type": "big_candle", "x": 2, "within": 8},
    {"type": "breakout", "n": 20, "within": 8}, {"type": "rsi_turn", "n": 14, "low": 30, "within": 8},
]
MIN_TRADES, MIN_GAIN, MAX_ADDED = 60, 0.03, 2


class Base:
    """One strategy with every trade already simulated, so trying a condition only means leaving trades out."""

    def __init__(self, B, qs):
        filled = sorted(((q, engine.fill(B, q)) for q in qs if q.start), key=lambda x: x[0].start)
        filled = [(q, t) for q, t in filled if t]
        self.start = np.array([q.start for q, _ in filled], int)
        self.long = np.array([q.side > 0 for q, _ in filled], bool)
        self.out = np.array([t["i_out"] for _, t in filled], int)
        self.r = np.array([t["r"] for _, t in filled])

    def keep(self, gate):
        up, dn = gate
        return np.where(self.long, up[self.start - 1], dn[self.start - 1])

    def trades(self, mask):
        """(exit bars, R) of the trades left, one position at a time, exactly like engine.run."""
        idx, busy = [], -1
        for k in np.flatnonzero(mask):
            if self.start[k] >= busy:
                idx.append(k)
                busy = self.out[k]
        return self.out[idx], self.r[idx]


def score(out, r, edges):
    """(t value, average) of the build part, or None when it is too thin or one third of it loses."""
    use = out < edges[-1]
    out, r = out[use], r[use]
    if len(r) < MIN_TRADES:
        return None
    thirds = [r[(out >= a) & (out < b)] for a, b in zip(edges[:-1], edges[1:])]
    s = judge.stats(r)
    if any(len(x) < 10 or x.mean() <= 0 for x in thirds):
        return None
    return s["t"], s["avg"]


def search(B, known):
    """Best combination for one market: (rules, build stats) or None. `known` = {id: recipe}."""
    split = B.t[0] + (B.t[-1] - B.t[0]) * judge.TRAIN
    edges = np.searchsorted(B.t, np.linspace(B.t[0], split, 4))
    gate = {}

    def gated(x, confirm):
        key = repr(x)
        if key not in gate:
            gate[key] = rules.confirmed(B, x) if confirm else rules.allowed(B, x)
        return gate[key]

    best = None
    for name, rec in known.items():
        if rec["kind"] == "mix":
            continue
        for s in rec["grid"][:4]:
            head = s if rec["kind"] == "web" else {"entry": {"type": "recipe", "recipe": name, "settings": s}, "filters": []}
            base = Base(B, rec["fn"](B, s))
            if len(base.r) < MIN_TRADES:
                continue
            mask, cur = np.ones(len(base.r), bool), head
            use = base.out < edges[-1]
            level = float(base.r[use].mean()) if use.any() else 0.0
            for _ in range(MAX_ADDED):
                step = None
                taken = {f["type"] for f in cur["filters"]}
                options = [(f, False) for f in FILTERS if f["type"] not in taken and len(cur["filters"]) < 4]
                options += [(c, True) for c in CONFIRMS if not cur.get("confirm") and c["type"] != cur["entry"]["type"]
                            and not (c["type"] == "candle_range" and name == "candle_range")]
                for x, is_confirm in options:
                    m = mask & base.keep(gated(x, is_confirm))
                    sc = score(*base.trades(m), edges)
                    if sc and sc[1] >= level + MIN_GAIN and (step is None or sc > step[0]):
                        step = (sc, m, {**cur, "confirm": x} if is_confirm else {**cur, "filters": cur["filters"] + [x]})
                if step is None:
                    break
                (t, level), mask, cur = step
                if best is None or t > best[0]:
                    best = (t, cur, name)
    if best is None:
        return None
    return rules.validate(best[1], allow_recipe=True), best[2]


def title(r, base_name):
    short = {"trend": "with the trend", "against_trend": "against the trend", "hours": "set hours", "trending": "trending market",
             "ranging": "flat market", "volatile": "lively market", "calm": "calm market", "day_direction": "with the day",
             "yesterday_direction": "with yesterday", "quiet_yesterday": "after a quiet day", "rsi_side": "RSI agrees",
             "cheap_half": "better half of the range", "candle_range": "Candle Range agrees", "yesterday_sweep": "after a sweep of yesterday",
             "failed_breakout": "after a failed breakout", "window_sweep": "after an Asian range sweep", "big_candle": "after a big candle",
             "breakout": "after a breakout", "rsi_turn": "RSI turned"}
    extra = [short[f["type"]] for f in r["filters"] if f["type"] in short] + ([short[r["confirm"]["type"]]] if r.get("confirm") else [])
    return f"{base_name} + {' + '.join(extra)}"
