"""Validation gate: structural and consistency checks over data/ and the
forecast. Run by `make verify`, the pre-commit hook and CI; a non-zero exit
blocks the commit.

Checks only what must be true regardless of source quirks:
  - every state has its 2020-apportionment number of districts (435 total),
    ids unique, exactly one row per district
  - the election's definition adds up: 100 Senate seats, 50 governorships, 538
    electoral votes; and data/races/ has every race it lists
  - polls: valid dates (not after the as-of date), shares in [0, 100]
  - forecast: probabilities in [0, 1], seat histograms sum to 1, every race
    on the ballot has a forecast, fixed races are certain
"""

from __future__ import annotations

import csv
import datetime
import json
import math
import re
from collections import Counter, defaultdict

import yaml

from elections.election import Election, election
from elections.journal.primaries import Book, eastern
from elections.paths import DATA, FORECAST, POLLS, RACES
from elections.pipeline import civic, congress, excluded, primaries, primary_night, seats, votehub

APPORTIONMENT_2020 = {
    "AL": 7, "AK": 1, "AZ": 9, "AR": 4, "CA": 52, "CO": 8, "CT": 5, "DE": 1,
    "FL": 28, "GA": 14, "HI": 2, "ID": 2, "IL": 17, "IN": 9, "IA": 4, "KS": 4,
    "KY": 6, "LA": 6, "ME": 2, "MD": 8, "MA": 9, "MI": 13, "MN": 8, "MS": 4,
    "MO": 8, "MT": 2, "NE": 3, "NV": 4, "NH": 2, "NJ": 12, "NM": 3, "NY": 26,
    "NC": 14, "ND": 1, "OH": 15, "OK": 5, "OR": 6, "PA": 17, "RI": 2, "SC": 7,
    "SD": 1, "TN": 9, "TX": 38, "UT": 4, "VT": 1, "VA": 11, "WA": 10, "WV": 2,
    "WI": 8, "WY": 1,
}
assert sum(APPORTIONMENT_2020.values()) == 435


class Gate:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.checks = 0

    def check(self, ok: bool, msg: str) -> None:
        self.checks += 1
        if not ok:
            self.errors.append(msg)


def _csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def check_definition(g: Gate, e: Election) -> None:
    """curated/<id>/election.yaml against itself and the apportionment."""
    where = f"election {e.id}"
    g.check(e.deadline[:10] == e.day, f"{where}: the deadline isn't on Election Day")
    for name, c in e.chambers.items():
        up = len(c.get("up") or []) + len(c.get("specials") or []) if name != "house" else c["seats"]
        off = sum((c.get("seats_not_up") or {}).values())
        g.check(up + off == c["seats"], f"{where}: {name} has {up} up + {off} not up, want {c['seats']}")
        g.check(c["majority"] == c["seats"] // 2 + 1, f"{where}: {name} majority {c['majority']}")
        listed = (c.get("up") or []) + list(c.get("not_up") or {})
        g.check(len(set(listed)) == len(listed) and set(listed) <= set(APPORTIONMENT_2020),
                f"{where}: {name} lists a state twice, or one that isn't")
        if c.get("not_up"):
            g.check(dict(Counter(c["not_up"].values())) == c["seats_not_up"],
                    f"{where}: {name} not_up doesn't match seats_not_up")
    if e.last:                       # which of a state's seats a special fills, for how it went last time
        senate = e.chambers["senate"]
        g.check(set(senate.get("special_class") or {}) == set(senate.get("specials") or []), f"{where}: special_class doesn't match specials")
    if e.president:
        ev, by_district = e.president["votes"], e.president["by_district"]
        g.check(sum(ev.values()) == 538 and e.president["majority"] == 270, f"{where}: electoral votes")
        g.check({s: n - 2 for s, n in ev.items() if s != "DC"} == APPORTIONMENT_2020,
                f"{where}: a state's electoral votes aren't its House seats plus two")
        g.check(set(by_district) == {"ME", "NE"}, f"{where}: states that split by district")


def check_president(g: Gate) -> None:
    """data/<id>/races/president.csv against the definition."""
    path = RACES / "president.csv"
    if not election.president or not path.exists():
        return
    rows = _csv(path)
    split = election.president["by_district"]
    n = {s: APPORTIONMENT_2020[s] for s in split}
    want = set(election.president["votes"]) | {f"{s}-{k:02d}" for s in split for k in range(1, n[s] + 1)}
    g.check({r["id"] for r in rows} == want and len(rows) == len(want),
            f"president.csv has {len(rows)} contests, want {len(want)}")
    votes = Counter()
    for r in rows:
        votes[r["state"]] += int(r["votes"])
        g.check(all(0 < float(r[t]) <= 1 for t in ("white", "college", "urban")), f"president {r['id']}: bad traits")
    g.check(dict(votes) == election.president["votes"], "president.csv: electoral votes differ from the definition")
    share = sum(float(r["share"]) for r in rows if "-" not in r["id"])
    g.check(abs(share - 1) < 1e-3, f"president.csv: the states' shares of the vote sum to {share:.4f}")


def check_primaries(g: Gate, spec: dict) -> None:
    """curated/<id>/primaries.yaml: every state once per party, in order, on
    days that can be; the polls built with it; and what's on record."""
    path = POLLS / "primaries.csv"
    polls = _csv(path) if path.exists() else []
    for party, p in spec.items():
        where, contests = f"primaries {party}", p["contests"]
        want = {*APPORTIONMENT_2020, "DC"}
        g.check(Counter(c["state"] for c in contests) == Counter(want), f"{where}: not every state exactly once")
        g.check([c["date"] for c in contests] == sorted(c["date"] for c in contests), f"{where}: contests out of order")
        for c in contests:
            day = datetime.date.fromisoformat(c["date"])
            g.check(day.year == election.year and c["delegates"] > 0, f"{where}: {c}")
        if "window" in p:             # a few states may go first; an assumed date can't be outside
            lo, hi = p["window"]
            g.check(all(lo <= c["date"] <= hi for c in contests if c.get("assumed")), f"{where}: assumed dates outside {lo} to {hi}")
        g.check(set(p["home"].values()) <= want and not set(p["home"]) & set(p["out"]), f"{where}: homes")
        polled, quit, declared = {r["candidate"] for r in polls if r["race"][-1] == party}, p.get("quit") or {}, p.get("declared") or {}
        strange = {*p["out"], *quit, *declared} - polled
        g.check(not polls or not strange, f"{where}: out, quit or declared, but in no poll: {sorted(strange)}")
        g.check(not set(declared) & set(p["out"]), f"{where}: both declared and out: {sorted(set(declared) & set(p['out']))}")
        for what, day in [*quit.items(), *declared.items(), ("the lists", p.get("checked"))]:
            g.check(re.fullmatch(r"\d{4}-\d\d-\d\d", str(day)) is not None, f"{where}: {what}: {day!r} isn't a date")
        check_primary_record(g, party, {c["state"]: c for c in contests})
    if spec:
        known = {party: primaries.spellings(p, {r["candidate"] for r in polls if r["race"][-1] == party}) for party, p in spec.items()}
        for bad in primary_night.by_hand({(party, c["state"]): c["delegates"] for party, p in spec.items() for c in p["contests"]}, known)[1]:
            g.check(False, bad)
    for i, r in enumerate(polls):
        g.check(0 <= float(r["share"]) <= 100 and r["race"][-1] in spec and r["source"].startswith("votehub:")
                and excluded.match(r["pollster"]) is None, f"primaries.csv:{i + 2}: {r['pollster']} {r['share']}")


def check_congress(g: Gate) -> None:
    """Past races for Congress and governor, and the fit on them."""
    if not congress.HOUSE.exists():
        return
    house, state, polls = _csv(congress.HOUSE), _csv(congress.STATEWIDE), _csv(congress.POLLS)
    ids = {r["id"] for r in state}
    g.check(len({(r["year"], r["district"]) for r in house}) == len(house) and len(ids) == len(state), "past races: one is there twice")
    for r in [*house, *state]:
        name = r.get("id") or f"house:{r['district']}:{r['year']}"
        g.check(abs(float(r["margin"])) < 100 and abs(float(r["lean"])) < 90 and r["incumbent"] in ("-1", "0", "1")
                and (not r["rating"] or abs(float(r["rating"])) <= 3), f"{name}: {r['margin']} {r['lean']} {r['incumbent']} {r['rating']}")
        g.check(r["last"] in (("", "same", "other") if "district" in r else ids | {""}), f"{name}: last time {r['last']!r}")
    for p in polls:
        g.check(congress.in_time(p) and excluded.match(p["pollster"]) is None, f"race_polls.csv: {p['race']}, {p['pollster']} {p['end']}")
    fit = DATA / "backtest_congress.yaml"
    if fit.exists():
        n = Counter(r.get("chamber", "house") for r in [*house, *state])
        g.check(yaml.safe_load(fit.read_text())["races"] == dict(n), "backtest_congress.yaml is of other races: `elections backtest --only congress`")


def check_primary_record(g: Gate, party: str, contests: dict[str, dict]) -> None:
    """The primaries' forecasts and results on record."""
    book = Book(DATA / "primaries")
    for f in sorted(book.snapshots.glob("*.json")):
        x = json.loads(f.read_text())
        g.check(x["generated"].replace(":", "") == f.stem and x["asof"] == eastern(x["generated"]), f"{f.name}: dated otherwise inside")
        for st, v in ((x["parties"].get(party) or {}).get("states") or {}).items():
            g.check(st in contests and sum(v["win"].values()) <= 1.01, f"{f.name}: {party} {st}")
    for (who, st), r in book.results().items():
        if who == party:
            g.check(st in contests and r["date"] == contests[st]["date"], f"primaries/results.csv: {party} {st} on {r['date']}")


def check_last_time(g: Gate, rows: list[dict]) -> None:
    """Who holds each seat and how it went last time (seats.py)."""
    if not election.last:
        return
    for r in rows:
        parties, names = r["inc_party"].split(" & "), r["incumbent"].split(" & ")
        g.check(set(parties) <= {"", "D", "R", "IND"} and len(parties) in (1, len(names)) and r["inc_running"] in ("yes", "no", "both"),
                f"{r['id']}: held by {r['inc_party']!r}, running {r['inc_running']!r}")
        g.check(re.fullmatch(r"(20\d\d-\d\d-\d\d)?", r["changed"]) and r["source"].startswith("wikipedia:"), f"{r['id']}: changed {r['changed']!r}, from {r['source']!r}")
        g.check(bool(r["lean"]) and r["lean_basis"] in ("2024+2020", "state"), f"{r['id']}: lean {r['lean']!r} from {r['lean_basis']!r}")
        if r["last_year"]:
            g.check(0 < election.year - int(r["last_year"]) <= 6 and abs(float(r["last_margin"])) < 100
                    and r["last_who"] in ("same", "other") and r["last_inc"] in ("-1", "0", "1"), f"{r['id']}: last time {r['last_margin']!r}, {r['last_who']!r}")
        else:
            g.check(not (r["last_margin"] or r["last_who"]), f"{r['id']}: a last result without a year")


def check_races(g: Gate) -> None:
    house = RACES / "house.csv"
    if house.exists():
        rows = _csv(house)
        ids = [r["id"] for r in rows]
        g.check(len(ids) == 435, f"house.csv has {len(ids)} rows, want 435")
        dup = [k for k, v in Counter(ids).items() if v > 1]
        g.check(not dup, f"duplicate house ids: {dup[:5]}")
        per_state = Counter(r["state"] for r in rows)
        for st, n in APPORTIONMENT_2020.items():
            g.check(per_state.get(st, 0) == n,
                    f"house: {st} has {per_state.get(st, 0)} districts, want {n}")
        for r in rows:
            if r.get("lean") not in (None, ""):
                lean = float(r["lean"])
                g.check(-100 < lean < 100, f"house {r['id']}: lean {lean} out of range")
            g.check(r.get("fixed", "") in ("", "D", "R", "I", "L", "G", "O"),
                    f"house {r['id']}: bad fixed {r.get('fixed')!r}")
        check_last_time(g, rows)
    for chamber, c in election.chambers.items():
        path = RACES / f"{chamber}.csv"
        if chamber == "house" or not path.exists():
            continue
        rows = _csv(path)
        want = {f"{chamber}:{s}" for s in c["up"]} | {f"{chamber}:{s}-special" for s in c.get("specials") or []}
        g.check({r["id"] for r in rows} == want and len(rows) == len(want),
                f"{chamber}.csv has {len(rows)} races, want the {len(want)} in the definition")
        check_last_time(g, rows)
    if election.last and house.exists():
        g.check(seats.last_read().keys() == election.chambers.keys(), "races/read.yaml doesn't say when each table was read: run `make seats`")


def check_polls(g: Gate, asof: str) -> None:
    if not POLLS.exists():
        return
    for path in sorted(p for p in POLLS.glob("*.csv") if p.name != "primaries.csv"):      # check_primaries
        for i, r in enumerate(_csv(path)):
            where = f"{path.name}:{i + 2}"
            try:
                end = datetime.date.fromisoformat(r["end"])
            except (KeyError, ValueError):
                g.check(False, f"{where}: bad end date {r.get('end')!r}")
                continue
            g.check(end.isoformat() <= asof, f"{where}: poll ends after as-of ({end})")
            for k in ("d", "r", "approve", "disapprove"):
                if r.get(k) not in (None, ""):
                    v = float(r[k])
                    g.check(0 <= v <= 100, f"{where}: {k}={v} outside [0,100]")
            src = r.get("source") or ""
            g.check(src.startswith(("wikipedia:", "votehub:")), f"{where}: unknown source {src!r}")
            fake = excluded.match(r.get("pollster", ""))
            g.check(fake is None, f"{where}: {r.get('pollster')!r} is excluded as a fabricator "
                    f"({fake and fake['name']}, curated/excluded_pollsters.yaml)")
    # the VoteHub supplement never double-counts a poll Wikipedia carries
    races_csv = POLLS / "races.csv"
    if races_csv.exists():
        rows = _csv(races_csv)
        wiki_by_race = defaultdict(list)
        for r in rows:
            if (r.get("source") or "").startswith("wikipedia:"):
                wiki_by_race[r["race"]].append(r)
        for r in rows:
            if (r.get("source") or "").startswith("votehub:"):
                dup = next((w for w in wiki_by_race[r["race"]] if votehub.is_duplicate(r, w)), None)
                g.check(dup is None, f"races.csv: VoteHub poll {r['source']} ({r['race']}, "
                        f"{r['pollster']} {r['end']}) duplicates Wikipedia's "
                        f"{dup and dup['pollster']} {dup and dup['end']}")


def check_forecast(g: Gate) -> None:
    path = FORECAST / "latest.json"
    if not path.exists():
        return
    fc = json.loads(path.read_text())
    for version, v in fc.get("versions", {}).items():
        for cname, ch in v["chambers"].items():
            s = sum(ch["hist"].values())
            g.check(abs(s - 1) < 1e-6, f"{version}/{cname}: histogram sums to {s}")
            pc = ch["p_control"]
            g.check(abs(sum(pc.values()) - 1) < 1e-6, f"{version}/{cname}: control sums != 1")
        for rid, r in v["races"].items():
            p = r["p_d_side"]
            g.check(0 <= p <= 1 and not math.isnan(p), f"{version}/{rid}: p={p}")
    races = fc.get("races", {})
    for rid, r in races.items():
        if r.get("fixed"):
            for version, v in fc.get("versions", {}).items():
                p = v["races"][rid]["p_d_side"]
                g.check(p in (0.0, 1.0), f"{version}/{rid}: fixed race has p={p}")


def check_site_early(g: Gate) -> None:
    """The website's files before there is a forecast (docs/site-data.md):
    complete, and from the odds, polls and calendar in the repository now."""
    from elections.paths import SITE
    from elections.pipeline import site_early
    docs = {}
    for name in site_early.FILES:
        path = SITE / f"{name}.json"
        g.check(path.exists(), f"{path.name} is missing: run `elections export`")
        docs[name] = json.loads(path.read_text()) if path.exists() else {}
    if not all(docs.values()):
        return
    latest = json.loads((DATA / "primaries" / "latest.json").read_text())
    for name, doc in docs.items():
        g.check((doc.get("generated"), doc.get("asof")) == (latest["generated"], latest["asof"]),
                f"site/{name}.json isn't from the latest odds: run `elections export`")
    g.check(docs["primaries"]["status"] == "test", "site/primaries.json isn't marked as a test")
    for party, spec in primaries.definition().items():
        x, where = docs["primaries"]["parties"][party], f"site/primaries.json {party}"
        same = lambda contests: [(c["state"], c["date"], c["delegates"], bool(c.get("assumed"))) for c in contests]
        g.check(same(x["contests"]) == same(spec["contests"]), f"{where}: not the calendar in primaries.yaml: run `elections primaries` and `export`")
        g.check(abs(sum(c["most"] for c in x["candidates"]) + x["newcomer"] - 1) < 0.02, f"{where}: the odds don't add up to 1")
        for c in x["contests"]:
            g.check(sum(c["win"].values()) <= 1.01 and all(0 <= v <= 1 for v in c["win"].values()), f"{where} {c['state']}: odds")
            g.check((c["polls"] is None) == (c["n_polls"] == 0), f"{where} {c['state']}: polls")
        t = x["trend"]
        g.check(all(len(v) == len(t["dates"]) for v in t["avg"].values()) and t["dates"][-1:] == [latest["asof"]], f"{where}: trend")
        g.check(not set(x["trend"]["avg"]) & {c for p, y in primaries.definition().items() if p != party for c in y["home"]},
                f"{where}: someone from the other party in the polls")
    path = POLLS / "primaries.csv"
    g.check(len(docs["primary_polls"]["polls"]) == len({(r["race"], r["place"], r["source"]) for r in _csv(path)}), "site/primary_polls.json: not every poll")
    for c in docs["map"]["contests"]:
        g.check(len(c["p"]) == len(docs["map"]["margins"]) and c["p"] == sorted(c["p"]), f"site/map.json {c['id']}")
    g.check(all(docs["seats"].get(k) == v for k, v in json.loads(json.dumps(site_early.seats())).items()),
            "site/seats.json isn't the seats in races/: run `elections export`")
    days = [e["date"] for e in docs["meta"]["events"]]
    g.check(days == sorted(days) and all(e.get("end", e["date"]) >= e["date"] for e in docs["meta"]["events"]), "events.yaml: out of order")
    g.check(all(e["kind"] in ("vote", "party", "office", "law") for e in docs["meta"]["events"]), "events.yaml: a kind it doesn't explain")


def check_site(g: Gate) -> None:
    """data/site/ must be complete and agree with the forecast it came from."""
    from elections.paths import SITE
    if SITE.exists() and election.president and not (FORECAST / "latest.json").exists():
        return check_site_early(g)
    want = ["summary", "races", "polls", "generic", "history", "changes", "sim", "backtest", "meta"]
    if election.president:
        want.append("president")
    if not SITE.exists():
        return
    for name in want:
        g.check((SITE / f"{name}.json").exists(), f"data/site/{name}.json missing")
    path = FORECAST / "latest.json"
    if not (path.exists() and (SITE / "summary.json").exists() and (SITE / "races.json").exists()):
        return
    fc = json.loads(path.read_text())
    summ = json.loads((SITE / "summary.json").read_text())
    g.check(summ["generated"] == fc["generated"], "data/site/ is stale: rerun `elections export`")
    for name in want:
        path_n = SITE / f"{name}.json"
        if path_n.exists():
            doc = json.loads(path_n.read_text())
            g.check(isinstance(doc, dict) and "generated" in doc and "asof" in doc,
                    f"data/site/{name}.json lacks the generated/asof envelope")
    races = json.loads((SITE / "races.json").read_text())["races"]
    g.check(len(races) == len(fc["races"]), f"races.json has {len(races)} races, forecast {len(fc['races'])}")
    slugs = [r["slug"] for r in races]
    g.check(len(set(slugs)) == len(slugs), "duplicate race slugs")
    for r in races:
        for v, f in r["forecast"].items():
            p = f["p_d_side"]
            g.check(abs(sum(f["p_party"].values()) - 1) < 1e-3, f"site {r['id']}/{v}: p_party sums to "
                    f"{sum(f['p_party'].values())}")
            g.check(p is not None and 0 <= p <= 1, f"site {r['id']}/{v}: p={p}")
            if r["fixed"]:
                g.check(p in (0.0, 1.0), f"site {r['id']}: fixed race p={p}")


def check_live(g: Gate) -> None:
    """data/site/live.json (election night), when present: the contract in
    docs/site-data.md, and never a simulated night."""
    from elections.paths import SITE
    path = SITE / "live.json"
    if not path.exists():
        return
    doc = json.loads(path.read_text())
    g.check(doc.get("fixture") is False, "data/site/live.json is a fixture (a simulated night)")
    g.check(doc.get("status") in ("awaiting", "counting", "complete"), f"live.json status {doc.get('status')!r}")
    fc_path = FORECAST / "latest.json"
    ids = set(json.loads(fc_path.read_text())["races"]) if fc_path.exists() else set(doc.get("races", {}))
    races = doc.get("races", {})
    g.check(set(races) == ids, f"live.json races differ from the forecast's ({len(races)} vs {len(ids)})")
    for rid, r in races.items():
        g.check(r.get("status") in ("awaiting", "counting", "called", "runoff", "uncontested"),
                f"live {rid}: status {r.get('status')!r}")
        for k in ("p_pre", "p_live"):
            g.check(isinstance(r.get(k), (int, float)) and 0 <= r[k] <= 1, f"live {rid}: {k}={r.get(k)}")
        if r.get("status") in ("called", "uncontested"):
            g.check(r.get("winner") in ("D", "R", "other"), f"live {rid}: winner {r.get('winner')!r}")
        if r.get("flip"):
            g.check(r.get("status") in ("called", "uncontested") and r.get("held")
                    and r.get("party") not in (None, r.get("held")), f"live {rid}: flip without a change of party")
        if "top_two" in r:
            top = r["top_two"]
            g.check((rid.startswith(civic.FIRST_ROUND) or r.get("status") == "uncontested")
                    and isinstance(top, list) and len(top) == 2
                    and all(isinstance(x.get("votes"), int) and x.get("party") in ("D", "R", "L", "G", "IND")
                            for x in top), f"live {rid}: top_two {top!r}")
        if "runoff" in r:
            g.check(rid.startswith(civic.FIRST_ROUND) and r["runoff"] == civic.RUNOFF and "votes" in r,
                    f"live {rid}: runoff {r['runoff']!r}")
    for c in election.chambers:
        ch = (doc.get("chambers") or {}).get(c)
        g.check(ch is not None, f"live.json lacks {c}")
        if ch:
            tot = sum(ch["live"]["p_control"].values())
            g.check(abs(tot - 1) < 1e-3, f"live {c}: p_control sums to {tot}")
            if "flips" in ch:
                n = len(ch["flips"])
                g.check(sum(ch["gains"].values()) == n == sum(ch["losses"].values()),
                        f"live {c}: {n} flips vs gains {ch['gains']} / losses {ch['losses']}")
    pc = doc.get("polls_close")
    if pc is not None:
        states = pc.get("states") or {}
        g.check(len(states) == 50, f"live.json polls_close has {len(states)} states")
        g.check(all(v["first"] <= v["last"] for v in [*states.values(), *(pc.get("races") or {}).values()]),
                "live.json polls_close: a first closing after the last")


def main() -> int:
    g = Gate()
    meta_path = DATA / "meta.yaml"
    asof = datetime.date.today().isoformat()
    if meta_path.exists():
        meta = yaml.safe_load(meta_path.read_text()) or {}
        asof = max(asof, str(meta.get("asof", asof)))
    check_definition(g, election)
    check_president(g)
    check_primaries(g, primaries.definition())
    check_congress(g)
    check_races(g)
    check_polls(g, asof)
    check_forecast(g)
    check_site(g)
    check_live(g)
    if g.errors:
        print(f"✗ verify: {len(g.errors)} of {g.checks} checks failed")
        for e in g.errors[:40]:
            print("  -", e)
        return 1
    built = (FORECAST / "latest.json").exists() or election.frozen
    print(f"✓ verify {election.id}: {g.checks} checks passed" + ("" if built else " (no forecast yet)"))
    return 0
