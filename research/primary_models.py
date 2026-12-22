#!/usr/bin/env python3
"""What helps call a primary the day before it? Seven open races, 2008-2024.

    python3 research/primary_models.py        (a minute or two; no downloads)

1. The same model told less: national polls only; with the results so far;
   with the state's own polls; with everything.
2. What makes two states alike to a party's voters: nothing, region, how Black
   and college-educated and urban they are, or both. Log-likelihood of how the
   candidates' results differed from national polls, on a race left out.

The answers are in RESEARCH.md. Reads the committed tables in data/2028/.
"""

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ["ELECTION"] = "2028"
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # small matrices: threads only get in the way
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from elections.model import backtest_primaries as B  # noqa: E402
from elections.model import primaries as M  # noqa: E402
from elections.pipeline import primaries as src  # noqa: E402

TOLD = {"national polls only": (False, False), "and the results so far": (True, False),
        "and the state's own polls": (False, True), "everything": (True, True)}
ALIKE = {"nothing": (), "region": ("region",), "similar voters": ("similar", "length"),
         "both": ("region", "similar", "length")}


def calls(race):
    """{told: [(right, chance given to the winner)]}"""
    h, doc = B.History(), yaml.safe_load(B.OUT.read_text())
    p = {**B.fixed(), **{k: v for k, v in doc["fit"].items() if k not in "DR"}, **doc["fit_without"][race]}
    out = {k: [] for k in TOLD}
    for day in sorted({c["date"] for c in h.results[race]}):
        for told, (results, polls) in TOLD.items():
            s = h.season(race, src.shift(day, -1), only_next=True)
            s.voted, s.polls = s.voted if results else [], s.polls if polls else {}
            if sum(v >= p["least"] for v in s.national.values()) < 2:
                continue
            got = M.play(s, h.states, p, sims=3000, seed=7)["states"]
            for c in h.results[race]:
                if c["date"] == day and c["state"] in got:
                    odds, won = got[c["state"]]["win"], max(c["shares"], key=c["shares"].get)
                    out[told].append((max(odds, key=odds.get) == won, odds.get(won, 0.0)))
    return out


def alike(job):
    """Fit how states differ on a party's other races, and score this one."""
    race, use = job
    h = B.History()
    home, home_sd = B.home_bonus(h)
    keys = [k for k in B.KERNEL if k in ("own", "level", "caucus") or k in use]

    def score(x, races):
        p = {"similar": 0.0, "length": 1.0, "region": 0.0, **dict(zip(keys, x))}
        c = h.states.differ(p, race[4])
        return sum(B.log_normal(c[np.ix_(ix, ix)] + np.diag(p["caucus"] ** 2 * caucus + home_sd ** 2 * at_home), d)
                   for r in races for ix, d, caucus, at_home in B.differences(h, r, home))
    others = [r for r in h.results if r[4] == race[4] and r != race]
    start = {"own": 0.3, "similar": 0.4, "length": 1.5, "region": 0.2, "level": 0.1, "caucus": 0.4}
    return score(B.climb(lambda x: score(x, others), [start[k] for k in keys]), [race])


if __name__ == "__main__":
    races = list(src.PAGES)
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(calls, races))
        jobs = [(r, use) for use in ALIKE.values() for r in races]
        ll = dict(zip(jobs, pool.map(alike, jobs)))
    print("1. Each contest, the day before           called right   log loss (lower is better)")
    for told in TOLD:
        v = [x for g in got for x in g[told]]
        print(f"   {told:36s}  {np.mean([a for a, _ in v]):6.0%} of {len(v)}   {B.surprise_of(b for _, b in v):.3f}")
    print("\n2. States alike by                        Democrats   Republicans   (higher is better)")
    for name, use in ALIKE.items():
        d, r = (sum(ll[x, use] for x in races if x[4] == party) for party in "DR")
        print(f"   {name:36s}  {d:9.1f}   {r:11.1f}")
