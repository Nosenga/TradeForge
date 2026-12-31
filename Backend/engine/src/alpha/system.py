"""Alpha/config/system.yaml: the rules the bot trades."""

import yaml

from alpha import settings as cfg
from alpha import signals

FILE = cfg.HOME / "config" / "system.yaml"
NOTES = {
    "funding": "on_top = a sleeve is bought on top of the core, inside = its slot comes out of the core",
    "slot": "share of the account in one sleeve trade",
    "margin_rate": "a year on borrowed money. 0 on HFM, where the overnight charge on each position is the loan's cost",
    "filter": "when the VIX turns above its median of the last `lookback` days, the core holds `hold` for `days` days",
    "size_rule": "true = a sleeve trade that starts on a wild day uses half its slot",
    "ai_layer": "true = the bot follows saved Fed calls for the core",
    "cost_per_fill": "share of the traded value on every buy and sell",
}
# family in the file -> (signal, {name in the file: name in the signal})
FAMILIES = {
    "DIP-BUY": (signals.dip_buy, {"rsi_below": "rsi_below", "exit_above_avg_days": "exit_average",
                                  "max_days": "max_days", "stop": "stop"}),
    "BREAKOUT": (signals.breakout, {"high_days": "high", "low_days": "low", "stop": "stop"}),
    # the two ideas of Prompt 4B that passed. They are only on the bench
    "LOW CLOSE": (signals.low_close, {"low_days": "low", "high_days": "high", "max_days": "max_days", "stop": "stop"}),
    "PULLBACK": (signals.pullback, {"drop": "drop", "high_days": "high", "exit_high_days": "exit_high", "max_days": "max_days", "stop": "stop"}),
    # passed for BTC after Prompt 13. Only on the bench, and without a stop
    "TREND HOLD": (signals.trend_hold, {"line_days": "line"}),
}


def load() -> dict:
    return (yaml.safe_load(FILE.read_text(encoding="utf-8")) or {}) if FILE.exists() else {}


def update(**parts):
    """Replace the named top-level parts and leave the rest alone."""
    lines = yaml.safe_dump({**load(), **parts}, sort_keys=False).splitlines()
    lines = [f"{x}   # {NOTES[x.split(':')[0]]}" if x.split(":")[0] in NOTES else x for x in lines]
    FILE.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def sleeve(ticker: str, family: str, settings: dict) -> dict:
    """One line of `sleeves`, from a gates.Family name and its settings."""
    names = FAMILIES[family.upper()][1]
    return {"name": f"{ticker} {family}", "ticker": ticker, "family": family.upper(), "enabled": True,
            **{ours: settings[theirs] for ours, theirs in names.items()}}


def signal_of(line: dict) -> tuple:
    """(signal, its settings) for one line of `sleeves`."""
    signal, names = FAMILIES[line["family"]]
    return signal, {"ticker": line["ticker"], **{theirs: line[ours] for ours, theirs in names.items()}}
