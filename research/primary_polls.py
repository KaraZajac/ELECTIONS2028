#!/usr/bin/env python3
"""How much do presidential primary polls tell you?

Two measurements, from FiveThirtyEight's data. The numbers are in RESEARCH.md.

1. How far off polls in the last three weeks were, on the margin between the
   top two: primaries against general elections.
2. In open races (no sitting president running), how often the leader in
   national polls went on to be the nominee.

    python3 primary_polls.py DIR

DIR holds three downloads (CC BY 4.0, not kept in the repo):

  raw_polls.csv     https://raw.githubusercontent.com/fivethirtyeight/data/master/pollster-ratings/raw_polls.csv
  primary_old.csv   https://raw.githubusercontent.com/fivethirtyeight/data/master/polls/pres_primary_avgs_1980-2016.csv
  primary_new.csv   https://web.archive.org/web/20250306062816id_/https://projects.fivethirtyeight.com/polls/data/presidential_primary_averages.csv
"""

import csv
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

# open race: (first contest, nominee)
RACES = {
    "1980 R": ("1980-01-21", "Reagan"), "1984 D": ("1984-02-20", "Mondale"),
    "1988 D": ("1988-02-08", "Dukakis"), "1988 R": ("1988-02-08", "Bush"),
    "1992 D": ("1992-02-10", "Clinton"), "1996 R": ("1996-02-12", "Dole"),
    "2000 D": ("2000-01-24", "Gore"), "2000 R": ("2000-01-24", "Bush"),
    "2004 D": ("2004-01-19", "Kerry"), "2008 D": ("2008-01-03", "Obama"),
    "2008 R": ("2008-01-03", "McCain"), "2012 R": ("2012-01-03", "Romney"),
    "2016 D": ("2016-02-01", "Clinton"), "2016 R": ("2016-02-01", "Trump"),
    "2020 D": ("2020-02-03", "Biden"), "2024 R": ("2024-01-15", "Trump")}
DAYS = [75, 30, 1, -40]          # before the first contest; -40 is 40 days into voting


def poll_misses(path):
    seen, miss = set(), defaultdict(list)
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r["type_simple"] not in ("Pres-P", "Pres-G") or int(r["cycle"]) < 2000:
                continue
            key = r["race_id"], r["pollster"], r["polldate"]
            try:
                off = abs(float(r["margin_poll"]) - float(r["margin_actual"]))
                left = float(r["time_to_election"])
            except ValueError:
                continue
            if key in seen or not 0 <= left <= 21:
                continue
            seen.add(key)
            kind = "General election" if r["type_simple"] == "Pres-G" else (
                "Democratic primaries" if r["cand1_party"].upper().startswith("D") else "Republican primaries")
            miss[kind].append(off)
    return miss


def national(folder):
    """{(race, days before the first contest): {candidate: share}}"""
    got = defaultdict(dict)

    def take(race, day, who, share):
        if race in RACES and share not in ("", "NA"):
            left = (dt.date.fromisoformat(RACES[race][0]) - dt.date.fromisoformat(day)).days
            if left in DAYS:
                got[race, left][who] = float(share)

    with open(folder / "primary_old.csv", newline="") as f:
        rows = csv.reader(f)
        col = {c: i for i, c in enumerate(next(rows))}
        race, state, day, who, share, plain = (col[c] for c in (
            "race", "state", "modeldate", "candidate_name", "pct_trend_adjusted", "pct_estimate"))
        for r in rows:
            if r[state] == "National":
                take(f"{r[race][:4]} {r[race][4:]}", r[day], r[who], r[share] or r[plain])
    with open(folder / "primary_new.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["state"] == "National":
                take(f"{r['cycle']} {r['party'][0]}", r["date"], r["candidate"],
                     r["pct_trend_adjusted"] or r["pct_estimate"])
    return got


def main(folder):
    print("Average miss on the margin, polls in the last three weeks, 2000 on")
    for kind, xs in sorted(poll_misses(folder / "raw_polls.csv").items()):
        xs.sort()
        print(f"  {kind:21s} {sum(xs) / len(xs):4.1f} points  (one in ten over {xs[int(len(xs) * .9)]:.0f}; {len(xs)} polls)")

    polls = national(folder)
    print("\nDid the national leader become the nominee? Open races since 1980")
    for left in DAYS:
        lead = {race: max(polls[race, left].items(), key=lambda kv: kv[1]) for race in RACES if polls.get((race, left))}
        won = {race: RACES[race][1] in who for race, (who, _) in lead.items()}
        when = f"{left} days before the first contest" if left > 0 else f"{-left} days after it"
        print(f"  {when:34s} {sum(won.values()):2d} of {len(won)}")
        if left == 30:
            for name, test in (("leader at 40% or more", lambda s: s >= 40), ("leader below 40%", lambda s: s < 40)):
                some = [race for race in lead if test(lead[race][1])]
                print(f"      {name:30s} {sum(won[r] for r in some):2d} of {len(some)}: "
                      + ", ".join(f"{r} {lead[r][1]:.0f}{'' if won[r] else ' (lost)'}" for r in some))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
