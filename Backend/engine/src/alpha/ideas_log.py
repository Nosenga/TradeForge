"""Alpha/results/ideas_log.csv: every idea tested after Prompt 5, passed or not."""

import pandas as pd

from alpha import settings as cfg

FILE = cfg.HOME / "results" / "ideas_log.csv"


def log(prompt: str, name: str, rule: str, passed: bool, stopped_at: str, **numbers):
    """Add one idea. Running the same idea again replaces its row."""
    row = pd.DataFrame([{"prompt": prompt, "name": name, "passed": "yes" if passed else "no",
                         "stopped_at": stopped_at, **numbers, "rule": rule}])
    if FILE.exists():
        old = pd.read_csv(FILE)
        row = pd.concat([old[~((old["prompt"] == prompt) & (old["name"] == name))], row])
    row.to_csv(FILE, index=False, float_format="%.6g", encoding="utf-8", lineterminator="\n")
