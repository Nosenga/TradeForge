"""
The VIX's daily closes: Alpha/data/vix.csv (date, vix). The bot's trading days don't matter here:
a value counts from the first trading day after its date, which the signal takes care of.

    python -m alpha.vix            download it from FRED (series VIXCLS) if the file is missing

The research file was made on 23 December 2026 from CBOE's own history, which FRED republishes.
"""

import io

import pandas as pd
import requests

from alpha import settings as cfg

FILE = cfg.HOME / "data" / "vix.csv"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS"
FIRST = "2019-01-01"          # more than a year before the first price, for the one-year median


def download(until: str) -> pd.DataFrame:
    text = requests.get(URL, timeout=30)
    text.raise_for_status()
    d = pd.read_csv(io.StringIO(text.text), na_values=".")
    d.columns = ["date", "vix"]
    d = d.dropna()
    return d[(d["date"] >= FIRST) & (d["date"] <= until)]


def load(until: str = None) -> pd.DataFrame:
    if not FILE.exists():
        raise SystemExit("No VIX prices. Run: python -m alpha.vix")
    return pd.read_csv(FILE, parse_dates=["date"]).set_index("date").loc[:until]


def main():
    if not FILE.exists():
        download(cfg.load().data_end).to_csv(FILE, index=False, lineterminator="\n")
    d = load()
    print(f"VIX: {len(d)} days, {d.index[0].date()} to {d.index[-1].date()}, longest gap {d.index.to_series().diff().max().days} days")


if __name__ == "__main__":
    main()
