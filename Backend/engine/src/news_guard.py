"""
News guard (free): no NEW bot entries around high-impact economic news.

Ported from SignalForge (lazy-trader-hub/backend/news.py).

Data: ForexFactory's free weekly calendar JSON (no key, no account). Fetched at most
once an hour and kept on disk, so restarts don't refetch (the feed refuses clients
that poll it often). If the feed is down, entries are NOT blocked, and the bot log
says the calendar could not be read.

Window: an entry at time t is blocked when a relevant event falls between
NEWS_BEFORE_MINUTES ahead of t and NEWS_AFTER_MINUTES behind it, i.e. from 30 min
before the release to 60 min after it by default. Open positions are left alone:
their stop and target sit on the broker order.

Which currencies matter: both halves of the symbol, minus metals and crypto.
XAUUSD -> USD, BTCUSD -> USD, EURUSD -> EUR + USD.

Settings (Backend/engine/.env), all optional:
  NEWS_GUARD=off             hold = block entries, off = no checks (default off: the
                             held-out test in Docs/signalforge-findings.md was neutral)
  NEWS_IMPACTS=High          comma separated: High, Medium, Low
  NEWS_BEFORE_MINUTES=30
  NEWS_AFTER_MINUTES=60
"""

import json
import os
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import requests

FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
CACHE_FILE = Path(__file__).parent / "news_cache.json"
REFRESH = timedelta(hours=1)
RETRY_AFTER_FAIL = timedelta(minutes=15)
NOT_CURRENCIES = {"XAU", "XAG", "XPT", "XPD", "BTC", "ETH"}


def mode() -> str:
    m = os.getenv("NEWS_GUARD", "off").strip().lower()
    return "hold" if m == "hold" else "off"


def before_minutes() -> int:
    return int(os.getenv("NEWS_BEFORE_MINUTES", "30"))


def after_minutes() -> int:
    return int(os.getenv("NEWS_AFTER_MINUTES", "60"))


def impacts() -> set:
    return {i.strip().lower() for i in os.getenv("NEWS_IMPACTS", "High").split(",") if i.strip()}


def currencies(symbol: str) -> List[str]:
    s = symbol.upper()
    return [c for c in (s[:3], s[3:6]) if len(c) == 3 and c not in NOT_CURRENCIES]


def in_window(at: datetime, event_times, before: int = None, after: int = None) -> Optional[datetime]:
    """First event time inside the blackout around `at`, else None. Shared with the backtest."""
    before = before_minutes() if before is None else before
    after = after_minutes() if after is None else after
    lo, hi = at - timedelta(minutes=after), at + timedelta(minutes=before)
    for t in event_times:
        if lo <= t <= hi:
            return t
    return None


def _parse(items) -> List[dict]:
    events = []
    for it in items if isinstance(items, list) else []:
        try:
            t = datetime.fromisoformat(str(it["date"]))
        except (KeyError, ValueError, TypeError):
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        events.append({"title": str(it.get("title", "")).strip(),
                       "currency": str(it.get("country", "")).upper(),
                       "impact": str(it.get("impact", "")),
                       "time": t.astimezone(timezone.utc)})
    return events


class Calendar:
    def __init__(self, cache_file: Path = CACHE_FILE):
        self.cache_file = cache_file
        self.events: List[dict] = []
        self.fetched_at: Optional[datetime] = None
        self.last_try: Optional[datetime] = None
        self.error: Optional[str] = None
        self._lock = threading.Lock()
        self._load_disk()

    def _load_disk(self):
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            self.events = _parse(raw.get("events"))
            self.fetched_at = datetime.fromisoformat(raw["fetched_at"])
        except (OSError, ValueError, KeyError, TypeError):
            self.events, self.fetched_at = [], None

    def _download(self):
        r = requests.get(FEED, timeout=10, headers={"User-Agent": "TradeForge/1.0 (personal trading tool)"})
        r.raise_for_status()
        try:
            return r.json()
        except ValueError:
            raise RuntimeError("calendar feed did not return JSON (rate-limited?)")

    def refresh(self, now: Optional[datetime] = None) -> bool:
        """Refetch if the copy is older than an hour. Never raises. True if data is usable."""
        now = now or datetime.now(timezone.utc)
        with self._lock:
            fresh = self.fetched_at and now - self.fetched_at < REFRESH
            failed_recently = self.last_try and self.error and now - self.last_try < RETRY_AFTER_FAIL
            if fresh or failed_recently:
                return self.usable(now)
            self.last_try = now
            try:
                items = self._download()
                if not isinstance(items, list) or not items:
                    raise RuntimeError("calendar feed returned no events")
            except Exception as e:          # network, HTTP, JSON: keep the old copy
                self.error = str(e)
                print(f"⚠️  News calendar fetch failed: {e}")
                return self.usable(now)
            self.events, self.fetched_at, self.error = _parse(items), now, None
            try:
                self.cache_file.write_text(json.dumps({"fetched_at": now.isoformat(), "events": items}),
                                           encoding="utf-8")
            except OSError:
                pass
            return True

    def usable(self, now: Optional[datetime] = None) -> bool:
        now = now or datetime.now(timezone.utc)
        return bool(self.events) and self.fetched_at is not None and now - self.fetched_at < timedelta(days=3)

    def relevant(self, symbol: str) -> List[dict]:
        cur, imp = set(currencies(symbol)), impacts()
        return [e for e in self.events if e["currency"] in cur and e["impact"].lower() in imp]

    def check(self, symbol: str, now: Optional[datetime] = None) -> dict:
        """{"blocked": bool, "reason": str}. Never raises."""
        now = now or datetime.now(timezone.utc)
        if mode() == "off":
            return {"blocked": False, "reason": ""}
        if not self.refresh(now):
            return {"blocked": False, "reason": "news calendar unavailable, entry not checked for news"}
        events = self.relevant(symbol)
        hit = in_window(now, [e["time"] for e in events])
        if hit is None:
            return {"blocked": False, "reason": ""}
        e = next(e for e in events if e["time"] == hit)
        mins = round((hit - now).total_seconds() / 60)
        when = f"in {mins} min" if mins > 0 else ("now" if mins == 0 else f"{-mins} min ago")
        return {"blocked": True, "reason": f"high-impact news: {e['currency']} {e['title']} {when}"}


calendar = Calendar()
