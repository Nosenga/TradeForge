"""Order flow for the Day Desk: who pushed the price, buyers or sellers?

Delta = buying minus selling with market orders. Bitcoin's is real: Binance publishes it for free. Gold, silver, NAS100
and currencies have no free source, so theirs is an ESTIMATE from MT5: each minute's quotes are shared between buyers and sellers
by how far the price moved (bulk volume classification). It uses 1-minute candles: their number of quotes and last price are
all it needs. Asking for the single quotes kept MT5 busy for about 18 seconds per day of quotes, and everything waited for it.
Every answer says which one it is. On HFM's own Bitcoin quotes
(499 candles, December 2026) it picked the real side 66% of the time, the colour of the candle 65%. Counting quotes up
and down was a coin flip there. The two signs use the rules from the 30 December backtest:
- absorption: volume 1.5x its average and 30% net selling, yet the candle closes in its upper half (mirror for buying)
- divergence: a new 20-candle low that the running delta doesn't confirm (mirror for highs)
They were a coin flip as signals, and Candle Range trades that agreed with order flow did no better than the others
(Bitcoin 2022-2026, 15,011 setups). This helps you read a chart, it doesn't tell you to trade.
"""
import threading
import time

import numpy as np
import pandas as pd
import requests

BINANCE = "https://data-api.binance.vision/api/v3/klines"
REAL = {"BTCUSD": "BTCUSDT"}
LOOK, VOLUME_X, NET = 20, 1.5, 30
SHOWN = 48                                            # candles on the chart
STEP = 300                                            # the MT5 estimate is kept per 5 minutes
KEEP = 10 * 86400                                     # the longest chart needs a week
WARM_UP = 75 * 60                                     # what counts as a big minute comes from the hour before
PATIENCE = 2.5                                        # seconds a page waits for quotes before it is shown without them
RECENT = 120                                          # quotes this old are still good enough while newer ones are on their way
_cells, _klines, _since = {}, {}, {}                  # _since: how far back a market has been read
_jobs, _fresh = {}, {}
_locks, _locks_lock = {}, threading.Lock()


def _lock_for(name):
    """One lock per market: gold doesn't have to wait until Bitcoin is read."""
    with _locks_lock:
        return _locks.setdefault(name, threading.Lock())


def signs(o, h, l, c, volume, delta):
    """+1 / -1 / 0 per candle for absorption and for divergence, and the net delta in % of the volume."""
    o, h, l, c, volume, delta = (np.asarray(x, float) for x in (o, h, l, c, volume, delta))
    net = np.where(volume > 0, delta / np.where(volume > 0, volume, 1) * 100, 0)
    usual, mid, cvd = pd.Series(volume).rolling(LOOK).mean().to_numpy(), (h + l) / 2, np.cumsum(delta)
    before = lambda x, f: getattr(pd.Series(x).rolling(LOOK), f)().shift(1).to_numpy()     # noqa: E731
    big = volume >= usual * VOLUME_X
    absorbed = np.where(big & (net <= -NET) & (c >= mid), 1, np.where(big & (net >= NET) & (c <= mid), -1, 0))
    diverged = np.where((l < before(l, "min")) & (cvd > before(cvd, "min")), 1,
                        np.where((h > before(h, "max")) & (cvd < before(cvd, "max")), -1, 0))
    return absorbed, diverged, net


SAY = {("a", 1): "heavy selling was absorbed", ("a", -1): "heavy buying was absorbed",
       ("d", 1): "a new low without new selling", ("d", -1): "a new high without new buying"}


def reading(side, start, h, l, volume, delta, absorbed, diverged):
    """Does order flow since the sweep began (candle `start`) agree with a trade to `side` (+1 buy, -1 sell)?
    The newest sign decides. Without one: who has pushed since the furthest point of the sweep. Closed candles only."""
    n = len(volume)
    if start >= n:
        return {"verdict": "unclear", "why": "the first candle hasn't closed yet"}
    for i in range(n - 1, start - 1, -1):
        found = [(k, x[i]) for k, x in (("a", absorbed), ("d", diverged)) if x[i]]
        if len(found) == 2 and found[0][1] != found[1][1]:
            continue
        if found:
            return {"verdict": "agrees" if found[0][1] == side else "against", "why": SAY[found[0][0], int(found[0][1])]}
    far = start + int(np.argmin(l[start:]) if side > 0 else np.argmax(h[start:]))
    v, d = float(np.sum(volume[far + 1:])), float(np.sum(delta[far + 1:]))
    if not v:
        return {"verdict": "unclear", "why": "no candle has closed since the turn"}
    net = d / v * 100
    who = "buying and selling are about even since the turn" if abs(net) < 10 else f"{abs(net):.0f}% net {'buying' if net > 0 else 'selling'} since the turn"
    return {"verdict": "unclear" if abs(net) < 10 else "agrees" if net * side > 0 else "against", "why": who}


# ------------------------------------------------------------------ where the numbers come from

def share_minutes(times, close, quotes):
    """{start of 5 minutes: (quotes, quotes for buyers minus for sellers)} from 1-minute candles. A minute with a big rise,
    measured against the hour before it, goes mostly to the buyers; one that ends where it began is shared evenly."""
    g = pd.DataFrame({"p": np.asarray(close, float), "n": np.asarray(quotes, float)}, index=np.asarray(times, "int64"))
    step = g["p"].diff()
    usual = step.rolling(60, min_periods=20).std()
    part = (step / usual.where(usual > 0)).clip(-2.5, 2.5).fillna(0) / 2.5
    g = pd.DataFrame({"cell": g.index // STEP * STEP, "n": g["n"].to_numpy(), "d": (g["n"] * part).to_numpy()}).groupby("cell").sum()
    return {int(k): (float(n), float(d)) for k, n, d in zip(g.index, g["n"], g["d"])}


class StillReading(Exception):
    """MT5 is still handing over the quotes. The reading goes on in the background; ask again in a moment."""


def _fetch(mt5, name, have, a, b):
    """Read [a, b). False when MT5 had nothing to give at all (it may still be downloading)."""
    rows = mt5.copy_rates_range(name, mt5.TIMEFRAME_M1, a - WARM_UP, b)
    if rows is None or len(rows) < 2:
        return False
    have.update({k: v for k, v in share_minutes(rows["time"], rows["close"], rows["tick_volume"]).items() if a <= k < b})
    return True


def _bring_up_to_date(mt5, name, first):
    """Only what is missing: the newest cell again (it was still open), and older days when a longer chart asks for them.
    Going by the oldest cell itself read everything again each time a market's first minutes had no quotes."""
    have, end = _cells.setdefault(name, {}), int(time.time()) + 2 * 86400
    known = _since.get(name) if have else None
    if known is None:
        if _fetch(mt5, name, have, first, end):
            _since[name] = first
    else:
        _fetch(mt5, name, have, max(have), end)
        if first < known and _fetch(mt5, name, have, first, known):
            _since[name] = first
    _fresh[name] = time.monotonic()
    if have:
        oldest = max(have) - KEEP
        for k in [k for k in have if k < oldest]:
            del have[k]
        if name in _since:
            _since[name] = max(_since[name], oldest)


class _Job(threading.Thread):
    """Brings one market up to date. Whoever needs it can wait for it as long as they like."""

    def __init__(self, mt5, name, first):
        super().__init__(daemon=True, name=f"quotes {name}")
        self.began = time.monotonic()
        self.asked, self.problem = (mt5, name, first), None

    def run(self):
        try:
            _bring_up_to_date(*self.asked)
        except Exception as e:  # noqa: BLE001  (passed on to whoever asked)
            self.problem = e


def mt5_flow(mt5, name, first, wait=PATIENCE):
    """share_minutes() from `first` (server time) until now. Finished cells are kept, so later calls read little.
    Waits `wait` seconds at most. Not done by then: what is known, if that is complete and recent, else StillReading."""
    first, until = int(first) // STEP * STEP, time.monotonic() + wait
    while True:
        with _lock_for(name):
            job = _jobs.get(name)
            if job is None or not job.is_alive():
                job = _jobs[name] = _Job(mt5, name, first)
                job.start()
        job.join(max(0.0, min(until, job.began + wait) - time.monotonic()))     # known to be slow: nobody waits again
        if job.is_alive():
            break
        if job.problem:
            raise job.problem
        if job.asked[2] <= first:
            return dict(_cells.get(name, {}))
    if _since.get(name, first + 1) <= first and time.monotonic() - _fresh.get(name, float("-inf")) < RECENT:
        return dict(_cells[name])
    raise StillReading("MT5 is still loading the quotes for this market")


def binance(pair, minutes, count):
    """{start in UTC: (volume, delta)} from Binance's free public data. Raises requests.RequestException or ValueError."""
    key = pair, minutes, count
    at, kept = _klines.get(key, (0, None))
    if kept is None or time.time() - at > 10:
        r = requests.get(BINANCE, params={"symbol": pair, "interval": "1h" if minutes == 60 else f"{minutes}m", "limit": count}, timeout=8)
        r.raise_for_status()
        kept = {int(k[0]) // 1000: (float(k[5]), 2 * float(k[9]) - float(k[5])) for k in r.json()}
        _klines[key] = time.time(), kept
    return kept


def read(mt5, name, symbol, minutes=15, shown=SHOWN, estimate=False, wait=PATIENCE):
    """Candles with volume and delta, oldest first (the last one is still open), or None without MT5 candles."""
    from lab.data import server_to_utc
    count = shown + LOOK + 1
    rates = mt5.copy_rates_from_pos(name, getattr(mt5, {5: "TIMEFRAME_M5", 15: "TIMEFRAME_M15", 60: "TIMEFRAME_H1"}[minutes]), 0, count)
    if rates is None or len(rates) < LOOK + 2:
        return None
    server = np.asarray(rates["time"], "int64")
    utc = pd.Series(server_to_utc(server)).ffill()
    out = {"t": ((utc - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)).to_numpy(),
           **{k: np.asarray(rates[x], float) for k, x in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"))}}
    got = None
    if symbol in REAL and not estimate:
        try:
            got = binance(REAL[symbol], minutes, count + 8)
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
            print(f"Binance not read: {type(e).__name__}")
    out["real"] = got is not None
    if got is not None:
        pairs = [got.get(int(t), (0.0, 0.0)) for t in out["t"]]
    else:
        kept = mt5_flow(mt5, name, int(server[0]), wait)
        cells = [[kept.get(int(s) + k, (0, 0)) for k in range(0, minutes * 60, STEP)] for s in server]
        pairs = [(sum(n for n, _ in x), sum(d for _, d in x)) for x in cells]
    out["volume"], out["delta"] = np.array(pairs, float).T
    out["absorbed"], out["diverged"], out["net"] = signs(out["o"], out["h"], out["l"], out["c"], out["volume"], out["delta"])
    out["absorbed"][-1] = out["diverged"][-1] = 0                      # the open candle can still change
    return out


def for_side(f, side, since, level):
    """reading() for a trade against a sweep of `level` that came after `since` (UTC seconds), or None if it can't be read."""
    if f is None or f["t"][0] > since or not f["volume"].any():
        return None
    beyond = f["l"] < level if side == "BUY" else f["h"] > level
    a = np.flatnonzero(beyond & (f["t"] >= since))
    if not len(a):
        return None
    closed = {k: f[k][:-1] for k in ("h", "l", "volume", "delta", "absorbed", "diverged")}
    return {**reading(1 if side == "BUY" else -1, int(a[0]), **closed), "real": f["real"]}


def mark_at(f, side, since, level, now=None):
    """The newest absorption or divergence mark that agrees with `side`, on a candle that traded beyond the level and closed
    in the last half hour: {why, at, real} or None."""
    if f is None or not f["volume"].any():
        return None
    want, step, now = 1 if side == "BUY" else -1, int(f["t"][-1] - f["t"][-2]), now or time.time()
    for i in range(len(f["t"]) - 2, -1, -1):                             # the last candle is still open
        if f["t"][i] < since or now - f["t"][i] - step > 1800:
            return None
        if (f["l"][i] < level if side == "BUY" else f["h"][i] > level):
            for k, x in (("a", f["absorbed"][i]), ("d", f["diverged"][i])):
                if x == want:
                    return {"why": SAY[k, want], "at": int(f["t"][i]), "real": f["real"]}
    return None


def compare(mt5, name, symbol="BTCUSD"):
    """How often the MT5 estimate picks the same side as Binance's real delta, and how often the candle's colour does, on the last 500 closed 15-minute candles."""
    real, guess = (read(mt5, name, symbol, 15, 480, estimate=e) for e in (False, True))
    if not real or not guess or not real["real"]:
        return None
    ok = (real["volume"][:-1] > 0) & (guess["volume"][:-1] > 0) & (guess["delta"][:-1] != 0)
    a, b, colour = real["net"][:-1][ok], guess["net"][:-1][ok], (guess["c"] - guess["o"])[:-1][ok]
    if len(a) < 100:
        return None
    return {"candles": int(len(a)), "same": round(float(np.mean(np.sign(a) == np.sign(b))) * 100),
            "colour": round(float(np.mean(np.sign(a) == np.sign(colour))) * 100),
            "correlation": round(float(np.corrcoef(a, b)[0, 1]), 2)}
