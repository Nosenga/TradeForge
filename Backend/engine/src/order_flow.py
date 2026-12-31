"""Order flow for the Day Desk: who pushed the price, buyers or sellers?

Delta = buying minus selling with market orders. Bitcoin's is real: Binance publishes it for free. Gold, silver, NAS100
and currencies have no free source, so theirs is an ESTIMATE from MT5: each minute's quotes are shared between buyers and sellers
by how far the price moved (bulk volume classification). Every answer says which one it is. On HFM's own Bitcoin quotes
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
_cells, _klines = {}, {}
_lock = threading.Lock()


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

def share_quotes(times, bid, ask):
    """{start of 5 minutes: (quotes, quotes for buyers minus for sellers)}. A minute with a big rise, measured against the
    hour before it, goes mostly to the buyers; one that ends where it began is shared evenly."""
    df = pd.DataFrame({"m": np.asarray(times, "int64") // 60, "p": (np.asarray(bid, float) + np.asarray(ask, float)) / 2})
    g = df.groupby("m").agg(p=("p", "last"), n=("p", "size"))
    step = g["p"].diff()
    usual = step.rolling(60, min_periods=20).std()
    part = (step / usual.where(usual > 0)).clip(-2.5, 2.5).fillna(0) / 2.5
    g = pd.DataFrame({"cell": g.index * 60 // STEP * STEP, "n": g["n"], "d": g["n"] * part}).groupby("cell").sum()
    return {int(k): (float(n), float(d)) for k, n, d in zip(g.index, g["n"], g["d"])}


def mt5_flow(mt5, name, first):
    """share_quotes() from `first` (server time) until now. Finished cells are kept, so later calls read little."""
    with _lock:
        have = _cells.setdefault(name, {})
        start = max(have) if have and min(have) <= first else first // STEP * STEP
        ticks = mt5.copy_ticks_range(name, int(start) - WARM_UP, int(time.time()) + 2 * 86400, mt5.COPY_TICKS_INFO)
        if ticks is not None and len(ticks) > 1:
            good = ticks[(ticks["bid"] > 0) & (ticks["ask"] > 0)]
            have.update({k: v for k, v in share_quotes(good["time"], good["bid"], good["ask"]).items() if k >= start})
        for k in [k for k in have if k < max(have) - KEEP]:
            del have[k]
        return dict(have)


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


def read(mt5, name, symbol, minutes=15, shown=SHOWN, estimate=False):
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
        kept = mt5_flow(mt5, name, int(server[0]))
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
