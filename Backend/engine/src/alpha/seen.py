"""
The prices and the VIX that the bot saw on every run: Alpha/logs/seen_prices.csv.

HFM or FRED can correct an old price after a run. The backtest then works with another price than the
bot did, and alpha/replay.py has to call that a data change instead of a bug. The first run saves
every price it used. A later run only adds the prices that are new or different, so the file stays
small and every session can be put back together exactly.
"""

import pandas as pd

VALUES = ["open", "high", "low", "close"]
COLUMNS = ["session", "ticker", "date", *VALUES]
SAME = 1e-9                     # smaller differences are only rounding


def _path():
    from alpha import bot
    return bot.LOGS / "seen_prices.csv"


def _table(data: dict, fear) -> pd.DataFrame:
    """One row for each ticker and day. The VIX only has a close."""
    parts = [b[VALUES].rename_axis("date").reset_index().assign(ticker=t) for t, b in data.items()]
    if fear is not None:
        parts.append(pd.DataFrame({"date": fear.index, "close": fear["vix"].to_numpy(), "ticker": "VIX"}))
    return pd.concat(parts).reindex(columns=COLUMNS[1:]).set_index(["ticker", "date"])


def read() -> pd.DataFrame:
    return pd.read_csv(_path(), parse_dates=["session", "date"]) if _path().exists() else pd.DataFrame(columns=COLUMNS)


def _known(saved: pd.DataFrame, session) -> pd.DataFrame:
    """Every price as the bot had last seen it on `session`."""
    d = saved[saved["session"] <= pd.Timestamp(session)] if len(saved) else saved
    return d.drop_duplicates(["ticker", "date"], keep="last").set_index(["ticker", "date"])[VALUES].astype(float)


def _changed(old: pd.DataFrame, new: pd.DataFrame) -> pd.Series:
    """For every row of `new`: whether `old` has no such row, or another price."""
    was = old.reindex(new.index)
    same = ((new - was).abs() <= SAME * was.abs()) | (new.isna() & was.isna())
    return ~same.all(axis=1) | ~new.index.isin(old.index)


def save(data: dict, fear, session):
    new, saved = _table(data, fear), read()
    rows = new[_changed(_known(saved, session), new)].reset_index().assign(session=f"{pd.Timestamp(session):%Y-%m-%d}")[COLUMNS]
    if len(rows):
        rows.to_csv(_path(), mode="a", header=not _path().exists(), index=False, date_format="%Y-%m-%d", lineterminator="\n")


def at(saved: pd.DataFrame, session) -> tuple:
    """(bars, the VIX or None) as the bot saw them on `session`, or None when that run saved nothing."""
    if saved.empty or saved["session"].min() > pd.Timestamp(session):
        return None
    d = _known(saved, session).sort_index()
    bars = {t: d.loc[t] for t in d.index.unique("ticker")}
    fear = bars.pop("VIX", None)
    return bars, None if fear is None else fear[["close"]].rename(columns={"close": "vix"})


def corrected(then: tuple, data: dict, fear) -> list:
    """What is different now, newest day first: ["USA500 on 10 Dec 2026: close 6,812.30 then, 6,790.10 now", ...]."""
    old, now, out = _table(*then), _table(data, fear), []
    for t, day in old.index.union(now.index):
        a, b = (x.loc[(t, day)] if (t, day) in x.index else None for x in (old, now))
        if a is None or b is None:
            out.append((day, f"{t} on {day:%d %b %Y}: {'missing then' if a is None else 'missing now'}"))
            continue
        for c in ("close", "open", "high", "low"):
            if abs(a[c] - b[c]) > SAME * abs(a[c]):
                out.append((day, f"{t} on {day:%d %b %Y}: {c} {a[c]:,.2f} then, {b[c]:,.2f} now"))
                break
    return [text for _, text in sorted(out, key=lambda x: x[0], reverse=True)]
