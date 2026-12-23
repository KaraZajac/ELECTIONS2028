"""Past races for Congress and governor: what the forecasts of those learn
from (model/backtest_congress.py).

  data/<election>/history/house.csv       every contested House district, 2016-2026
  data/<election>/history/statewide.csv   every Senate and governor race, 2014-2026
  data/<election>/history/race_polls.csv  their polls, and the generic ballot's

Sources (`elections pull --only congress`):

  House       results: the FEC's, 2016-2022. It hasn't published 2024's: those
              come from the table in Wikipedia's article on that year's House
              elections, and who was on the ballot from the FEC
              money: the FEC's summaries of every candidate's cycle
              lean: The Downballot's presidential results by district (lean.py
              says how they may be used)
              ratings: Wikipedia's tables of each year's last ones
  statewide   Wikipedia's page of each race (CC BY-SA 4.0): result, polls,
              ratings, incumbent
  generic     FiveThirtyEight's polls, 2018-2024 (CC BY 4.0), by the Internet
  ballot      Archive
  the last    data/<its id>/, as this project's forecast before this one had it,
  election    and its final scorecard for the results (`last` in the definition)

Left out: races that weren't one Democrat against one Republican (an
independent can take the Democrat's place in a statewide one), and Louisiana's,
which used to begin with everyone on one ballot.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
import re
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import yaml

from elections.election import election
from elections.model import ratings as R
from elections.model.polls import two_party
from elections.paths import DATA, ROOT, SOURCES
from elections.pipeline import fetch, finance, lean, wiki
from elections.pipeline import racepage as rp
from elections.pipeline import races as racemod
from elections.pipeline.htmltable import extract_tables
from elections.pipeline.president import RESULTS, _write
from elections.pipeline.states import ABBR, STATES
from elections.pipeline.xlsx import sheet_names, xlsx_rows

RAW, HISTORY = SOURCES / "history", DATA / "history"
HOUSE, STATEWIDE, POLLS = HISTORY / "house.csv", HISTORY / "statewide.csv", HISTORY / "race_polls.csv"
HOUSE_COLS = ["year", "district", "margin", "lean", "incumbent", "money", "rating", "last", "d_id", "r_id"]
STATE_COLS = ["id", "year", "chamber", "state", "d", "d_party", "r", "margin", "lean", "incumbent", "rating", "last", "source"]
POLL_COLS = ["race", "pollster", "partisan", "start", "end", "n", "population", "d", "r"]

DAY = {2014: "2014-11-04", 2016: "2016-11-08", 2018: "2018-11-06", 2020: "2020-11-03", 2022: "2022-11-08",
       2024: "2024-11-05", 2025: "2025-11-04"}
HOUSE_YEARS = [2016, 2018, 2020, 2022, 2024]
# States whose House map wasn't the one of two years before.
REDRAWN = {2016: set(STATES), 2018: {"PA"}, 2020: {"NC"}, 2022: set(STATES), 2024: {"AL", "GA", "LA", "NC", "NY"}}
LAST = election.last
if LAST:                         # its races come last, from its own data
    OWN = ROOT / "data" / LAST["id"]
    DAY[LAST["year"]] = LAST["day"]
    HOUSE_YEARS.append(LAST["year"])
    REDRAWN[LAST["year"]] = set(LAST["redrawn"])
KEEP = 240                       # days before its election that a poll is still kept

# ------------------------------------------------------------------- pull

SHEET = "https://docs.google.com/spreadsheets/d/{}/export?format=csv&gid={}"
FEC = "https://www.fec.gov/"
FILES = {
    **{f"fec-results-{y}": (f"{FEC}documents/{n}/federalelections{y}.xlsx", f"federalelections{y}.xlsx")
       for y, n in ((2016, 1890), (2018, 2706), (2020, 4228), (2022, 5676))},
    "fec-ballot-2024": (f"{FEC}documents/5548/2024congressgecands.xlsx", "2024congressgecands.xlsx"),
    **{f"fec-weball{y % 100}": (f"{FEC}files/bulk-downloads/{y}/weball{y % 100}.zip", f"weball{y % 100}.zip")
       for y in HOUSE_YEARS},
    "downballot-pres-2018-lines": (SHEET.format("1zLNAuRqPauss00HDz4XbTH2HqsCzMe0pR8QmD1K8jk8", 0),
                                   "downballot-pres-2018-lines.csv"),
    "downballot-pres20-2022-lines": (SHEET.format("1CKngqOp8fzU22JOlypoxNsxL6KSAH920Whc-rd7ebuM", 1913458313),
                                     "downballot-pres20-2022-lines.csv"),
    "downballot-pres-2024-lines": (SHEET.format("1ng1i_Dm_RMDnEvauH44pgE6JCUsapcuu8F2pCfeLWFo", 1491069057),
                                   "downballot-pres-2024-lines.csv"),
    "fte-generic-ballot-historical": ("https://web.archive.org/web/20250305204633id_/https://projects.fivethirtyeight.com/"
                                      "polls/data/generic_ballot_polls_historical.csv",
                                      "fte-generic-ballot-polls-historical.csv"),
    **({f"scorecard-{LAST['id']}": (LAST["scorecard"], f"scorecard-{LAST['id']}.yaml")} if LAST else {}),
}
ARTICLE_2024 = "2024 United States House of Representatives elections"
RATED = "{} United States House of Representatives election ratings"

CLASS = {
    1: "AZ CA CT DE FL HI IN ME MD MA MI MN MS MO MT NE NV NJ NM NY ND OH PA RI TN TX UT VT VA WA WV WI WY",
    2: "AL AK AR CO DE GA ID IL IA KS KY LA ME MA MI MN MS MT NE NH NJ NM NC OK OR RI SC SD TN TX VA WV WY",
    3: "AL AK AZ AR CA CO CT FL GA HI ID IL IN IA KS KY LA MD MO NV NH NY NC ND OH OK OR PA SC SD UT VT WA WI",
}
SENATE = {2014: 2, 2016: 3, 2018: 1, 2020: 2, 2022: 3, 2024: 1}
SPECIAL = {2014: "HI OK SC", 2018: "MN MS", 2020: "AZ GA", 2022: "OK", 2024: "NE"}
GOV36 = "AL AK AZ AR CA CO CT FL GA HI ID IL IA KS ME MD MA MI MN NE NV NH NM NY OH OK OR PA RI SC SD TN TX VT WI WY"
GOV11 = "DE IN MO MT NH NC ND UT VT WA WV"
GOVERNOR = {2014: GOV36, 2016: GOV11, 2018: GOV36, 2020: GOV11, 2022: GOV36, 2024: GOV11, 2025: "NJ VA"}


def pages() -> list[tuple[str, int, str, str, str]]:
    """(id, year, chamber, state, title) of every statewide race's page, but for the last election's."""
    out = []
    for y in GOVERNOR:
        out += [(f"senate:{s}:{y}", y, "senate", s, f"{y} United States Senate election in {STATES[s]}")
                for s in (CLASS[SENATE[y]].split() if y in SENATE else [])]
        out += [(f"senate:{s}-special:{y}", y, "senate", s, f"{y} United States Senate special election in {STATES[s]}")
                for s in SPECIAL.get(y, "").split()]
        out += [(f"governor:{s}:{y}", y, "governor", s, f"{y} {STATES[s]} gubernatorial election") for s in GOVERNOR[y].split()]
    return out + [("governor:OR-special:2016", 2016, "governor", "OR", "2016 Oregon gubernatorial special election")]


def pull(force: bool = False) -> None:
    print("congress: past House, Senate and governor races")
    for name, (url, file) in FILES.items():
        try:
            fetch.fetch_to(name, url, f"history/{file}", force=force)
        except SystemExit as e:
            print(f"  ! {e} — the tables in {fetch.shown(HISTORY)}/ stand")
    # a year after an election its pages hardly change, so these are never fetched twice
    for title in [ARTICLE_2024, *(RATED.format(y) for y in HOUSE_YEARS[:-1]), *(p[-1] for p in pages())]:
        try:
            wiki.fetch_page(title, max_age_hours=None)
        except SystemExit as e:
            print(f"  ! {e}")


# ------------------------------------------------------------------ House

# Two-party votes for president, for lean: a district against the nation.
NATION = {2008: (69_498_516, 59_948_323), 2012: (65_915_795, 60_933_504), 2016: (65_853_514, 62_984_828),
          2020: lean.NATIONAL[2020]}
PARTY = {"D": "D", "DFL": "D", "DEM": "D", "DNL": "D", "R": "R", "REP": "R", "GOP": "R"}


def _num(x: str) -> float | None:
    try:
        return float((x or "").replace(",", "").replace("%", ""))
    except ValueError:
        return None


def label(state: str, district: str) -> str:
    return f"{state}-" + ("AL" if district in ("00", "0", "at-large") else f"{int(district):02d}")


def _district(cell: str) -> str | None:
    """'New York 19' or 'Alaska at-large' -> 'NY-19', 'AK-AL'."""
    m = re.match(r"^(.+?)\s(\d+|at-large)", cell)
    return label(ABBR[m[1]], m[2]) if m and m[1] in ABBR else None


def house_lean(year: int) -> dict[str, float]:
    """{district: its last two presidential results against the nation's, the
    last one counting three quarters (alone where the other isn't known)}, on
    the map of that year's House election."""
    file, cols = {2016: ("-2018", (5, 7)), 2018: ("-2018", (3, 5)), 2020: ("-2018", (3, 5)), 2022: ("20-2022", (3, None)),
                  2024: ("-2024", (10, None))}[year]              # where its Democratic columns are, the last election's first
    last = (year - 1) // 4 * 4                 # the presidential election before this one
    unlike = {2016: "PA", 2020: "NC"}.get(year)          # the sheet has a newer, or an older, map there
    out = {}
    with open(RAW / f"downballot-pres{file}-lines.csv", newline="") as f:
        for r in csv.reader(f):
            if not r or not re.fullmatch(r"[A-Z]{2}-(AL|\d\d)", r[0]) or r[0][:2] == unlike:
                continue
            at = [None if c is None or None in (d := _num(r[c]), x := _num(r[c + 1])) else
                  two_party(d, x) - two_party(*NATION[last - 4 * i]) for i, c in enumerate(cols)]
            if at[0] is not None:
                out[r[0]] = at[0] if at[1] is None else lean.W24 * at[0] + (1 - lean.W24) * at[1]
    return out


def money(year: int) -> dict[str, float]:
    """{FEC candidate id: what individuals gave over the cycle}"""
    with zipfile.ZipFile(RAW / f"weball{year % 100}.zip") as z:
        text = io.TextIOWrapper(z.open(z.namelist()[0]), encoding="latin-1").read()
    at = finance.COLS.index("TTL_INDIV_CONTRIB")
    return {p[0]: _num(p[at]) or 0.0 for p in (line.split("|") for line in text.splitlines()) if len(p) > at}


def house_ratings(year: int) -> dict[str, float]:
    """{district: the average of Cook's, Inside Elections' and Sabato's last
    ratings, 3 safe for the Democrat to -3}. The tables have only the
    districts somebody rated competitive; the rest were safe."""
    page = wiki.fetch_page(RATED.format(year), max_age_hours=None)
    rows = max((t.texts() for t in extract_tables(page["html"])), key=len)
    cols = [i for i, h in enumerate(rows[0]) if re.match(r"(Cook|Sabato|IE|Inside|Rothenberg)\b", h)]
    out = {}
    for r in rows[1:]:
        got = [s for i in cols if i < len(r) and (s := R.scale(r[i])) is not None]
        if got and (d := _district(r[0])):
            out[d] = sum(got) / len(got)
    return out


def fec_results(year: int) -> dict[str, dict[str, list[dict]]]:
    """{district: {'D': candidates, 'R': candidates}}, each {id, votes, incumbent}."""
    path = RAW / f"federalelections{year}.xlsx"
    sheet = next(n for n in sheet_names(path) if "House Results" in n)
    by: dict = defaultdict(dict)
    for r in xlsx_rows(path, sheet)[1:]:
        if len(r) < 17:
            continue
        st, dist, i, inc, party, votes = (r[k].strip() for k in (1, 3, 4, 5, 10, 15))
        votes = _num(votes)
        if votes is None or st not in STATES or not dist[:2].isdigit() or "UNEXPIRED" in dist.upper() or not i or i.lower() == "n/a":
            continue
        c = by[label(st, dist[:2])].setdefault(i, {"id": i, "votes": 0.0, "incumbent": False, "party": None})
        c["votes"] += votes                       # one candidate can be on several parties' lines
        c["incumbent"] |= inc.startswith("(I)")
        c["party"] = c["party"] or PARTY.get(party)
    return {d: {p: [c for c in cs.values() if c["party"] == p] for p in "DR"} for d, cs in by.items()}


def results_2024() -> dict[str, dict[str, list[dict]]]:
    """The same for 2024: shares and incumbents from Wikipedia's article, FEC
    ids from its list of who was on the ballot."""
    ids: dict = defaultdict(lambda: defaultdict(list))
    path = RAW / "2024congressgecands.xlsx"
    for sheet in sheet_names(path):
        for r in xlsx_rows(path, sheet)[1:]:
            party = PARTY.get(re.split(r"[/ ]", r[8].strip())[0]) if len(r) > 8 else None
            if party and r[0].strip() in STATES and re.fullmatch(r"\d\d", r[2].strip()):
                ids[label(r[0].strip(), r[2].strip())][party].append(r[3].split(",")[0].strip())
    page = wiki.fetch_page(ARTICLE_2024, max_age_hours=None)
    tables = extract_tables(page["html"])
    ran = defaultdict(set)                        # who held it and was on November's ballot there
    for t in tables:
        g = t.grid()
        head = [c.text if c else "" for c in g[1]] if len(g) > 2 else []
        if head[-2:] != ["Results", "Candidates"] or t.heading.startswith("Special"):
            continue
        for r in g[2:]:
            if r[0] and r[-2] and (d := _district(r[0].text)) and re.search(r"re-elected|lost re-election", r[-2].text):
                ran[d].add(rp.party_code(r[head.index("Party")].text))
    out = {}
    for d, x in rp.house_table(tables).items():
        out[d] = {p: [{"id": (ids[d][p] or [""])[0], "votes": c["votes"], "incumbent": p in ran[d]}
                      for c in x["cands"] if c["party_code"] == p] for p in "DR"}
    return out


def scorecard() -> dict[str, float]:
    """{race id: its final margin} in the last election; the definition's `margins` stand over the scorecard's."""
    races = yaml.safe_load((RAW / f"scorecard-{LAST['id']}.yaml").read_text())["races"]
    return {r["id"]: r["margin"] for r in races if r["margin"] is not None} | LAST.get("margins", {})


def _csv(path) -> list[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _running(r: dict) -> int:
    """Whose incumbent is on the ballot: 1 the Democrat's side, -1 the
    Republican's, 0 neither or both."""
    return (r["inc_party"] == r["d_side"]) - (r["inc_party"] == r["r_side"]) if r["inc_running"] == "yes" else 0


def own_ratings() -> dict[str, float]:
    latest: dict = defaultdict(dict)
    for r in _csv(OWN / "ratings.csv"):
        if r["rater"] in R.CORE and r["scale"] and r["asof"] >= latest[r["race"]].get(r["rater"], ("",))[0]:
            latest[r["race"]][r["rater"]] = (r["asof"], float(r["scale"]))
    return {race: sum(s for _, s in v.values()) / len(v) for race, v in latest.items()}


def own_results() -> tuple[dict, dict[str, float], dict[str, float]]:
    """The last election's: the same as fec_results(), with leans and ratings."""
    ids, final, rated = defaultdict(dict), scorecard(), own_ratings()
    for r in _csv(OWN / "finance.csv"):
        ids[r["race"]][r["side"]] = r["fec_id"]
    out, leans = {}, {}
    for r in _csv(OWN / "races" / "house.csv"):
        if not r["fixed"] and (r["d_side"], r["r_side"]) == ("D", "R") and r["id"] in final:
            m, inc = final[r["id"]], _running(r)
            out[r["label"]] = {"D": [{"id": ids[r["id"]].get("D", ""), "votes": 100 + m, "incumbent": inc == 1}],
                               "R": [{"id": ids[r["id"]].get("R", ""), "votes": 100 - m, "incumbent": inc == -1}]}
            leans[r["label"]] = float(r["lean"])
    return out, leans, {i.split(":")[1]: s for i, s in rated.items() if i.startswith("house:")}


def house_table() -> list[dict]:
    rows, before = [], {}
    for year in HOUSE_YEARS:
        if LAST and year == LAST["year"]:
            found, leans, rated = own_results()
        else:
            found, leans, rated = (results_2024() if year == 2024 else fec_results(year)), house_lean(year), house_ratings(year)
        given, now = money(year), {}
        for d, x in sorted(found.items()):
            if d not in leans or d[:2] == "LA" or len(x["D"]) != 1 or len(x["R"]) != 1:
                continue
            a, b = x["D"][0], x["R"][0]
            if not a["votes"] or not b["votes"] or a["incumbent"] and b["incumbent"]:
                continue
            inc = a["incumbent"] - b["incumbent"]
            old = before.get(d) if d[:2] not in REDRAWN[year] else None
            # nothing filed means nothing worth reporting: under $5,000 there's no need to
            ratio = math.log2((given.get(a["id"], 0.0) + 5000) / (given.get(b["id"], 0.0) + 5000))
            now[d] = {"year": year, "district": d, "margin": round(two_party(a["votes"], b["votes"]), 2),
                      "lean": round(leans[d], 2), "incumbent": inc, "money": round(ratio, 2),
                      "rating": "" if d not in rated else round(rated[d], 2),
                      "last": "" if old is None else
                      "same" if inc and (a["id"] == old["d_id"] if inc > 0 else b["id"] == old["r_id"]) else "other",
                      "d_id": a["id"], "r_id": b["id"]}
        rows += now.values()
        before = now
    return rows


# -------------------------------------------------------------- statewide

def _surname(name: str) -> str:
    words = re.sub(r"[^a-z ]", "", re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", name.lower())).split()
    return words[-1] if words else ""


def one_page(job: tuple[str, int, str, str, str]) -> tuple[dict, list[dict]] | None:
    """A statewide race from its page: its row, without lean, and its polls."""
    race, year, chamber, st, title = job
    try:
        page = wiki.fetch_page(title, max_age_hours=None)
    except SystemExit:
        return None
    tables = extract_tables(page["html"])
    twice = [t for t in tables if t.headings[0] == "General elections"]        # California's, with a special the same day
    for t in twice:
        t.headings = ("General election", *t.headings[1:])
    gen = rp.general(tables)
    box = rp.results_box(gen[::-1] if twice else gen) or []                    # where the regular one comes last
    if not box:                                   # some pages keep it in a section of its own
        there = [t for t in tables if t.headings[0].lower().startswith("results")]
        box = rp.results_box([t for t in there if not rp.subsection(t)]) or rp.results_box(there) or []
    box = sorted((c for c in box if c.get("votes")), key=lambda c: -c["votes"])
    reps, rest = [c for c in box if c["party_code"] == "R"], [c for c in box if c["party_code"] != "R"]
    if not reps or not rest or st == "LA" or {c["party_code"] for c in box[:2]} == {"R"}:
        return None
    d, r = rest[0], reps[0]
    held = (rp.incumbent(tables) or {}).get("names") or []
    is_in = lambda c: c["incumbent"] or any(rp.match_label(c["candidate"], n) for n in held)
    latest = {}
    for p in rp.predictions(gen, default_year=year):
        who = R.rater(p["source"])
        s = R.scale(p["rating"], d_side_party=d["party_code"]) if who in R.CORE and (p["asof"] or "") <= DAY[year] else None
        if s is not None and (p["asof"] or "") >= latest.get(who, ("",))[0]:
            latest[who] = (p["asof"] or "", s)
    row = {"id": race, "year": year, "chamber": chamber, "state": st, "d": d["candidate"], "d_party": d["party_code"],
           "r": r["candidate"], "margin": round(two_party(d["votes"], r["votes"]), 2), "incumbent": is_in(d) - is_in(r),
           "rating": round(sum(s for _, s in latest.values()) / len(latest), 2) if latest else "",
           "source": f"wikipedia:{page['title']}@{page['revid']}"}
    polls = racemod._poll_rows(race, gen, d, r, "")
    return row, [{k: p[k] for k in POLL_COLS} for p in polls]


def state_lean(year: int, results: dict[int, dict[str, tuple[float, float]]]) -> dict[str, float]:
    """The states' last two presidential results against the nation's, as in house_lean()."""
    last = (year - 1) // 4 * 4
    nation = {y: two_party(*map(sum, zip(*results[y].values()))) for y in (last, last - 4)}
    return {s: sum(w * (two_party(*results[y][s]) - nation[y]) for y, w in ((last, lean.W24), (last - 4, 1 - lean.W24)))
            for s in results[last]}


def statewide_table() -> tuple[list[dict], list[dict]]:
    with ProcessPoolExecutor(4) as pool:
        got = [x for x in pool.map(one_page, pages(), chunksize=8) if x]
    rows, polls = [r for r, _ in got], [p for _, ps in got for p in ps]
    final, rated, year = scorecard(), own_ratings(), LAST["year"]
    for chamber in ("senate", "governor"):
        for r in _csv(OWN / "races" / f"{chamber}.csv"):
            if not r["fixed"] and r["id"] in final:
                rows.append({"id": f"{r['id']}:{year}", "year": year, "chamber": chamber, "state": r["state"], "d": r["d_cand"],
                             "d_party": r["d_side"], "r": r["r_cand"], "margin": final[r["id"]], "incumbent": _running(r),
                             "rating": round(rated[r["id"]], 2) if r["id"] in rated else "", "source": f"data/{LAST['id']}"})
    results: dict = defaultdict(dict)
    for r in _csv(RESULTS):
        results[int(r["year"])][r["state"]] = (float(r["d"]), float(r["r"]))
    leans = {y: state_lean(y, results) for y in DAY}
    for r in rows:
        r["lean"] = round(leans[r["year"]][r["state"]], 2)
        side = "d" if r["incumbent"] > 0 else "r"
        old = [q for q in rows if r["incumbent"] and q["chamber"] == r["chamber"] and q["state"] == r["state"]
               and 0 < r["year"] - q["year"] <= (6 if r["chamber"] == "senate" else 4) and _surname(q[side]) == _surname(r[side])]
        r["last"] = max(old, key=lambda q: q["year"])["id"] if old else ""       # where this incumbent last ran
    return rows, polls


def own_polls() -> list[dict]:
    rows = [{**r, "race": f"{r['race']}:{LAST['year']}"} for r in _csv(OWN / "polls" / "races.csv")]
    return rows + [{**r, "race": f"generic:{LAST['year']}"} for r in _csv(OWN / "polls" / "generic.csv")]


def generic_polls() -> list[dict]:
    date = lambda s: "20{2}-{0:0>2}-{1:0>2}".format(*s.split("/"))
    with open(RAW / "fte-generic-ballot-polls-historical.csv", newline="", encoding="utf-8") as f:
        return [{"race": f"generic:{r['cycle']}", "pollster": r["display_name"] or r["pollster"],
                 "partisan": {"DEM": "D", "REP": "R"}.get((r["partisan"] or "").upper(), ""),
                 "start": date(r["start_date"]), "end": date(r["end_date"]),
                 "n": int(float(r["sample_size"])) if r["sample_size"] else "",
                 "population": {"lv": "LV", "rv": "RV", "a": "A", "v": "V"}.get(r["population"], ""), "d": r["dem"], "r": r["rep"]}
                for r in csv.DictReader(f)]


def in_time(p: dict) -> bool:
    day = DAY[int(p["race"].rsplit(":", 1)[1])]
    return bool(p["end"] and p["d"] and p["r"]) and float(p["d"]) + float(p["r"]) > 0 and \
        (dt.date.fromisoformat(day) - dt.timedelta(days=KEEP)).isoformat() <= p["end"] <= day


def build() -> None:
    print("build: past races for Congress and governor")
    if not (RAW / FILES["fec-results-2016"][1]).exists():
        if HOUSE.exists():
            return print(f"  nothing downloaded; the tables in {fetch.shown(HISTORY)}/ stand")
        raise SystemExit("no past races — run `elections pull --only congress`")
    house = house_table()
    _write(HOUSE, house, HOUSE_COLS)
    rows, polls = statewide_table()
    _write(STATEWIDE, rows, STATE_COLS)
    polls = [p for p in polls + own_polls() + generic_polls() if in_time(p)]
    _write(POLLS, polls, POLL_COLS)
    print(f"✓ {len(house)} House races, {len(rows)} for Senate and governor, {len(polls)} polls -> {fetch.shown(HISTORY)}/")
