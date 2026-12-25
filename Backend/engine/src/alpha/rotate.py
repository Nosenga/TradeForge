"""
Prompt 12: the bench, and swapping a sleeve for one from it.

    python -m alpha.rotate --bench                                          list the bench again (Alpha/results/bench.csv)
    python -m alpha.rotate --retire "USA500 dip-buy" --add "XLY dip-buy"    check a swap, and change nothing
    ... --yes                                                               do it, when every check passed and I said yes

A swap needs a ticker that nothing else in the account uses, a correlation of at most 0.6 with the core
and every other sleeve, and an account return per drawdown at least as good as with the old sleeve. That's
judged on the training window, or on the recent year for a sleeve that comes from the quarterly re-pick.
"""

import argparse

import pandas as pd

from alpha import account, backtest, gates, ideas, ideas_log, kill, system
from alpha import settings as cfg
from alpha.sleeves import rules

MOST_ALIKE = 0.6
FILE = cfg.HOME / "results" / "bench.csv"


def passed(sys: dict) -> list:
    """[(source, sleeve line, (first test window, second test window))] for everything that isn't in the account."""
    s, out = cfg.load(), []
    settings = {**{(None, n): f.settings for n, f in gates.FAMILIES.items()}, **{(t, f.name): f.settings for t, f, _ in ideas.IDEAS}}
    for file, source in (("sleeves.csv", "Prompt 4"), ("ideas.csv", "Prompt 4B")):
        path = cfg.HOME / "results" / file
        t = pd.read_csv(path) if path.exists() else pd.DataFrame(columns=["ticker", "family", "stopped_at"])
        for r in t[t["stopped_at"] == gates.PASSED].itertuples():
            out.append((source, system.sleeve(r.ticker, r.family, settings.get((r.ticker, r.family)) or settings[None, r.family]), (s.train, s.locked)))
    out += [("Later test", x, (s.train, s.locked)) for _, x in ideas_log.passed()]
    found = kill.repick_file()
    out += [(f"re-pick {found['as_of']}", x, (found["pick_window"], found["recent_year"])) for x in found["roster"]]
    seen, bench = {x["name"] for x in account.active(sys)}, []
    for row in out:
        if row[1]["name"] not in seen:
            seen.add(row[1]["name"])
            bench.append(row)
    return bench


def judged_on(windows: tuple) -> tuple:
    """Training for a sleeve that passed the gates, the recent year for a re-pick."""
    return windows[0] if tuple(windows[0]) == tuple(cfg.load().train) else windows[1]


def not_yet(ticker: str):
    """Why the bot can't trade this ticker yet, or None."""
    if ticker not in cfg.instruments():
        return f"{ticker} isn't in instruments.json"
    return f"{ticker} also moves at weekends, and the bot doesn't handle that yet" if kill.every_day(ticker) else None


def alike(line: dict, sys: dict, window) -> dict:
    """The correlation of daily returns with the core and every sleeve in `sys`."""
    mine = kill.alone(line, window).equity
    others = {"Core": whole({**sys, "sleeves": []}, window).equity, **{x["name"]: kill.alone(x, window).equity for x in account.active(sys)}}
    # a weekend's move belongs to the next market day
    move = lambda e: (mine.reindex(e.index) if kill.every_day(line["ticker"]) else mine).pct_change()
    return {n: float(move(e).corr(e.pct_change())) for n, e in others.items()}


def whole(sys: dict, window) -> backtest.Result:
    return account.run(sys, *window, data=kill.bars_through(tuple(account.tickers(sys)), window[1]), fear=kill.fear_through(window[1]))


def without(sys: dict, name) -> dict:
    return {**sys, "sleeves": [x for x in sys["sleeves"] if x["name"] != name]}


def checks(sys: dict, retire, line: dict, windows: tuple) -> list:
    """[(check, passed, what it saw)]. `retire` None only adds."""
    window, rest = judged_on(windows), without(sys, retire)
    used = {sys["core"]["engine"]: "the core", sys["core"]["safe"]: "the core", **{x["ticker"]: x["name"] for x in account.active(rest)}}
    ticker, wait = line["ticker"], not_yet(line["ticker"])
    if ticker not in cfg.instruments():
        return [("the bot can trade it", False, wait)]
    out = [("ticker is free", ticker not in used, f"{ticker} is used by {used[ticker]}" if ticker in used else f"nothing else trades {ticker}")]
    near = alike(line, rest, window)
    most = max(near, key=near.get)
    out.append((f"correlation at most {MOST_ALIKE:g}", near[most] <= MOST_ALIKE, f"{near[most]:.2f} with {most}"))
    # a sleeve that was switched off still counts as what the new one has to beat
    before = {**sys, "sleeves": [{**x, "enabled": x["enabled"] or x["name"] == retire} for x in sys["sleeves"]]}
    score = lambda r: whole(r, window).report["return_per_drawdown"] or 0.0
    old, new = score(before), score({**rest, "sleeves": [*rest["sleeves"], line]})
    out.append(("account at least as good", new >= old, f"return per drawdown {new:.3f}, against {old:.3f} now, on {window[0]} to {window[1]}"))
    return [*out, ("the bot can trade it", wait is None, wait or f"HFM's details for {ticker} are known")]


def results(line: dict, windows: tuple) -> str:
    """The sleeve's own two tests, for the change log."""
    text = []
    for w in windows:
        r = kill.alone(line, w).report
        text.append(f"{w[0]} to {w[1]}: {r['return_per_year']:+.1%} a year, worst drop {-r['max_drawdown']:.1%}, {r['trades']} trades")
    return "; ".join(text)


def write_bench(sys: dict) -> pd.DataFrame:
    rows = []
    retire = account.active(sys)[0]["name"] if account.active(sys) else None
    logged = {x["name"]: row for row, x in ideas_log.passed()}
    for source, x, windows in passed(sys):
        if x["ticker"] not in cfg.instruments():           # it can't be tested in the account, so these are its own test results
            r = logged[x["name"]]
            rows.append({"name": x["name"], "source": source, "return_per_drawdown": r["train_return_per_drawdown"],
                         "first_return_per_year": r["train_return_per_year"], "first_max_drawdown": r["train_max_drawdown"],
                         "second_return_per_year": r["locked_return_per_year"], "second_max_drawdown": r["locked_max_drawdown"],
                         "verdict": f"no: {not_yet(x['ticker'])}", "rules": r["rule"]})
            continue
        first, second = (kill.alone(x, w).report for w in windows)
        window = judged_on(windows)
        near = alike(x, sys, window)
        most = max(near, key=near.get)
        failed = [seen for _, ok, seen in checks(sys, retire, x, windows) if not ok]
        rows.append({"name": x["name"], "source": source, "return_per_drawdown": (first if window == windows[0] else second)["return_per_drawdown"],
                     "first_return_per_year": first["return_per_year"], "first_max_drawdown": first["max_drawdown"],
                     "second_return_per_year": second["return_per_year"], "second_max_drawdown": second["max_drawdown"], "second_trades": second["trades"],
                     "closest": most, "closest_correlation": near[most], "correlations": "; ".join(f"{n} {v:.2f}" for n, v in near.items()),
                     "verdict": f"no: {failed[0]}" if failed else f"yes, for {retire}" if retire else "yes", "rules": rules(x["ticker"], x["family"].lower(), system.signal_of(x)[1])})
    t = pd.DataFrame(rows)
    t.to_csv(FILE, index=False, float_format="%.6g", lineterminator="\n")
    return t


def swap(sys: dict, retire, line: dict, windows: tuple, found: list):
    """found: what checks() saw, which goes into the change log with the sleeve's own tests."""
    from alpha import overview
    new, s = without(sys, retire), cfg.load()
    old = next((x for x in sys["sleeves"] if x["name"] == retire), None)
    old_tests = results(old, (s.train, s.locked)) if old else ""
    new_tests = "; ".join([results(line, windows), *(f"{name}: {seen}" for name, _, seen in found)])
    system.update(sleeves=[*new["sleeves"], line])
    kill.write(system.load())
    if retire:
        kill.log("retired", retire, f"swapped for {line['name']}", "me", tests=old_tests)
    kill.log("added", line["name"], f"in place of {retire}" if retire else "added", "me", tests=new_tests)
    write_bench(system.load())
    overview.refresh()


def main():
    from alpha import live_page
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", action="store_true")
    ap.add_argument("--retire")
    ap.add_argument("--add")
    ap.add_argument("--yes", action="store_true", help="really change system.yaml. Only after I said yes")
    args = ap.parse_args()
    sys = system.load()
    if args.bench or not args.add:
        for r in write_bench(sys).to_dict("records"):
            near = f", {r['closest_correlation']:.2f} with {r['closest']}" if isinstance(r["closest"], str) else ""
            print(f"{r['name']:18} {r['source']:20} return per drawdown {r['return_per_drawdown']:.2f}{near}. Fits: {r['verdict']}")
        live_page.refresh()
        return
    options = {x["name"]: (x, w) for _, x, w in passed(sys)}
    if args.add not in options:
        raise SystemExit(f"{args.add} isn't on the bench: {', '.join(options)}")
    if args.retire and args.retire not in [x["name"] for x in sys["sleeves"]]:
        raise SystemExit(f"{args.retire} isn't in system.yaml")
    line, windows = options[args.add]
    print(f"{line['name']}: {rules(line['ticker'], line['family'].lower(), system.signal_of(line)[1])}\n")
    found = checks(sys, args.retire, line, windows)
    for name, ok, seen in found:
        print(f"{'OK    ' if ok else 'FAILED'} {name}: {seen}")
    good = all(ok for _, ok, _ in found)
    if args.yes and good:
        swap(sys, args.retire, line, windows, found)
        live_page.refresh()
        print("Done. system.yaml has changed, and the bot trades it from its next run.")
    else:
        print("Nothing changed." + (" Add --yes to do it." if good else " A swap needs every check."))


if __name__ == "__main__":
    main()
