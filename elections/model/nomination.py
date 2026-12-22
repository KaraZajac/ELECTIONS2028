"""`elections primaries`: this election's two nominations, from the polls so far.

Takes the national average of every candidate still in (primaries.yaml says
who is out), the states' own polls and any results, and plays both seasons
forward (primaries.py). Writes data/<election>/primaries.json.
"""

from __future__ import annotations

import csv
import datetime as dt
import json

import yaml

from elections.election import election
from elections.model import pollsters as PQ
from elections.model import polls as P
from elections.model import primaries as M
from elections.model.forecast import PARAMS
from elections.paths import DATA
from elections.pipeline import primaries as src
from elections.pipeline.president import CONTESTS

OUT = DATA / "primaries.json"
PARTY = {"D": "Democrats", "R": "Republicans"}
EARLY = 400              # days before voting that `newcomer` was measured at


def params() -> dict:
    """params.yaml's, with the backtest's measurements in place of its own."""
    p = {k: v["value"] for k, v in yaml.safe_load(PARAMS.read_text())["primaries"].items()}
    path = DATA / "backtest_primaries.yaml"
    if path.exists():
        p |= yaml.safe_load(path.read_text())["fit"]
    return p


def season(party: str, spec: dict, polls: dict, asof: str, quality: dict, p: dict) -> M.Season:
    contests = [M.Contest(c["date"], c["state"], c["delegates"], bool(c.get("caucus"))) for c in spec["contests"]]
    averages = {place: M.average(v, asof, quality, p["half_life_days"], p["max_age_days"])
                for (who, place), v in polls.items() if who == party}
    averages = {place: {c: x for c, x in a.items() if c not in spec["out"]} for place, a in averages.items()}
    return M.Season(party=party, day=asof, first=min(c.date for c in contests), national=averages.pop("US", {}),
                    ahead=[c for c in contests if c.date > asof], polls=averages, home=spec["home"])


def estimate(asof: str, sims: int) -> dict:
    """Both parties' odds. `most`: of having the most delegates at the end,
    after `newcomer`, the chance it's someone the polls don't ask about yet."""
    p, polls = params(), src.read_polls()
    with open(CONTESTS, newline="") as f:
        states = M.States([r for r in csv.DictReader(f) if "-" not in r["id"]])
    ratings = PQ.load_ratings(PQ.read_rating_rows(DATA / "pollster_ratings" / "ratings.csv"))
    names = {x["pollster"] for v in polls.values() for x in v}
    quality = {P.canonical_pollster(q["pollster"]): q["weight"] for q in PQ.quality_table(names, ratings)}
    out = {"asof": asof, "parties": {}}
    for party, spec in src.definition().items():
        s = season(party, spec, polls, asof, quality, p)
        if not s.national:
            continue
        got = M.play(s, states, p, sims=sims, seed=election.seed)
        new = p["newcomer"] * min(max(M.days_between(asof, s.first), 0) / EARLY, 1.0)
        latest = max(x["end"] for x in polls[party, "US"] if x["end"] <= asof)
        out["parties"][party] = {
            "first": s.first, "latest_poll": latest, "assumed_dates": sum(bool(c.get("assumed")) for c in spec["contests"]),
            "contests": len(spec["contests"]), "out": spec["out"], "newcomer": round(new, 3), "no_majority": got["no_majority"],
            "candidates": [{"name": c, "polls": round(s.national[c], 1), "most": round(got["most"][c] * (1 - new), 4),
                            "majority": round(got["majority"][c] * (1 - new), 4)}
                           for c in sorted(got["candidates"], key=lambda c: -got["most"][c])],
            "states": got["states"]}
    return out


def main(*, asof: str | None = None, sims: int = 20_000) -> dict:
    if not src.definition():
        raise SystemExit(f"no curated/{election.id}/primaries.yaml")
    if not src.POLLS.exists():
        raise SystemExit("no primary polls — run `elections pull --only primaries`, then `elections build --only primaries`")
    asof = asof or dt.date.today().isoformat()
    out = estimate(asof, sims)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    show(out)
    return out


def show(out: dict) -> None:
    day = lambda d: f"{dt.date.fromisoformat(d):%B} {int(d[8:])}, {d[:4]}"
    print(f"{election.year} nominations, as of {day(out['asof'])}")
    for party, x in out["parties"].items():
        left = M.days_between(out["asof"], x["first"])
        print(f"\n{PARTY[party]}: first vote {day(x['first'])}, {left} days away; latest poll {day(x['latest_poll'])}")
        print(f"  {'':28s}polls now   most delegates")
        for c in x["candidates"][:7]:
            print(f"  {c['name']:28s}{c['polls']:6.0f}%   {c['most']:10.0%}")
        rest = sum(c["most"] for c in x["candidates"][7:])
        print(f"  {'anyone else in the polls':28s}{'':7s}   {rest:10.0%}")
        if x["newcomer"]:
            print(f"  {'someone not in them yet':28s}{'':7s}   {x['newcomer']:10.0%}")
        print(f"  Nobody with a majority of delegates: {x['no_majority']:.0%}")
    print("\nThis far out, treat it as a test of the model and not as a forecast: leads this early have been")
    print("worth little, who runs isn't settled, and most dates and delegate rules are assumed.")
