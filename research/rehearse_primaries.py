#!/usr/bin/env python3
"""A dress rehearsal for the primary nights, on two real seasons.

    python3 research/rehearse_primaries.py [2020D|2024R] [HALF_LIFE]

Plays the 2020 Democratic and 2024 Republican seasons through the code 2028
will use, from the polls of the time: the evening before each day of voting it
freezes a forecast, that night it takes in the results as the feed would send
them, and at the end it grades every forecast. The model's knowledge of how
states differ comes from the party's other races. Everything is written to a
temporary folder.

HALF_LIFE, in days, overrides params.yaml's half-life of a poll during voting.

Polls: FiveThirtyEight's file of primary polls (CC BY 4.0), through the Internet
Archive, kept in sources/2028/. Results: data/2028/history/primary_results.csv.
"""

import csv
import datetime as dt
import os
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

os.environ["ELECTION"] = "2028"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import elections.one_thread  # noqa: E402,F401
import yaml  # noqa: E402

from elections.journal.primaries import Book, deadline  # noqa: E402
from elections.model import backtest_primaries as B  # noqa: E402
from elections.model import nomination as N  # noqa: E402
from elections.pipeline import fetch  # noqa: E402
from elections.pipeline import primaries as src  # noqa: E402
from elections.pipeline import primary_night as feed  # noqa: E402
from elections.pipeline.president import _date  # noqa: E402

URL = ("https://web.archive.org/web/20250305204638id_/https://projects.fivethirtyeight.com/polls/data/"
       "president_primary_polls_historical.csv")


def polls(race: str) -> dict:
    """{(party, place): [{pollster, end, n, shares}]}: each poll by its
    question with the most candidates, likeliest voters first."""
    path = fetch.fetch_to("fte-primary-polls-2020-2024", URL, "primaries/polls-2020-2024.csv")
    asked, about = defaultdict(dict), {}
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            if r["cycle"] == race[:4] and r["party"][:1] == race[4] and r["pct"]:
                asked[r["question_id"]][r["candidate_name"]] = float(r["pct"])
                about[r["question_id"]] = r
    best = {}
    for q, shares in asked.items():
        r = about[q]
        place = "US" if not r["state"] else src.PLACES.get(r["state"])
        if place is None or len(shares) < 2:
            continue
        k, rank = (r["poll_id"], place), (len(shares), {"lv": 3, "v": 2, "rv": 1}.get(r["population"], 0))
        if k not in best or rank > best[k][0]:
            n = int(float(r["sample_size"])) if r["sample_size"] else None
            best[k] = (rank, {"pollster": r["display_name"] or r["pollster"], "end": _date(r["end_date"]), "n": n, "shares": shares})
    out = defaultdict(list)
    for (_, place), (_, p) in best.items():
        out[race[4], place].append(p)
    return dict(out)


def inputs(race: str, half_life: float | None = None) -> tuple[N.Inputs, dict[tuple, dict], str]:
    """(what the model is given, {(party, state): the real result}, the nominee)"""
    party, asked, history = race[4], polls(race), src.read_results()[race]
    often = Counter(c for v in asked.values() for p in v for c in p["shares"])

    def full(surname: str) -> str:
        """The results table has surnames: whoever was polled most by that name."""
        return max((c for c in often if src.key(src.surname(c)) == src.key(surname)), key=often.get, default=surname)
    once = {c["state"]: c for c in reversed(history)}                 # a state that voted twice: the first time
    spec = {party: {
        "contests": [{"date": c["date"], "state": c["state"], "delegates": sum(c["delegates"].values()) or 25, "caucus": c["caucus"]}
                     for c in sorted(once.values(), key=lambda c: c["date"])],
        "out": {}, "quit": {full(c): d for c, d in src.QUIT[race].items()}, "home": {full(c): s for c, s in src.HOME[race].items()}}}
    p = {**N.params(), **yaml.safe_load(B.OUT.read_text())["fit_without"][race], "newcomer": 0.0}
    if half_life:
        p["half_life_voting"] = half_life
    results = {(party, st): {**c, "shares": {full(k): v for k, v in c["shares"].items()}} for st, c in once.items()}
    return (N.Inputs(spec, asked, p, B.History().states, N.quality_of(asked), seed=int(race[:4])), results,
            full(src.OPEN[race][1]))


def as_the_feed_has_it(state: str, c: dict, party: str) -> dict:
    """A result in civicAPI's words."""
    top = max(c["shares"], key=c["shares"].get)
    return {"type": "President", "province": state, "election_date": c["date"] + "T05:00:00.000Z", "percent_reporting": 100,
            "election_name": f"{state} US President {'Democratic' if party == 'D' else 'Republican'} Primary",
            "candidates": [{"name": k, "votes": round(1000 * v), "winner": k == top} for k, v in c["shares"].items()]}


def rehearse(race: str, half_life: float | None = None, sims: int = 4000, say=print) -> dict:
    party, (inp, results, nominee) = race[4], inputs(race, half_life)
    hour = lambda t, h: (dt.datetime.fromisoformat(t.replace("Z", "+00:00")) + dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    calendar, line = inp.calendar(), []
    with tempfile.TemporaryDirectory() as folder:
        book = Book(Path(folder))
        for date in sorted(set(calendar.values())):
            before = N.estimate(inp, book, src.shift(date, -1), sims)
            if len((before["parties"].get(party) or {}).get("candidates", [])) < 2:
                break                                                 # nobody left to beat
            book.freeze(before, hour(deadline(date), -1))
            races = [as_the_feed_has_it(st, c, party) for (_, st), c in results.items() if c["date"] == date]
            got, odd = feed.parse(races, calendar, {party: inp.names(party)})
            N.report(inp, book, feed.merge(got, {}, calendar), date, hour(deadline(date), 24), 200)
            for x in odd:
                say(f"  ! {x}")
            line.append((date, next((c["most"] for c in before["parties"][party]["candidates"] if c["name"] == nominee), 0.0)))
        out = book.score()
    say(f"{race}: {len(line)} days of voting. {nominee}'s odds of the most delegates, the evening before each: "
        + ", ".join(f"{d[5:]} {x:.0%}" for d, x in line[:12]))
    N.show_scores(out)
    return out


if __name__ == "__main__":
    for r in sys.argv[1:2] or ["2020D", "2024R"]:
        rehearse(r, float(sys.argv[2]) if len(sys.argv) > 2 else None)
