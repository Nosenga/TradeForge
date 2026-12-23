"""
Prompt 5: put the core and the sleeves together and finish the rules file.

Run from Backend/engine/src:  python -m alpha.account_study
Sleeves and the size rule are chosen on the training window; prices after it are only loaded
once the rules are final. Writes Alpha/config/system.yaml, Alpha/results/account.json,
Alpha/results/final_rules.md, Alpha/reports/account.md and the 05_account and 00_overview sections.
"""

import html
import json
import runpy

import pandas as pd

from alpha import account, backtest, charts, gates, prices, system
from alpha import settings as cfg
from alpha.core import always, chained
from alpha.sleeves import rules

MOST_SLEEVES, MOST_CORRELATION = 3, 0.6
COLORS = ["#3987e5", "#c98500", "#00a888", "#9887ef", "#e76624"]


def passed_sleeves() -> list:
    f = cfg.HOME / "results" / "sleeves.csv"
    if not f.exists():
        raise SystemExit("Sleeves missing: run Prompt 4 first (python -m alpha.sleeves)")
    t = pd.read_csv(f)
    return [system.sleeve(r.ticker, r.family, gates.FAMILIES[r.family].settings)
            for r in t[t["stopped_at"] == gates.PASSED].itertuples()]


def score(result) -> float:
    return result.report["return_per_drawdown"] or 0.0


def alone(line, data, window) -> pd.Series:
    """Daily returns of one sleeve on its own money."""
    signal, params = system.signal_of(line)
    r = backtest.run(signal, {line["ticker"]: data[line["ticker"]]}, *window, params, stop=line["stop"])
    return r.equity.pct_change()


def pick(base, candidates, test, returns) -> tuple:
    """Add the sleeve that improves return per drawdown the most, until none does."""
    picked, best = [], score(test({**base, "sleeves": []}))
    steps = [{"added": "Core alone", "return_per_drawdown": best, "kept": True}]
    left = list(candidates)
    while left and len(picked) < MOST_SLEEVES:
        left = [c for c in left if c["ticker"] not in [p["ticker"] for p in picked]
                and all(returns[c["name"]].corr(returns[p["name"]]) <= MOST_CORRELATION for p in picked)]
        tries = sorted(((score(test({**base, "sleeves": [*picked, c]})), i) for i, c in enumerate(left)), reverse=True)
        for value, i in tries[:1]:
            steps.append({"added": left[i]["name"], "return_per_drawdown": value, "kept": value > best})
        if not tries or tries[0][0] <= best:
            break
        best = tries[0][0]
        picked.append(left.pop(tries[0][1]))
    return picked, steps


def core_rule(core) -> str:
    return (f"Hold {core['engine']} while it closes above its {core['line_days']}-day line, otherwise hold {core['safe']}. "
            "Trade at the next open.")


def final_rules(sys) -> list:
    """(title, text) for every rule in the file."""
    out = [("Core", core_rule(sys["core"]) + " It is kept at 100% of the account: it is set back at the next open after it "
            "drifts more than 5 points, and at every switch.")]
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


def study(s=None):
    s = s or cfg.load()
    core, candidates = system.load().get("core"), passed_sleeves()
    if not core:
        raise SystemExit("Core missing: run Prompt 3 first (python -m alpha.core)")
    base = {"core": core, "funding": "on_top", "slot": 0.20, "margin_rate": 0.0, "size_rule": False, "ai_layer": False,
            "cash": cfg.CASH, "cost_per_fill": s.cost}
    names = [core["engine"], core["safe"], *(c["ticker"] for c in candidates)]
    data = {t: b.loc[:s.train[1]] for t, b in prices.bars(names).items()}
    test = lambda sys: account.run(sys, *s.train, data=data)
    returns = {c["name"]: alone(c, data, s.train) for c in candidates}
    picked, steps = pick(base, candidates, test, returns)
    final = {**base, "sleeves": picked}
    plain, halved = test(final), test({**final, "size_rule": True})
    final["size_rule"] = bool(picked) and score(halved) > score(plain)
    core_only = {**base, "sleeves": []}
    table = pd.DataFrame({"Core": test(core_only).equity.pct_change(), **{p["name"]: returns[p["name"]] for p in picked}}).corr()

    # the rules are final: now the later prices
    full = prices.bars([*names, s.market])
    windows = {"Training": s.train, "Locked test": s.locked}
    runs = {way: {w: account.run({**final, "funding": way}, *dates, data=full) for w, dates in windows.items()}
            for way in ("on_top", "inside")}
    runs["core"] = {w: account.run(core_only, *dates, data=full) for w, dates in windows.items()}
    whole = (s.train[0], s.data_end)
    runs["whole"] = {"account": account.run(final, *whole, data=full),
                     "market": backtest.run(always, {s.market: full[s.market]}, *whole, {"ticker": s.market})}
    return final, steps, {"off": plain.report, "on": halved.report}, table, runs


def pct(v, sign=True):
    return f"{v:{'+' if sign else ''}.1%}"


def numbers(r) -> str:
    return (f"<td>{pct(r['return_per_year'])}</td><td>{pct(r['max_drawdown'], False)}</td>"
            f"<td>{r['return_per_drawdown']:.2f}</td>")


def drawdown(equity):
    return (equity / equity.cummax().clip(lower=cfg.load().start_money) - 1) * 100


def write_account_section(final, steps, size, table, runs):
    on, core = list(runs["on_top"].values()), list(runs["core"].values())
    shade = (on[1].equity.index[0], "locked test")
    quiet = (shade[0], "")               # the label only fits on the tall charts
    names = {"Full account": COLORS[0], "Core alone": "#9c9c9c"}
    equity = dict(zip(names, (chained(on), chained(core))))
    held = pd.concat([r.held for r in on]).fillna(0.0) * 100
    held = held[sorted(held, key=lambda c: not c.startswith("Core"))]
    out = ['<section class="panel"><h2>Which sleeves make the account better?</h2>'
           '<p class="sub">Return per drawdown in training after adding each sleeve. A sleeve stays only if the number goes up.</p>',
           charts.bars([(("+ " if k else "") + x["added"], x["return_per_drawdown"], "" if not k else "kept" if x["kept"] else "not kept")
                        for k, x in enumerate(steps)], show="{:.3f}".format),
           f'<p class="note">Half size on wild days: {size["on"]["return_per_drawdown"]:.3f} against '
           f'{size["off"]["return_per_drawdown"]:.3f} without it, so the size rule is {"on" if final["size_rule"] else "off"}.</p></section>',
           '<section class="panel"><h2>Do the sleeves help the core?</h2><p class="sub">$100,000 from January 2022, after all costs.</p>',
           charts.line_chart(equity, names, shade=shade), '<p class="sub small">Fall from the last peak</p>',
           charts.line_chart({n: drawdown(e) for n, e in equity.items()}, names, unit="%", shade=quiet, height=170),
           '<p class="sub small">Borrowed each day, as a share of the account</p>',
           charts.line_chart({"Borrowed": pd.concat([r.borrowed for r in on]) * 100}, {"Borrowed": COLORS[0]}, unit="%",
                             shade=quiet, height=150), "</section>",
           '<section class="panel"><h2>What the account held</h2><p class="sub">Share of the account. Above 100% it is borrowing.</p>',
           charts.area_chart(held, dict(zip(held, COLORS)), shade=shade), "</section>",
           '<div class="pair"><section class="panel"><h2>The final account</h2><p class="sub">Return and worst drop, after all costs.</p>'
           '<div class="scroll"><table><thead><tr><th>Window</th><th>Funding</th><th>Return per year</th><th>Max drawdown</th>'
           "<th>Return per drawdown</th><th>Trades a year</th></tr></thead><tbody>"]
    for way, label in (("on_top", "on top"), ("inside", "inside"), ("core", "core alone")):
        for w, r in runs[way].items():
            out.append(f"<tr><td>{w}</td><td>{label}</td>{numbers(r.report)}<td>{r.report['trades_per_year']:.1f}</td></tr>")
    head = "".join(f"<th>{html.escape(c)}</th>" for c in table)
    body = "".join(f"<tr><td>{html.escape(n)}</td><td></td>" + "".join(f"<td>{v:.2f}</td>" for v in row) + "</tr>"
                   for n, row in zip(table.index, table.to_numpy()))
    out.append('</tbody></table></div></section><section class="panel"><h2>Do they move together?</h2>'
               '<p class="sub">Correlation of daily returns in training. 1 is always together, 0 is unrelated.</p>'
               f'<div class="scroll"><table><thead><tr><th></th><th></th>{head}</tr></thead><tbody>{body}</tbody></table></div></section></div>')
    save_section("05_account", out)


def write_overview(final, runs, s):
    rows = [("Core", "", *(r.report for r in runs["core"].values()))]
    for file, place in (("sleeves.csv", "sleeve"), ("ideas.csv", "sleeve idea")):
        f = cfg.HOME / "results" / file
        t = pd.read_csv(f) if f.exists() else pd.DataFrame({"stopped_at": []})
        used = [x["ticker"] + x["family"] for x in final["sleeves"]]
        for _, r in t[t["stopped_at"] == gates.PASSED].iterrows():
            part = [{k: r[f"{w}_{k}"] for k in ("return_per_year", "max_drawdown", "return_per_drawdown")} for w in ("train", "locked")]
            state = "in the account" if r["ticker"] + r["family"].upper() in used else "on the bench"
            rows.append((f"{r['ticker']} {r['family']}", f"{place}, {state}", *part))
    rows.append(("Full account", "core and sleeves", *(r.report for r in runs["on_top"].values())))
    whole = runs["whole"]
    names = {"Full account": COLORS[0], f"{s.market} bought and held": "#9c9c9c"}
    out = ['<section class="panel"><h2>The whole system so far</h2><p class="sub">Every backtest that passed, after all costs.</p>'
           '<div class="scroll"><table><thead><tr><th></th><th></th><th>2022 to 2024 per year</th><th>Max drawdown</th><th>Return per drawdown</th>'
           "<th>Locked test per year</th><th>Max drawdown</th><th>Return per drawdown</th></tr></thead><tbody>"]
    out += [f"<tr><td>{html.escape(n)}</td><td>{note}</td>{numbers(a)}{numbers(b)}</tr>" for n, note, a, b in rows]
    out += ["</tbody></table></div></section>",
            f'<section class="panel"><h2>The account against holding {s.market}</h2>'
            f'<p class="sub">One run from January 2022 to December 2026, starting with ${s.start_money:,.0f}. Both pay HFM\'s overnight charge.</p>',
            charts.line_chart({n: r.equity.reindex(whole["account"].equity.index).ffill()
                               for n, r in zip(names, whole.values())}, names, shade=(pd.Timestamp(s.locked[0]), "locked test")),
            '<div class="scroll"><table><thead><tr><th></th><th></th><th>Ending value</th><th>Return per year</th><th>Max drawdown</th></tr></thead><tbody>']
    out += [f"<tr><td>{n}</td><td></td><td>${r.equity.iloc[-1]:,.0f}</td><td>{pct(r.report['return_per_year'])}</td>"
            f"<td>{pct(r.report['max_drawdown'], False)}</td></tr>" for n, r in zip(names, whole.values())]
    out += ['</tbody></table></div></section><section class="panel"><h2>The final rules</h2><table class="settings"><tbody>']
    out += [f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td></tr>" for a, b in final_rules(final)]
    save_section("00_overview", out + ["</tbody></table></section>"])


def save_section(name, parts):
    (cfg.HOME / "dashboard" / "sections" / f"{name}.html").write_text("\n".join(parts), encoding="utf-8", newline="\n")


def write_files(final, steps, size, table, runs):
    say = lambda f, text: (cfg.HOME / f).write_text(text, encoding="utf-8", newline="\n")
    out = {"rules": final, "steps": steps, "size_rule_check": size, "correlation": table.to_dict(),
           **{way: {w: r.report for w, r in runs[way].items()} for way in runs}}
    say("results/account.json", json.dumps(out, indent=1) + "\n")
    text = [x for title, rule in final_rules(final) for x in (f"## {title}", "", rule, "")]
    say("results/final_rules.md", "\n".join(["# The final rules", "", *text]))
    line = lambda name, r: (f"- {name}: {pct(r.report['return_per_year'])} a year, worst drop {pct(-r.report['max_drawdown'], False)}, "
                            f"return per drawdown {r.report['return_per_drawdown']:.2f}, most borrowed {r.report['most_borrowed']:.0%}")
    md = ["# The account", "", "Sleeves that failed the locked test were already dropped in Prompt 4, so the locked test here is a "
          "check that the parts work together, not a fresh test.", "", "## Picking the sleeves on 2022 to 2024", ""]
    md += [f"- {x['added']}: return per drawdown {x['return_per_drawdown']:.3f}{'' if x['kept'] else ', not kept'}" for x in steps]
    md += [f"- Half size on wild days: {size['on']['return_per_drawdown']:.3f}, so the size rule is {'on' if final['size_rule'] else 'off'}", ""]
    for way, label in (("on_top", "Sleeves on top of the core"), ("inside", "Sleeves inside the core, no borrowing"), ("core", "Core alone")):
        md += [f"## {label}", "", *(line(w, r) for w, r in runs[way].items()), ""]
    say("reports/account.md", "\n".join(md))


def main():
    s = cfg.load()
    final, steps, size, table, runs = study(s)
    system.update(**{k: v for k, v in final.items() if k != "core"})
    write_files(final, steps, size, table, runs)
    write_account_section(final, steps, size, table, runs)
    write_overview(final, runs, s)
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    a, b = (r.report for r in runs["on_top"].values())
    most = max(a["most_borrowed"], b["most_borrowed"])
    print(f"FINGERPRINT P5: core={final['core']['engine']}/{final['core']['safe']}, "
          f"sleeves={'; '.join(x['name'] for x in final['sleeves']) or 'none'}, size rule={'on' if final['size_rule'] else 'off'}, "
          f"most borrowed={most:.1%}, train return/yr={a['return_per_year']:.1%}, train max DD={-a['max_drawdown']:.1%}, "
          f"test return/yr={b['return_per_year']:.1%}, test max DD={-b['max_drawdown']:.1%}")


if __name__ == "__main__":
    main()
