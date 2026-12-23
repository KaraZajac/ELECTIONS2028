"""What the website reads while there is no forecast yet: both primaries, the map
and the seats that are up. Written to data/<election>/site/ by `elections export`;
the contract is docs/site-data.md.

    meta.json            what this is, the polls behind it, what happens when
    primaries.json       each party's odds, contests and polling averages, and how
                         the model did on past races
    primary_polls.json   every poll, newest first
    map.json             who wins each state at each national margin
    seats.json           who holds each seat in Congress and each governor's office
                         that is up, whether they are running, and how it went last time

Everything comes from what `elections primaries`, `elections map`, `elections build
--only seats` and the backtest left in data/<election>/. Once there is a forecast,
site_export.py writes the folder, and has to take these along.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter

import yaml

from elections.election import election
from elections.model import electoral_map
from elections.model import nomination as N
from elections.model import primaries as M
from elections.model.polls import canonical_pollster
from elections.paths import DATA, SITE
from elections.pipeline import fetch, states
from elections.pipeline import primaries as src
from elections.pipeline import seats as up

FILES = ("meta", "primaries", "primary_polls", "map", "seats")
EVENTS = election.dir / "events.yaml"
ENOUGH = 3               # polls an average needs to be a point on the trend
SHOWN = 3.0              # % someone must have reached at some point to be on it
LOOKS = {"d90": "90 days before", "eve": "eve of the first contest", "before_super": "eve of Super Tuesday",
         "after_super": "after it"}
ATTRIBUTION = [
    "Primary polls: VoteHub (votehub.com, CC BY 4.0)",
    "The seats up for election and results of past elections: Wikipedia contributors (CC BY-SA 4.0)",
    "Presidential results by district: The Downballot (the-downballot.com/p/data)",
    "Votes by census block, for districts that were redrawn: Dave's Redistricting App (CC BY-SA 4.0), from the Voting and Election "
    "Science Team (CC BY 4.0). This data was generated using data from the Redistricting Data Hub.",
    "Polling averages of past primaries: FiveThirtyEight (CC BY 4.0)",
    "Pollster ratings: Silver Bulletin; FiveThirtyEight (CC BY 4.0)",
    "Past presidential results: MIT Election Data and Science Lab, U.S. President 1976–2024 (doi:10.7910/DVN/42MVDX)",
    "Voters by state: U.S. Census Bureau. This product uses the Census Bureau Data API but is not endorsed or "
    "certified by the Census Bureau.",
]


def trend(inp: N.Inputs, party: str, asof: str) -> dict:
    """The national average each week, back from today for as long as there
    were polls enough; people no longer in it included."""
    points, day = [], asof
    while len(weighed := N.weighed(inp, party, day).get("US", [])) >= ENOUGH:
        points.append((day, M.average(weighed)))
        day = src.shift(day, -7)
    points.reverse()
    best: dict[str, float] = {}
    for _, average in points:
        for c, v in average.items():
            best[c] = max(best.get(c, 0), v)
    now = points[-1][1] if points else {}
    who = sorted((c for c, v in best.items() if v >= SHOWN), key=lambda c: (-now.get(c, 0), -best[c]))
    return {"dates": [d for d, _ in points], "avg": {c: [round(a[c], 1) if c in a else None for _, a in points] for c in who}}


def one_party(inp: N.Inputs, party: str, x: dict, asof: str) -> dict:
    """`x`: the party's part of `elections primaries`' output."""
    spec, weighed = inp.spec[party], N.weighed(inp, party, asof)
    everyone, total = M.average(weighed["US"]), sum(c["delegates"] for c in spec["contests"])
    high = lambda d: dict(sorted(d.items(), key=lambda kv: -kv[1]))
    contests = []
    for c in spec["contests"]:
        s, polls = x["states"].get(c["state"]) or {}, x["polls"].get(c["state"])
        contests.append({"state": c["state"], "date": c["date"], "assumed": bool(c.get("assumed")), "caucus": bool(c.get("caucus")),
                         "delegates": c["delegates"], "win": high(s.get("win", {})), "share": high(s.get("share", {})),
                         "polls": high(polls) if polls else None, "n_polls": len(weighed.get(c["state"], [])) if polls else 0})
    return {
        "first": x["first"], "first_assumed": any(c["assumed"] for c in contests if c["date"] == x["first"]),
        "delegates": total, "needed": total // 2 + 1,
        "n_polls": len(weighed["US"]), "latest_poll": x["latest_poll"], "assumed_dates": x["assumed_dates"],
        "newcomer": x["newcomer"], "no_majority": x["no_majority"],
        "candidates": [{"name": c["name"], "polls": c["polls"], "most": c["most"], "majority": c["majority"],
                        "home": spec["home"].get(c["name"])} for c in x["candidates"]],
        "out": [{"name": c, "why": why, "polls": round(everyone[c], 1) if c in everyone else None}
                for c, why in spec["out"].items()],
        "declared": [{"name": c, "date": str(day)} for c, day in sorted((spec.get("declared") or {}).items(), key=lambda kv: str(kv[1]))],
        "checked": str(spec["checked"]),
        "contests": contests, "trend": trend(inp, party, asof)}


def past(backtest: dict) -> dict:
    """How the model did: on seven past nominations, and on their states."""
    states = backtest["states_on_the_eve"]
    return {
        "tests": [{"race": race, "year": int(race[:4]), "party": race[4], "nominee": r["nominee"],
                   **{k: r[look]["nominee"] for k, look in LOOKS.items()}} for race, r in backtest["nomination"]["races"].items()],
        "state_test": {"n": states["n"], "right": states["right"], "national_leader_right": states["national_leader_right"],
                       "favorites": [{k: b[k] for k in ("said", "n", "happened")} for b in states["favorites"]]}}


def polls() -> list[dict]:
    """Every poll with its shares, newest first."""
    by: dict[tuple, dict] = {}
    with open(src.POLLS, newline="") as f:
        for r in csv.DictReader(f):
            p = by.setdefault((r["race"], r["place"], r["source"]), {
                "party": r["race"][-1], "place": r["place"], "pollster": r["pollster"], "start": r["start"], "end": r["end"],
                "n": int(r["n"]) if r["n"] else None, "population": r["population"] or None, "url": r["url"] or None, "shares": []})
            p["shares"].append([r["candidate"], float(r["share"])])
    for p in by.values():
        p["shares"].sort(key=lambda s: -s[1])
    newest = sorted(by.values(), key=lambda p: (p["party"], p["place"] != "US", p["place"], p["pollster"]))
    return sorted(newest, key=lambda p: (p["end"], p["start"] or ""), reverse=True)


def seat(x: dict) -> dict:
    """One row of the seats' tables."""
    num = lambda v: round(float(v), 1) if v else None
    names, runs = x["incumbent"].split(" & ") if x["incumbent"] else [], up.answer(x)
    parties = x["inc_party"].split(" & ")
    said = (re.sub(r"^(incumbent|interim appointee)\s+", "", s, flags=re.I) for s in x["status"].split("; "))
    return {
        "id": x["id"], "chamber": x["chamber"], "state": x["state"], "label": x["label"],
        "party": x["inc_party"] if len(parties) == 1 and x["inc_party"] else None,
        "holders": [{"name": n, "party": p or None, "first_elected": int(y) if y else None}
                    for n, p, y in zip(names, parties * len(names) if len(parties) == 1 else parties, x["first_elected"].split(" & "))],
        "running": runs, "leaving": "; ".join(s[:1].lower() + s[1:] for s in said) if runs is False else None,
        "changed": x["changed"] or None, "note": x["notes"] or None,
        "lean": num(x["lean"]), "new_lines": x["lines"] == "new",
        "last": {"year": int(x["last_year"]), "margin": num(x["last_margin"]), "d": x["last_d"], "r": x["last_r"]} if x["last_year"]
        else up.otherwise(x)}


def seats() -> dict:
    """Every seat that is up, and what each party has in its chamber."""
    chambers, out, read = {}, [], up.last_read()
    for name, c in election.chambers.items():
        rows = [seat(x) for x in sorted(up.table(name), key=lambda x: x["label"])]
        held = Counter(p for x in rows for p in ([h["party"] for h in x["holders"]] or [x["party"]]) if p)
        chambers[name] = {"seats": c["seats"], "majority": c["majority"], "up": len(rows), "held": dict(sorted(held.items())),
                          "empty": len(rows) - sum(held.values()), "not_up": c.get("seats_not_up") or {}, "checked": read[name][:10],
                          "article": f"https://en.wikipedia.org/wiki/{states.OVERVIEW[name].replace(' ', '_')}"}
        out += rows
    return {"chambers": chambers, "maps": [{"state": st, "what": v["what"]} for st, v in election.lean.get("new_lines", {}).items()], "seats": out}


def build() -> dict[str, dict]:
    for path, command in ((N.LATEST, "primaries"), (electoral_map.OUT, "map"), (DATA / "backtest_primaries.yaml", "backtest --only primaries")):
        if not path.exists():
            raise SystemExit(f"no {fetch.shown(path)} — run `elections {command}` first")
    latest, inp, every = json.loads(N.LATEST.read_text()), N.load(), polls()
    asof = latest["asof"]
    files = {
        "meta": {"name": election.name, "model": election.model, "phase": "early", "election_day": election.day,
                 "polls": {"n": len(every), "pollsters": len({canonical_pollster(p["pollster"]) for p in every}),
                           "latest": max(p["end"] for p in every)},
                 "events": yaml.safe_load(EVENTS.read_text())["events"],
                 "license": {"code": "MIT", "data": "CC BY-SA 4.0"}, "repo": election.repo, "site": election.site,
                 "attribution": ATTRIBUTION},
        "primaries": {"status": "test", "parties": {p: one_party(inp, p, x, asof) for p, x in latest["parties"].items()},
                      **past(yaml.safe_load((DATA / "backtest_primaries.yaml").read_text()))},
        "primary_polls": {"polls": every},
        "map": json.loads(electoral_map.OUT.read_text()), "seats": seats()}
    return {name: {"generated": latest["generated"], "asof": asof, **files[name]} for name in FILES}


def main() -> None:
    SITE.mkdir(parents=True, exist_ok=True)
    sizes = []
    for name, doc in build().items():
        path = SITE / f"{name}.json"
        path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
        sizes.append(f"{path.name} {path.stat().st_size / 1024:.0f}K")
    print(f"✓ export (no forecast yet): {', '.join(sizes)}")
