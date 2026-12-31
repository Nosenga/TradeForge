"""
The top of the dashboard: the whole system in system.yaml on one screen.

    python -m alpha.overview

Run it after system.yaml changes. Writes the 00_overview section, Alpha/results/final_rules.md
and current.json, which holds the drawdown that the bot's borrowing stop uses.
"""

import html
import json

import pandas as pd

from alpha import account, backtest, charts, gates, prices, system
from alpha import settings as cfg
from alpha.core import always
from alpha.sleeves import rules

COLORS = ["#3987e5", "#c98500", "#00a888", "#9887ef", "#e76624"]


def pct(v, sign=True):
    return f"{v:{'+' if sign else ''}.1%}"


def numbers(r) -> str:
    return (f"<td>{pct(r['return_per_year'])}</td><td>{pct(r['max_drawdown'], False)}</td>"
            f"<td>{r['return_per_drawdown']:.2f}</td>")


def save_section(name, parts):
    (cfg.HOME / "dashboard" / "sections" / f"{name}.html").write_text("\n".join(parts), encoding="utf-8", newline="\n")


def core_rule(core) -> str:
    return (f"Hold {core['engine']} while it closes above its {core['line_days']}-day line, otherwise hold {core['safe']}. "
            "Trade at the next open.")


def final_rules(sys) -> list:
    """(title, text) for every rule in the file."""
    out = [("Core", core_rule(sys["core"]) + " It is kept at 100% of the account: it is set back at the next open after it "
            "drifts more than 5 points, and at every switch.")]
    f = sys.get("filter")
    if f:
        out.append(("Market filter", f"When the VIX turns high, the core holds {f['hold']} for {f['days']} trading days from the next open. High means above "
                    f"the median of its values in the {f['lookback']} calendar days before. Each new jump starts the {f['days']} days over."))
    out += [(x["name"], rules(x["ticker"], x["family"].lower(), system.signal_of(x)[1])) for x in account.active(sys)]
    if sys["funding"] == "on_top":
        out.append(("Funding", f"A sleeve trade buys {sys['slot']:.0%} of the account on top of the core with borrowed money, "
                    "and the loan is paid back when the trade ends."))
    else:
        out.append(("Funding", f"A sleeve trade takes {sys['slot']:.0%} of the account out of the core, and it goes back when the trade ends."))
    out.append(("Cost of borrowing", "HFM charges its overnight rate on every position, borrowed or not, so there is no separate margin rate."
                if not sys["margin_rate"] else f"{sys['margin_rate']:.1%} a year on borrowed money, plus HFM's overnight rate."))
    out.append(("Size rule", "On: a sleeve trade that starts on a wild day uses half its slot." if sys["size_rule"]
                else "Off: every sleeve trade uses its full slot."))
    return out


def refresh():
    """Backtest system.yaml as it is now and rewrite the overview and the rules in plain English."""
    s, final = cfg.load(), system.load()
    data = prices.bars([*account.tickers(final), s.market])
    core_only = {**final, "sleeves": [], "filter": None}
    windows, whole = (s.train, s.locked), (s.train[0], s.data_end)
    cores = [account.run(core_only, *w, data=data) for w in windows]
    accounts = [account.run(final, *w, data=data) for w in windows]
    runs = [account.run(final, *whole, data=data),
            backtest.run(always, {s.market: data[s.market]}, *whole, {"ticker": s.market})]
    (cfg.HOME / "results" / "current.json").write_text(json.dumps({"rules": final, "training": accounts[0].report}, indent=1, default=str) + "\n",
                                                       encoding="utf-8", newline="\n")
    text = [x for title, rule in final_rules(final) for x in (f"## {title}", "", rule, "")]
    (cfg.HOME / "results" / "final_rules.md").write_text("\n".join(["# The final rules", "", *text]), encoding="utf-8", newline="\n")
    rows = [("Core", "", *(r.report for r in cores))]
    for file, place in (("sleeves.csv", "sleeve"), ("ideas.csv", "sleeve idea")):
        f = cfg.HOME / "results" / file
        t = pd.read_csv(f) if f.exists() else pd.DataFrame({"stopped_at": []})
        used = [x["ticker"] + x["family"] for x in final["sleeves"]]
        for _, r in t[t["stopped_at"] == gates.PASSED].iterrows():
            part = [{k: r[f"{w}_{k}"] for k in ("return_per_year", "max_drawdown", "return_per_drawdown")} for w in ("train", "locked")]
            state = "in the account" if r["ticker"] + r["family"].upper() in used else "on the bench"
            rows.append((f"{r['ticker']} {r['family']}", f"{place}, {state}", *part))
    rows.append(("Full account", "core, filter and sleeves" if final.get("filter") else "core and sleeves", *(r.report for r in accounts)))
    names = {"Full account": COLORS[0], f"{s.market} bought and held": "#9c9c9c"}
    out = ['<section class="panel"><h2>The whole system so far</h2><p class="sub">Every backtest that passed, after all costs.</p>'
           '<div class="scroll"><table><thead><tr><th></th><th></th><th>2022 to 2024 per year</th><th>Max drawdown</th><th>Return per drawdown</th>'
           "<th>Locked test per year</th><th>Max drawdown</th><th>Return per drawdown</th></tr></thead><tbody>"]
    out += [f"<tr><td>{html.escape(n)}</td><td>{note}</td>{numbers(a)}{numbers(b)}</tr>" for n, note, a, b in rows]
    out += ["</tbody></table></div></section>",
            f'<section class="panel"><h2>The account against holding {s.market}</h2>'
            f'<p class="sub">One run from January 2022 to December 2026, starting with ${s.start_money:,.0f}. Both pay HFM\'s overnight charge.</p>',
            charts.line_chart({n: r.equity.reindex(runs[0].equity.index).ffill()
                               for n, r in zip(names, runs)}, names, shade=(pd.Timestamp(s.locked[0]), "locked test")),
            '<div class="scroll"><table><thead><tr><th></th><th></th><th>Ending value</th><th>Return per year</th><th>Max drawdown</th></tr></thead><tbody>']
    out += [f"<tr><td>{n}</td><td></td><td>${r.equity.iloc[-1]:,.0f}</td><td>{pct(r.report['return_per_year'])}</td>"
            f"<td>{pct(r.report['max_drawdown'], False)}</td></tr>" for n, r in zip(names, runs)]
    out += ['</tbody></table></div></section><section class="panel"><h2>The final rules</h2><table class="settings"><tbody>']
    out += [f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td></tr>" for a, b in final_rules(final)]
    save_section("00_overview", out + ["</tbody></table></section>"])


def main():
    from alpha import live_page
    refresh()
    live_page.refresh()


if __name__ == "__main__":
    main()
