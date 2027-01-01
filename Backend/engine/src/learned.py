"""What TradeForge learns from the trader: the hand-placed MT5 trades in the journal and the practice trades on the Replay page.

Every closed trade with a stop is sorted into patterns. Facts (market, side, time, straight after a loss, over the daily maximum) come from the
trade itself. Words (setup, order flow, followed the plan, the notes) come from the trader, usually after the result was known, so they look
clearer than they are. That is why only facts may change a lot size. Words are only ever shown.

A pattern is trusted when it has MIN trades, points the same way in its older and newer half, and is further from zero than luck explains, counting
how many patterns were looked at. Nothing here needs the internet or an AI, and nothing is sent anywhere.
"""
import math
import re
from datetime import timedelta, timezone
from statistics import NormalDist, fmean, stdev

MIN, SHOW = 30, 5               # trades before a pattern can be trusted, and before it is shown at all
REAL_FOR_GOOD = 10              # "this works for you" also needs this many MT5 trades: practice has no nerves and no overnight fee
REAL_TO_OBJECT = 5              # this many MT5 trades that point the other way keep a pattern from being trusted
LUCK = 0.002                    # chance of a false lesson at one look. Looked at again and again over 200 trades, 6% of made-up traders without any pattern got one
AFTER_LOSS = timedelta(hours=1)
NAMES = {"XAUUSD": "Gold", "XAGUSD": "Silver", "BTCUSD": "Bitcoin", "USA100": "NAS100"}
FACTS = ("market", "side", "time", "afterloss", "extra")

# key: (name, what to look for in a note). Closing early comes first, so that "closed too early" isn't read as an early entry.
# The names are also in Frontend/src/pages/desk/Learned.tsx.
HABITS = {
    "closed-early": ("Closed too early", r"(?:clos\w+|exit\w*|got out|took profits?|cut it|sold)(?: \w+){0,2} (?:too )?(?:early|soon)"),
    "chased": ("Chased the price", r"chas(?:e|ed|ing)\b|fomo\b|(?:enter\w*|got in|entry(?: was)?) (?:too )?late|late entry|too late"),
    "entered-early": ("Got in too early", r"(?:enter\w*|got in|entry(?: was)?) (?:too )?(?:early|soon)|early entry|(?:didn'?t|did not) wait|no confirmation|too early"),
    "moved-stop": ("Moved the stop", r"(?:moved?|moving|widened|removed)(?: \w+)? (?:stop|sl)\b"),
    "revenge": ("Revenge trade", r"revenge|(?:win|make|get) it back|angry|frustrat\w+"),
    "news": ("Traded around news", r"\bnews\b|\bnfp\b|\bcpi\b|\bfomc\b"),
    "waited": ("Waited for confirmation", r"waited|patien(?:t|ce)|(?:got|with|after) confirmation|confirmed"),
    "with-trend": ("With the trend", r"(?:with|follow\w*|overall) (?:the )?trend|trend continuation"),
    "against-trend": ("Against the trend", r"against the trend|counter[ -]?trend"),
    "key-level": ("At a key level", r"key level|support|resistance|liquidity|order ?blocks?|\bobs?\b|\bsupply\b|\bdemand\b|sweep|swept"),
    "structure-break": ("Structure break", r"change of character|\bchoch\b|\bbos\b|(?:break|shift) (?:of|in) (?:market )?structure|broke (?:the |its )?(?:\w+ )?(?:h[hl]|l[hl]|high|low|structure)\b"),
    "moving-average": ("Used a moving average", r"moving averages?|\b[es]?ma\b"),
}
NOT = re.compile(r"(?:\bno|\bnot|\bnever|\bwithout|\bavoid\w*|n'?t)(?: \w+){0,2} $")


def habits(note):
    """What a note says: {key: name}. Own #hashtags count too, and #no-chased takes back a habit that was read by mistake."""
    text = re.sub(r"\s+", " ", (note or "").lower().replace("’", "'"))
    tags = re.findall(r"#([a-z0-9][a-z0-9_-]*)", text)
    rest = re.sub(r"#\S+", " ", text)
    out = {}
    for key, (name, words) in HABITS.items():
        found = [m for m in re.finditer(words, rest) if not NOT.search(rest[:m.start()])]
        if found:
            out[key] = name
        for m in found:                                        # a phrase counts for one habit
            rest = rest[:m.start()] + " " * (m.end() - m.start()) + rest[m.end():]
    for t in tags:
        t = t.strip("-_")
        if t and not t.startswith("no-"):
            out[t] = HABITS[t][0] if t in HABITS else t.replace("-", " ").replace("_", " ").capitalize()
    for t in tags:
        out.pop(t.strip("-_").removeprefix("no-") if t.startswith("no-") else "", None)
    return out


def market(symbol):
    """The broker's name back to ours: #BTCUSD is BTCUSD."""
    return next((s for s in ("XAUUSD", "XAGUSD", "BTCUSD", "USA100", "USDJPY") if s in symbol.upper()), symbol)


# ------------------------------------------------------------------ one list out of two sources

def from_journal(ideas):
    """`ideas` are the journal's rows after merge_ideas: a trade split over targets counts once."""
    return [{"source": "mt5", "group": f"mt5-{t.get('account')}", "symbol": market(t["symbol"]), "side": t["side"], "opened": t["opened"], "closed": t["closed"],
             "r": t["profit"] / t["risk"] if t["risk"] else None, "setup": t["setup"], "flow": t["flow"], "followed_plan": t["followed_plan"], "note": t["note"]}
            for t in ideas if t["closed"]]


def from_replay(sessions, utc):
    """Closed practice trades. Days that were already played in an earlier replay are left out: the outcome was known. `utc` turns seconds into a time."""
    out, skipped, played = [], 0, []
    for s in sorted(sessions, key=lambda s: s["made"]):
        for t in s["trades"]:
            if t["status"] != "CLOSED" or t["r"] is None or t["opened"] is None or t["closed"] is None:
                continue
            if any(x == s["symbol"] and a <= t["opened"] < b for x, a, b in played):
                skipped += 1
                continue
            out.append({"source": "replay", "group": s["id"], "symbol": s["symbol"], "side": t["side"], "opened": utc(t["opened"]), "closed": utc(t["closed"]),
                        "r": t["r"], "setup": t["setup"], "flow": None, "followed_plan": t["followed_plan"], "note": t["note"]})
        played.append((s["symbol"], s["start"], s["at"]))
    return out, skipped


# ------------------------------------------------------------------ patterns

def block(moment, tz):
    return moment.replace(tzinfo=timezone.utc).astimezone(tz).hour // 4 * 4


def after_loss(earlier, opened):
    """Was this opened within an hour of closing a loser?"""
    return any(x["closed"] and x["r"] is not None and x["r"] < 0 and timedelta(0) <= opened - x["closed"] <= AFTER_LOSS for x in earlier)


def patterns_of(symbol, side, hour, lost, over=False):
    """The facts that are known before a trade is placed."""
    name = NAMES.get(symbol, symbol)
    out = {f"market:{symbol}": name, f"side:{symbol}:{side}": f"{name} {'buys' if side == 'BUY' else 'sells'}", f"time:{hour:02d}": f"Trades between {hour:02d}:00 and {hour + 4:02d}:00"}
    if lost:
        out["afterloss"] = "Trades within an hour of a loss"
    if over:
        out["extra"] = "Trades over your daily maximum"
    return out


def words_of(t):
    out, name = {}, NAMES.get(t["symbol"], t["symbol"])
    if t["setup"]:
        out[f"setup:{t['setup']}"] = f"{t['setup']} setups"
        out[f"setup:{t['setup']}:{t['symbol']}"] = f"{t['setup']} on {name}"
        if t["flow"] in ("agrees", "against"):
            out[f"flow:{t['setup']}:{t['flow']}"] = f"{t['setup']} with order flow {'agreeing' if t['flow'] == 'agrees' else 'against it'}"
    if t["followed_plan"] is not None:
        out[f"plan:{'yes' if t['followed_plan'] else 'no'}"] = "Trades that followed your plan" if t["followed_plan"] else "Trades that broke your plan"
    out.update({f"habit:{k}": n for k, n in habits(t["note"]).items()})
    return out


def sort_out(trades, tz, most):
    """{key: [name, trades]} over every trade that has a result in R."""
    groups, out = {}, {}
    for t in sorted(trades, key=lambda t: t["opened"]):
        earlier = groups.setdefault(t["group"], [])
        day = t["opened"].replace(tzinfo=timezone.utc).astimezone(tz).date()
        found = patterns_of(t["symbol"], t["side"], block(t["opened"], tz), after_loss(earlier, t["opened"]), sum(x["day"] == day for x in earlier) >= most)
        earlier.append({**t, "day": day})
        if t["r"] is None:
            continue
        for key, name in {**found, **words_of(t)}.items():
            out.setdefault(key, [name, []])[1].append(t)
    return out


def edge(n, looked_at):
    """How many standard errors from zero a pattern of n trades must be (Student's t, both sides, shared over all patterns)."""
    z, v = NormalDist().inv_cdf(1 - LUCK / 2 / max(looked_at, 1)), n - 1
    return z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v * v)


def judge(key, name, ts, looked_at):
    rs = [min(5.0, max(-3.0, t["r"])) for t in ts]             # one freak result can't make a lesson
    n, avg = len(rs), fmean(rs)
    real = [r for r, t in zip(rs, ts) if t["source"] == "mt5"]
    out = {"key": key, "name": name, "fact": key.split(":")[0] in FACTS, "trades": n, "mt5": len(real), "replay": n - len(real), "avg_r": round(avg, 2),
           "mt5_r": round(fmean(real), 2) if real else None, "win": round(sum(r > 0 for r in rs) / n * 100), "status": "watching", "why": None, "needs": None}
    if n < SHOW:
        return {**out, "sort": 0.0}
    spread = max(stdev(rs), 0.25)                              # five equal losses are no proof
    t, sign = avg / (spread / math.sqrt(n)), 1 if avg > 0 else -1
    bar = edge(n, looked_at)
    want = MIN if not avg else max(MIN, math.ceil((edge(max(n, MIN), looked_at) * spread / avg) ** 2))
    half = n // 2
    steady = fmean(rs[:half]) * sign > 0 and fmean(rs[half:]) * sign > 0
    if n < want or abs(t) < bar:
        out["needs"] = MIN - n if n < MIN and want <= 200 else min(max(want - n, 1), 999)
        out["why"] = f"{MIN - n} more trades before it can say anything" if n < MIN and want <= 200 else (
            f"about {out['needs']} more trades like these to be sure" if want <= 200 else "no clear pattern so far")
    elif not steady:
        out["why"] = "only true for part of the time, so not trusted"
    elif len(real) >= REAL_TO_OBJECT and fmean(real) * sign <= 0:
        out["why"] = "your MT5 trades say the opposite of your replays"
    elif sign > 0 and len(real) < REAL_FOR_GOOD:
        out["needs"] = REAL_FOR_GOOD - len(real)
        out["why"] = f"works in replay, {out['needs']} more MT5 trades to confirm it"
    else:
        out["status"] = "works" if sign > 0 else "loses"
    return {**out, "sort": round(abs(t), 3)}


def view(trades, tz, most, skipped=0):
    """Everything TradeForge knows about the trader. `trades` from from_journal and from_replay."""
    groups = sort_out(trades, tz, most)
    looked_at = sum(len(ts) >= MIN for _, ts in groups.values())
    rows = sorted((judge(k, name, ts, looked_at) for k, (name, ts) in groups.items() if len(ts) >= SHOW), key=lambda r: (r["status"] == "watching", -r["sort"]))
    scored = [t for t in trades if t["r"] is not None]
    return {"lessons": rows, "counted": {"mt5": sum(t["source"] == "mt5" for t in scored), "replay": sum(t["source"] == "replay" for t in scored)},
            "no_stop": len(trades) - len(scored), "played_twice": skipped, "first_at": SHOW,
            "silent": sum(not t["setup"] and not habits(t["note"]) for t in scored)}


# ------------------------------------------------------------------ using it

def say(r):
    return f"{r['name']}: {r['avg_r']:+.2f}R a trade over {r['trades']} ({source(r)})"


def source(r):
    return " and ".join(f"{r[k]} {name}" for k, name in (("mt5", "MT5"), ("replay", "replay")) if r[k])


def before_trade(v, symbol, side, hour, lost, over=False):
    """(loses, works): trusted facts that fit a trade that is about to be placed."""
    now = patterns_of(symbol, side, hour, lost, over)
    mine = [r for r in v["lessons"] if r["key"] in now]
    return [r for r in mine if r["status"] == "loses"], [r for r in mine if r["status"] == "works"]


def for_setup(v, symbol, side, hour, setup, flow=None):
    """One line for a Telegram setup, or None: what this trader's own trades say about it."""
    keys = {*patterns_of(symbol, side, hour, False), f"setup:{setup}", f"setup:{setup}:{symbol}", f"flow:{setup}:{flow}"}
    mine = [r for r in v["lessons"] if r["key"] in keys]
    for status, text in (("loses", "You lose on these. {}. Skip it or trade it smaller."), ("works", "Your own trades back this. {}.")):
        hit = next((r for r in mine if r["status"] == status), None)
        if hit:
            return text.format(say(hit))
    early = next((r for r in mine if r["key"] == f"setup:{setup}:{symbol}"), None)
    return f"Your trades so far: {say(early)}. Too early to lean on." if early else None
