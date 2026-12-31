"""Run the lab: python -m lab.run [--forward] [--saved] [--only recipe] [--symbol XAUUSD]"""
import argparse
from datetime import datetime, timezone

import numpy as np

from lab import data, engine, judge
from lab.recipes import RECIPES


def trades(B, recipe, settings):
    return engine.run(B, RECIPES[recipe]["fn"](B, settings))


def test_one(recipe, symbol, df):
    """Full test of one recipe on one symbol. Nothing after the 70% mark is read before the settings are chosen."""
    B, S = data.Bars(symbol, df), data.Bars(symbol, df, spread_mult=1.5)
    grid = RECIPES[recipe]["grid"]
    split = B.t[0] + (B.t[-1] - B.t[0]) * judge.TRAIN
    edges = np.linspace(B.t[0], B.t[-1] + 1, 5)
    done = [trades(B, recipe, s) for s in grid]
    build = [judge.stats([x["r"] for x in tr if B.t[x["i_out"]] < split]) for tr in done]
    able = [k for k in range(len(grid)) if build[k]["n"] >= judge.MIN_BUILD]
    if not able:
        return {"verdict": "FAIL", "why": ["too few trades to judge"], "recipe": recipe, "symbol": symbol,
                "settings": grid[0], "build": build[0], "exam": judge.stats([]), "windows": [], "stress": judge.stats([]),
                "neighbours": 0.0, "published": judge.stats([x["r"] for x in done[0]]), "days_per_trade": None, "curve": []}
    best = max(able, key=lambda k: build[k]["avg"])
    tr = done[best]
    exam = judge.stats([x["r"] for x in tr if B.t[x["i_in"]] >= split])
    windows = [judge.stats([x["r"] for x in tr if a <= B.t[x["i_in"]] < b]) for a, b in zip(edges[:-1], edges[1:])]
    stress = judge.stats([x["r"] for x in trades(S, recipe, grid[best]) if S.t[x["i_in"]] >= split])
    others = [build[k]["avg"] for k in able if k != best]
    near = round(float(np.mean(others)), 3) if others else build[best]["avg"]
    verdict, why = judge.decide(build[best], exam, windows, stress, near)
    eq = np.cumsum([x["r"] for x in tr]) if tr else np.array([])
    pick = np.unique(np.linspace(0, len(eq) - 1, min(len(eq), 60)).astype(int)) if len(eq) else []
    return {"recipe": recipe, "symbol": symbol, "verdict": verdict, "why": why, "settings": grid[best],
            "build": build[best], "exam": exam, "windows": windows, "stress": stress, "neighbours": near,
            "published": judge.stats([x["r"] for x in done[0]]), "older": older(recipe, symbol, grid[best], df),
            "days_per_trade": round(len(B.days) / len(tr), 1) if tr else None,
            "curve": [[int(B.t[tr[k]["i_out"]]), round(float(eq[k]), 2)] for k in pick]}


HOURLY = {"london_break", "quiet_day"}       # recipes that also work on 1-hour candles


def older(recipe, symbol, settings, df):
    """The chosen settings on the years before the M15 history starts. For information, not part of the pass mark."""
    old = data.load_older(symbol, df["time"].iloc[0]) if recipe in HOURLY else None
    if old is None:
        return None
    B = data.Bars(symbol, old)
    return {**judge.stats([x["r"] for x in trades(B, recipe, settings)]), "from": str(old["time"].iloc[0].date())}


def forward(frozen, frames):
    """Frozen recipes on candles that came after their freeze date: a real paper test that can't be tuned."""
    for f in frozen:
        if f["status"] == "RETIRED":
            continue
        B = data.Bars(f["symbol"], frames(f["symbol"]))
        rs = [x["r"] for x in trades(B, f["recipe"], f["settings"]) if B.t[x["i_in"]] > f["frozen_at"]]
        f["forward"], f["status"] = judge.stats(rs), judge.forward_status(judge.stats(rs))
    return frozen


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--forward", action="store_true", help="only update the frozen recipes")
    p.add_argument("--saved", action="store_true", help="don't ask MT5 for new candles")
    p.add_argument("--only")
    p.add_argument("--symbol")
    a = p.parse_args(argv)
    try:                                           # MT5 login and symbol names when started by hand
        from dotenv import load_dotenv
        load_dotenv(data.ROOT / "Backend" / "engine" / ".env")
    except ImportError:
        pass
    cache = {}

    def frames(sym):
        if sym not in cache:
            cache[sym] = data.load(sym, use_mt5=not a.saved)
        return cache[sym]

    old = data.read_json("results.json", {"tests": [], "frozen": [], "exams": 0})
    out = {(t["recipe"], t["symbol"]): t for t in old["tests"]}
    frozen, exams = old["frozen"], old["exams"]
    if not a.forward:
        for recipe in RECIPES:
            for sym in data.SYMBOLS:
                if (a.only and recipe != a.only) or (a.symbol and sym != a.symbol):
                    continue
                r = test_one(recipe, sym, frames(sym))
                r["tested"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
                out[(recipe, sym)] = r
                exams += 1
                print(f"{recipe:14} {sym} {r['verdict']:5} build {r['build']['avg']:+.3f} ({r['build']['n']})"
                      f"  exam {r['exam']['avg']:+.3f} ({r['exam']['n']}) t {r['exam']['t']:+.1f}  {r['settings']}", flush=True)
                known = any(f["recipe"] == recipe and f["symbol"] == sym for f in frozen)
                if judge.paper_worthy(r["verdict"], r["windows"], r["neighbours"]) and not known:
                    frozen.append({"recipe": recipe, "symbol": sym, "settings": r["settings"], "status": "PAPER",
                                   "verdict": r["verdict"],
                                   "frozen_at": int(data.Bars(sym, frames(sym)).t[-1]), "forward": judge.stats([])})
    frozen = forward(frozen, frames)
    data.write_json("results.json", {
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "exams": exams,
        "lucky_passes_expected": round(exams * 0.023, 1),
        "tests": sorted(out.values(), key=lambda t: -t["exam"]["t"]), "frozen": frozen,
        "history": {s: [str(cache[s]["time"].iloc[0].date()), str(cache[s]["time"].iloc[-1].date())] for s in cache}
                   or old.get("history", {})})


if __name__ == "__main__":
    main()
