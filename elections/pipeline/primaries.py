"""What the primary model is built on (model/primaries.py).

This election's, from curated/<election>/primaries.yaml (the calendar, who is
out, home states) and VoteHub's polls (CC BY 4.0):

  data/<election>/polls/primaries.csv            every poll of a primary

And the past, for the backtest:

  data/<election>/history/primary_results.csv    each state's vote in the seven
                                                 open primaries of 2008-2024
  data/<election>/history/primary_averages.csv   polling averages of 17 primaries
                                                 since 1980: the nation's every
                                                 day, the states' on the days the
                                                 backtest looks at (looks())

Sources (`elections pull --only primaries`): Wikipedia's results pages, each
pinned to a revision (CC BY-SA 4.0), and FiveThirtyEight's primary averages
(CC BY 4.0; the 2020 and 2024 ones through the Internet Archive).
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import unicodedata
from collections import defaultdict

import yaml

from elections.election import election
from elections.paths import DATA, SOURCES
from elections.pipeline import excluded, fetch, votehub, wiki
from elections.pipeline.htmltable import extract_tables
from elections.pipeline.states import ABBR
from elections.pipeline.wikipolls import MONTHS

RAW = SOURCES / "primaries"
POLLS, VOTEHUB = DATA / "polls" / "primaries.csv", RAW / "votehub.json"
POLL_COLS = ["race", "place", "pollster", "start", "end", "n", "population", "candidate", "share", "source", "url"]
# the longer names first: Washington, D.C. isn't Washington
PLACES = dict(sorted({**ABBR, "District of Columbia": "DC", "Washington, D.C.": "DC", "Washington D.C.": "DC"}.items(),
                     key=lambda kv: -len(kv[0])))
RESULTS, AVERAGES = DATA / "history" / "primary_results.csv", DATA / "history" / "primary_averages.csv"
RESULT_COLS = ["race", "date", "state", "caucus", "candidate", "share", "delegates"]
AVERAGE_COLS = ["race", "day", "place", "candidate", "share"]

ARCHIVE = "https://web.archive.org/web/20250306062816id_/https://projects.fivethirtyeight.com/polls/data/"
FILES = {
    "fte-primary-averages-1980-2016": ("averages-1980-2016.csv", "https://raw.githubusercontent.com/fivethirtyeight/"
                                       "data/master/polls/pres_primary_avgs_1980-2016.csv"),
    "fte-primary-averages-2020-2024": ("averages-2020-2024.csv", ARCHIVE + "presidential_primary_averages.csv"),
}
# race -> (page, revision, which table on it)
PAGES = {
    "2008D": ("Results of the 2008 Democratic Party presidential primaries", 1392012615, 5),
    "2008R": ("Results of the 2008 Republican Party presidential primaries", 1382547773, 5),
    "2012R": ("Results of the 2012 Republican Party presidential primaries", 1387488076, 7),
    "2016D": ("Results of the 2016 Democratic Party presidential primaries", 1381715075, 3),
    "2016R": ("Results of the 2016 Republican Party presidential primaries", 1390237499, 6),
    "2020D": ("Results of the 2020 Democratic Party presidential primaries", 1388566610, 4),
    "2024R": ("Results of the 2024 Republican Party presidential primaries", 1307574662, 5),
}
# Caucuses the 2024 page doesn't mark as such.
CAUCUSES = {"2024R": {"IA", "ID", "MO", "ND", "UT", "HI", "AK"}}
# Open races (no sitting president running) with averages: first contest, nominee.
OPEN = {
    "1980R": ("1980-01-21", "Reagan"), "1984D": ("1984-02-20", "Mondale"), "1988D": ("1988-02-08", "Dukakis"),
    "1988R": ("1988-02-08", "Bush"), "1992D": ("1992-02-10", "Clinton"), "1996R": ("1996-02-12", "Dole"),
    "2000D": ("2000-01-24", "Gore"), "2000R": ("2000-01-24", "Bush"), "2004D": ("2004-01-19", "Kerry"),
    "2008D": ("2008-01-03", "Obama"), "2008R": ("2008-01-03", "McCain"), "2012R": ("2012-01-03", "Romney"),
    "2016D": ("2016-02-01", "Clinton"), "2016R": ("2016-02-01", "Trump"), "2020D": ("2020-02-03", "Biden"),
    "2024R": ("2024-01-15", "Trump")}
# When candidates withdrew once voting was near or under way. 2012, 2016
# (Republicans) and 2020 are on the results pages; the others are on the
# candidates' own.
QUIT = {
    "2008D": {"Dodd": "2008-01-03", "Biden": "2008-01-03", "Richardson": "2008-01-10", "Kucinich": "2008-01-24",
              "Edwards": "2008-01-30", "Clinton": "2008-06-07"},
    "2008R": {"Hunter": "2008-01-19", "Thompson": "2008-01-22", "Giuliani": "2008-01-30", "Romney": "2008-02-07",
              "Huckabee": "2008-03-04", "Paul": "2008-06-12"},
    "2012R": {"Bachmann": "2012-01-04", "Huntsman": "2012-01-16", "Perry": "2012-01-19", "Santorum": "2012-04-10",
              "Gingrich": "2012-05-02"},
    "2016D": {"O'Malley": "2016-02-01"},
    "2016R": {"Huckabee": "2016-02-01", "Santorum": "2016-02-01", "Paul": "2016-02-03", "Christie": "2016-02-10",
              "Fiorina": "2016-02-10", "Bush": "2016-02-20", "Carson": "2016-03-04", "Rubio": "2016-03-15",
              "Cruz": "2016-05-03", "Kasich": "2016-05-04"},
    "2020D": {"Yang": "2020-02-11", "Bennet": "2020-02-11", "Patrick": "2020-02-12", "Steyer": "2020-02-29",
              "Buttigieg": "2020-03-01", "Klobuchar": "2020-03-02", "Bloomberg": "2020-03-04", "Warren": "2020-03-05",
              "Gabbard": "2020-03-19", "Sanders": "2020-04-08"},
    "2024R": {"Christie": "2024-01-10", "Ramaswamy": "2024-01-15", "Hutchinson": "2024-01-16", "DeSantis": "2024-01-21",
              "Haley": "2024-03-06"}}
# The state each main candidate had represented or governed (or lived in).
HOME = {
    "2008D": {"Obama": "IL", "Clinton": "NY", "Edwards": "NC"},
    "2008R": {"McCain": "AZ", "Romney": "MA", "Huckabee": "AR", "Giuliani": "NY", "Paul": "TX", "Thompson": "TN"},
    "2012R": {"Romney": "MA", "Santorum": "PA", "Gingrich": "GA", "Paul": "TX", "Perry": "TX"},
    "2016D": {"Sanders": "VT", "Clinton": "NY"},
    "2016R": {"Trump": "NY", "Cruz": "TX", "Rubio": "FL", "Kasich": "OH", "Bush": "FL"},
    "2020D": {"Biden": "DE", "Sanders": "VT", "Warren": "MA", "Buttigieg": "IN", "Klobuchar": "MN", "Bloomberg": "NY"},
    "2024R": {"Haley": "SC", "DeSantis": "FL", "Trump": "FL"}}


def definition() -> dict:
    """curated/<election>/primaries.yaml: {'D': {contests, out, quit, home, also}, 'R': …}"""
    path = election.dir / "primaries.yaml"
    return yaml.safe_load(path.read_text()) if path.exists() else {}


def pull_polls() -> bool:
    """Fetch VoteHub's primary polls. False if it couldn't be done."""
    try:
        votehub.download(VOTEHUB, ["presidential-primary"], "votehub-primary-polls")
    except (SystemExit, ValueError, KeyError, TypeError) as e:
        print(f"  ! {e} — keeping the polls already in the data")
        return False
    return True


def pull(force: bool = False) -> None:
    print("primaries: this election's polls, past results by state, past averages")
    if definition() and (force or not VOTEHUB.exists()):
        pull_polls()
    for name, (file, url) in FILES.items():
        try:
            fetch.fetch_to(name, url, f"primaries/{file}", force=force)
        except SystemExit as e:
            print(f"  ! {e} — the tables in {fetch.shown(DATA)}/ stand")
    for title, revision, _ in PAGES.values():
        if force or not (wiki.WIKI_DIR / f"{wiki.slug(title)}.json").exists():
            wiki.fetch_page(title, oldid=revision)


# ---------------------------------------------------------------- results

def surname(name: str) -> str:
    """'Hillary Rodham Clinton', 'Jon M. Huntsman, Jr.', 'Nikki Haley (withdrawn)'"""
    return re.sub(r"\(.*?\)|\[.*?\]|,? [JS]r\.?$", "", name.strip()).strip().rstrip(",").split()[-1]


def _state(cell: str) -> tuple[str | None, str]:
    """'Iowa[B] Nonbinding precinct caucuses' -> ('IA', 'nonbinding precinct caucuses')"""
    cell = re.sub(r"\[.*?\]", "", cell).strip()
    for name, state in PLACES.items():
        if cell.startswith(name):
            return state, cell[len(name):].strip().lower()
    return None, ""


def _day(cell: str, year: int) -> str | None:
    m = re.match(r"([A-Z][a-z]+)\.? (\d+)", cell)
    month = MONTHS.get(m[1].lower()) if m else None
    return dt.date(year, month, int(m[2])).isoformat() if month else None


def _cell(text: str) -> tuple[float | None, int | None, int]:
    """'46% (99 delegates) (1,079,870 votes)' -> (46.0, 1079870, 99)"""
    pct = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    votes = re.search(r"([\d,]+)\s*votes", text)
    won = re.search(r"([\d,]+)\s*delegates?", text)
    number = lambda m: int(m[1].replace(",", "")) if m else None
    return (float(pct[1]) if pct else None), number(votes), number(won) or 0


def parse_results(race: str, grid: list[list[str]]) -> list[dict]:
    """The contests in one page's table: every state's vote, shares of the
    candidates listed (from vote counts where the table has them)."""
    year = int(race[:4])
    if race == "2016D":                            # votes in columns 6-7, pledged delegates in 8 and 11
        names = {6: "Clinton", 7: "Sanders"}
    else:
        skip = re.compile(r"$|Total|Other|Pledged|Uncommitted|Date|Event|Contest|Location|Delegates|Candidates")
        names = {i: surname(h) for i, h in enumerate(grid[0]) if not skip.match(h)}
    out = []
    for row in grid[1:]:
        day = _day(row[0], year)
        state, kind = next((x for x in map(_state, row[1:3]) if x[0]), (None, ""))
        if day is None or state is None:
            continue
        kind = row[5].lower() if race == "2016D" else kind
        got = {}
        for i, name in names.items():
            pct, votes, won = _cell(row[i] if i < len(row) else "")
            if race == "2008D":                    # '[ 16 ] 38%', '69 73 55%': the last bare number is the final count
                bare = re.findall(r"\b(\d+)\b(?!%)", row[i])
                won = int(bare[-1]) if bare else 0
            elif race == "2016D":
                n = row[{6: 8, 7: 11}[i]]
                won = int(n) if n.isdigit() else 0
            if pct is not None:
                got[name] = (pct, votes, won)
        if len(got) < 2:
            continue
        use = 1 if all(v[1] is not None for v in got.values()) and sum(v[1] for v in got.values()) else 0
        total = sum(v[use] for v in got.values())
        if total:
            caucus = "caucus" in kind or "convention" in kind or state in CAUCUSES.get(race, ())
            out.append({"race": race, "date": day, "state": state, "caucus": "yes" if caucus else "",
                        "shares": {c: 100 * v[use] / total for c, v in got.items()},
                        "delegates": {c: v[2] for c, v in got.items()}})
    return out


def results_table() -> list[dict]:
    rows = []
    for race, (title, _, index) in PAGES.items():
        page = wiki.fetch_page(title, max_age_hours=None)
        grid = next(t for t in extract_tables(page["html"]) if t.index == index).texts()
        for c in parse_results(race, grid):
            rows += [{**c, "candidate": k, "share": round(v, 2), "delegates": c["delegates"][k]}
                     for k, v in c["shares"].items()]
    return rows


def read_results() -> dict[str, list[dict]]:
    """{race: [{date, state, caucus, shares, delegates}]}, in the order voted"""
    by: dict[tuple, dict] = {}
    with open(RESULTS, newline="") as f:
        for r in csv.DictReader(f):
            c = by.setdefault((r["race"], r["date"], r["state"], r["caucus"]), {
                "date": r["date"], "state": r["state"], "caucus": r["caucus"] == "yes", "shares": {}, "delegates": {}})
            c["shares"][r["candidate"]] = float(r["share"])
            c["delegates"][r["candidate"]] = int(r["delegates"])
    out = defaultdict(list)
    for (race, *_), c in sorted(by.items()):
        out[race].append(c)
    return dict(out)


# --------------------------------------------------------------- averages

def shift(day: str, days: int) -> str:
    return (dt.date.fromisoformat(day) + dt.timedelta(days=days)).isoformat()


def looks(contests: list[dict]) -> dict[str, str]:
    """The days the backtest forecasts a season from. Super Tuesday is the day
    most states vote; "after" means that night, with the results in."""
    days = sorted({c["date"] for c in contests})
    big = max(days, key=lambda d: sum(c["date"] == d for c in contests))
    return {"90 days before": shift(days[0], -90), "30 days before": shift(days[0], -30),
            "eve of the first contest": shift(days[0], -1), "after 1 day of voting": days[0],
            "after 2": days[1], "after 4": days[3], "eve of Super Tuesday": shift(big, -1), "after it": big}


def averages_table(results: dict[str, list[dict]]) -> list[dict]:
    """The nation's average every day, and each state's on its own eve and on
    looks(). Candidates under 0.5% are left out."""
    want = defaultdict(set)
    for race, contests in results.items():
        for c in contests:
            want[race, c["state"]] |= {shift(c["date"], -1), *looks(contests).values()}
    rows = {}
    for file, race_of, day, name in (
            ("averages-1980-2016.csv", lambda r: r["race"], "modeldate", "candidate_name"),
            ("averages-2020-2024.csv", lambda r: r["cycle"] + r["party"][0], "date", "candidate")):
        with open(RAW / file, newline="") as f:
            for r in csv.DictReader(f):
                race, share = race_of(r), r["pct_trend_adjusted"] or r["pct_estimate"]
                place = "US" if r["state"] == "National" else PLACES.get(r["state"], "")
                if race not in OPEN or not place or share in ("", "NA") or float(share) < 0.5:
                    continue
                if place == "US" or r[day] in want[race, place]:
                    rows[race, r[day], place, surname(r[name])] = round(float(share), 1)
    return [dict(zip(AVERAGE_COLS, (*k, v))) for k, v in sorted(rows.items())]


def read_averages() -> dict[str, dict[str, dict[str, dict[str, float]]]]:
    """{race: {place: {day: {candidate: share}}}}"""
    out: dict = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    with open(AVERAGES, newline="") as f:
        for r in csv.DictReader(f):
            out[r["race"]][r["place"]][r["day"]][r["candidate"]] = float(r["share"])
    return out


def _write(path, rows: list[dict], cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def key(name: str) -> str:
    """One spelling per candidate: 'Ocasio Cortez' and 'Ocasio-Cortez', 'J. B.' and 'JB'"""
    plain = unicodedata.normalize("NFKD", name).lower().replace("-", " ")
    plain = " ".join(re.sub(r"[^a-z ]", "", plain).split())
    return re.sub(r"^(?:[a-z] ){2,}", lambda m: m[0].replace(" ", "") + " ", plain)


def spellings(party: dict, polled=()) -> dict[str, str]:
    """{key: the name as we write it}, for everyone in the polls or in a
    party's part of primaries.yaml, whose `also` lists other spellings."""
    also = party.get("also") or {}
    return ({key(n): n for n in (*polled, *party["out"], *party["home"])}
            | {key(other): n for n, others in also.items() for other in (n, *others)})


def polls_table(items: list[dict], spelled: dict[str, dict[str, str]]) -> list[dict]:
    """VoteHub's primary polls, one row per candidate, names as each party's
    `spelled` (spellings()) has them. A poll that asked several ways counts by
    the question with the most candidates: the whole field, not a
    head-to-head. One filed under the wrong party, by its names, is left out."""
    spelled = {party: dict(spelled.get(party) or {}) for party in "DR"}
    ours = {party: set(names) for party, names in spelled.items()}
    best: dict[tuple, dict] = {}
    for p in items:
        m = re.fullmatch(r"(\d{4})(?: (.+))? (Democratic|Republican)", (p.get("subject") or "").strip())
        if not m or m[1] != str(election.year):
            continue
        place = "US" if m[2] is None else PLACES.get(m[2])
        answers = [a for a in p.get("answers") or [] if a.get("choice") and isinstance(a.get("pct"), (int, float))
                   and not votehub.UNDECIDED.search(a["choice"]) and not re.match(r"other|someone|none|would", a["choice"], re.I)]
        if place is None or len(answers) < 3 or excluded.match(p.get("pollster") or ""):
            continue
        fits = {party: sum(key(a["choice"]) in names for a in answers) for party, names in ours.items()}
        if fits[m[3][0]] < max(fits.values()):
            print(f"  ! {p.get('pollster')}, {p.get('end_date')}: filed as {m[3]}, but the names are the other party's; left out")
            continue
        k = (m[3][0], place, p.get("pollster"), p.get("start_date"), p.get("end_date"), p.get("population"))
        if k not in best or len(answers) > len(best[k]["answers"]):
            best[k] = {**p, "answers": answers}
    rows = []
    for (party, place, *_), p in best.items():
        for a in p["answers"]:
            name = spelled[party].setdefault(key(a["choice"]), a["choice"])
            rows.append({"race": f"{election.year}{party}", "place": place, "pollster": p["pollster"],
                         "start": p["start_date"], "end": p["end_date"], "n": p.get("sample_size") or "",
                         "population": votehub.POPULATION.get((p.get("population") or "").lower(), ""),
                         "candidate": name, "share": a["pct"], "source": f"votehub:{p['id']}", "url": p.get("url") or ""})
    return sorted(rows, key=lambda r: (r["race"], r["place"], r["end"], r["pollster"], r["source"], -r["share"]))


def read_polls() -> dict[tuple[str, str], list[dict]]:
    """{(party, place): [{pollster, end, n, shares}]}"""
    by: dict[tuple, dict] = {}
    if POLLS.exists():
        with open(POLLS, newline="") as f:
            for r in csv.DictReader(f):
                p = by.setdefault((r["race"][-1], r["place"], r["source"]), {
                    "pollster": r["pollster"], "end": r["end"], "n": int(r["n"]) if r["n"] else None, "shares": {}})
                p["shares"][r["candidate"]] = float(r["share"])
    out = defaultdict(list)
    for (party, place, _), p in by.items():
        out[party, place].append(p)
    return dict(out)


def believable(rows: list[dict], path=POLLS) -> int:
    """How many polls a new table has. One that has lost a tenth of the polls
    of the last one is a list cut short, not news: nobody would see the
    website's averages change for no reason."""
    ids = lambda table: {(r["race"], r["place"], r["source"]) for r in table}
    had, has = 0, len(ids(rows))
    if path.exists():
        with open(path, newline="") as f:
            had = len(ids(csv.DictReader(f)))
    if has < 0.9 * had:
        raise SystemExit(f"VoteHub lists {has} primary polls, and there were {had}: the old table stands. If the new list "
                         f"is right, delete {fetch.shown(path)} and build again")
    return has


def build() -> None:
    if VOTEHUB.exists() and (d := definition()):
        rows = polls_table(json.loads(VOTEHUB.read_text()), {party: spellings(p) for party, p in d.items()})
        n = believable(rows)
        _write(POLLS, rows, POLL_COLS)
        print(f"build: {n} primary polls -> {fetch.shown(POLLS)}")
    print("build: past primaries")
    if not (RAW / "averages-2020-2024.csv").exists():
        if RESULTS.exists():
            return print("  no downloads — the committed tables stand")
        raise SystemExit("no past primaries — run `elections pull --only primaries`")
    _write(RESULTS, results_table(), RESULT_COLS)
    results = read_results()
    _write(AVERAGES, averages_table(results), AVERAGE_COLS)
    print("✓ " + ", ".join(f"{k} {len(v)}" for k, v in results.items()) + f" contests -> {fetch.shown(RESULTS)}")
