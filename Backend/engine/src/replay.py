"""Chart replay: go back to a moment in the past, move candle by candle and practise trades with the costs HFM really charges.

Nothing here touches the account. It reads MT5's old candles once, keeps them in Lab/data/ and afterwards works without MT5.
Practice trades live in Lab/data/replay.json only, apart from the real journal and the funded account practice.

The step is a 5-minute candle as far back as MT5 has them (Lab/data/<market>_5min.csv, made here), and the lab's 15-minute
candle before that. The browser builds the bigger candles out of these steps, so a 4h candle grows while it is still open and never shows
how it ended. Rows are [UTC seconds, open, high, low, close, spread, hours HFM's clock is ahead of UTC].
"""
import random
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from day_desk import DIGITS, SYMBOLS, require_owner
from lab import data

router = APIRouter(prefix="/api/v1/desk/replay")
Market = Literal["XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY"]
DAY = 86400
AHEAD = 3000                                          # steps per answer: about two weeks of 5-minute candles
SHOWN = {5: 500, 15: 500, 60: 400, 240: 300, 1440: 200}   # finished candles on each chart when a replay opens
BEFORE, AFTER = {5: 3 * DAY, 15: 30 * DAY}, 7 * DAY   # a replay needs something to look back at, and somewhere to go
CHUNK, MOST = 5000, 100000                            # MT5 keeps all of Python waiting while it answers, so ask for little at a time
FILE = "data/replay.json"


# ------------------------------------------------------------------ candles

def path_of(symbol, base):
    return data.LAB / "data" / f"{symbol}_{base}min.csv"


_kept = {}                                            # file -> (when it was written, candles)


def bars(symbol, base):
    """Every step we have as float rows, see the top of this file. None when there is no file."""
    p = path_of(symbol, base)
    if not p.exists():
        return None
    at = p.stat().st_mtime_ns
    if _kept.get(p, (None,))[0] != at:
        df = pd.read_csv(p)
        t = pd.to_datetime(df["time"], utc=True)
        ny = t.dt.tz_convert("America/New_York").dt.tz_localize(None)
        seconds = t.astype("datetime64[s, UTC]").astype("int64")
        ahead = (ny.astype("datetime64[s]").astype("int64") - seconds) / 3600 + 7
        cost, sp = data.COSTS[symbol], df["spread"].to_numpy(float)
        usual = float(np.median(sp[(seconds >= seconds.iloc[-1] - 365 * DAY).to_numpy()]))     # the same spread the lab's tests pay
        sp = np.maximum(sp, usual) * cost["spread_factor"]
        _kept[p] = at, np.column_stack([seconds, df[["open", "high", "low", "close"]].to_numpy(float), sp, ahead])
    return _kept[p][1]


def build(rows, minutes):
    """Bigger candles on HFM's clock: [UTC start, open, high, low, close]. A daily candle carries its date instead of a clock time.
    The browser does the same with the steps that follow (bucket() in engine.ts), so change both together."""
    if not len(rows):
        return []
    step, off = minutes * 60, rows[:, 6] * 3600
    start = np.floor((rows[:, 0] + off) / step) * step - (0 if minutes == 1440 else off)
    start = np.maximum.accumulate(start)              # the clock change can't make time run backwards
    a = np.r_[0, np.flatnonzero(np.diff(start)) + 1]
    last = np.r_[a[1:], len(rows)] - 1
    high, low = np.maximum.reduceat(rows[:, 2], a), np.minimum.reduceat(rows[:, 3], a)
    return [[int(start[i]), rows[i, 1], h, l, rows[j, 4]] for i, j, h, l in zip(a, last, high, low)]


def span(symbol):
    """{step: (first moment to start from, last one)} for the steps this market has."""
    out = {}
    for base in (5, 15):
        rows = bars(symbol, base)
        if rows is not None and rows[-1, 0] - AFTER > rows[0, 0] + BEFORE[base]:
            out[base] = int(rows[0, 0] + BEFORE[base]), int(rows[-1, 0] - AFTER)
    return out


def pick(symbol, at=None, rng=random):
    """(step, moment) for a new replay: the first candle from `at` on, or a random 4-hour close on a weekday."""
    known = span(symbol)
    if not known:
        raise HTTPException(409, "No old candles for this market yet. Open MT5 and try again in a minute.")
    lo, hi = min(a for a, _ in known.values()), max(b for _, b in known.values())
    if at is None:
        rows = bars(symbol, min(known))               # random replays use the finest step there is
        lo, hi = known[min(known)]
        clock = rows[:, 0] + rows[:, 6] * 3600
        good = np.flatnonzero((rows[:, 0] >= lo) & (rows[:, 0] <= hi) & (clock % 14400 == 0) & ((clock // DAY + 3) % 7 < 5))
        if not len(good):
            raise HTTPException(409, "Not enough old candles for a random start.")
        return min(known), int(rows[rng.choice(good), 0])
    if not lo <= at <= hi:
        day = lambda s: datetime.fromtimestamp(s, timezone.utc).strftime("%d %b %Y")      # noqa: E731
        raise HTTPException(422, f"Pick a day between {day(lo)} and {day(hi)}.")
    base = next(b for b in sorted(known) if known[b][0] <= at <= known[b][1])
    rows = bars(symbol, base)
    return base, int(rows[np.searchsorted(rows[:, 0], at), 0])


def neat(rows):
    return [[int(r[0]), *(round(float(v), 5) for v in r[1:])] for r in rows]


def candles(symbol, base, at, only_ahead=False):
    rows = bars(symbol, base)
    if rows is None:
        raise HTTPException(409, "The old candles for this market are gone. Open MT5 and try again in a minute.")
    k = int(np.searchsorted(rows[:, 0], at))          # rows[:k] have closed at `at`
    out = {"ahead": neat(rows[k:k + AHEAD]), "more": k + AHEAD < len(rows)}
    if only_ahead:
        return out
    seen, older = rows[:k], bars(symbol, 15)
    if base == 5 and older is not None:               # years of 15-minute candles fill the bigger charts
        older = older[older[:, 0] < rows[0, 0] // 900 * 900]
    else:
        older = None
    out["now"] = neat(seen[-1:])[0] if k else None
    out["history"] = {}
    for m, n in SHOWN.items():
        if m < base:
            continue
        need = seen[-(n + 2) * (m // base):]
        if older is not None and m > 5 and len(need) == len(seen):
            need = np.vstack([older, seen])
        out["history"][m] = neat(build(need, m)[-n:])
    return {**out, "digits": DIGITS[symbol], "slip": data.COSTS[symbol]["slip"]}


# ------------------------------------------------------------------ bringing 5-minute candles in from MT5

_job = None
_job_lock = threading.Lock()


def read_mt5(mt5, symbol, name, known_until):
    """Finished 5-minute candles newer than `known_until`, in small bites."""
    parts, info = [], mt5.symbol_info(name)
    if info is None or (not info.visible and not mt5.symbol_select(name, True)):
        return None
    for start in range(1, MOST, CHUNK):               # 0 is the candle that is still open
        r = mt5.copy_rates_from_pos(name, mt5.TIMEFRAME_M5, start, CHUNK)
        if r is None or len(r) == 0:
            break
        df = pd.DataFrame(r)
        df = df.assign(time=data.server_to_utc(df["time"]), spread=df["spread"].astype(float) * float(info.point)).dropna(subset=["time"])
        parts.append(df[["time", "open", "high", "low", "close", "spread"]])
        if len(r) < CHUNK or (known_until is not None and len(df) and df["time"].iloc[0] <= known_until):
            break
        time.sleep(0.2)                               # let the rest of TradeForge have a turn
    return pd.concat(parts) if parts else None


def bring_in(symbol):
    import mt5_executor
    p = path_of(symbol, 5)
    old = data._read(p) if p.exists() else None
    fresh = read_mt5(mt5_executor.ensure_connected(), symbol, mt5_executor.broker_symbol(symbol), None if old is None else old["time"].iloc[-1])
    if fresh is None:
        return
    df = pd.concat([x for x in (old, fresh) if x is not None]).drop_duplicates("time", keep="last").sort_values("time")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    df.to_csv(tmp, index=False)
    for wait in (0.1, 0.5, 2, None):                  # Windows refuses while the file is being read
        try:
            tmp.replace(p)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _bring_all_in(symbols):
    for s in symbols:
        try:
            bring_in(s)
        except Exception as e:  # noqa: BLE001  (MT5 closed: the saved candles still work)
            print(f"Replay: no 5-minute candles for {s}: {type(e).__name__}: {e}")


def top_up():
    """Start reading what is missing or over three days old, in the background. True while that is going on."""
    global _job
    with _job_lock:
        if _job is not None and _job.is_alive():
            return True
        late = [s for s in SYMBOLS if not path_of(s, 5).exists() or time.time() - path_of(s, 5).stat().st_mtime > 3 * DAY]
        if not late or time.time() - getattr(_job, "began", 0) < 120:       # MT5 was closed a moment ago: don't keep asking
            return False
        _job = threading.Thread(target=_bring_all_in, args=(late,), daemon=True, name="replay candles")
        _job.began = time.time()
        _job.start()
        return True


# ------------------------------------------------------------------ saved replays

class Trade(BaseModel):
    """One practice trade. Prices are what you would have got: the spread and the slippage are in them."""
    id: str = Field(max_length=40)
    side: Literal["BUY", "SELL"]
    status: Literal["WAITING", "OPEN", "CLOSED", "CANCELLED"]
    kind: Literal["MARKET", "LIMIT", "STOP"] = "MARKET"
    level: Optional[float] = None                     # the price a waiting order waits for
    entry: Optional[float] = None
    stop: float
    first_stop: float
    target: Optional[float] = None
    placed: int
    opened: Optional[int] = None
    closed: Optional[int] = None
    exit: Optional[float] = None
    why: Optional[Literal["target", "stop", "hand"]] = None
    left: float = Field(1, ge=0, le=1)                # share that is still open
    banked: float = 0                                 # R already taken from the closed share
    r: Optional[float] = None
    risk: float = Field(0, ge=0)                      # money risked
    setup: Optional[str] = Field(None, max_length=40)
    followed_plan: Optional[bool] = None
    note: str = Field("", max_length=500)


class Start(BaseModel):
    symbol: Market
    at: Optional[int] = None                          # UTC seconds; None = a surprise
    hide_date: bool = False
    balance: float = Field(10000, gt=0, le=1e9, allow_inf_nan=False)
    risk_percent: float = Field(1, gt=0, le=10, allow_inf_nan=False)


class Change(BaseModel):
    at: Optional[int] = None
    trades: Optional[list[Trade]] = Field(None, max_length=1000)
    note: Optional[str] = Field(None, max_length=4000)
    finished: Optional[bool] = None


_file_lock = threading.Lock()


def sessions():
    return data.read_json(FILE, {"sessions": []})["sessions"]


def store(rows):
    (data.LAB / "data").mkdir(parents=True, exist_ok=True)
    data.write_json(FILE, {"sessions": rows})


@router.get("")
def overview(user: dict = Depends(require_owner)):
    loading = top_up()
    markets = []
    for s in SYMBOLS:
        known = span(s)
        markets.append({"symbol": s, "from": min((a for a, _ in known.values()), default=None), "to": max((b for _, b in known.values()), default=None),
                        "fine_from": known[5][0] if 5 in known else None})
    return {"loading": loading, "markets": markets, "sessions": sessions()}


@router.post("")
def begin(body: Start, user: dict = Depends(require_owner)):
    base, at = pick(body.symbol, body.at)
    new = {"id": uuid.uuid4().hex[:12], "symbol": body.symbol, "base": base, "start": at, "at": at, "hide_date": body.hide_date, "balance": body.balance,
           "risk_percent": body.risk_percent, "made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "finished": False, "note": "", "trades": []}
    with _file_lock:
        store([new, *sessions()][:500])
    return new


@router.get("/candles")
def get_candles(symbol: Market, at: int = Query(ge=0), base: Literal["5", "15"] = "5", more: bool = False, user: dict = Depends(require_owner)):
    return candles(symbol, int(base), at, more)


@router.patch("/{session}")
def change(session: str, body: Change, user: dict = Depends(require_owner)):
    with _file_lock:
        rows = sessions()
        mine = next((x for x in rows if x["id"] == session), None)
        if mine is None:
            raise HTTPException(404, "This replay is gone.")
        mine.update({k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None})
        store(rows)
    return {"ok": True}


@router.delete("/{session}")
def remove(session: str, user: dict = Depends(require_owner)):
    with _file_lock:
        store([x for x in sessions() if x["id"] != session])
    return {"ok": True}
