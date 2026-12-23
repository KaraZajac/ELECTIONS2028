"""The seats that are up: who holds each, whether they are running again, and how
it went last time. All that can be known of a race before it has nominees.

  data/<election>/races/{house,senate,governor}.csv
  data/<election>/races/read.yaml       when each was last checked against Wikipedia

  who holds it   the tables in Wikipedia's three articles on the elections (CC
                 BY-SA 4.0): the incumbent, the party, when first elected, and in
                 `status` what they have said. `inc_running` is yes until they say
                 no, as more than four in five do run. Two members whom new lines
                 have put in one district are 'A & B', and their parties 'D & R'
  changed        the day that became so, or empty if it was when the table began
  lean           the last two presidential results against the nation's: lean.py's
                 for districts, the official ones for states, as in the fit. `lines`
                 is 'new' where the district isn't what it was last time
  last_*         the race before this one, from the past races (congress.py). A
                 district's last general election, if its lines are still the same;
                 for Senate and governor, the last time this incumbent ran, or else
                 the seat's last regular race. `last_who` is 'same' if today's
                 incumbent ran then, against the other party, and 'other' if not

Anyone can edit those articles, and a job reads them every day with nobody looking.
Most edits that get undone are undone within hours, so a change counts only once it
has stood for a day: the article is read as it is now and as it was then, and where
the two differ, a seat keeps what it had. A table that can't be read, with a race
missing, something in it that isn't a name, or many seats in new hands at once,
leaves that chamber as it was.

`elections pull --only seats` and `elections build --only seats`, or `make seats`.
`elections build` has yet to learn to lay nominees, polls and ratings over these.
"""

from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict

import yaml

from elections.election import election
from elections.model.polls import two_party
from elections.paths import RACES
from elections.pipeline import congress, fetch, finance, lean, states, wiki
from elections.pipeline.htmltable import extract_tables
from elections.pipeline.president import _write, read_results
from elections.pipeline.racepage import party_code
from elections.pipeline.states import ABBR, STATES

COLS = ["id", "chamber", "state", "label", "incumbent", "inc_party", "inc_running", "status", "first_elected",
        "d_cand", "d_side", "r_cand", "r_side", "others", "fixed", "lean", "pres24_margin", "pres20_margin", "lean_basis", "lines",
        "last_year", "last_d", "last_r", "last_margin", "last_inc", "last_money", "last_who", "notes", "changed", "source"]
SAID = ["incumbent", "inc_party", "inc_running", "status", "first_elected", "notes"]           # what comes from the articles
READ = RACES / "read.yaml"
STOOD = 24                             # hours a change has to have stood
MANY = 10                              # seats in new hands at once that somebody should look at first
HOLDER = {"Member", "Senator", "Governor", "Representative"}          # what the articles call the column
NOBODY = re.compile(r"^(none|vacant|tbd|tba|to be)\b", re.I)
NAME = re.compile(r"[^\W\d_]+\.?(?:[ ,.'’-]+[^\W\d_]+\.?){1,6}")
OUT = re.compile(r"retir|term-limited|lost re-?(nomination|election)|withdr|resign|died|not (running|seeking)|^new (member|representative)", re.I)
IN = re.compile(r"running|renominated|nominated|advanced|re-elected", re.I)
UNSAID = re.compile(r"intent unknown|to be determined", re.I)
TURN = {1: 2, 2: 4, 3: 0}              # a Senate class votes in years that leave this over, divided by six
SPECIAL = election.chambers.get("senate", {}).get("special_class") or {}         # {state: the class of the seat a special fills}


def pull(force: bool = False) -> None:
    """The three articles, now and a day ago. Always anew, `force` or not: the daily
    job may have read them since the copies here were made."""
    print("seats: who holds each")
    for title in states.OVERVIEW.values():
        try:
            wiki.fetch_page(title, force=True)
            wiki.fetch_earlier(title, STOOD)
        except SystemExit as e:                 # build() says what that means for the table
            print(f"  ! {e}")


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
                "status": re.sub(r"\s*\[[^\]]*\]", "", r[status].replace("’", "'")), "note": "; ".join(more)})
    return dict(out)


def row(race: str, who: list[dict]) -> dict:
    """A race's row from who holds it, as far as that goes. Of two members put
    in one district, those who are running."""
    chamber, place = race.split(":")
    running = [w for w in who if w["name"] and not OUT.search(w["status"])]
    there = running or [w for w in who if w["name"]]
    parties = [w["party"] for w in there or who]
    two = len(set(parties)) > 1
    return {"id": race, "chamber": chamber, "state": place[:2],
            "label": place if chamber == "house" else STATES[place[:2]] + (" (special)" if place.endswith("-special") else ""),
            "incumbent": " & ".join(w["name"] for w in there), "inc_party": " & ".join(parties) if two else parties[0],
            "inc_running": "no" if not running else "both" if two else "yes",
            "status": "; ".join(dict.fromkeys(w["status"] for w in who)), "first_elected": " & ".join(w["since"] for w in there),
            "d_side": "D", "r_side": "R",
            "notes": "; ".join(f"{w['name']}: {w['note']}" if len(who) > 1 and w["name"] else w["note"] for w in who if w["note"])}


def answer(x: dict) -> bool | None:
    """Is the incumbent running again? None if they haven't said, or there is nobody yet."""
    if not x["incumbent"]:
        return None
    if x["inc_running"] == "no":
        return False
    return any(IN.search(s) and not OUT.search(s) for s in x["status"].split("; ")) or None


def _surnames(x: dict) -> set[str]:
    return {finance._surname(n) for n in x["incumbent"].split(" & ") if n}


def settle(new: dict, then: dict | None, old: dict | None, day: str) -> bool:
    """Makes `new`, a seat as an article has it now, what the table should say: that
    if it was already so a day before (`then`), else what the table has (`old`).
    Is it in other hands than before?"""
    if old is None:
        new["changed"] = ""
        return False
    if any(new[k] != old[k] for k in SAID):
        what = f"  {new['label']}: {new['incumbent'] or 'nobody'} ({new['inc_party']}), {new['status']!r}"
        if then and all(new[k] == then[k] for k in SAID):
            print(what)
            hands = _surnames(new) != _surnames(old)
            moved = hands or (new["inc_party"], answer(new)) != (old["inc_party"], answer(old))
            new["changed"] = day if moved else old["changed"]
            return hands
        print(f"{what}: not yet, it hasn't stood for {STOOD} hours")
    new |= {k: old[k] for k in (*SAID, "changed", "source")}
    return False


def _runs(x: dict, name: str) -> bool:
    """Is this the incumbent, and on the ballot as far as is known?"""
    return x["inc_running"] == "yes" and finance._surname(name) in _surnames(x)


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


def otherwise(x: dict) -> dict | None:
    """How a seat without a `last_margin` went last time, for the website: {year,
    margin, d, r} if the definition says, or {year, why} there is none. None if its
    lines are new."""
    by_hand = election.last.get("by_hand") or {}
    if x["lines"] or x["chamber"] != "house" or x["id"] in by_hand:
        return None if x["lines"] else by_hand.get(x["id"])
    q = next(r for r in congress._csv(congress.OWN / "races" / "house.csv") if r["id"] == x["id"])
    there = {q[f"{side}_side"] for side in "dr" if q[f"{side}_cand"]} | set(re.findall(r"\(([^()]+)\)(?:;|$)", q["others"]))
    return {"year": election.last["year"], "why":
            "every candidate was on one ballot" if x["state"] == "LA" else
            "no Republican was on the ballot" if "R" not in there else
            "no Democrat was on the ballot" if "D" not in there else "an independent came second"}


def on_the_ballot() -> dict[str, set[str]]:
    """{chamber: the races the definition says are up}; the House's are all of them."""
    up = lambda c: {f"{c}:{s}" for s in election.chambers[c]["up"]} | {f"{c}:{s}-special" for s in election.chambers[c].get("specials") or []}
    return {c: up(c) for c in ("senate", "governor")}


def table(chamber: str) -> list[dict]:
    """The chamber's seats as they are in the repository."""
    path = RACES / f"{chamber}.csv"
    return congress._csv(path) if path.exists() else []


def last_read() -> dict[str, str]:
    """{chamber: when its article was last read}"""
    return yaml.safe_load(READ.read_text()) if READ.exists() else {}


def read(chamber: str, title: str, want: set[str], most: int) -> tuple[list[dict], str]:
    """A chamber's rows as far as its article goes, and when that was read."""
    page, mine = wiki.fetch_page(title, max_age_hours=None), {r["id"]: r for r in table(chamber)}
    if page.get("fetched", "") < last_read().get(chamber, "0"):
        raise SystemExit(f"{title}: the copy in {fetch.shown(wiki.WIKI_DIR)}/ is older than the table — run `elections pull --only seats` first")
    now, then = ({race: row(race, who) for race, who in holders(chamber, p).items()} for p in (page, wiki.earlier(title)))
    if set(now) != want:
        raise SystemExit(f"{title}: {len(now)} races, not the {len(want)} there should be: {sorted(set(now) ^ want)[:8]}")
    rows, hands = [now[race] for race in sorted(want)], []
    for x in rows:
        x["source"] = f"wikipedia:{page['title']}@{page['revid']}"
        if settle(x, then.get(x["id"]), mine.get(x["id"]), page["fetched"][:10]):
            hands.append(x["label"])
        for name in filter(None, x["incumbent"].split(" & ")):
            if not NAME.fullmatch(name):
                raise SystemExit(f"{title}: {x['label']}'s {name!r} isn't a name")
    if len(hands) > most:
        raise SystemExit(f"{title}: {len(hands)} seats in new hands at once ({', '.join(hands[:8])}, …). If that's right, "
                         f"run: python3 -c 'from elections.pipeline import seats; seats.build(most={len(hands)})'")
    return rows, page["fetched"]


def build(most: int = MANY) -> None:
    print("build: the seats that are up")
    districts, _ = lean.tables()
    results = read_results()
    leans, now, before = congress.state_lean(election.year, results), *(results[y] for y in sorted(results)[:-3:-1])
    want = on_the_ballot() | {"house": {f"house:{d}" for d in districts}}
    moved = {d for d, v in districts.items() if v.get("moved")}
    failed = []
    for chamber, title in states.OVERVIEW.items():
        try:
            rows, when = read(chamber, title, want[chamber], most)
        except (SystemExit, LookupError, ValueError) as e:          # the others may be fine
            print(f"  ! {e!r}" if isinstance(e, Exception) else f"  ! {e}")
            failed.append(chamber)
            continue
        for x in rows:
            if chamber == "house":
                x |= {**{k: districts[x["label"]][k] for k in ("lean", "lean_basis")}, "lines": "new" if x["label"] in moved else ""}
            else:
                st = x["state"]
                x |= {"lean": round(leans[st], 2), "lean_basis": "state", "pres24_margin": round(two_party(*now[st]), 2),
                      "pres20_margin": round(two_party(*before[st]), 2)}
        last_time(rows, moved)
        _write(RACES / f"{chamber}.csv", rows, COLS)
        READ.write_text(yaml.safe_dump(last_read() | {chamber: when}))
        show(chamber, rows)
    if failed:
        raise SystemExit(f"not read, and left as they were: {', '.join(failed)}")


def overdue(days: int = 3) -> None:
    """Stops with a message if an article hasn't been read for so many days. A bad
    day or two is no news: Wikipedia's tables break, and get mended."""
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    late = [f"{chamber} ({when[:10]})" for chamber, when in last_read().items() if when < since]
    if late:
        raise SystemExit(f"not read from Wikipedia for {days} days: {', '.join(late)}. `make seats` says why")


def show(chamber: str, rows: list[dict]) -> None:
    held = Counter(x["inc_party"] or "?" for x in rows)
    out = [x["label"] for x in rows if x["inc_running"] == "no"]
    print(f"✓ {chamber}: {len(rows)} seats, " + ", ".join(f"{n} {p}" for p, n in held.most_common())
          + f"; last time known for {sum(bool(x.get('last_year')) for x in rows)}; no incumbent running: {', '.join(out) or 'none'}")
    for x in rows:
        if x.get("last_year") and x["inc_party"] and (float(x["last_margin"]) > 0) != (x["inc_party"] != "R"):
            print(f"  {x['label']}: held by {x['incumbent'] or 'nobody'} ({x['inc_party']}), but won by the other party in {x['last_year']}")
        for s in x["status"].split("; "):
            if not (IN.search(s) or OUT.search(s) or UNSAID.search(s)):
                print(f"  ! {x['label']}: {s!r} is a new one, taken as running")
