#!/usr/bin/env python3
"""How did national primary polls look 13 months before voting began?

    python3 research/primary_early.py        (reads 7 Wikipedia pages, slowly)

For the seven open races since 2008: the average of every national poll that
ended 350 to 450 days before the first contest, who led, and whether the
eventual nominee was in them at all. The numbers are in RESEARCH.md; "1 of 7"
is `newcomer` in elections/model/params.yaml. Pages are kept in sources/2028/.
"""

import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

os.environ["ELECTION"] = "2028"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from elections.pipeline import primaries as src  # noqa: E402
from elections.pipeline import wiki  # noqa: E402
from elections.pipeline import wikipolls as wp  # noqa: E402
from elections.pipeline.htmltable import extract_tables  # noqa: E402

PARTY = {"D": "Democratic", "R": "Republican"}


def polls(race):
    title = f"Nationwide opinion polling for the {race[:4]} {PARTY[race[4]]} Party presidential primaries"
    if not (wiki.WIKI_DIR / f"{wiki.slug(title)}.json").exists():
        time.sleep(4)
    for t in extract_tables(wiki.fetch_page(title, max_age_hours=None)["html"]):
        if wp.is_poll_table(t):
            years = re.findall(r"20\d\d", t.heading)
            for r in wp.rows(t, int(years[0]) if years else None):
                if r["end"] and len(r["answers"]) >= 3:
                    yield r["end"], {src.surname(c): v for c, v in r["answers"].items() if re.sub(r"\(.*?\)", "", c).strip()}


led = second = absent = 0
for race in src.PAGES:
    first, nominee = src.OPEN[race]
    lo, hi = src.shift(first, -450), src.shift(first, -350)
    then = [shares for end, shares in polls(race) if lo <= end <= hi]
    by = defaultdict(list)
    for shares in then:
        for c, v in shares.items():
            by[c].append(v)
    average = {c: sum(v) / len(v) for c, v in by.items() if len(v) >= max(2, len(then) / 4)}
    order = sorted(average, key=lambda c: -average[c])
    led, second, absent = led + (nominee == order[0]), second + (nominee == order[1]), absent + (nominee not in by)
    print(f"{race}: {len(then):2d} polls, " + ", ".join(f"{c} {average[c]:.0f}" for c in order[:4]) + f"  -> {nominee}")
print(f"The leader became the nominee in {led} of {len(src.PAGES)}, the runner-up in {second}; {absent} wasn't in any poll.")
