"""
Is a simple trend rule on BTC worth a place? One rule, written down before its first run here.

    python -m alpha.btc_trend             training only
    python -m alpha.btc_trend --locked    also the locked test, which runs once

Fixed before the first run:
- hold BTCUSD from the next open after a close above its 50-day average, and go to cash at the next open
  after a close at or below it. No other filter, and no stop, because the average is the exit;
- neighbors: 40 and 60 days;
- the gates of Prompt 4, bars for all 7 days, HFM's costs from alpha/crypto_study.py: 0.06% on every buy
  and sell, and 7.6% a year overnight.

The 50 days come from the CryptoForge study of December 2026. That study used Binance prices up to 2026,
so neither window here is really unseen for this rule. Research only: it doesn't change system.yaml.
"""

import argparse

from alpha import gates, ideas_log, labels, prices, system
from alpha import settings as cfg
from alpha.crypto_study import COSTS, SWAPS
from alpha.signals import trend_hold, trend_switch

RULE = "Hold BTCUSD from the next open after a close above its 50-day average, and cash from the next open after a close at or below it. No stop."


def always(data, ticker, stop=None):
    return trend_switch(data, ticker, ticker, 2)


FAMILY = gates.Family("trend hold", trend_hold, "KEEPS GOING", {"line": 50, "stop": None}, ({"line": 40}, {"line": 60}))
HOLD = gates.Family("bought and held", always, "", {"stop": None}, ())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--locked", action="store_true")
    args = ap.parse_args()
    s, bars = cfg.load(), prices.bars(["BTCUSD"])
    g = gates.Gates(train=s.train, locked=s.locked, costs=COSTS, swaps=SWAPS, bars_per_year=labels.EVERY_DAY_BARS)
    market = prices.closes(s.train[1])[s.market]
    fits = labels.profile(bars["BTCUSD"].loc[:s.train[1], "close"], market, *s.train, bars=labels.EVERY_DAY_BARS, swap_per_year=SWAPS["BTCUSD"])["labels"]
    row = gates.screen("BTCUSD", FAMILY, fits, bars, g)
    show = lambda n, r: print(f"{n:24} {r['return_per_year']:+7.1%} a year, worst drop {r['max_drawdown']:.1%}, {r['trades']} trades, {r['win_rate'] or 0:.0%} won, "
                              f"profit factor {r['profit_factor'] or 0:.2f}, in the market {r['time_in_market']:.0%}, total {r['total_return']:+.1%}")
    show("Training", row["train"].report)
    show("  bought and held", gates.test("BTCUSD", HOLD, bars, s.train, g).report)
    print("  neighbors", row["neighbors"], "stopped at", row["stopped_at"])
    if not args.locked:
        return
    if row["stopped_at"] is None:
        gates.locked_test(row, bars, g)
        show("Locked test", row["locked"].report)
        show("  bought and held", gates.test("BTCUSD", HOLD, bars, s.locked, g).report)
        print("  result", row["stopped_at"])
    a, b = row["train"].report, row["locked"].report if row["locked"] else {}
    ideas_log.log("focus", "BTCUSD trend hold", RULE, row["stopped_at"] == gates.PASSED, row["stopped_at"], [system.sleeve("BTCUSD", FAMILY.name, FAMILY.settings)], train_return_per_drawdown=a["return_per_drawdown"],
                  train_return_per_year=a["return_per_year"], train_max_drawdown=a["max_drawdown"],
                  locked_return_per_year=b.get("return_per_year"), locked_max_drawdown=b.get("max_drawdown"))


if __name__ == "__main__":
    main()
