"""
Prompt 6: test the way the sleeves get picked, not just the sleeves that got picked.

Run from Backend/engine/src:  python -m alpha.picking
Runs alpha/repick.py at the end of each of the last 11 quarters and backtests the account with
every roster in turn. Nothing in system.yaml changes. Writes Alpha/results/repick/*.json,
Alpha/results/picking.json, Alpha/reports/picking.md and the 06_picking dashboard section.
"""

import html
import json
import runpy

import pandas as pd

from alpha import account, charts, prices, repick, system
from alpha import settings as cfg
from alpha.overview import numbers, pct, save_section

QUARTERS = 11
LINES = {"Re-picked every quarter": "#3987e5", "Core alone": "#9c9c9c", "Fixed sleeves": "#c98500"}


def quarter_ends(days, count=QUARTERS) -> list:
    """The last trading day of each of the last `count` quarters that end inside the data."""
    days = pd.Series(days, index=days)
    last = days.groupby(days.index.to_period("Q")).max()
    over = [d for q, d in last.items() if q.end_time.normalize() <= days.iloc[-1]]
    return over[-count:]


def study(s=None):
    s, inst, rules = s or cfg.load(), cfg.instruments(), system.load()
    bars = prices.bars([s.market, *s.sleeves])
    found = [repick.roster(d, bars, s, inst) for d in quarter_ends(bars[s.market].index)]
    for f in found:
        repick.save(f)
    rosters = {f["as_of"]: repick.names(f) for f in found}
    ever = list({x["name"]: x for f in found for x in f["roster"]}.values())
    first = bars[s.market].index[bars[s.market].index > pd.Timestamp(found[0]["as_of"])][0]
    stretches = {"Whole stretch": (f"{first:%Y-%m-%d}", s.data_end), "Locked test": s.locked}
    data = prices.bars([*account.tickers(rules), *(x["ticker"] for x in ever)])
    runs = {w: dict(zip(LINES, (account.run({**rules, "sleeves": ever}, *dates, data=data, rosters=rosters),
                                account.run({**rules, "sleeves": []}, *dates, data=data),
                                account.run(rules, *dates, data=data)))) for w, dates in stretches.items()}
    return rules, found, rosters, runs


def changes(rosters) -> int:
    sets = [set(r) for r in rosters.values()]
    return sum(a != b for a, b in zip(sets, sets[1:]))


def verdict(runs) -> str:
    whole = runs["Whole stretch"]
    routine, core = whole["Re-picked every quarter"].report, whole["Core alone"].report
    made = "made money" if routine["total_return"] > 0 else "lost money"
    word = "better than" if routine["return_per_drawdown"] > core["return_per_drawdown"] else "worse than"
    return (f"The routine {made}: {pct(routine['return_per_year'])} a year. Its return per drawdown was {routine['return_per_drawdown']:.2f}, "
            f"{word} the core alone at {core['return_per_drawdown']:.2f}.")


FAIR = "The fixed sleeves were picked on 2022 to 2024, so only the locked test is a fair comparison with them."


def write_report(rules, rosters, runs):
    md = ["# Testing the picking", "", verdict(runs), "", FAIR + " This is a check on the routine, not a gate, so nothing changes because of it.", "",
          "## Rosters", ""]
    md += [f"- {d}: {', '.join(r) or 'none'}" for d, r in rosters.items()] + [f"- The roster changed {changes(rosters)} times", ""]
    for w, group in runs.items():
        md += [f"## {w}", ""] + [
            f"- {n}: {pct(r.report['return_per_year'])} a year, worst drop {pct(-r.report['max_drawdown'], False)}, "
            f"return per drawdown {r.report['return_per_drawdown']:.2f}, {r.report['trades_per_year']:.1f} trades a year" for n, r in group.items()] + [""]
    now = ", ".join(x["name"] for x in rules["sleeves"]) or "none"
    md += ["## Latest roster next to system.yaml", "", f"- Routine: {', '.join(list(rosters.values())[-1]) or 'none'}", f"- system.yaml: {now}", ""]
    (cfg.HOME / "reports" / "picking.md").write_text("\n".join(md), encoding="utf-8", newline="\n")


def write_section(rules, rosters, runs):
    ever = list(dict.fromkeys(n for r in rosters.values() for n in r))
    fixed = [x["name"] for x in rules["sleeves"]]
    head = "".join(f"<th>{pd.Timestamp(d):%b %Y}</th>" for d in rosters) + "<th>system.yaml</th>"
    cell = lambda on: f'<td class="{"on" if on else "off"}">{"&#10003;" if on else ""}</td>'
    rows = "".join(f"<tr><td>{html.escape(n)}</td>" + "".join(cell(n in r) for r in rosters.values()) + cell(n in fixed) + "</tr>"
                   for n in [*ever, *(n for n in fixed if n not in ever)])
    out = ['<section class="panel"><h2>Which sleeves would it have picked each quarter?</h2>'
           '<p class="sub">Picked at the end of each quarter with only the prices known then.</p>'
           f'<div class="scroll"><table class="roster"><thead><tr><th></th>{head}</tr></thead><tbody>{rows}</tbody></table></div></section>',
           f'<section class="panel"><h2>Does re-picking every quarter work?</h2><p class="sub">{verdict(runs)} {FAIR}</p>',
           charts.line_chart({n: r.equity for n, r in runs["Whole stretch"].items()}, LINES,
                             shade=(pd.Timestamp(cfg.load().locked[0]), "locked test")),
           '<div class="scroll"><table><thead><tr><th>Window</th><th></th><th>Return per year</th><th>Max drawdown</th><th>Return per drawdown</th></tr></thead><tbody>']
    out += [f"<tr><td>{w}</td><td>{n}</td>{numbers(r.report)}</tr>" for w, group in runs.items() for n, r in group.items()]
    save_section("06_picking", out + ["</tbody></table></div></section>"])


def main():
    rules, found, rosters, runs = study()
    average = sum(map(len, rosters.values())) / len(rosters)
    out = {"decisions": len(rosters), "average_sleeves": average, "roster_changes": changes(rosters), "rosters": rosters,
           "results": {w: {n: r.report for n, r in group.items()} for w, group in runs.items()}}
    (cfg.HOME / "results" / "picking.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_report(rules, rosters, runs)
    write_section(rules, rosters, runs)
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    whole = runs["Whole stretch"]
    routine, core = whole["Re-picked every quarter"].report, whole["Core alone"].report
    print(f"FINGERPRINT P6: decisions={len(rosters)}, average sleeves held={average:.2f}, roster changes={changes(rosters)}, "
          f"routine return/yr={routine['return_per_year']:.1%}, routine max DD={-routine['max_drawdown']:.1%}, "
          f"core return/yr={core['return_per_year']:.1%}, latest roster={'; '.join(list(rosters.values())[-1]) or 'none'}")


if __name__ == "__main__":
    main()
