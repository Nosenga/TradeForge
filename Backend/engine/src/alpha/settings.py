"""Reads "My settings" from CLAUDE.md, the one place they are written."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HOME = ROOT / "Alpha"
PRICES = HOME / "data" / "prices.csv"
INSTRUMENTS = HOME / "config" / "instruments.json"
CASH = "CASH"


@dataclass(frozen=True)
class Settings:
    bar_size: str
    data_start: str
    data_end: str
    train: tuple
    locked: tuple
    study: list
    market: str
    engines: list
    safe: list
    never_traded: list
    cost: float            # fraction of traded value, each way
    start_money: float

    @property
    def sleeves(self) -> list:
        return [t for t in self.study if t != CASH and t not in self.never_traded]


def lines(path=None) -> dict:
    """{'Bar size': 'daily. A "day" ...', ...} exactly as written in CLAUDE.md."""
    text = Path(path or ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    block = text.split("## My settings", 1)[1].split("\n## ", 1)[0]
    return {k.strip(): v.strip() for k, v in re.findall(r"^- ([^:\n]+): (.+)$", block, re.M)}


def load(path=None) -> Settings:
    raw = lines(path)

    def first(key):
        return raw[key].split(". ")[0].rstrip(".")

    def tickers(key):
        return first(key).split()

    data = re.findall(r"\d{4}-\d\d-\d\d", raw["Data"])
    windows = re.findall(r"\d{4}-\d\d-\d\d", raw["Training"])
    if len(data) != 2 or len(windows) != 4:
        raise ValueError("CLAUDE.md: the Data line needs 2 dates and the Training line needs 4")
    s = Settings(
        bar_size=first("Bar size"), data_start=data[0], data_end=data[1],
        train=tuple(windows[:2]), locked=tuple(windows[2:]),
        study=tickers("Study tickers"), market=first("Market ticker"),
        engines=tickers("Engine candidates"), safe=tickers("Safe candidates"),
        never_traded=tickers("Studied but never traded"),
        cost=float(re.search(r"([\d.]+)%", raw["Cost"])[1]) / 100,
        start_money=float(re.search(r"\$([\d,]+)", raw["Starting money"])[1].replace(",", "")),
    )
    unknown = [t for t in [s.market, *s.engines, *s.safe, *s.never_traded]
               if t != CASH and t not in s.study]
    if unknown:
        raise ValueError(f"CLAUDE.md: not in the study tickers: {' '.join(unknown)}")
    return s


def instruments() -> dict:
    return json.loads(INSTRUMENTS.read_text(encoding="utf-8"))
