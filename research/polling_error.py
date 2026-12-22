#!/usr/bin/env python3
"""How wrong have presidential polling averages been? 1976-2024.

Compares FiveThirtyEight's state and national averages with the official
results, as two-party margins (100 * (D - R) / (D + R)). Prints the miss on
the eve of each election, then the typical miss by days before it. These are
the numbers in RESEARCH.md; they size the 2028 model's shared error.

    python3 polling_error.py DIR

DIR holds three downloads (not kept in the repo):

  results.csv       MEDSL, U.S. President 1976-2024, CC0
                    https://dataverse.harvard.edu/api/access/datafile/13887042?format=original
  averages_old.csv  538 averages 1968-2016, CC BY 4.0
                    https://raw.githubusercontent.com/fivethirtyeight/data/master/polls/pres_pollaverages_1968-2016.csv
  averages_new.csv  538 averages 2020 and 2024 (via the Internet Archive), CC BY 4.0
                    https://web.archive.org/web/20250306062813id_/https://projects.fivethirtyeight.com/polls/data/presidential_general_averages.csv
"""

import csv
import datetime as dt
import math
import sys
from collections import defaultdict
from pathlib import Path

TICKETS = {1976: ("Carter", "Ford"), 1980: ("Carter", "Reagan"), 1984: ("Mondale", "Reagan"),
           1988: ("Dukakis", "Bush"), 1992: ("Clinton", "Bush"), 1996: ("Clinton", "Dole"),
           2000: ("Gore", "Bush"), 2004: ("Kerry", "Bush"), 2008: ("Obama", "McCain"),
           2012: ("Obama", "Romney"), 2016: ("Clinton", "Trump"), 2020: ("Biden", "Trump"),
           2024: ("Harris", "Trump")}
DAYS = [250, 200, 150, 120, 90, 60, 45, 30, 14, 7, 1]
CLOSE = 10          # a "close" state was decided by under 10 points
REGIONS = {  # Census regions
    "Northeast": "CT ME MA NH RI VT NJ NY PA",
    "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
    "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX",
    "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA"}


def margin(d, r):
    return 100 * (d - r) / (d + r)


def rms(xs):
    return math.sqrt(sum(x * x for x in xs) / len(xs)) if xs else float("nan")


def election_day(year):
    nov1 = dt.date(year, 11, 1)                      # the Tuesday after the first Monday
    return nov1 + dt.timedelta(days=(7 - nov1.weekday()) % 7 + 1)


def results(path):
    """{(year, 'PA'): margin}, {year: national margin}, {'Pennsylvania': 'PA'}"""
    votes, names = defaultdict(lambda: [0, 0]), {"District of Columbia": "DC"}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            names[r["state"].title().replace(" Of ", " of ")] = r["state_po"]
            side = {"DEMOCRAT": 0, "REPUBLICAN": 1}.get(r["party_simplified"])
            if side is not None:
                n = int(float(r["candidatevotes"] or 0))
                votes[int(r["year"]), r["state_po"]][side] += n
                votes[int(r["year"]), "US"][side] += n
    got = {k: margin(*v) for k, v in votes.items() if sum(v)}
    return got, names


def averages(folder):
    """{(year, state name, days before the election): margin}"""
    pair, day_of = defaultdict(dict), {}
    want = set(DAYS) | {0}

    def days_left(year, text):
        if "/" in text:
            m, day, y = map(int, text.split("/"))
            return (election_day(year) - dt.date(y, m, day)).days
        return (election_day(year) - dt.date.fromisoformat(text)).days

    for name, date_col, cand_col, cycles in (
            ("averages_old.csv", "modeldate", "candidate_name", range(1976, 2017, 4)),
            ("averages_new.csv", "date", "candidate", (2020, 2024))):
        with open(folder / name, newline="") as f:
            rows = csv.reader(f)
            col = {c: i for i, c in enumerate(next(rows))}
            # 2020 and 2024 publish the final average as pct_trend_adjusted
            first = "pct_estimate" if name == "averages_old.csv" else "pct_trend_adjusted"
            cyc, day, who, state, pct, alt = (col[c] for c in (
                "cycle", date_col, cand_col, "state", first, "pct_estimate"))
            for r in rows:
                year = int(r[cyc])
                if year not in cycles:
                    continue
                key = year, r[day]
                if key not in day_of:
                    day_of[key] = days_left(*key)
                share = r[pct] or r[alt]
                if day_of[key] not in want or share in ("", "NA"):
                    continue
                for side, surname in enumerate(TICKETS[year]):
                    if surname in r[who]:
                        pair[year, r[state], day_of[key]][side] = float(share)
    return {k: margin(v[0], v[1]) for k, v in pair.items() if len(v) == 2}


def by_region(errors):
    """(sd of the misses states of a region share, sd of what is left), once
    each election's average miss is taken out. errors: {year: {state: miss}}"""
    shared, left = [], []
    for err in errors.values():
        mean = sum(err.values()) / len(err)
        for states in REGIONS.values():
            xs = [err[s] - mean for s in states.split() if s in err]
            if len(xs) < 4:
                continue
            m = sum(xs) / len(xs)
            var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
            shared.append(m * m - var / len(xs))     # less what chance alone would give
            left.append(var)
    return math.sqrt(max(sum(shared) / len(shared), 0)), math.sqrt(sum(left) / len(left))


def main(folder):
    won, names = results(folder / "results.csv")
    avg = averages(folder)
    miss = defaultdict(list)                         # (year, days left) -> [(state, avg, result)]
    for (year, state, left), m in avg.items():
        po = "US" if state == "National" else names.get(state)
        if (year, po) in won:
            miss[year, left].append((po, m, won[year, po]))

    print("The last average before each election (positive miss: the Democrat did better than the polls)")
    print("year  national miss | states  mean miss  rmse  spread around the mean | close states  rmse")
    for year in TICKETS:
        rows = miss[year, 1] or miss[year, 0]
        nat = [w - m for po, m, w in rows if po == "US"]
        err = [w - m for po, m, w in rows if po != "US"]
        close = [w - m for po, m, w in rows if po != "US" and abs(w) < CLOSE]
        mean = sum(err) / len(err)
        print(f"{year}      {nat[0]:+5.1f}     |  {len(err):3d}     {mean:+5.1f}    {rms(err):4.1f}           "
              f"{rms([e - mean for e in err]):4.1f}           |     {len(close):3d}      {rms(close):4.1f}")

    eve = {y: {po: w - m for po, m, w in miss[y, 1] or miss[y, 0] if po != "US"} for y in TICKETS}
    region, rest = by_region({y: e for y, e in eve.items() if y >= 2000})
    print(f"\nSince 2000, on the eve: misses shared by a Census region {region:.1f} points, state by state {rest:.1f}")

    for since in (1976, 2000):
        print(f"\nTypical (rms) miss by days before the election, {since}-2024")
        print("days  national | all states | close states  leader in the average won")
        for left in DAYS:
            rows = [x for y in TICKETS if y >= since for x in miss[y, left]]
            nat = [w - m for po, m, w in rows if po == "US"]
            st = [(m, w) for po, m, w in rows if po != "US"]
            close = [(m, w) for m, w in st if abs(w) < CLOSE]
            hit = sum((m > 0) == (w > 0) for m, w in close) / len(close)
            print(f"{left:4d}    {rms(nat):4.1f}   |    {rms([w - m for m, w in st]):4.1f}    |    "
                  f"{rms([w - m for m, w in close]):4.1f}            {hit:4.0%}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
