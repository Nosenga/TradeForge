"""ALPHA prompt 11: a pretend bot lives through real days, and the replay has to agree with it or say why not."""

import pandas as pd
import pytest

from alpha import account, bot, broker, limits, live_page, prices, replay, seen, system, vix
from alpha import settings as cfg
from test_alpha_bot import SPECS, Pretend, needs_prices

START, SESSIONS = "2026-09-01", 60


class Market(Pretend):
    """HFM on the research prices: fills a little above or below the open, charges swap, and knows its deals."""

    def __init__(self, data, slip=0.0002):
        super().__init__()
        self.data, self.slip, self.cash, self.book, self.today, self.paid = data, slip, 100_000.0, [], None, {}
        self.swap = {t: cfg.instruments()[t]["swap_per_year"] for t in data}

    def at(self, ticker, what):
        b = self.data[ticker].loc[:self.today]
        return float(b[what].iloc[-1]) if b.index[-1] == self.today else float(b["close"].iloc[-1])

    def account(self):
        return {**super().account(), "equity": self.cash + sum(p["lots"] * SPECS[p["ticker"]].per_point * self.at(p["ticker"], "open") for p in self.held)}

    def positions(self):
        return [{**p, "now": self.at(p["ticker"], "open"), "profit": p["lots"] * SPECS[p["ticker"]].per_point * (self.at(p["ticker"], "open") - p["price"])}
                for p in self.held]

    def bars(self, tickers, until):
        return {t: self.data[t].loc[:pd.Timestamp(until)] for t in tickers}

    def deal(self, o, side, price, stop=False):
        self.cash += (1 if side == "sell" else -1) * o["lots"] * SPECS[o["ticker"]].per_point * price
        self.paid.setdefault(o["ticket"], price)
        self.book.append({"date": self.today, "order": o["ticket"], "position": o["ticket"], "magic": broker.magic(o["part"]), "side": side,
                          "ticker": o["ticker"], "lots": o["lots"], "price": price, "stop": stop,
                          "result": 0.0 if side == "buy" else o["lots"] * SPECS[o["ticker"]].per_point * (price - self.paid[o["ticket"]])})

    def send(self, o):
        r = super().send(o)
        if r["ok"]:
            r["price"] = self.at(o["ticker"], "open") * (1 + (self.slip if o["side"] == "buy" else -self.slip))
            for p in self.held:
                if p["ticket"] == r["ticket"]:
                    p.update(price=r["price"], part=o["part"])
            self.deal({**o, "ticket": r["ticket"]}, o["side"], r["price"])
        return r

    def deals(self, since):
        return list(self.book)

    def end_of_day(self, nights):
        for p in list(self.held):
            if p["stop"] and self.at(p["ticker"], "low") <= p["stop"]:
                price = min(p["stop"], self.at(p["ticker"], "open"))
                self.held.remove(p)
                self.stops_hit[p["ticket"]] = price
                self.deal(p, "sell", price, stop=True)
        for p in self.held:
            self.cash += p["lots"] * SPECS[p["ticker"]].per_point * self.at(p["ticker"], "close") * self.swap[p["ticker"]] * nights / 365


@pytest.fixture
def live(tmp_path, monkeypatch):
    """live(change) runs the bot on every session and returns the replay. change(broker, n) may break something on session n."""
    data = prices.bars(account.tickers(system.load()))
    days = data["USA100"].index
    first = days.searchsorted(pd.Timestamp(START))
    monkeypatch.setattr(bot, "LOGS", tmp_path)
    monkeypatch.setattr(limits, "PAUSE", tmp_path / "PAUSE")
    monkeypatch.setattr(bot, "tell", lambda text: None)
    monkeypatch.setattr(live_page, "refresh", lambda: None)
    monkeypatch.setattr(vix, "live", lambda need: vix.load(need))

    def go(change=lambda b, n: None):
        b = Market(data)
        monkeypatch.setattr(bot, "connect", lambda: b)
        for n, i in enumerate(range(first, first + SESSIONS)):
            b.today = days[i]
            monkeypatch.setattr(broker, "server_now", lambda: b.today + pd.Timedelta(hours=1, minutes=5))
            if change(b, n) != "asleep":
                bot.real_run()
            b.end_of_day((days[i + 1] - days[i]).days)
        b.today = days[first + SESSIONS]
        return replay.run(b)
    return go


@needs_prices
def test_a_bot_that_follows_its_rules_has_no_rules_gaps(live):
    out = live()
    s, t = replay.summary(out), out["trades"]
    assert s["rules"] == 0 and s["days"] == SESSIONS and s["matched"] == s["trades"] > 4, t.to_string()
    assert set(t["part"]) == {"core", "USA500 dip-buy"} and set(t["group"]) <= {"fills", "rounding"}
    assert abs(s["gap_pct"]) < 2 and t["difference_pct"].abs().max() == pytest.approx(0.02, abs=1e-6)
    assert (out["equity"]["The bot"] / out["equity"]["The backtest"] - 1).abs().max() < 0.01     # and it never drifts far on any day
    known = sum(v for _, v in s["groups"].values())
    assert abs(s["gap"] - known) < 150                       # the groups add up to the whole gap, but for swap


@needs_prices
def test_days_asleep_refused_orders_and_a_pause_are_explained(live):
    whole = live()["trades"]
    entry = whole[(whole["part"] != "core") & (whole["side"] == "buy")]["date"].iloc[0]
    for f in bot.LOGS.iterdir():
        f.unlink()
    out = live(lambda b, n: "asleep" if b.today == entry else None)
    t = out["trades"]
    mine = t[(t["part"] != "core") & (t["date"] == entry)]
    assert mine["group"].tolist() == ["timing"] and "no finished run" in mine["why"].iloc[0] and out["missed"] == [entry]
    assert replay.summary(out)["rules"] == 0 and mine["paper_fill"].isna().all()
    for f in bot.LOGS.iterdir():
        f.unlink()

    def refuse(b, n):
        b.refuse = {"USA500"} if b.today == entry else set()
    t = live(refuse)["trades"]
    assert "No money" in t[(t["part"] != "core") & (t["date"] == entry)]["why"].iloc[0] and "rules" not in set(t["group"])
    for f in bot.LOGS.iterdir():
        f.unlink()

    def pause(b, n):
        limits.PAUSE.unlink(missing_ok=True) if b.today != entry else limits.PAUSE.write_text("")
    t = live(pause)["trades"]
    assert set(t[(t["part"] != "core") & (t["date"] >= entry) & t["backtest_fill"].notna() & t["paper_fill"].isna()]["group"]) == {"limits"} and "rules" not in set(t["group"])


@needs_prices
def test_a_real_bug_lands_in_rules(live, monkeypatch):
    honest = bot.look

    def buggy(*a):
        out = honest(*a)
        for d in out.sleeves.values():
            d["action"] = "none" if d["action"] == "enter" else d["action"]
        return out
    monkeypatch.setattr(bot, "look", buggy)
    out = live()
    assert replay.summary(out)["rules"] >= 1 and "bug to fix" in " ".join(replay.headline(replay.summary(out)))


@needs_prices
def test_the_report(live, tmp_path, monkeypatch):
    out = live()
    for d in ("results", "reports", "dashboard/sections"):
        (tmp_path / d).mkdir(parents=True)
    monkeypatch.setattr(replay.cfg, "HOME", tmp_path)
    replay.write(out)
    page = (tmp_path / "dashboard" / "sections" / "11_replay.html").read_text(encoding="utf-8")
    assert "The bot" in page and "<polyline" in page and "Every gap is explained" in page and "nan" not in page.lower()
    assert "| 2026-09-01 | " in (tmp_path / "reports" / "replay.md").read_text(encoding="utf-8")
    assert len(pd.read_csv(tmp_path / "results" / "replay.csv")) == len(out["trades"])
    replay.write({})
    assert "nothing to compare" in (tmp_path / "reports" / "replay.md").read_text(encoding="utf-8")


# ------------------------------------------------------------------ prices that were corrected after a run

@needs_prices
def test_every_session_can_be_put_back_together(tmp_path, monkeypatch):
    monkeypatch.setattr(bot, "LOGS", tmp_path)
    data, fear = prices.bars(["USA500", "XAUUSD"]), vix.load()
    first = {t: b.loc[:"2026-12-09"] for t, b in data.items()}
    second = {t: b.loc[:"2026-12-10"].copy() for t, b in data.items()}
    second["USA500"].loc["2026-12-01", "close"] += 5
    seen.save(first, fear.loc[:"2026-12-08"], "2026-12-10")
    size = len(seen.read())
    seen.save(second, fear.loc[:"2026-12-09"], "2026-12-11")
    saved = seen.read()
    assert len(saved) == size + 4                    # two new bars, one VIX and one corrected bar
    for day, bars, last in (("2026-12-10", first, "2026-12-08"), ("2026-12-11", second, "2026-12-09"), ("2026-12-14", second, "2026-12-09")):
        got, vix_then = seen.at(saved, day)
        assert seen.corrected((got, vix_then), bars, fear.loc[:last]) == []
        for t in bars:
            pd.testing.assert_frame_equal(got[t], bars[t], check_freq=False, check_names=False)
    assert seen.at(saved, "2026-12-09") is None
    assert "USA500 on 01 Dec 2026: close" in seen.corrected(seen.at(saved, "2026-12-10"), {t: b.loc[:"2026-12-09"] for t, b in second.items()}, fear.loc[:"2026-12-08"])[0]


@needs_prices
@pytest.mark.parametrize("kept", [True, False])
def test_a_price_corrected_after_the_run_is_a_data_gap(live, monkeypatch, kept):
    """The bot saw no quick drop. A later correction makes one, so only the backtest buys."""
    whole = live()["trades"]
    entry = whole[(whole["part"] != "core") & (whole["side"] == "buy")]["date"].iloc[0]
    for f in bot.LOGS.iterdir():
        f.unlink()
    if not kept:
        monkeypatch.setattr(seen, "save", lambda *a: None)
    honest = Market.bars

    def bars(self, tickers, until):
        out = honest(self, tickers, until)
        wrong = out["USA500"].copy() if "USA500" in out else None
        if wrong is not None and self.today < LATER:              # until then, the last bars before the entry had a higher close
            day = wrong.index[wrong.index < entry][-1] if (wrong.index < entry).any() else None
            wrong.loc[day, ["close", "high"]] = wrong["close"].iloc[:-1].max() * 1.02 if day == wrong.index[-1] else wrong.loc[day, ["close", "high"]]
            out["USA500"] = wrong
        return out
    LATER = entry + pd.Timedelta(days=1)
    monkeypatch.setattr(Market, "bars", bars)
    out = live()
    mine = out["trades"][(out["trades"]["part"] != "core") & (out["trades"]["date"] == entry)]
    if kept:
        assert mine["group"].tolist() == ["data"] and "corrected after the run (USA500 on" in mine["why"].iloc[0]
        assert replay.summary(out)["rules"] == 0
    else:
        assert mine["group"].tolist() == ["rules"]


@needs_prices
def test_a_correction_that_changes_no_signal_does_not_hide_a_bug(live, monkeypatch):
    honest = bot.look

    def buggy(*a):
        out = honest(*a)
        for d in out.sleeves.values():
            d["action"] = "none" if d["action"] == "enter" else d["action"]
        return out
    monkeypatch.setattr(bot, "look", buggy)
    keep = seen.save

    def other(data, fear, session):
        b = data["USA500"].copy()
        b.iloc[-30, b.columns.get_loc("high")] += 1               # a price that no signal uses
        keep({**data, "USA500": b}, fear, session)
    monkeypatch.setattr(seen, "save", other)
    assert replay.summary(live())["rules"] >= 1


@needs_prices
def test_the_bot_runs_on_when_the_prices_cannot_be_saved(live, monkeypatch):
    def locked(*a):
        raise PermissionError("open in Excel")
    monkeypatch.setattr(seen, "save", locked)
    assert replay.summary(live())["rules"] == 0


@needs_prices
def test_the_vix_of_a_run_is_compared_too(monkeypatch):
    """A corrected VIX turns the market filter on, so today's core is in cash and the bot's wasn't."""
    sys, day = system.load(), pd.Timestamp("2026-12-11")
    data = {t: b.loc[:"2026-12-10"] for t, b in prices.bars(account.tickers(sys)).items()}
    calm = pd.DataFrame({"vix": 15 + (pd.Series(range(800)) % 7) * 0.1}).set_index(pd.bdate_range(end="2026-12-09", periods=800))
    calm.iloc[-20:, 0] = 14.0
    jump = calm.copy()
    jump.iloc[-1, 0] = 40.0
    core = lambda f: account.core_plan(sys, data, fear=f)["hold"].iloc[-1]
    assert core(calm) != "CASH" and core(jump) == "CASH"
    saved = seen._table(data, calm).reset_index().assign(session=day)[seen.COLUMNS]
    changed = replay.price_changes(sys, data, jump, saved)
    row = {"part": "core", "side": "sell", "ticker": core(calm)}
    assert changed(row, day, False)[0] == "data" and "VIX on 09 Dec 2026" in changed(row, day, False)[1]
    assert changed(row, day, True) is None and replay.price_changes(sys, data, calm, saved)(row, day, False) is None
