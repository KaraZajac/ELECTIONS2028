"""The seats that are up: who holds each, whether they are running again, and how
it went last time. All that can be known of a race before it has nominees.

  data/<election>/races/{house,senate,governor}.csv

  who holds it   the tables in Wikipedia's three articles on the elections (CC
                 BY-SA 4.0): the incumbent, the party, when first elected, and in
                 `status` what they have said. `inc_running` is yes until they say
                 no, as more than four in five do run
  lean           the last two presidential results against the nation's: lean.py's
                 for districts, the official ones for states, as in the fit
  last_*         the race before this one, from the past races (congress.py). A
                 district's last general election, if its lines are still the same;
                 for Senate and governor, the last time this incumbent ran, or else
                 the seat's last regular race. `last_who` is 'same' if today's
                 incumbent ran then, against the other party, and 'other' if not

`elections pull --only seats` and `elections build --only seats`, or `make seats`.
`elections build` has yet to learn to lay nominees, polls and ratings over these.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from elections.election import election
from elections.model.polls import two_party
from elections.paths import RACES
from elections.pipeline import congress, finance, lean, states, wiki
from elections.pipeline.htmltable import extract_tables
from elections.pipeline.president import _write, read_results
from elections.pipeline.racepage import party_code
from elections.pipeline.states import ABBR, STATES

COLS = ["id", "chamber", "state", "label", "incumbent", "inc_party", "inc_running", "status", "first_elected",
        "d_cand", "d_side", "r_cand", "r_side", "others", "fixed", "lean", "pres24_margin", "pres20_margin", "lean_basis",
        "last_year", "last_d", "last_r", "last_margin", "last_inc", "last_money", "last_who", "notes", "source"]
HOLDER = {"Member", "Senator", "Governor", "Representative"}          # what the articles call the column
NOBODY = re.compile(r"^(none|vacant|tbd|tba|to be)\b", re.I)
OUT = re.compile(r"retir|term-limited|lost re-?nomination|withdr|resign|died|not (running|seeking)|^new (member|representative)", re.I)
IN = re.compile(r"running|renominated|nominated|advanced|re-elected|intent unknown|to be determined", re.I)
TURN = {1: 2, 2: 4, 3: 0}              # a Senate class votes in years that leave this over, divided by six
SPECIAL = election.chambers.get("senate", {}).get("special_class") or {}         # {state: the class of the seat a special fills}


def pull(force: bool = False) -> None:
    print("seats: who holds each")
    for title in states.OVERVIEW.values():
        wiki.fetch_page(title, force=force)


def _place(chamber: str, heading: str, cell: str) -> str | None:
    """The race a table's row is about: 'house:GA-06', 'senate:TN-special'."""
    if chamber == "house":
        d = congress._district(cell) if heading in ABBR else None
        return d and f"house:{d}"
    st = ABBR.get(re.sub(r"\s*\(.*", "", cell)) if heading.startswith("Race summary") else None
    return st and f"{chamber}:{st}" + ("-special" if "Special elections" in heading else "")


def holders(chamber: str, page: dict) -> dict[str, list[dict]]:
    """{race: who holds it} from an article's tables: each {name (none if the
    seat is empty or new), party, since, status, note}. More than one where new
    lines have put two members in a district."""
    out = defaultdict(list)
    for t in extract_tables(page["html"]):
        grid = t.grid()
        text = [[c.text if c else "" for c in r] for r in grid]
        top = next((i for i, r in enumerate(text[:3]) if HOLDER & set(r)), None)
        if top is None:
            continue
        head = text[top]
        who = next(i for i, h in enumerate(head) if h in HOLDER)              # the party is next to it, headed or not
        since = next((i for i, h in enumerate(head) if h.startswith(("First elected", "Electoral history"))), None)
        status = next((i for i, h in enumerate(head) if h.startswith(("Status", "Results"))), None)
        if since is None or status is None:
            continue
        for r, cells in zip(text[top + 1:], grid[top + 1:]):
            race = _place(chamber, t.heading, r[0]) if len(r) > max(since, status) else None
            if not race:
                continue
            name, *more = [x.replace("\xad", "") for x in cells[who].lines or [r[who]]]
            empty, party = NOBODY.match(name), party_code(r[who + 1])
            # the first year won: not '2009 (appointed)', nor '2024 (lost)'
            years = re.findall(r"((?:19|20)\d\d)(?:\s*\((\w+)[^)]*\))?", r[since])
            if empty:
                more = [f"special election in {y}" for y, how in years if how == "special"] or [name.lower()] * name.startswith("To be")
            out[race].append({
                "name": "" if empty else name, "party": party if party in ("D", "R", "IND") else "",
                "since": next((y for y, how in years if how not in ("appointed", "lost")), ""),
                "status": r[status].replace("’", "'"), "note": "; ".join(more)})
    return dict(out)


def row(race: str, who: list[dict]) -> dict:
    """A race's row from who holds it, as far as that goes. Of two members put
    in one district, those who are running."""
    chamber, place = race.split(":")
    running = [w for w in who if w["name"] and not OUT.search(w["status"])]
    there = running or [w for w in who if w["name"]]
    parties = {w["party"] for w in there or who}
    return {"id": race, "chamber": chamber, "state": place[:2],
            "label": place if chamber == "house" else STATES[place[:2]] + (" (special)" if place.endswith("-special") else ""),
            "incumbent": " & ".join(w["name"] for w in there), "inc_party": "" if len(parties) > 1 else [*parties][0],
            "inc_running": "no" if not running else "both" if len(parties) > 1 else "yes",
            "status": "; ".join(dict.fromkeys(w["status"] for w in who)), "first_elected": there[0]["since"] if len(there) == 1 else "",
            "d_side": "D", "r_side": "R", "notes": "; ".join(w["note"] for w in who if w["note"])}


def _runs(x: dict, name: str) -> bool:
    """Is this the incumbent, and on the ballot as far as is known?"""
    return x["inc_running"] == "yes" and finance._surname(name) in {finance._surname(n) for n in x["incumbent"].split(" & ")}


def last_race(past: list[dict], x: dict) -> dict | None:
    """For Senate and governor: the last race of `x`'s incumbent for this
    office, or else (nobody there yet, or appointed) the seat's last regular one."""
    term = 6 if x["chamber"] == "senate" else 4
    here = [q for q in past if (q["chamber"], q["state"]) == (x["chamber"], x["state"]) and 0 < election.year - int(q["year"]) <= term]
    side, name = "r" if x["inc_party"] == "R" else "d", finance._surname(x["incumbent"])
    own = [q for q in here if name and finance._surname(q[side]) == name]
    if not own and term == 6:                    # the state's other seat is another matter
        turn = TURN[SPECIAL[x["state"]]] if x["id"].endswith("-special") else election.year % 6
        here = [q for q in here if int(q["year"]) % 6 == turn and "-special" not in q["id"]]
    return max(own or here, key=lambda q: q["year"], default=None)


def last_time(rows: list[dict], moved: set[str]) -> None:
    """Fills in how each race went last time. `moved`: the districts that have
    new lines since."""
    year = str(election.last["year"])
    house = {r["district"]: r for r in congress._csv(congress.HOUSE) if r["year"] == year}
    names = {r["label"]: r for r in congress._csv(congress.OWN / "races" / "house.csv")}
    past = congress._csv(congress.STATEWIDE)
    for x in rows:
        if x["chamber"] == "house":
            q = None if x["label"] in moved else house.get(x["label"])
            q = q and {**q, "d": names[x["label"]]["d_cand"], "r": names[x["label"]]["r_cand"], "d_party": "D"}
        else:
            q = last_race(past, x)
        if q:
            same = _runs(x, q["r" if x["inc_party"] == "R" else "d"]) and (x["inc_party"] != "R" or q["d_party"] == "D")
            x |= {"last_year": q["year"], "last_d": q["d"] + (f" ({q['d_party']})" if q["d_party"] != "D" else ""), "last_r": q["r"],
                  "last_margin": q["margin"], "last_inc": q["incumbent"], "last_money": q.get("money", ""),
                  "last_who": "same" if same else "other"}


def on_the_ballot() -> dict[str, set[str]]:
    """{chamber: the races the definition says are up}; the House's are all of them."""
    up = lambda c: {f"{c}:{s}" for s in election.chambers[c]["up"]} | {f"{c}:{s}-special" for s in election.chambers[c].get("specials") or []}
    return {c: up(c) for c in ("senate", "governor")}


def build() -> None:
    print("build: the seats that are up")
    districts, _ = lean.tables()
    results = read_results()
    leans, now, before = congress.state_lean(election.year, results), *(results[y] for y in sorted(results)[:-3:-1])
    want = on_the_ballot() | {"house": {f"house:{d}" for d in districts}}
    moved = {d for d, v in districts.items() if v.get("moved")}
    for chamber, title in states.OVERVIEW.items():
        page = wiki.fetch_page(title, max_age_hours=None)
        got = holders(chamber, page)
        if set(got) != want[chamber]:
            raise SystemExit(f"{title}: {len(got)} races, not the {len(want[chamber])} there should be: {sorted(set(got) ^ want[chamber])[:8]}")
        rows = [row(race, got[race]) for race in sorted(want[chamber])]
        for x in rows:
            x["source"] = f"wikipedia:{page['title']}@{page['revid']}"
            if chamber == "house":
                x |= {k: districts[x["label"]][k] for k in ("lean", "lean_basis")}
                x["notes"] = "; ".join(filter(None, ["new lines" if x["label"] in moved else "", x["notes"]]))
            else:
                st = x["state"]
                x |= {"lean": round(leans[st], 2), "lean_basis": "state", "pres24_margin": round(two_party(*now[st]), 2),
                      "pres20_margin": round(two_party(*before[st]), 2)}
        last_time(rows, moved)
        _write(RACES / f"{chamber}.csv", rows, COLS)
        show(chamber, rows)


def show(chamber: str, rows: list[dict]) -> None:
    held = Counter(x["inc_party"] or "?" for x in rows)
    out = [x["label"] for x in rows if x["inc_running"] == "no"]
    print(f"✓ {chamber}: {len(rows)} seats, " + ", ".join(f"{n} {p}" for p, n in held.most_common())
          + f"; last time known for {sum(bool(x.get('last_year')) for x in rows)}; no incumbent running: {', '.join(out) or 'none'}")
    for x in rows:
        if x.get("last_year") and x["inc_party"] and (float(x["last_margin"]) > 0) != (x["inc_party"] != "R"):
            print(f"  {x['label']}: held by {x['incumbent'] or 'nobody'} ({x['inc_party']}), but won by the other party in {x['last_year']}")
        for s in x["status"].split("; "):
            if not IN.search(s) and not OUT.search(s):
                print(f"  ! {x['label']}: {s!r} is a new one, taken as running")
