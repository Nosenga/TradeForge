"""
Prompt 7: score the sealed AI calls on the core.

Run from Backend/engine/src:  python -m alpha.ai_study
Refuses to run before alpha/ai_calls.py has sealed both passes. It never changes system.yaml.
Writes Alpha/results/ai_layer.json, Alpha/reports/ai_layer.md and the 07_ai dashboard section.
"""

import html
import json
import runpy

from alpha import account, ai_calls, charts, prices, system
from alpha import settings as cfg
from alpha.overview import numbers, pct, save_section

LINES = {"Core alone": "#9c9c9c", "With the dated calls": "#c98500", "With the hidden calls": "#3987e5"}
WARNING = ("This is a replay, not a clean test. The model may remember what happened after these dates, and even with the dates "
           "hidden, a statement's wording can give away when it was written.")
CLASH = ("The core also has the fear jump filter now, and the prompt was written without it. When both want something on the same day, "
         "the filter comes first: it passed its tests, and the AI layer hasn't.")


def study():
    s, rules, calls = cfg.load(), {**system.load(), "sleeves": []}, ai_calls.sealed_calls()
    data = prices.bars(account.tickers(rules))
    windows = {"Whole replay": (s.train[0], s.locked[1]), "Training": s.train, "Locked test": s.locked}
    runs = {w: dict(zip(LINES, (account.run(rules, *dates, data=data, calls=c) for c in (None, calls["dated"], calls["hidden"]))))
            for w, dates in windows.items()}
    clash = {}
    for p, c in calls.items():
        plan = account.core_plan(rules, data, c, s.data_end).loc[s.train[0]:]
        clash[p] = int(((plan["call"] != "") & plan["filter"]).sum()) if rules.get("filter") else 0
    return s, rules, calls, runs, clash, data[rules["core"]["engine"]]["close"].loc[s.train[0]:]


def leave_one_out(s, rules, calls, whole) -> dict:
    """Return per drawdown over the whole replay without each call, for the calls that changed what the core earned."""
    data, out = prices.bars(account.tickers(rules)), {}
    for (p, c), base in zip(calls.items(), list(whole.values())[1:]):
        for day in c.index[c["action"] != "hold"]:
            without = c.copy()
            without.loc[day, ["action", "days"]] = ["hold", 0]
            run = account.run(rules, s.train[0], s.locked[1], data=data, calls=without)
            if abs(run.equity.iloc[-1] - base.equity.iloc[-1]) > 0.01:
                out.setdefault(p, {})[f"{day:%Y-%m-%d}"] = run.report["return_per_drawdown"]
    return out


def rests_on(calls, runs, without) -> list:
    whole = [r.report["return_per_drawdown"] for r in runs["Whole replay"].values()]
    out = [f"The core alone makes {whole[0]:.2f}. Calls that aren't listed changed nothing, because the core or the filter already held the same thing."]
    for p, total in zip(calls, whole[1:]):
        out.append(f"{p.capitalize()} calls, {total:.2f} with all of them: " + "; ".join(
            f"{v:.2f} without {d} ({says(calls[p].loc[d])})" for d, v in without.get(p, {}).items()) + ".")
    return out


def answer(runs) -> bool:
    whole = runs["Whole replay"]
    return whole["With the hidden calls"].report["return_per_drawdown"] > whole["Core alone"].report["return_per_drawdown"]


def says(c) -> str:
    name = "cash" if c["action"] == cfg.CASH else c["action"]
    return name if name == "hold" else f"{name}, {c['days']} days"


def tally(c) -> str:
    n = c["action"].replace(cfg.CASH, "cash").value_counts()
    return ", ".join(f"{k} {v}" for k, v in n.items())


def write_report(calls, runs, clash, agreed, on, rests):
    md = [f"# {ai_calls.MODEL}", "", WARNING, "", f"The answer: {'turn it on' if on else 'leave it off'}. The rule was set before scoring: on only if "
          "the core with the hidden calls beats the core alone on return per drawdown over the whole replay.", "", "## Results", ""]
    for w, group in runs.items():
        md += [f"### {w}", ""] + [f"- {n}: {pct(r.report['return_per_year'])} a year, worst drop {pct(-r.report['max_drawdown'], False)}, "
                                  f"return per drawdown {r.report['return_per_drawdown']:.2f}" for n, r in group.items()] + [""]
    md += [f"The two passes picked the same action {agreed:.0%} of the time. Dated: {tally(calls['dated'])}. Hidden: {tally(calls['hidden'])}. "
           f"Failed calls: {int(calls['dated']['failed'].sum())} dated, {int(calls['hidden']['failed'].sum())} hidden.", "",
           "## What the result rests on", "", *(f"- {x}" for x in rests), "",
           "## The AI and the fear jump filter", "", CLASH + f" That happened on {clash['dated']} days in the dated pass and {clash['hidden']} in the hidden pass.",
           "", "## Every call", ""]
    for day in calls["dated"].index:
        a, b = calls["dated"].loc[day], calls["hidden"].loc[day]
        md += [f"### {day:%Y-%m-%d}", "", f"- Dated: {says(a)}. {a['reason']}", f"- Hidden: {says(b)}. {b['reason']}", ""]
    (cfg.HOME / "reports" / "ai_layer.md").write_text("\n".join(md), encoding="utf-8", newline="\n")


def write_section(s, rules, calls, runs, engine, agreed, on, rests):
    core, hidden = rules["core"], calls["hidden"]
    colors = {"hold": "#f8fafc", core["engine"]: "#3987e5", core["safe"]: "#c98500", cfg.CASH: "#00a888"}
    marks = [(d, colors[c["action"]], f"{d:%d %b %Y}: {says(c)}") for d, c in hidden.iterrows()]
    pill = f'<span class="pill {"ok" if on else "bad"}">{"turn on" if on else "leave off"}</span>'
    shade = (runs["Locked test"]["Core alone"].equity.index[0], "locked test")
    out = [f'<section class="panel"><h2>Can an AI reading Fed statements help the core? {pill}</h2><p class="sub">{WARNING}</p>',
           f'<p class="sub small">{core["engine"]}, with each statement colored by its hidden call</p>',
           charts.line_chart({core["engine"]: engine}, {core["engine"]: "#64748b"}, unit="", marks=marks, height=240),
           charts.legend({("cash" if k == cfg.CASH else k): v for k, v in colors.items()}),
           '<p class="sub small">The core, $100,000 from January 2022</p>',
           charts.line_chart({n: r.equity for n, r in runs["Whole replay"].items()}, LINES, shade=shade),
           '<div class="scroll"><table><thead><tr><th>Window</th><th></th><th>Return per year</th><th>Max drawdown</th><th>Return per drawdown</th></tr></thead><tbody>']
    out += [f"<tr><td>{w}</td><td>{n}</td>{numbers(r.report)}</tr>" for w, group in runs.items() for n, r in group.items()]
    out += [f'</tbody></table></div><p class="sub small">Return per drawdown when one call is taken out. {" ".join(rests)}</p></section><section class="panel"><h2>Every call and its reason</h2><p class="sub">The passes picked the same action {agreed:.0%} of the time.</p>'
            '<div class="scroll"><table class="settings calls"><thead><tr><th>Statement</th><th>Dated call</th><th>Reason</th><th>Hidden call</th><th>Reason</th></tr></thead><tbody>']
    for d in hidden.index:
        cells = "".join(f"<td>{html.escape(says(c))}</td><td>{html.escape(c['reason'])}</td>" for c in (calls["dated"].loc[d], hidden.loc[d]))
        out.append(f"<tr><td>{d:%d %b %Y}</td>{cells}</tr>")
    save_section("07_ai", out + ["</tbody></table></div></section>"])


def main():
    s, rules, calls, runs, clash, engine = study()
    agreed, on = float((calls["dated"]["action"] == calls["hidden"]["action"]).mean()), answer(runs)
    without = leave_one_out(s, rules, calls, runs["Whole replay"])
    rests = rests_on(calls, runs, without)
    out = {"model": ai_calls.MODEL, "agreed": agreed, "answer": "turn on" if on else "leave off", "filter_came_first_days": clash, "without_one_call": without,
           "results": {w: {n: r.report for n, r in group.items()} for w, group in runs.items()}}
    (cfg.HOME / "results" / "ai_layer.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_report(calls, runs, clash, agreed, on, rests)
    write_section(s, rules, calls, runs, engine, agreed, on, rests)
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    dd = [f"{r.report['return_per_drawdown']:.2f}" for r in runs["Whole replay"].values()]
    print(f"FINGERPRINT P7: statements={len(calls['hidden'])}, model={ai_calls.MODEL}, calls dated={len(calls['dated'])}, calls hidden={len(calls['hidden'])}, "
          f"agreed={agreed:.0%}, core return/dd={dd[0]}, dated return/dd={dd[1]}, hidden return/dd={dd[2]}, answer={'turn on' if on else 'leave off'}")


if __name__ == "__main__":
    main()
