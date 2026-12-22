"""What the presidential model is built on (model/president.py):

  data/<election>/races/president.csv   the 56 contests: electoral votes, lean,
                                        share of the national vote, voter traits
  data/<election>/history/results.csv   every state's two-party vote since 1976
  data/<election>/history/averages.csv  our own polling average, replayed on the
                                        campaigns of 2008-2024 at DAYS before
                                        each election (for the backtest)

Sources (`elections pull --only president`):

  results   MIT Election Data and Science Lab, U.S. President 1976-2024 (CC0)
  polls     2016, 2020 and 2024: FiveThirtyEight (CC BY 4.0), the last two
            through the Internet Archive. 2008 and 2012: collected by HuffPost
            Pollster, as published with The Economist's 2020 model; its licence
            doesn't cover other people's data, so only the averages computed
            from them here are kept
  traits    Census Bureau: American Community Survey 2020-2024 (race and
            ethnicity, education) and the 2020 Census (urban population), by its
            API, which needs CENSUS_API_KEY in .env
  districts The Downballot's results by congressional district (see lean.py)
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from urllib.parse import quote

from elections.election import election
from elections.model import pollsters as PQ
from elections.model import polls as P
from elections.model.president import TRAITS, averages
from elections.paths import DATA, RACES, SOURCES
from elections.pipeline import fetch, lean
from elections.pipeline.states import ABBR, STATES

RAW = SOURCES / "president"
HISTORY = DATA / "history"
RESULTS, AVERAGES, CONTESTS = HISTORY / "results.csv", HISTORY / "averages.csv", RACES / "president.csv"
POLLS = DATA / "polls" / "president.csv"      # this election's, once there are nominees
CONTEST_COLS = ["id", "state", "votes", "lean", "share", *TRAITS, "black"]      # black: for primaries.py
AVERAGE_COLS = ["year", "days", "contest", "margin", "var", "n_eff", "n_polls"]

ARCHIVE = "https://web.archive.org/web/"
FILES = {
    "medsl-president": ("results.csv", "https://dataverse.harvard.edu/api/access/datafile/13887042?format=original"),
    "fte-president-polls": ("polls-2020-2024.csv", ARCHIVE + "20250305204637id_/https://projects.fivethirtyeight.com/"
                            "polls/data/president_polls_historical.csv"),
    "fte-president-polls-2016": ("polls-2016.csv", ARCHIVE + "20240918214613id_/https://projects.fivethirtyeight.com/"
                                 "general-model/president_general_polls_2016.csv"),
    "huffpost-polls-2008": ("polls-2008.csv", "https://raw.githubusercontent.com/TheEconomist/us-potus-model/"
                            "master/data/all_polls_2008.csv"),
    "huffpost-polls-2012": ("polls-2012.csv", "https://raw.githubusercontent.com/TheEconomist/us-potus-model/"
                            "master/data/all_polls_2012.csv"),
}
CENSUS = "https://api.census.gov/data/"
ACS = "2024/acs/acs5?get=B03002_001E,B03002_003E,B03002_004E,B15003_001E,B15003_022E,B15003_023E,B15003_024E,B15003_025E"
FIPS = {**lean.FIPS, "DC": "11"}
SPLIT = election.president["by_district"] if election.president else []

DATES = {2008: "2008-11-04", 2012: "2012-11-06", 2016: "2016-11-08", 2020: "2020-11-03", 2024: "2024-11-05"}
DAYS = (1, 7, 14, 30, 60, 90, 120, 150)
HARRIS = "2024-07-21"            # the day Biden withdrew: from here on her polls are the race's


# ------------------------------------------------------------------- pull

def _census(name: str, query: str, *, force: bool = False) -> None:
    """One Census table, kept as sources/<id>/president/<name>.json."""
    path = RAW / f"{name}.json"
    if path.exists() and not force:
        print(f"  cached {fetch.shown(path)}")
        return
    key = os.environ.get("CENSUS_API_KEY", "").strip()
    if not key:
        raise SystemExit("no CENSUS_API_KEY in .env (free: https://api.census.gov/data/key_signup.html)")
    url = f"{CENSUS}{query}&key={key}"
    body = fetch.get(url)
    if not body.startswith(b"["):
        raise SystemExit(f"the Census API refused {fetch.public(url)}: a new key can take a few minutes to work")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    fetch.record(f"census-{name}", url, path)
    print(f"  -> {fetch.shown(path)}")


def pull(force: bool = False) -> None:
    print("president: past results and polls, voter traits")
    if not election.president:
        print("  this election has no presidential race")
        return
    jobs = [(fetch.fetch_to, (name, url, f"president/{file}")) for name, (file, url) in FILES.items()]
    jobs.append((fetch.fetch_to, (f"downballot-pres-by-cd-{lean.LINES}", election.lean["lines"]["url"],
                                  f"lean/{lean.SHEET.name}")))
    jobs += [(_census, ("traits-states", f"{ACS}&for=state:*")),
             (_census, ("urban-states", "2020/dec/dhc?get=P2_001N,P2_002N&for=state:*"))]
    for st in SPLIT:
        where = f"&for={quote('congressional district')}:*&in=state:{FIPS[st]}"
        jobs += [(_census, (f"traits-{st}", ACS + where)),
                 (_census, (f"urban-{st}", "2020/dec/cd118?get=P2_001N,P2_002N" + where))]
    for get, args in jobs:
        try:
            get(*args, force=force)
        except SystemExit as e:
            print(f"  ! {e} — the tables in {fetch.shown(DATA)}/ stand")


# ----------------------------------------------------------------- tables

def _rows(file: str) -> list[dict]:
    with open(RAW / file, newline="", encoding="utf-8-sig", errors="replace") as f:
        return list(csv.DictReader(f))


def _write(path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read_results(path=RESULTS) -> dict[int, dict[str, tuple[int, int]]]:
    """{year: {state: (Democratic votes, Republican votes)}}"""
    out: dict[int, dict] = defaultdict(dict)
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            out[int(r["year"])][r["state"]] = (int(r["d"]), int(r["r"]))
    return dict(out)


def results_table() -> list[dict]:
    votes: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    for r in _rows("results.csv"):
        side = {"DEMOCRAT": 0, "REPUBLICAN": 1}.get(r["party_simplified"])
        if side is not None:
            votes[int(r["year"]), r["state_po"]][side] += int(float(r["candidatevotes"] or 0))
    return [{"year": y, "state": s, "d": d, "r": r} for (y, s), (d, r) in sorted(votes.items())]


def margins(votes: dict[str, tuple[int, int]]) -> tuple[float, dict[str, float]]:
    """The national two-party margin, and each state's margin."""
    nation = P.two_party(sum(d for d, _ in votes.values()), sum(r for _, r in votes.values()))
    return nation, {s: P.two_party(d, r) for s, (d, r) in votes.items()}


def state_table(results: dict, year: int) -> dict[str, dict]:
    """Each state before `year`'s election: its lean (75% the last election,
    25% the one before, against the nation, as in lean.py) and its share of
    the last election's vote."""
    (n1, m1), (n2, m2) = margins(results[year - 4]), margins(results[year - 8])
    cast = {s: sum(v) for s, v in results[year - 4].items()}
    return {s: {"lean": lean.W24 * (m1[s] - n1) + (1 - lean.W24) * (m2[s] - n2),
                "share": cast[s] / sum(cast.values())} for s in m1}


def _census_table(name: str) -> list[dict]:
    head, *body = json.loads((RAW / f"{name}.json").read_text())
    return [dict(zip(head, r)) for r in body]


def traits() -> dict[str, dict]:
    """{contest: {white, black, college, urban}} as shares, for the states, DC and
    the districts of the states that split their votes."""
    of = {code: st for st, code in FIPS.items()}
    out: dict[str, dict] = defaultdict(dict)
    for kind, tables in (("traits", ["states", *SPLIT]), ("urban", ["states", *SPLIT])):
        for t in tables:
            for r in _census_table(f"{kind}-{t}"):
                st, cd = of.get(r["state"]), r.get("congressional district")
                if st is None or (cd is not None and not cd.isdigit()):
                    continue                                   # Puerto Rico; "no district"
                x = out[st if cd is None else f"{st}-{cd}"]
                if kind == "urban":
                    x["urban"] = int(r["P2_002N"]) / int(r["P2_001N"])
                else:
                    x["white"], x["black"] = (int(r[f"B03002_00{i}E"]) / int(r["B03002_001E"]) for i in (3, 4))
                    x["college"] = sum(int(r[f"B15003_0{i}E"]) for i in (22, 23, 24, 25)) / int(r["B15003_001E"])
    return dict(out)


def contests_table() -> list[dict]:
    """The contests of this election, statewide ones first."""
    states, who = state_table(read_results(), election.year), traits()
    sheet = lean.read_downballot(lean.SHEET)
    rows = []
    for st in [*STATES, "DC"]:
        n = election.president["votes"][st]
        parts = sorted(k for k in who if k.startswith(st + "-"))
        rows.append({"id": st, "state": st, "votes": n - len(parts), **states[st], **who[st]})
        cast = {k: (sheet[k]["d24"], sheet[k]["r24"], sheet[k]["d20"], sheet[k]["r20"]) for k in parts}
        for k, (d24, r24, d20, r20) in cast.items():
            rows.append({"id": k, "state": st, "votes": 1, **who[k],
                         "share": states[st]["share"] * (d24 + r24) / sum(v[0] + v[1] for v in cast.values()),
                         "lean": lean.W24 * (P.two_party(d24, r24) - lean.national_margin(2024))
                         + (1 - lean.W24) * (P.two_party(d20, r20) - lean.national_margin(2020))})
    rows.sort(key=lambda r: "-" in r["id"])
    return [{**r, "lean": round(r["lean"], 2), "share": round(r["share"], 6),
             **{t: round(r[t], 4) for t in (*TRAITS, "black")}} for r in rows]


# ------------------------------------------------- past polls, our average

def _date(s: str) -> str:
    m, d, y = (int(x) for x in s.split("/"))
    return dt.date(y if y > 100 else 2000 + y, m, d).isoformat()


def _contest(s: str) -> str:
    """'Pennsylvania', 'PA', 'Maine CD-2', 'U.S.', '' -> 'PA', 'ME-02', 'US'"""
    s = s.strip()
    if s in ("", "U.S.", "--"):
        return "US"
    m = re.fullmatch(r"(Maine|Nebraska) (?:CD-)?(\d)", s)
    if m:
        return f"{ABBR[m[1]]}-0{m[2]}"
    return s if len(s) == 2 else {**ABBR, "District of Columbia": "DC"}.get(s, "")


_POP = {"lv": "LV", "rv": "RV", "a": "A", "v": "V", "Likely Voters": "LV", "Registered Voters": "RV", "Adults": "A"}


def _poll(contest: str, pollster: str, start: str, end: str, n, population: str, d, r, partisan=None):
    try:
        d, r = float(d), float(r)
        n = int(float(n)) if n else None
    except ValueError:
        return None
    if not contest or not pollster or d + r <= 0:
        return None
    return P.Poll(race=contest, pollster=pollster, start=_date(start), end=_date(end), n=n,
                  population=_POP.get(population), partisan=partisan, d=d, r=r, margin=P.two_party(d, r))


def past_polls(year: int) -> list[tuple[P.Poll, str]]:
    """[(poll of the two parties' candidates, the Democrat's surname)]"""
    if year in (2008, 2012):
        dem, rep = ("obama", "mccain") if year == 2008 else ("obama", "romney")
        got = [(_poll(_contest(r["state"]), r["pollster"], r["start.date"], r["end.date"],
                      r["number.of.observations"].replace("NA", ""), r["population"], r[dem], r[rep]), "Obama")
               for r in _rows(f"polls-{year}.csv")]
    elif year == 2016:
        got = [(_poll(_contest(r["state"]), r["pollster"], r["startdate"], r["enddate"], r["samplesize"],
                      r["population"], r["rawpoll_clinton"], r["rawpoll_trump"]), "Clinton")
               for r in _rows("polls-2016.csv") if r["type"] == "polls-only"]     # the file repeats each poll per model
    else:
        # one row per answer; a poll that asked several versions of the
        # question counts once per population, by the one with fewest names
        asked = defaultdict(list)
        for r in _rows("polls-2020-2024.csv"):
            if r["cycle"] == str(year) and r["stage"] == "general":
                asked[r["question_id"], r["population"]].append(r)
        best: dict[tuple, tuple] = {}
        for answers in asked.values():
            by = {a["candidate_name"]: a for a in answers}
            for name in ("Joe Biden", "Kamala Harris"):
                if name in by and "Donald Trump" in by:
                    a, k = by[name], None
                    k = (a["poll_id"], a["population"], a["state"], name)
                    if k not in best or len(answers) < best[k][0]:
                        best[k] = (len(answers), a, by["Donald Trump"]["pct"], name.split()[-1])
        got = [(_poll(_contest(a["state"]), a["display_name"] or a["pollster"], a["start_date"], a["end_date"],
                      a["sample_size"], a["population"], a["pct"], trump,
                      {"DEM": "D", "REP": "R"}.get(a["partisan"])), who) for _, a, trump, who in best.values()]
    return [(p, who) for p, who in got if p is not None]


HALF_LIFE, MAX_AGE = 14, 150


def replay(year: int) -> list[dict]:
    """One past campaign's averages, as they stood on each of DAYS."""
    polls = past_polls(year)
    ratings = PQ.load_ratings(PQ.read_rating_rows(DATA / "pollster_ratings" / "ratings.csv"))
    quality = {P.canonical_pollster(q["pollster"]): q["weight"]
               for q in PQ.quality_table({p.pollster for p, _ in polls}, ratings)}
    rows = []
    for days in DAYS:
        asof = (dt.date.fromisoformat(DATES[year]) - dt.timedelta(days=days)).isoformat()
        since = (dt.date.fromisoformat(asof) - dt.timedelta(days=MAX_AGE)).isoformat()
        nominee = {2020: "Biden", 2024: "Harris" if asof > HARRIS else "Biden"}.get(year)
        if nominee == "Harris":
            since = HARRIS
        now = [p for p, who in polls if since <= p.end <= asof and nominee in (None, who)]
        rows += [{"year": year, "days": days, "contest": c, "margin": round(a["margin"], 3), "var": round(a["var"], 3),
                  "n_eff": round(a["n_eff"], 3), "n_polls": a["n_polls"]}
                 for c, a in sorted(averages(now, P.fit_adjustments(now), asof, quality, HALF_LIFE, MAX_AGE).items())]
    return rows


def build() -> None:
    print("build: the presidential contests")
    if (RAW / "results.csv").exists():
        _write(RESULTS, results_table(), ["year", "state", "d", "r"])
        with ProcessPoolExecutor(3) as pool:
            _write(AVERAGES, [r for rows in pool.map(replay, DATES) for r in rows], AVERAGE_COLS)
        _write(CONTESTS, contests_table(), CONTEST_COLS)
    elif not CONTESTS.exists():
        raise SystemExit("no presidential data — run `elections pull --only president`")
    with open(CONTESTS, newline="") as f:
        rows = list(csv.DictReader(f))
    print(f"✓ {len(rows)} contests, {sum(int(r['votes']) for r in rows)} electoral votes -> {fetch.shown(CONTESTS)}")
