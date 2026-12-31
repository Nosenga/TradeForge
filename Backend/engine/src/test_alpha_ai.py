"""ALPHA prompt 7: the Fed statements, hiding, checked and sealed calls, and how a call moves the core."""

import json

import numpy as np
import pandas as pd
import pytest

from alpha import ai_calls, fed
from alpha import settings as cfg
from alpha.fed_redact import redact
from alpha.signals import called_core

CORE = {"engine": "USA100", "safe": "XAUUSD", "line_days": 200}
DAYS = pd.bdate_range("2023-01-02", periods=500)

STATEMENT = """The invasion of Ukraine by Russia is causing tremendous hardship. In May the Committee decided to raise the target range for the federal funds rate to 1/4 to 1/2 percent.
The Committee seeks inflation at the rate of 2 percent. Effective March 17, 2022, the Federal Reserve will see www.federalreserve.gov/x.htm for more. Hurricanes Helene and Milton and the COVID-19 pandemic slowed growth in 2020, as did COVID-related lockdowns.
Voting for the monetary policy action were Jerome H. Powell, Chair; John C. Williams, Vice Chair; and Lisa D. Cook. Voting against this action was James Bullard, who preferred to raise the target range by 0.5 percentage point to 1/2 to 3/4 percent."""


def test_redact_hides_dates_names_rates_and_events():
    out = redact(STATEMENT)
    for word in ("Ukraine", "Russia", "invasion", "May", "March", "2022", "2020", "1/4", "0.5", "2 percent", "federalreserve", "Helene", "Milton",
                 "COVID", "pandemic", "Powell", "Williams", "Cook", "Bullard", "Committee", "Federal Reserve"):
        assert word not in out, word
    for mark in ("[YEAR]", "[RATE]", "[NAME]", "[EVENT]", "raise the target range", "Voting against"):
        assert mark in out
    assert redact(STATEMENT) == out


def test_reads_links_and_text_from_the_page():
    assert fed.links('<a href="/newsevents/pressreleases/monetary20220316a.htm">HTML</a>') == {
        "2022-03-16": fed.SITE + "/newsevents/pressreleases/monetary20220316a.htm"}
    page = ('<title>Federal Reserve Board - Federal Reserve issues FOMC statement</title><div id="article"><p class="article__time">March 16, 2022</p>'
            '<p>For release at 2:00 p.m. EDT</p><p>Indicators of <b>activity</b>&nbsp;are strong.</p><p>Implementation Note issued March 16, 2022</p></div>')
    assert fed.is_statement(page) and fed.text_of(page) == "Indicators of activity are strong."
    assert not fed.is_statement("<title>Minutes of the Federal Open Market Committee</title>")


def test_reply_check():
    ok = ai_calls.check('```json\n{"action": "Cash", "days": 10, "reason": "The U.S. Committee sounds worried."}\n```', CORE)
    assert ok == {"action": cfg.CASH, "days": 10, "reason": "The U.S. Committee sounds worried."}
    assert ai_calls.check('{"action": "hold", "days": 0, "reason": "No change"}', CORE)["days"] == 0
    for bad in ("cash", '{"action": "short", "days": 5, "reason": "x"}', '{"action": "hold", "days": 5, "reason": "x"}',
                '{"action": "USA100", "days": 7, "reason": "x"}', '{"action": "USA100", "days": 5, "reason": "One. Two."}',
                '{"action": "USA100", "days": 5, "reason": ""}'):
        with pytest.raises(ValueError):
            ai_calls.check(bad, CORE)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_calls, "FOLDER", tmp_path)
    monkeypatch.setattr(ai_calls, "SEAL", tmp_path / "sealed.json")
    monkeypatch.setattr(ai_calls, "packets", lambda: {("dated", "2022-01-26"): "a", ("hidden", "2022-01-26"): "b"})
    return tmp_path


def test_calls_are_saved_once_failed_twice_is_hold_and_the_seal_notices_changes(folder):
    good = '{"action": "USA100", "days": 5, "reason": "Growth is strong."}'
    assert ai_calls.save("dated", "2022-01-26", good, "a", CORE) == "saved"
    with pytest.raises(FileExistsError):
        ai_calls.save("dated", "2022-01-26", good, "a", CORE)
    with pytest.raises(SystemExit):
        ai_calls.seal()                                  # the hidden call is missing
    with pytest.raises(SystemExit):
        ai_calls.sealed_calls()
    assert ai_calls.save("hidden", "2022-01-26", "no idea", "b", CORE) == "ask again"
    assert ai_calls.save("hidden", "2022-01-26", "no idea", "b", CORE, again=True) == "failed"
    ai_calls.seal()
    calls = ai_calls.sealed_calls()
    assert calls["hidden"]["action"].tolist() == ["hold"] and calls["dated"]["days"].tolist() == [5]
    f = folder / "dated" / "2022-01-26.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "days": 20}))
    with pytest.raises(SystemExit):
        ai_calls.sealed_calls()


def core(calls, jump=None, **kw):
    close = pd.Series(np.linspace(100, 200, len(DAYS)), index=DAYS)
    b = pd.DataFrame({k: close for k in ("open", "high", "low", "close")})
    v = pd.Series(15.0, index=pd.bdate_range("2021-06-01", DAYS[-1]))
    if jump is not None:
        v[jump] = 30.0
    table = pd.DataFrame(calls, columns=["date", "action", "days"]).set_index("date")
    return called_core({"E": b, "G": b, "CALLS": table, "VIX": pd.DataFrame({"vix": v})}, "E", "G",
                       filter={"hold": "CASH", "days": 5, "lookback": 365}, **kw)["hold"]


def test_a_call_lasts_its_days_and_a_newer_one_ends_it():
    h = core([(DAYS[300], "G", 5)])
    assert np.flatnonzero(h[250:] == "G").tolist() == [50, 51, 52, 53, 54]          # five opens, from the day after
    h = core([(DAYS[300], "G", 20), (DAYS[310], "hold", 0)])
    assert (h[300:310] == "G").all() and (h[310:] == "E").all()


def test_the_filter_comes_before_a_call():
    h = core([(DAYS[300], "G", 10)], jump=DAYS[301])
    assert h[300:302].tolist() == ["G", "G"] and (h[302:307] == "CASH").all() and (h[307:310] == "G").all() and h.iloc[310] == "E"


def test_shuffled_names_hide_the_order():
    keys = [(p, f"2022-{m:02d}-01") for p in ai_calls.PASSES for m in range(1, 13)]
    names = ai_calls.packet_names(keys)
    assert len(set(names.values())) == 24 and [names[k] for k in keys] != sorted(names.values())
    assert names == ai_calls.packet_names(reversed(keys))
