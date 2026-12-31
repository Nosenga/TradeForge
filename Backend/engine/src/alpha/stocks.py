"""
Prompt 4C on Tesla and Netflix. Research only: it doesn't change system.yaml or the bot.

    python -m alpha.stocks             on the PC with MT5: download both into Alpha/data/stocks.csv
    python -m alpha.stocks --test      the gates, training only
    python -m alpha.stocks --locked    also the locked test, which runs once

Written down before any price was downloaded:
- buy at the next open after RSI(2) closes below 10 while the stock is above its 200-day average. Sell at the
  next open after a close above the 5-day average, or after 10 days, with a stop 8% below the entry.
  It is Prompt 4's dip-buy, with nothing tuned for these stocks;
- one slot in two equal halves, one for each stock. A stock without the SNAPS BACK label in training is left out;
- both stocks are judged together: at least 30 trades, profit factor 1.3 and the neighbors below, then the locked test;
- cost of every buy and sell: 0.10% commission plus the larger of 0.05% and half the usual spread of the last
  year. Overnight: 7.48% a year (HFM's website, December 2026), or MT5's own rate if that is worse.
"""

import argparse
import json
import time

import pandas as pd

from alpha import backtest, gates, ideas_log, labels, prices, system
from alpha import settings as cfg

STOCKS = {"TSLA": ("#Tesla", "#TSLA", "TSLA"), "NFLX": ("#Netflix", "#NFLX", "NFLX")}      # HFM's name first
FILE, FACTS = cfg.HOME / "data" / "stocks.csv", cfg.HOME / "data" / "stocks.json"
SPLITS = {"TSLA": [("2022-08-25", 3)], "NFLX": [("2025-11-17", 10)]}
MIN_TRADES = 30
COMMISSION, SLIPPAGE, SWAP = 0.0010, 0.0005, -0.0748
RULE = "RSI(2) below 10 above the 200-day average, out above the 5-day average or after 10 days, 8% stop, half a slot each"
FAMILY = gates.Family("dip-buy", gates.FAMILIES["dip-buy"].signal, "SNAPS BACK", gates.FAMILIES["dip-buy"].settings,
                      ({"rsi_below": 5}, {"rsi_below": 15}, {"exit_average": 3}, {"exit_average": 10}, {"max_days": 5},
                       {"max_days": 15}, {"stop": 0.06}, {"stop": 0.10}, {"line": 150}, {"line": 250}))


def unsplit(ticker: str, d: pd.DataFrame) -> tuple:
    """Prices before a split divided by its ratio, but only if HFM's chart really shows the jump. (bars, notes)"""
    d, notes = d.copy(), []
    for day, ratio in SPLITS[ticker]:
        near = (d["open"] / d["close"].shift()).loc[pd.Timestamp(day) - pd.Timedelta(days=5):pd.Timestamp(day) + pd.Timedelta(days=5)]
        hit = near[(near * ratio - 1).abs() < 0.2]
        if len(hit):
            d.loc[d.index < hit.index[0], ["open", "high", "low", "close", "spread"]] /= ratio
        notes.append(f"{ratio}:1 split of {day} " + (f"taken out on {hit.index[0].date()}" if len(hit) else "not in the chart, so nothing changed"))
    return d, notes


def download():
    import mt5_executor
    s, mt5 = cfg.load(), mt5_executor.ensure_connected()
    frames, facts = [], {}
    for t, names in STOCKS.items():
        name = next((n for n in names if mt5.symbol_info(n)), None)
        if not name:
            words = [n.strip("#").lower() for n in names]
            near = [x.name for x in mt5.symbols_get() or () if any(w in f"{x.name} {x.description}".lower() for w in words)]
            print(f"{t}: this account has none of {', '.join(names)}. Close to it: {', '.join(near) or 'nothing'}")
            continue
        for left in (2, 1, 0):
            try:
                raw, swap = prices.from_mt5(t, name, s)
                break
            except RuntimeError as e:
                print(f"{name}: {e}")
                time.sleep(5)
        else:
            continue
        d, notes = unsplit(t, prices.clean(raw, s, every_day=False))
        i = mt5.symbol_info(name)
        share = d["spread"] / d["close"]
        facts[t] = {"broker": name, "swap_per_year": swap, "usual_spread": float(share.iloc[-252:].median()), "contract_size": i.trade_contract_size,
                    "smallest_order": i.volume_min, "currency": i.currency_profit, "splits": notes}
        frames.append(d.reset_index().assign(ticker=t)[prices.COLUMNS])
        print(prices.report(t, d, False))
        print(f"          {json.dumps(facts[t])}")
    if frames:
        pd.concat(frames).to_csv(FILE, index=False, date_format="%Y-%m-%d", float_format="%.10g")
        FACTS.write_text(json.dumps(facts, indent=1), encoding="utf-8")
        print(f"Saved {FILE.name} and {FACTS.name} in Alpha/data.")
    if len(frames) < len(STOCKS):
        raise SystemExit("Not every stock was downloaded.")


def costs(facts: dict) -> tuple:
    return ({t: COMMISSION + max(SLIPPAGE, f["usual_spread"] / 2) for t, f in facts.items()},
            {t: min(SWAP, f["swap_per_year"]) for t, f in facts.items()})


def together(bars: dict, tickers, window, g: gates.Gates, change=None) -> backtest.Result:
    """Both stocks, each on its own half of the money. The half of a stock that was left out stays in cash."""
    start = cfg.load().start_money
    parts = [gates.test(t, FAMILY, {t: bars[t].loc[:window[1]]}, window, g, change) for t in tickers]
    share = 1 / len(STOCKS)
    growth = pd.concat([p.equity / start for p in parts], axis=1).ffill().fillna(1.0)
    equity = (growth.sum(axis=1) * share + 1 - share * len(parts)) * start
    trades = pd.concat([p.trades.assign(profit=p.trades["profit"] * share) for p in parts])
    in_market = sum(p.report["time_in_market"] for p in parts) * share       # share of the slot in use
    return backtest.Result(equity, trades, backtest.report(equity, trades, start, g.bars_per_year, in_market))


def screen(bars: dict, facts: dict) -> dict:
    """Training only, in the order of gates.NAMES."""
    s = cfg.load()
    cost, swaps = costs(facts)
    g = gates.Gates(train=s.train, locked=s.locked, costs=cost, swaps=swaps)
    early = {t: b.loc[:s.train[1]] for t, b in bars.items()}
    market = prices.closes(s.train[1])[s.market]
    fits = [t for t, b in early.items() if FAMILY.label in labels.profile(b["close"], market, *s.train, swap_per_year=swaps[t])["labels"]]
    row = {"g": g, "fits": fits, "train": None, "neighbors": None, "locked": None, "stopped_at": "fits"}
    if not fits:
        return row
    row["train"] = together(early, fits, s.train, g)
    r = row["train"].report
    if r["total_return"] <= 0:
        row["stopped_at"] = "profitable"
    elif r["trades"] < MIN_TRADES:
        row["stopped_at"] = "enough trades"
    elif r["profit_factor"] is not None and r["profit_factor"] < g.min_profit_factor:
        row["stopped_at"] = "profit factor"
    else:
        row["neighbors"] = [together(early, fits, s.train, g, n).report["total_return"] for n in FAMILY.neighbors]
        row["stopped_at"] = None if min(row["neighbors"]) > 0 else "neighbors"
    return row


def locked_test(row: dict, bars: dict) -> dict:
    if row["stopped_at"] is not None:
        raise ValueError("the locked test runs once, after every other gate")
    g = row["g"]
    row["locked"] = together(bars, row["fits"], g.locked, g)
    r, deepest = row["locked"].report, g.max_drawdown_ratio * row["train"].report["max_drawdown"]
    row["stopped_at"] = gates.PASSED if r["total_return"] > 0 and r["max_drawdown"] >= deepest else "locked test"
    return row


def show(name: str, r: dict):
    print(f"{name:12} {r['return_per_year']:+.1%} a year, worst drop {r['max_drawdown']:.1%}, {r['trades']} trades, {r['win_rate'] or 0:.0%} won, "
          f"profit factor {r['profit_factor'] or 0:.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--locked", action="store_true")
    args = ap.parse_args()
    if not (args.test or args.locked):
        return download()
    facts, bars = json.loads(FACTS.read_text(encoding="utf-8")), prices.bars(STOCKS, FILE)
    row = screen(bars, facts)
    print("Snaps back in training:", ", ".join(row["fits"]) or "neither")
    if row["train"]:
        show("Training", row["train"].report)
    if row["neighbors"]:
        print("Neighbors", " ".join(f"{x:+.1%}" for x in row["neighbors"]))
    if args.locked and row["stopped_at"] is None:
        show("Locked test", locked_test(row, bars)["locked"].report)
    print("Stopped at:", row["stopped_at"] or "nothing yet, the locked test is next")
    if args.locked:
        a, b = row["train"].report if row["train"] else {}, row["locked"].report if row["locked"] else {}
        ideas_log.log("4C", "TSLA + NFLX dip-buy", RULE, row["stopped_at"] == gates.PASSED, row["stopped_at"],
                      [system.sleeve(t, FAMILY.name, FAMILY.settings) for t in row["fits"]],
                      train_return_per_drawdown=a.get("return_per_drawdown"), train_return_per_year=a.get("return_per_year"),
                      train_max_drawdown=a.get("max_drawdown"), locked_return_per_year=b.get("return_per_year"), locked_max_drawdown=b.get("max_drawdown"))


if __name__ == "__main__":
    main()
