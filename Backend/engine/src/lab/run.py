"""Run the lab: python -m lab.run [--forward] [--saved] [--only recipe] [--symbol XAUUSD]

--forward only updates the paper results. The finder and the weekly routine are in lab/auto.py.
"""
import argparse
from datetime import datetime, timezone

import numpy as np

from lab import data, engine, judge, library
from lab.recipes import SEEDLINGS

HOURLY = {"london_break", "quiet_day"}       # recipes that also work on 1-hour candles


def trades(B, recipe, settings, known=None):
    return engine.run(B, (known or library.everything())[recipe]["fn"](B, settings))


def test_one(recipe, symbol, df, known=None, tried=1):
    """Full test of one strategy on one market. Nothing after the 70% mark is read before the settings are chosen.

    `tried` is how many strategy-and-market pairs have ever been examined, this one included: it sets the pass mark."""
    known = known or library.everything()
    B, S = data.Bars(symbol, df), data.Bars(symbol, df, spread_mult=1.5)
    grid, built_in = known[recipe]["grid"], known[recipe]["kind"] == "built_in"
    split = B.t[0] + (B.t[-1] - B.t[0]) * judge.TRAIN
    edges = np.linspace(B.t[0], B.t[-1] + 1, 5)
    done = [trades(B, recipe, s, known) for s in grid]
    build = [judge.stats([x["r"] for x in tr if B.t[x["i_out"]] < split]) for tr in done]
    able = [k for k in range(len(grid)) if build[k]["n"] >= judge.MIN_BUILD]
    best = max(able, key=lambda k: build[k]["avg"]) if able else 0
    if not able or (not built_in and build[best]["avg"] <= 0):            # no need to spend an exam on it
        return {"verdict": "FAIL", "why": ["loses before the exam" if able else "too few trades to judge"], "recipe": recipe,
                "symbol": symbol, "settings": grid[best], "build": build[best], "exam": judge.stats([]), "windows": [],
                "stress": judge.stats([]), "neighbours": 0.0, "published": judge.stats([x["r"] for x in done[0]]),
                "older": None, "days_per_trade": None, "examined": False, "bar": None}
    tr = done[best]
    exam = judge.stats([x["r"] for x in tr if B.t[x["i_in"]] >= split])
    windows = [judge.stats([x["r"] for x in tr if a <= B.t[x["i_in"]] < b]) for a, b in zip(edges[:-1], edges[1:])]
    stress = judge.stats([x["r"] for x in trades(S, recipe, grid[best], known) if S.t[x["i_in"]] >= split])
    others = [build[k]["avg"] for k in able if k != best]
    near = round(float(np.mean(others)), 3) if others else build[best]["avg"]
    bar = judge.pass_mark(tried)
    verdict, why = judge.decide(build[best], exam, windows, stress, near, bar)
    return {"recipe": recipe, "symbol": symbol, "verdict": verdict, "why": why, "settings": grid[best],
            "build": build[best], "exam": exam, "windows": windows, "stress": stress, "neighbours": near,
            "published": judge.stats([x["r"] for x in done[0]]), "older": older(recipe, symbol, grid[best], df, known),
            "days_per_trade": round(len(B.days) / len(tr), 1) if tr else None, "examined": True, "bar": bar}


def older(recipe, symbol, settings, df, known):
    """The chosen settings on the years before the M15 history starts. For information, not part of the pass mark."""
    old = data.load_older(symbol, df["time"].iloc[0]) if recipe in HOURLY else None
    if old is None:
        return None
    B = data.Bars(symbol, old)
    return {**judge.stats([x["r"] for x in trades(B, recipe, settings, known)]), "from": str(old["time"].iloc[0].date())}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="minutes")


class Lab:
    """The saved results plus everything needed to add to them."""

    def __init__(self, saved=False):
        self.saved, self.cache, self.known = saved, {}, library.everything()
        old = data.read_json("results.json", {})
        self.tests = {(t["recipe"], t["symbol"]): t for t in old.get("tests", [])}
        self.frozen = old.get("frozen", [])
        self.tried = {tuple(x) for x in old.get("tried", [])} | {k for k, t in self.tests.items() if t.get("examined", True)}
        self.history, self.full = old.get("history", {}), old.get("full")

    def frames(self, sym):
        if sym not in self.cache:
            self.cache[sym] = data.load(sym, use_mt5=not self.saved)
        return self.cache[sym]

    def test(self, recipe, sym):
        df = self.frames(sym)
        r = test_one(recipe, sym, df, self.known, len(self.tried | {(recipe, sym)}))
        r["tested"] = now()
        self.tests[(recipe, sym)] = r
        if r["examined"]:
            self.tried.add((recipe, sym))
        print(f"{recipe:14} {sym} {r['verdict']:5} build {r['build']['avg']:+.3f} ({r['build']['n']})"
              f"  exam {r['exam']['avg']:+.3f} ({r['exam']['n']}) t {r['exam']['t']:+.1f}", flush=True)
        if (recipe, sym) not in SEEDLINGS and judge.paper_worthy(r["verdict"], r["windows"], r["neighbours"]):
            self.freeze(recipe, sym, r["settings"], r["verdict"])
        return r

    def freeze(self, recipe, sym, settings, verdict, seed=None):
        if not any(f["recipe"] == recipe and f["symbol"] == sym for f in self.frozen):
            self.frozen.append({"recipe": recipe, "symbol": sym, "settings": settings, "status": "PAPER", "verdict": verdict,
                                "from": seed, "frozen_at": int(data.Bars(sym, self.frames(sym)).t[-1]), "forward": judge.stats([])})

    def forward(self):
        """Frozen strategies on candles that came after their freeze date: a real paper test that can't be tuned."""
        for (recipe, sym), (seed, k) in SEEDLINGS.items():
            if sym in data.SYMBOLS:
                self.freeze(recipe, sym, self.known[recipe]["grid"][k], None, seed)
        for f in self.frozen:
            if f["status"] == "RETIRED" or f["recipe"] not in self.known:
                continue
            B = data.Bars(f["symbol"], self.frames(f["symbol"]))
            s = judge.stats([x["r"] for x in trades(B, f["recipe"], f["settings"], self.known) if B.t[x["i_in"]] > f["frozen_at"]])
            f["forward"], f["status"] = s, judge.forward_status(s)

    def save(self):
        self.history.update({s: [str(d["time"].iloc[0].date()), str(d["time"].iloc[-1].date())] for s, d in self.cache.items()})
        share = judge.lean(self.frozen)
        for f in self.frozen:
            f["weight"] = share.get((f["recipe"], f["symbol"]), 0)
        data.write_json("results.json", {
            "updated": now(), "full": self.full, "exams": len(self.tried), "pass_mark": judge.pass_mark(len(self.tried)),
            "tried": sorted(map(list, self.tried)), "tests": sorted(self.tests.values(), key=lambda t: -t["exam"]["t"]),
            "frozen": self.frozen, "history": self.history})


def load_env():
    try:                                           # MT5 login, symbol names and AI keys when started by hand
        from dotenv import load_dotenv
        load_dotenv(data.ROOT / "Backend" / "engine" / ".env")
    except ImportError:
        pass


def full(lab, only=None, symbol=None):
    """Test everything that is still in the race: built-in recipes always, found and combined ones unless they failed."""
    for recipe, rec in lab.known.items():
        if only and recipe != only:
            continue
        for sym in data.SYMBOLS:
            t = lab.tests.get((recipe, sym))
            if (symbol and sym != symbol) or (rec["kind"] == "mix" and not t and not only) \
                    or (rec["kind"] != "built_in" and not only and t and t["verdict"] == "FAIL"):
                continue
            lab.test(recipe, sym)
    if not only and not symbol:
        lab.full = now()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--forward", action="store_true", help="only update the paper results")
    p.add_argument("--saved", action="store_true", help="don't ask MT5 for new candles")
    p.add_argument("--only")
    p.add_argument("--symbol")
    a = p.parse_args(argv)
    load_env()
    lab = Lab(a.saved)
    if not a.forward:
        full(lab, a.only, a.symbol)
    lab.forward()
    lab.save()


if __name__ == "__main__":
    main()
