"""
Hides dates and names in a Fed statement, with code, the same way every time.

    python -m alpha.fed_redact 2022-03-16      shows one statement before and after

Web addresses, dates, months and weekdays are removed. Years become [YEAR], interest rates and
percentages [RATE], people, the Fed, the Committee, countries and places [NAME], and named events
like a war, a pandemic or a hurricane [EVENT].
"""

import re
import sys

MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
DAY = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day"
YEAR = r"\b(?:19|20)\d\d\b"
NUMBER = r"\d+(?:\.\d+)?(?:[-\u2011\u2013 ]\d+/\d+)?|\d+/\d+"
UNIT = r"(?:\s*%|[ -](?:percentage points?|percent|basis points?))"

PLACES = ["United States", "United Kingdom", "U.S.", "Middle East", "Ukrainian", "Ukraine", "Russian", "Russia", "China", "Chinese",
          "Israel", "Iranian", "Iran", "Gaza", "Europe", "European", "Japan", "Japanese", "Mexico", "Canada", "Venezuela", "Taiwan",
          "Boston", "New York", "Philadelphia", "Cleveland", "Richmond", "Atlanta", "Chicago", "St. Louis", "Minneapolis", "Kansas City",
          "Dallas", "San Francisco", "Washington"]
FED = ["Federal Open Market Committee", "Board of Governors of the Federal Reserve System", "Board of Governors", "Federal Reserve System",
       "Federal Reserve Banks", "Federal Reserve Bank", "Federal Reserve", "FOMC", "Open Market Desk", "Committee", "Fed"]
EVENTS = [r"(?:COVID[-\u2011]19|coronavirus|COVID|the virus)(?: pandemic)?", r"pandemic", r"Hurricanes? [A-Z][a-z]+(?:(?:,| and|, and) [A-Z][a-z]+)*", r"hurricanes?",
          r"invasion(?: of)?", r"wars?", r"conflicts?", r"wildfires?", r"earthquakes?", r"(?:partial |federal )*government shutdown",
          r"Omicron", r"Delta variant"]
NAME = r"[A-Z][\w'\u2019]+(?: [A-Z]\.)?(?: (?:[A-Z][\w'\u2019]+|Jr\.|III))+"


def _any(words):
    return r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")(?!\w)"


def redact(text: str) -> str:
    out = re.sub(r"(?:https?://|www\.)\S+|\b[\w.]+\.(?:gov|com|org)\S*", "", text)
    out = re.sub(rf"{MONTH} \d{{1,2}}(?:[-\u2013]\d{{1,2}})?(?:, (?=(?:19|20)\d\d\b))?|\b\d{{1,2}} {MONTH}\b", "", out)
    out = re.sub(rf"\b(?:{MONTH}|{DAY})\b", "", out)
    out = re.sub(rf"(?:{NUMBER})(?:{UNIT})?(?: (?:to|and|or) (?:{NUMBER}))?{UNIT}", "[RATE]", out)
    out = re.sub(YEAR, "[YEAR]", out)
    for e in EVENTS:
        out = re.sub(rf"\b{e}\b", "[EVENT]", out, flags=0 if "Hurricanes? [A-Z]" in e else re.I)
    out = re.sub(_any(FED), "[NAME]", out)
    out = re.sub(_any(PLACES), "[NAME]", out)
    lines = []
    for line in out.split("\n"):
        # people are only named where the vote is recorded
        if re.search(r"\b[Vv]ot(?:ing|ed)\b", line):
            line = re.sub(NAME, lambda m: re.sub(NAME, "[NAME]", m[0]) if not m[0].startswith("Voting") else m[0], line)
        lines.append(line)
    out = "\n".join(lines)
    out = re.sub(r"\[NAME\](?:'s|\u2019s)", "[NAME]'s", out)
    out = re.sub(r"\(\s*\)", "", out)
    out = re.sub(r"[ \t]+", " ", out)
    return re.sub(r" ([,.;])", r"\1", out).strip()


def main():
    from alpha import fed
    text = fed.saved()[sys.argv[1]]
    print("BEFORE\n" + text + "\n\nAFTER\n" + redact(text))


if __name__ == "__main__":
    main()
