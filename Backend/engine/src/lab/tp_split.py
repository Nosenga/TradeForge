"""How should one trade be divided over TP1, TP2 and TP3?   python -m lab.tp_split

The same entries, only the exit changes. Entries: three lab recipes with a stop you could place by hand, at their
published settings, so nothing is picked to make a split look good. TP1/2/3 = 1/2/3R, all trades closed the same day.
"""
from dataclasses import replace

import numpy as np

from lab import data, engine, judge
from lab.recipes import RECIPES

PLANS = {
    "All at TP1": (((1, 1),), None),
    "All at TP2": (((1, 2),), None),
    "All at TP3": (((1, 3),), None),
    "Half TP1, half TP2": (((.5, 1), (.5, 2)), None),
    "Half TP2, half TP3": (((.5, 2), (.5, 3)), None),
    "50/30/20 over TP1/2/3": (((.5, 1), (.3, 2), (.2, 3)), None),
    "A third each": (((1 / 3, 1), (1 / 3, 2), (1 / 3, 3)), None),
    "20/30/50 over TP1/2/3": (((.2, 1), (.3, 2), (.5, 3)), None),
    "A third each, stop to entry at TP1": (((1 / 3, 1), (1 / 3, 2), (1 / 3, 3)), 1),
    "Half TP1, half TP2, stop to entry at TP1": (((.5, 1), (.5, 2)), 1),
}
ENTRIES = ("donchian", "london_break", "candle_range")


def study(symbols):
    out = {}
    for sym in symbols:
        B = data.Bars(sym, data.load(sym, use_mt5=False))
        for rec in ENTRIES:
            base = RECIPES[rec]["fn"](B, RECIPES[rec]["grid"][0])
            for name, (parts, be) in PLANS.items():
                res = []
                for q in base:                       # every entry on its own, so all plans see the same trades
                    tr = engine.fill(B, replace(q, tp=None, tp_r=None, parts=parts, be_r=be))
                    if tr:
                        res.append(tr["r"])
                out.setdefault(name, {})[(sym, rec)] = res
    return out


if __name__ == "__main__":
    res = study(data.SYMBOLS)
    for only in (None, "XAUUSD"):
        print("\nAll markets" if only is None else f"\n{only} only")
        for name, d in res.items():
            r = [x for (s, _), v in d.items() if only in (None, s) for x in v]
            st = judge.stats(r)
            print(f"{name:42} win {st['win']:4.0f}%  avg {st['avg']:+.3f}R  spread of results {np.std(r):.2f}R  trades {st['n']}")
