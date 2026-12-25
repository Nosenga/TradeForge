"""
The VIX's daily closes: Alpha/data/vix.csv (date, vix). The bot's trading days don't matter here:
a value counts from the first trading day after its date, which the signal takes care of.

    python -m alpha.vix            download it from FRED (series VIXCLS) if the file is missing

The bot keeps its own copy in Alpha/data/live_vix.csv and never touches the research file.

The research file was made on 23 December 2026 from CBOE's own history, which FRED republishes.
"""

import io

import pandas as pd
import requests
from pandas.tseries.holiday import AbstractHolidayCalendar, GoodFriday, Holiday, nearest_workday, sunday_to_monday

from alpha import settings as cfg

FILE = cfg.HOME / "data" / "vix.csv"
LIVE = cfg.HOME / "data" / "live_vix.csv"
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS"
CBOE = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
FIRST = "2019-01-01"          # more than a year before the first price, for the one-year median


class NoVix(AbstractHolidayCalendar):
    """The weekdays without a VIX. Since June 2022 it has a value on every other US holiday, such as Thanksgiving."""
    rules = [Holiday("New Year", month=1, day=1, observance=sunday_to_monday), GoodFriday,
             Holiday("Christmas", month=12, day=25, observance=nearest_workday)]


def last_with_value(day) -> pd.Timestamp:
    """`day`, or the last weekday before it when the VIX has no value on `day`."""
    day = pd.Timestamp(day)
    closed = NoVix().holidays(day - pd.Timedelta(days=14), day)
    while day in closed or day.dayofweek > 4:
        day -= pd.Timedelta(days=1)
    return day


def download(until: str) -> pd.DataFrame:
    text = requests.get(URL, timeout=30)
    text.raise_for_status()
    d = pd.read_csv(io.StringIO(text.text), na_values=".")
    d.columns = ["date", "vix"]
    d = d.dropna()
    return d[(d["date"] >= FIRST) & (d["date"] <= until)]


def live(need: str) -> pd.DataFrame:
    """Every value up to `need`, fresh from FRED, or from CBOE when FRED is late.

    After Christmas, New Year's Day and Good Friday it needs the value of the day before, because those days never get one.
    On any other day a missing or empty value means that the data is late or broken, and the bot has to stop.
    """
    wanted = last_with_value(need)
    failed = []
    for name, url in (("FRED", URL), ("CBOE", CBOE)):
        try:
            text = requests.get(url, timeout=30)
            text.raise_for_status()
            d = pd.read_csv(io.StringIO(text.text), na_values=".").iloc[:, [0, -1]]
            d.columns = ["date", "vix"]
            d["date"] = pd.to_datetime(d["date"])
            d = d.dropna()
            if not (d["date"] == wanted).any():
                raise ValueError(f"no value for {wanted:%Y-%m-%d} yet")
        except (requests.RequestException, ValueError, IndexError) as e:
            failed.append(f"{name}: {type(e).__name__} {str(e)[:100]}")
            continue
        d = d[d["date"].between(FIRST, need)]
        d.to_csv(LIVE, index=False, lineterminator="\n")
        return d.set_index("date")
    raise RuntimeError(f"no VIX for {wanted:%Y-%m-%d} ({'; '.join(failed)})")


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
