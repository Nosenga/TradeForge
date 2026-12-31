"""ALPHA prompt 2: the backtester against trades worked out by hand, and its safety locks."""

import numpy as np
import pandas as pd
import pytest

from alpha import backtest, engine_check
from alpha.settings import CASH
from alpha.signals import trend_switch

DAYS = pd.to_datetime(["2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09"])


def bars(opens, closes, lows=None, days=DAYS):
    lows = lows or [min(o, c) for o, c in zip(opens, closes)]
    return pd.DataFrame({"open": opens, "high": [max(o, c) for o, c in zip(opens, closes)],
                         "low": lows, "close": closes}, index=days, dtype=float)


def plan(hold, **more):
    return pd.DataFrame({"hold": hold, **more}, index=DAYS)


def sim(p, data, **kw):
    kw = {"cost": 0.0, "start_money": 1000.0, **kw}
    return backtest.simulate(p, data, DAYS[0], DAYS[-1], **kw)


def test_fills_at_next_open_and_pays_both_costs():
    a = bars([100, 100, 110, 120, 130], [100, 105, 115, 125, 135])
    r = sim(plan(["A", "A", CASH, CASH, CASH]), {"A": a}, cost=0.01)
    t = r.trades.iloc[0]
    assert (t["entry"], t["exit"]) == (100, 120)          # next open after each signal
    assert t["entry_date"] == DAYS[1] and t["exit_date"] == DAYS[3] and t["days"] == 2
    want = 1.2 * 0.99 / 1.01
    assert t["ret"] == pytest.approx(want - 1)
    assert r.equity.iloc[-1] == pytest.approx(1000 * want)
    assert r.equity.iloc[1] == pytest.approx(1000 / 101 * 105)   # marked at the close
    assert r.report["time_in_market"] == pytest.approx(2 / 5)


def test_overnight_charge_counts_every_calendar_night():
    a = bars([100] * 5, [100] * 5)
    r = sim(plan(["A", "A", "A", CASH, CASH]), {"A": a}, swaps={"A": -0.365})
    # nights: Thu, then Fri to Mon is 3, then Mon. 0.1% each
    assert r.trades.iloc[0]["ret"] == pytest.approx(0.999 * 0.997 * 0.999 - 1)


def test_stop_fills_at_stop_or_worse_open_and_waits_for_a_new_trade():
    a = bars([100, 100, 100, 95, 95], [100, 100, 95, 95, 95], lows=[100, 100, 91, 95, 95])
    r = sim(plan(["A"] * 5), {"A": a}, stop=0.08)
    assert len(r.trades) == 1 and r.trades.iloc[0]["exit"] == pytest.approx(92)
    assert r.equity.iloc[-1] == pytest.approx(920)
    gap = bars([100, 100, 80, 95, 95], [100, 100, 95, 95, 95], lows=[100, 100, 79, 95, 95])
    assert sim(plan(["A"] * 5), {"A": gap}, stop=0.08).trades.iloc[0]["exit"] == 80


def test_switch_and_new_trade_id_sell_and_buy_at_the_same_open():
    a, b = bars([100, 100, 110, 1, 1], [100, 100, 110, 1, 1]), bars([50, 50, 50, 50, 60], [50, 50, 50, 50, 60])
    r = sim(plan(["A", "B", "B", "B", "B"]), {"A": a, "B": b})
    assert r.equity.iloc[-1] == pytest.approx(1000 * 1.1 * 1.2)
    assert r.trades["reason"].tolist() == ["signal", "still open"]
    same = sim(plan(["A", "A", CASH, CASH, CASH], trade=[1, 2, 3, 4, 5]), {"A": a}, cost=0.001)
    assert len(same.trades) == 2


def test_window_starts_flat_on_the_signal_from_the_close_before():
    a = bars([100, 100, 110, 120, 130], [100, 105, 115, 125, 135])
    r = backtest.simulate(plan(["A"] * 5), {"A": a}, DAYS[2], DAYS[3], cost=0.0, start_money=1000)
    assert r.trades.iloc[0]["entry"] == 110 and len(r.equity) == 2
    assert r.equity.iloc[-1] == pytest.approx(1000 * 125 / 110)


def test_holiday_uses_the_last_close():
    a = bars([100, 100, 110, 120, 130], [100, 105, 115, 125, 135]).drop(DAYS[2])
    r = sim(plan(["A"] * 5), {"A": a})
    assert r.equity.iloc[2] == pytest.approx(1000 / 100 * 105)


def test_report_numbers():
    eq = pd.Series([110.0, 88.0, 120.0], index=DAYS[:3])
    t = pd.DataFrame({"profit": [30.0, -10.0], "ret": [0.3, -0.1], "days": [2, 4]})
    r = backtest.report(eq, t, 100.0, 252, 1.0)
    assert r["max_drawdown"] == pytest.approx(-0.2) and r["profit_factor"] == pytest.approx(3)
    assert r["return_per_year"] == pytest.approx(1.2 ** 84 - 1)
    assert r["return_per_drawdown"] == pytest.approx(r["return_per_year"] / 0.2)
    assert r["win_rate"] == 0.5 and r["average_days_held"] == 3


def test_missing_overnight_rate_is_refused():
    with pytest.raises(ValueError, match="overnight rate"):
        sim(plan(["A"] * 5), {"A": bars([1] * 5, [1] * 5)}, swaps={"A": None})


def test_all_engine_checks_pass_without_the_price_file():
    market = {"USA30": engine_check.fake_bars(3, planted=False)}
    result, _ = engine_check.run_checks(market_bars=market)
    assert result["passed"], result["checks"]


def test_planted_edge_is_really_in_the_prices():
    """The average trade worked out straight from the prices, without the backtester."""
    b = engine_check.fake_bars(7, planted=True)
    f = np.flatnonzero(b["flag"].to_numpy()[:-2])
    o = b["open"].to_numpy()
    want = np.mean(o[f + 2] * 0.9995 / (o[f + 1] * 1.0005) - 1)
    done = backtest.simulate(engine_check.flag_trades({"FAKE": b}), {"FAKE": b}, b.index[0], b.index[-1], cost=0.0005).trades
    assert done[done["reason"] == "signal"]["ret"].mean() == pytest.approx(want)


def test_guard_runs_once_per_version_and_blocks_cheats(tmp_path, monkeypatch):
    monkeypatch.setattr(backtest, "GUARD_FILE", tmp_path / "g.json")
    data = {"FAKE": engine_check.fake_bars(5, planted=False)}
    params = {"engine": "FAKE", "safe": CASH}
    calls = []
    real = backtest.guard
    monkeypatch.setattr(backtest, "guard", lambda *a: (calls.append(1), real(*a)))
    backtest.guard_once(trend_switch, data, params)
    backtest.guard_once(trend_switch, data, params)
    assert len(calls) == 1
    backtest.guard_once(trend_switch, data, {**params, "line": 100})
    assert len(calls) == 2
    with pytest.raises(backtest.LookAheadError, match="signal uses future data"):
        backtest.guard_once(engine_check.cheating, data, {})


def test_real_prices_are_refused_until_the_checks_pass(tmp_path, monkeypatch):
    f = tmp_path / "c.json"
    monkeypatch.setattr(backtest, "CHECK_FILE", f)
    with pytest.raises(RuntimeError, match="engine_check"):
        backtest.run(trend_switch, {}, "2022-01-03", "2024-12-31")
    f.write_text('{"passed": true, "engine": "old version"}')
    with pytest.raises(RuntimeError, match="engine_check"):
        backtest.require_checked()
