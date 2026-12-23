"""
Prompt 2: check the backtester on fake prices before any real result goes through it.

Run from Backend/engine/src:  python -m alpha.engine_check
Writes Alpha/results/engine_check.json and the 02_engine dashboard section.
The pass ranges are fixed here, before any run. If a check fails, fix the backtester, not the range.
"""

import json
import runpy

import numpy as np
import pandas as pd

from alpha import backtest, charts, prices
from alpha import settings as cfg
from alpha.signals import trend_switch

DAYS = 1500
FAKE = "FAKE"
PLANTED_RANGE = (0.6, 1.2)      # % per trade: the planted 1% minus 0.1% of costs, give or take noise
NOISE_RANGE = (-0.4, 0.2)


def fake_bars(seed: int, planted: bool) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    open_moves = rng.normal(0, 0.005, DAYS)
    close_moves = rng.normal(0, 0.008, DAYS)
    flags = rng.random(DAYS) < 0.10
    close = 100 * np.cumprod((1 + open_moves) * (1 + close_moves))
    open_ = np.concatenate([[100.0], close[:-1]]) * (1 + open_moves)
    b = pd.DataFrame({"open": open_, "high": np.maximum(open_, close) * 1.002,
                      "low": np.minimum(open_, close) * 0.998, "close": close})
    if planted:
        lift = np.ones(DAYS)
        lift[2:] = 1.01 ** np.cumsum(flags)[:-2]      # a flag on day t lifts every price from day t+2
        b = b.mul(lift, axis=0)
    b["flag"] = flags
    b.index = pd.bdate_range("2020-01-01", periods=DAYS)
    return b


def flag_trades(data: dict) -> pd.DataFrame:
    """Buy at the open after every flagged close, sell at the open after that."""
    b = data[FAKE]
    return pd.DataFrame({"hold": np.where(b["flag"], FAKE, cfg.CASH), "trade": b.index}, index=b.index)


def cheating(data: dict) -> pd.DataFrame:
    """Buys when TOMORROW's close is higher than today's, which nobody can know."""
    close = data[FAKE]["close"]
    return pd.DataFrame({"hold": np.where(close.shift(-1) > close, FAKE, cfg.CASH)}, index=close.index)


def try_guard(signal, data, params) -> str:
    try:
        backtest.guard(signal, data, params)
        return ""
    except backtest.LookAheadError as e:
        return str(e)


def fake_run(bars, s):
    data = {FAKE: bars}
    backtest.guard(flag_trades, data, {})
    return backtest.simulate(flag_trades(data), data, bars.index[0], bars.index[-1],
                             cost=s.cost, start_money=s.start_money)


def run_checks(s=None, market_bars=None):
    """(results for engine_check.json, {name: Result})."""
    s = s or cfg.load()
    planted_bars = fake_bars(7, planted=True)
    runs = {"planted": fake_run(planted_bars, s), "noise": fake_run(fake_bars(8, planted=False), s)}
    checks = []
    for key, name, (lo, hi) in (("planted", "Planted edge", PLANTED_RANGE), ("noise", "Pure noise", NOISE_RANGE)):
        r = runs[key].report
        avg = r["average_trade"] * 100
        checks.append({"check": name, "pass_range_percent": [lo, hi], "average_trade_percent": round(avg, 4),
                       "trades": r["trades"], "passed": bool(lo <= avg <= hi)})
    stopped = try_guard(cheating, {FAKE: planted_bars}, {})
    checks.append({"check": "Cheating signal", "pass_range": 'stopped with "signal uses future data"',
                   "result": stopped or "not stopped", "passed": "signal uses future data" in stopped})
    params = {"engine": s.market, "safe": cfg.CASH}
    real = try_guard(trend_switch, market_bars or prices.bars([s.market]), params)
    checks.append({"check": "Real trend switch", "pass_range": "gets through the guard",
                   "result": real or f"got through on {s.market}", "passed": not real})
    return {"passed": all(c["passed"] for c in checks), "engine": backtest.engine_version(), "checks": checks}, runs


def pill(ok, yes="pass", no="fail"):
    return f'<span class="pill {"ok" if ok else "bad"}">{"&#10003; " + yes if ok else "&#10007; " + no}</span>'


def write_section(result, runs):
    planted, noise, cheat, real = result["checks"]
    out = ['<div class="pair">']
    for c, key, title, sub in (
            (planted, "planted", "Can the backtester find a real edge?", "Fake prices with 1% hidden after every flag. The tester should find about 0.9%."),
            (noise, "noise", "Does it stay quiet when there is nothing?", "Random fake prices. The tester should find about nothing, minus costs.")):
        lo, hi = c["pass_range_percent"]
        out.append(f'<section class="panel"><h2>{title} {pill(c["passed"])}</h2><p class="sub">{sub}</p>'
                   + charts.line_chart({"Account": runs[key].equity}, {"Account": "#3987e5"})
                   + f'<p class="sub small">Average of {c["trades"]} trades, against the range it has to land in</p>'
                   + charts.range_bar(c["average_trade_percent"], lo, hi) + "</section>")
    out.append("</div>")
    out.append('<section class="panel"><h2>Does it catch a signal that peeks at tomorrow?</h2>'
               '<p class="sub">Each signal is worked out again on 30 random days, without the days after them.</p>'
               '<table class="settings"><tbody>'
               f'<tr><td>Cheating signal</td><td>{pill(cheat["passed"], "stopped", "not stopped")}</td><td>{cheat["result"]}</td></tr>'
               f'<tr><td>Real trend switch</td><td>{pill(real["passed"], "got through", "stopped")}</td><td>{real["result"]}</td></tr>'
               "</tbody></table></section>")
    (cfg.HOME / "dashboard" / "sections" / "02_engine.html").write_text("\n".join(out), encoding="utf-8", newline="\n")


def main():
    result, runs = run_checks()
    backtest.CHECK_FILE.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    write_section(result, runs)
    runpy.run_path(str(cfg.HOME / "dashboard" / "build.py"), run_name="__main__")
    planted, noise, cheat, real = result["checks"]
    word = lambda c: "pass" if c["passed"] else "fail"
    print(f"FINGERPRINT P2: planted edge={planted['average_trade_percent']:.1f}% {word(planted)}, "
          f"noise={noise['average_trade_percent']:.1f}% {word(noise)}, "
          f"cheating signal={'stopped' if cheat['passed'] else 'not stopped'}, real signal={word(real)}")
    if not result["passed"]:
        raise SystemExit("A check failed: fix the backtester and run this again.")


if __name__ == "__main__":
    main()
