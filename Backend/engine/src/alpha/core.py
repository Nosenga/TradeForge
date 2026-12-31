"""
Prompt 3: find the core, one simple rule that holds most of the money.

Run from Backend/engine/src:  python -m alpha.core
Steps 1 to 4 only load prices up to the end of the training window. The locked test is
opened only if they pass. Writes Alpha/results/core.json, the 03_core dashboard section
and, if everything passes, the core in Alpha/config/system.yaml.
"""

import json
import runpy

import pandas as pd

from alpha import backtest, charts, labels, prices, system
from alpha import settings as cfg
from alpha.signals import trend_switch

MAIN = "200-day line"
VERSIONS = {
    MAIN: {},
    "100-day line": {"line": 100},
    "150-day line": {"line": 150},
    "250-day line": {"line": 250},
    "200-day exponential": {"average": "exponential"},
    "50-day crossing 200-day": {"fast": 50},
}


def always(data, ticker):
    """Buy and hold, for comparison."""
    return pd.DataFrame({"hold": ticker}, index=data[ticker].index)


def bars_until(end, tickers) -> dict:
    return {t: b.loc[:end] for t, b in prices.bars(tickers).items()}


def pick_engine(s) -> tuple:
    f = cfg.HOME / "results" / "asset_profiles.csv"
    if not f.exists():
        raise SystemExit("Asset study missing: run Prompt 1 first (python -m alpha.asset_study)")
    gaps = pd.read_csv(f, index_col=0)["trend_gap"].reindex(s.engines)
    if gaps.isna().any():
        raise SystemExit(f"No trend gap for {' '.join(gaps[gaps.isna()].index)}: run python -m alpha.asset_study")
    return gaps.idxmax(), {t: float(v) for t, v in gaps.items()}


def pick_safe(engine, s, inst, data) -> tuple:
    """Best return on the engine's downtrend days after the overnight charge, or cash."""
    start, end = s.train
    close = data[engine]["close"]
    down = (labels.trend_days(close) == "down").loc[start:end]
    ret = close.pct_change().loc[start:end]
    rows = {}
    for t in s.safe:
        if t == cfg.CASH:
            rows[t] = {"return": 0.0, "before_swap": 0.0, "correlation": 0.0, "allowed": True}
            continue
        r = labels.on_market_days(data[t]["close"], close).pct_change(fill_method=None).loc[start:end]
        gross = labels.annualized(r[down].dropna(), labels.MARKET_BARS)
        corr = float(r.corr(ret))
        rows[t] = {"return": gross + inst[t]["swap_per_year"], "before_swap": gross,
                   "correlation": corr, "allowed": corr < 0.5}
    best = max((t for t in rows if rows[t]["allowed"]), key=lambda t: rows[t]["return"])
    return (best if rows[best]["return"] > 0 else cfg.CASH), rows


def held(plan, start, end) -> pd.Series:
    """What the account is in each day of a window: the signal from the close before."""
    return plan["hold"].shift(1).loc[start:end]


def switches(h: pd.Series) -> list:
    change = h[h != h.shift()].iloc[1:]
    before = h.shift()[change.index]
    return [{"date": f"{d:%Y-%m-%d}", "from": before[d], "to": t} for d, t in change.items()]


def window(name, data, params, s, dates) -> dict:
    """Every number for one window: normal, double cost, without swap, and just holding the engine."""
    run = lambda **kw: backtest.run(trend_switch, data, *dates, params, **kw)
    base = run()
    h = held(trend_switch(data, **params), *dates)
    moves = switches(h)
    alone = backtest.run(always, {params["engine"]: data[params["engine"]]}, *dates, {"ticker": params["engine"]})
    return {"name": name, "result": base, "held": h, "alone": alone, "json": {
        "dates": list(dates), **base.report,
        "switches": len(moves), "switches_per_year": len(moves) * labels.MARKET_BARS / len(h),
        "time_in": {t: float((h == t).mean()) for t in h.unique()},
        "switch_dates": moves,
        "double_cost": run(cost=2 * s.cost).report,
        "without_overnight_charge": run(swaps={}).report,
        "just_holding_the_engine": alone.report}}


def find(s=None, inst=None) -> tuple:
    s, inst = s or cfg.load(), inst or cfg.instruments()
    engine, gaps = pick_engine(s)
    data = bars_until(s.train[1], [engine, *s.safe])
    safe, safes = pick_safe(engine, s, inst, data)
    params = {"engine": engine, "safe": safe}
    used = [t for t in dict.fromkeys((engine, safe)) if t != cfg.CASH]
    data = {t: data[t] for t in used}
    versions = {n: backtest.run(trend_switch, data, *s.train, {**params, **v}).report for n, v in VERSIONS.items()}
    neighbors_ok = all(r["total_return"] > 0 for r in versions.values())
    windows = [window("Training", data, params, s, s.train)]
    if neighbors_ok:
        windows.append(window("Locked test", bars_until(s.locked[1], used), params, s, s.locked))
    locked_ok = neighbors_ok and windows[1]["json"]["total_return"] > 0
    out = {"engine": engine, "safe": safe, "line_days": labels.LINE, "trend_gaps": gaps, "safe_candidates": safes,
           "neighbors": versions, "neighbors_pass": neighbors_ok, "training": windows[0]["json"],
           "locked_test": windows[1]["json"] if neighbors_ok else "not opened",
           "locked_pass": locked_ok, "passed": locked_ok}
    return out, windows


def chained(parts) -> pd.Series:
    """Windows as one curve: each one carries on from where the last one ended."""
    out, scale = [], 1.0
    for r in parts:
        out.append(r.equity * scale)
        scale = out[-1].iloc[-1] / cfg.load().start_money
    return pd.concat(out)


def write_section(out, windows):
    engine, safe = out["engine"], out["safe"]
    colors = {engine: "#3987e5", safe: "#c98500"}
    pill = lambda ok: f'<span class="pill {"ok" if ok else "bad"}">{"&#10003; pass" if ok else "&#10007; fail"}</span>'
    pc = lambda v: f"{v:+.1%}"
    html = ['<div class="pair"><section class="panel"><h2>Which index gains most from a trend rule?</h2>'
            f'<p class="sub">Yearly return on uptrend days minus downtrend days. {engine} is picked.</p>',
            charts.bars([(t, v, "") for t, v in out["trend_gaps"].items()], engine), "</section>",
            f'<section class="panel"><h2>Where to wait when {engine} is falling</h2>'
            f'<p class="sub">Yearly return on {engine}\'s downtrend days, after the overnight charge. {safe} is picked.</p>',
            charts.bars([(t, r["return"], "earns nothing" if t == cfg.CASH else f'correlation {r["correlation"]:.2f}')
                         for t, r in out["safe_candidates"].items()], safe), "</section></div>",
            f'<section class="panel"><h2>Does it still work with other lines? {pill(out["neighbors_pass"])}</h2>'
            '<p class="sub">Return per year in training, after all costs. Every version has to make money.</p>',
            charts.bars([(n, r["return_per_year"], f'worst drop {r["max_drawdown"]:.1%}')
                         for n, r in out["neighbors"].items()], MAIN), "</section>"]
    core, alone = chained([w["result"] for w in windows]), chained([w["alone"] for w in windows])
    peak = lambda e: (e / e.cummax().clip(lower=cfg.load().start_money) - 1) * 100
    names = {"Core": "#3987e5", f"Just holding {engine}": "#9c9c9c"}
    shade = (windows[1]["result"].equity.index[0], "locked test") if len(windows) > 1 else None
    pair = lambda f: dict(zip(names, (f(core), f(alone))))
    html += [f'<section class="panel"><h2>The core: {engine} above its 200-day line, otherwise {safe} {pill(out["passed"])}</h2>'
             '<p class="sub">$100,000 from January 2022, after trading costs and HFM\'s overnight charge.</p>',
             charts.line_chart(pair(lambda e: e), names, shade=shade),
             '<p class="sub small">Fall from the last peak</p>',
             charts.line_chart(pair(peak), names, unit="%", shade=shade, height=170),
             '<p class="sub small">What it held each day</p>',
             charts.strip(pd.concat([w["held"] for w in windows]), colors), "</section>",
             '<section class="panel"><h2>What costs do to it</h2>'
             '<p class="sub">Return per year, with the worst drop in brackets.</p>'
             '<div class="scroll"><table><thead><tr><th>Window</th><th></th><th>Normal costs</th><th>Double trading cost</th>'
             f"<th>Without the overnight charge</th><th>Just holding {engine}</th><th>Switches a year</th></tr></thead><tbody>"]
    for w in windows:
        j = w["json"]
        cell = lambda r: f'<td>{pc(r["return_per_year"])} <i>({r["max_drawdown"]:.1%})</i></td>'
        html.append(f'<tr><td>{w["name"]}</td><td></td>{cell(j)}{cell(j["double_cost"])}{cell(j["without_overnight_charge"])}'
                    f'{cell(j["just_holding_the_engine"])}<td>{j["switches_per_year"]:.1f}</td></tr>')
    html.append("</tbody></table></div></section>")
    (cfg.HOME / "dashboard" / "sections" / "03_core.html").write_text("\n".join(html), encoding="utf-8", newline="\n")


def main():
    out, windows = find()
    (cfg.HOME / "results" / "core.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_section(out, windows)
    if out["passed"]:
        system.update(core={"engine": out["engine"], "safe": out["safe"], "line_days": out["line_days"]})
    else:
        print("FAILED at step", "5 (locked test)" if out["neighbors_pass"] else "4 (neighbors)", "- nothing saved to system.yaml")
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    a, b = out["training"], out["locked_test"]
    test = f"{b['return_per_year']:.1%}, test max DD={-b['max_drawdown']:.1%}" if out["neighbors_pass"] else "not run, test max DD=not run"
    word = lambda ok: "pass" if ok else "fail"
    print(f"FINGERPRINT P3: engine={out['engine']}, safe={out['safe']}, train return/yr={a['return_per_year']:.1%}, "
          f"train max DD={-a['max_drawdown']:.1%}, test return/yr={test}, train switches={a['switches']}, "
          f"neighbors={word(out['neighbors_pass'])}, locked test={word(out['locked_pass'])}")


if __name__ == "__main__":
    main()
