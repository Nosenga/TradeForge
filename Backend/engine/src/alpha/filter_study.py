"""
Prompt 5B: a market filter that moves the core to cash for a few days when fear jumps.

Run from Backend/engine/src:  python -m alpha.filter_study
The account in system.yaml is run with and without the filter. The locked test is only opened if
training improves, and system.yaml is never changed here. Writes Alpha/reports/filter.md,
Alpha/results/ideas_log.csv and the 05b_filter dashboard section.
"""

import runpy

import pandas as pd

from alpha import account, charts, ideas_log, prices, system, vix
from alpha import settings as cfg
from alpha.account_study import drawdown
from alpha.core import chained
from alpha.overview import COLORS, numbers, pct, save_section

NAME = "fear jump"
FILTER = {"hold": cfg.CASH, "days": 5, "lookback": 365}


def rule(core) -> str:
    return (f"When the VIX goes from not high to high, the core holds {FILTER['hold']} for {FILTER['days']} trading days from the next open. "
            f"High means above the median of its values in the {FILTER['lookback']} calendar days before, and a value counts from the first "
            f"trading day after its date. If it turns high again while the filter is on, the {FILTER['days']} days start over. Otherwise the core "
            f"holds {core['engine']} above its {core['line_days']}-day line and {core['safe']} below it. Sleeves aren't affected.")


def stretches(plan, start, end) -> list:
    """(first, last) of every stretch of days held under the filter."""
    on = plan["filter"].shift(fill_value=False).loc[start:end]
    group = (on != on.shift()).cumsum()
    return [(g.index[0], g.index[-1]) for _, g in on[on].groupby(group[on])]


def test(s=None):
    s = s or cfg.load()
    rules = {**system.load(), "filter": None}
    if "funding" not in rules:
        raise SystemExit("system.yaml is missing: run Prompt 5 first (python -m alpha.account_study)")
    both = lambda dates: (account.run(rules, *dates), account.run({**rules, "filter": FILTER}, *dates))
    windows = {"Training": both(s.train)}
    without, with_ = (r.report for r in windows["Training"])
    stop = None if with_["return_per_drawdown"] > without["return_per_drawdown"] else "training"
    if stop is None:
        windows["Locked test"] = both(s.locked)
        without, with_ = (r.report for r in windows["Locked test"])
        if with_["total_return"] <= 0 or with_["max_drawdown"] < without["max_drawdown"]:
            stop = "locked test"
    return rules, windows, stop


def days_on(rules, dates) -> tuple:
    """The filter's stretches and the number of trading days it was on."""
    core = rules["core"]
    data = {t: b.loc[:dates[1]] for t, b in prices.bars([core["engine"], core["safe"]]).items()}
    plan = account.fear_jump({**data, "VIX": vix.load(dates[1])}, core["engine"], core["safe"], core["line_days"], **FILTER)
    return stretches(plan, *dates), int(plan["filter"].shift(fill_value=False).loc[dates[0]:dates[1]].sum())


def write_report(rules, windows, stop, on, s):
    verdict = "It passed." if stop is None else f"It failed at the {'training' if stop == 'training' else 'locked'} test, so nothing changes."
    md = ["# A market filter: fear jump", "", rule(rules["core"]), "", verdict, ""]
    for w, pair in windows.items():
        md += [f"## {w}", ""]
        for label, r in zip(("Without it", "With it"), pair):
            q = r.report
            md.append(f"- {label}: {pct(q['return_per_year'])} a year, worst drop {pct(-q['max_drawdown'], False)}, "
                      f"return per drawdown {q['return_per_drawdown']:.3f}, {q['trades_per_year']:.1f} trades a year")
        spans, n = on[w]
        md += [f"- The filter was on for {n} days in {len(spans)} stretches", ""]
        md += ["Days it was on: " + ", ".join(f"{a:%Y-%m-%d} to {b:%Y-%m-%d}" for a, b in spans), ""]
    if "Locked test" not in windows:
        md += ["The locked test was not opened.", ""]
    (cfg.HOME / "reports" / "filter.md").write_text("\n".join(md), encoding="utf-8", newline="\n")


def write_section(rules, windows, stop, on, s):
    last = s.train[1] if len(windows) == 1 else s.locked[1]
    market = prices.bars([s.market])[s.market]["close"].loc[s.train[0]:last]
    bands = [b for spans, _ in on.values() for b in spans]
    names = {"With the filter": COLORS[0], "Without it": "#9c9c9c"}
    equity = {n: chained([w[k] for w in windows.values()]) for n, k in zip(names, (1, 0))}
    shade = (pd.Timestamp(s.locked[0]), "locked test") if len(windows) > 1 else None
    pill = '<span class="pill ok">&#10003; pass</span>' if stop is None else f'<span class="pill bad">&#10007; failed {stop}</span>'
    out = [f'<section class="panel"><h2>Does leaving the market when fear jumps help? {pill}</h2><p class="rules">{rule(rules["core"])}</p>',
           f'<p class="sub small">{s.market}, with the days the filter was on shaded</p>',
           charts.line_chart({s.market: market}, {s.market: COLORS[0]}, unit="", bands=bands, height=220),
           '<p class="sub small">The account with and without it, $100,000 from January 2022</p>',
           charts.line_chart(equity, names, shade=shade), '<p class="sub small">Fall from the last peak</p>',
           charts.line_chart({n: drawdown(e) for n, e in equity.items()}, names, unit="%", height=170,
                             shade=shade and (shade[0], "")),
           '<div class="scroll"><table><thead><tr><th>Window</th><th></th><th>Return per year</th><th>Max drawdown</th>'
           "<th>Return per drawdown</th><th>Trades a year</th></tr></thead><tbody>"]
    for w, pair in windows.items():
        for label, r in zip(("without", "with the filter"), pair):
            out.append(f"<tr><td>{w}</td><td>{label}</td>{numbers(r.report)}<td>{r.report['trades_per_year']:.1f}</td></tr>")
    note = "" if len(windows) > 1 else '<p class="note">The locked test was not opened, because training did not improve.</p>'
    save_section("05b_filter", out + [f"</tbody></table></div>{note}</section>"])


def main():
    s = cfg.load()
    rules, windows, stop = test(s)
    dates = {"Training": s.train, "Locked test": s.locked}
    on = {w: days_on(rules, dates[w]) for w in windows}
    write_report(rules, windows, stop, on, s)
    write_section(rules, windows, stop, on, s)
    without, with_ = (r.report for r in windows["Training"])
    late = windows["Locked test"][1].report if "Locked test" in windows else None
    ideas_log.log("5B", NAME, rule(rules["core"]), stop is None, stop or "passed",
                  train_return_per_drawdown=with_["return_per_drawdown"], train_without=without["return_per_drawdown"],
                  train_return_per_year=with_["return_per_year"], train_max_drawdown=with_["max_drawdown"],
                  locked_return_per_year=late and late["return_per_year"], locked_max_drawdown=late and late["max_drawdown"])
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    tail = f"test return/yr={late['return_per_year']:.1%}, test max DD={-late['max_drawdown']:.1%}" if late else "test return/yr=not run, test max DD=not run"
    print(f"FINGERPRINT P5b: rule={NAME}, days on in training={on['Training'][1]}, train return per DD="
          f"{with_['return_per_drawdown']:.2f} vs {without['return_per_drawdown']:.2f}, {tail}, passed={'yes' if stop is None else 'no'}")


if __name__ == "__main__":
    main()
