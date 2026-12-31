"""Alpha/results/ideas_log.csv: every idea tested after Prompt 5, passed or not."""

import json

import pandas as pd

from alpha import settings as cfg

FILE = cfg.HOME / "results" / "ideas_log.csv"


def log(prompt: str, name: str, rule: str, passed: bool, stopped_at: str, sleeves=(), **numbers):
    """Add one idea. Running the same idea again replaces its row.

    sleeves: its lines from system.sleeve(). A sleeve that passed needs them to get on the bench of alpha/rotate.py.
    """
    row = pd.DataFrame([{"prompt": prompt, "name": name, "passed": "yes" if passed else "no",
                         "stopped_at": stopped_at, **numbers, "rule": rule, "sleeves": json.dumps(sleeves) if sleeves else ""}])
    if FILE.exists():
        old = pd.read_csv(FILE)
        row = pd.concat([old[~((old["prompt"] == prompt) & (old["name"] == name))], row])
    row.to_csv(FILE, index=False, float_format="%.6g", encoding="utf-8", lineterminator="\n")


def passed() -> list:
    """[(row, sleeve line)] for every sleeve that passed all its tests."""
    d = pd.read_csv(FILE) if FILE.exists() else pd.DataFrame()
    if "sleeves" not in d:
        return []
    good = d[(d["passed"] == "yes") & d["sleeves"].notna()]
    return [(r, line) for r in good.to_dict("records") for line in json.loads(r["sleeves"])]
