"""
FOMC policy statements from the Federal Reserve's website.

    python -m alpha.fed

Saves each statement's text in Alpha/data/fed/<date>.txt and every date and address in
Alpha/data/fed/sources.csv: all of them from the training start through the end date in my
settings, plus the one before the first. Statements already saved are not downloaded again.
"""

import html
import re

import pandas as pd
import requests

from alpha import settings as cfg

FOLDER = cfg.HOME / "data" / "fed"
SITE = "https://www.federalreserve.gov"
CALENDAR = SITE + "/monetarypolicy/fomccalendars.htm"
OLDER = SITE + "/monetarypolicy/fomchistorical{year}.htm"
LINK = re.compile(r'href="(?:https?://www\.federalreserve\.gov)?(/newsevents/pressreleases/monetary(\d{8})a\.htm)"')
NOT_TEXT = ("For release at", "For immediate release", "For media inquiries", "Implementation Note issued", "Share", "Last Update")


def get(url: str) -> str:
    r = requests.get(url, timeout=30)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def links(page: str) -> dict:
    """{date: address} of every press release that could be a policy statement."""
    return {f"{d[:4]}-{d[4:6]}-{d[6:]}": SITE + path for path, d in LINK.findall(page)}


def is_statement(page: str) -> bool:
    title = re.search(r"<title>(.*?)</title>", page, re.S | re.I)
    return bool(title) and "fomc statement" in html.unescape(title[1]).lower()


def text_of(page: str) -> str:
    """The statement's own paragraphs, one per line."""
    body = page[page.index('id="article"'):]
    body = re.split(r'id="lastUpdate"|class="lastUpdate"|<footer', body)[0]
    out = []
    for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.S | re.I):
        t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip()
        t = re.sub(r" ([,.;])", r"\1", t)
        if t and not t.startswith(NOT_TEXT) and not re.fullmatch(r"[A-Z][a-z]+ \d{1,2}, \d{4}", t):
            out.append(t)
    return "\n".join(out)


def saved() -> dict:
    """{date: text}, oldest first."""
    return {f.stem: f.read_text(encoding="utf-8") for f in sorted(FOLDER.glob("*.txt"))}


def download(s=None) -> pd.DataFrame:
    s = s or cfg.load()
    first, last = s.train[0], s.data_end
    found = links(get(CALENDAR))
    for year in range(int(first[:4]) - 1, int(min(found, default=last)[:4])):
        found |= links(get(OLDER.format(year=year)))
    FOLDER.mkdir(parents=True, exist_ok=True)
    rows = []
    for day in sorted((d for d in found if d <= last), reverse=True):
        f = FOLDER / f"{day}.txt"
        if not f.exists():
            page = get(found[day])
            if not is_statement(page):
                continue
            f.write_text(text_of(page) + "\n", encoding="utf-8", newline="\n")
        rows.append({"date": day, "url": found[day]})
        if day < first:                      # the one before the first is enough
            break
    table = pd.DataFrame(rows).sort_values("date")
    table.to_csv(FOLDER / "sources.csv", index=False, lineterminator="\n")
    return table


def main():
    t = download()
    for year, n in t.groupby(t["date"].str[:4]).size().items():
        print(f"{year}: {n} statements")
    print(f"{len(t)} in all, {t['date'].iloc[0]} to {t['date'].iloc[-1]}")


if __name__ == "__main__":
    main()
