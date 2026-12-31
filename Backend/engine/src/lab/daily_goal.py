"""What does "stop for the day once I hit my goal" do to results?   python -m lab.daily_goal

A pretend day trader takes up to 3 trades a day on real gold candles at random times between 09:00 and 21:00 South
African winter time, stop 2.5 ATR, target 2R, flat by the evening. The entries have no edge on purpose: whatever
changes between the rows comes from the stopping rule alone. `edge` hands every trade a fixed bonus, to see whether
the answer changes for a trader who does have one. When the goal is within reach, the target moves to the goal.
"""
import numpy as np

from lab import data, engine

POLICIES = {                       # (daily goal in R, daily loss limit in R)
    "No goal, no limit": (None, None),
    "Stop at +1R": (1, None),
    "Stop at +2R": (2, None),
    "Stop at -2R": (None, 2),
    "Stop at +1R or -2R": (1, 2),
    "Stop at +2R or -2R": (2, 2),
}
HOURS = (2 * 60, 14 * 60)          # New York minutes
PER_DAY, REPEATS = 3, 20


def simulate(B, goal, limit, edge, seed):
    rng = np.random.default_rng(seed)
    days, trades = [], []
    for a, b in B.days:
        slots = [i for i in range(a, b) if HOURS[0] <= B.m[i] < HOURS[1]]
        if len(slots) < 40 or np.isnan(B.atr[slots[0] - 1]):
            continue
        total, busy, last = 0.0, -1, B.last_bar(a, b)
        picks = sorted(rng.choice(slots, PER_DAY, replace=False))
        sides = rng.choice([-1, 1], PER_DAY)              # drawn first, so every policy sees the same trades
        for i, side in zip(picks, sides):
            if i < busy or (goal and total >= goal - 1e-9) or (limit and total <= -limit + 0.25):
                continue
            tp = min(2.0, goal - total) if goal else 2.0
            q = engine.Order(int(i), int(side), B.o[i] - side * 2.5 * B.atr[i - 1], last, tp_r=max(tp, 0.1))
            tr = engine.fill(B, q)
            if tr:
                r = tr["r"] + edge
                trades.append(r)
                total += r
                busy = tr["i_out"]
        days.append(total)
    return np.array(days), np.array(trades)


def table(edge=0.0):
    B = data.Bars("XAUUSD", data.load("XAUUSD", use_mt5=False))
    rows = []
    for name, (goal, limit) in POLICIES.items():
        runs = [simulate(B, goal, limit, edge, k) for k in range(REPEATS)]
        d, t = np.concatenate([x[0] for x in runs]), np.concatenate([x[1] for x in runs])
        dd = np.mean([(np.maximum.accumulate(np.r_[0, x[0].cumsum()]) - np.r_[0, x[0].cumsum()]).max() for x in runs])
        rows.append({"policy": name, "r_per_trade": t.mean(), "r_per_day": d.mean(), "green_days": (d > 0).mean() * 100,
                     "avg_green": d[d > 0].mean(), "avg_red": d[d <= 0].mean(), "worst_day": np.percentile(d, 1),
                     "trades_per_day": len(t) / len(d), "max_drop": dd, "days": len(d) // REPEATS})
    return rows


if __name__ == "__main__":
    for e in (0.0, 0.15):
        print(f"\nBonus per trade {e:+.2f}R")
        for r in table(e):
            print("{policy:20} per trade {r_per_trade:+.3f}R  per day {r_per_day:+.3f}R  green days {green_days:.0f}%  "
                  "avg green {avg_green:+.2f}R  avg red {avg_red:+.2f}R  worst 1% {worst_day:+.1f}R  "
                  "trades/day {trades_per_day:.1f}  biggest drop {max_drop:.0f}R  ({days} days)".format(**r))
