#!/usr/bin/env python3
"""Which parts of the presidential model earn their place? 2008-2024.

    python3 research/president_models.py        (under a minute; no downloads)

Four questions, the first two answered on elections the numbers weren't fitted on:

1. When polls miss, which states miss together: a region's, or those with
   similar voters? (log-likelihood of the misses; higher is better)
2. Is the model better than 2026's recipe, one state at a time, and why?
3. Do a state's Senate and governor polls miss with its presidential polls?
4. What has a lead in the final national polls been worth, since 1988?

The answers are in RESEARCH.md. Reads the committed tables in data/2028/ and,
for question 3, data/2026/backtest_statewide.yaml.
"""

import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ["ELECTION"] = "2028"
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")      # small matrices: threads only get in the way
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
import yaml  # noqa: E402

from elections.model import backtest_president as B  # noqa: E402
from elections.paths import ROOT  # noqa: E402
from elections.pipeline import president as src  # noqa: E402

YEARS, DAYS = list(src.DATES), (1, 7, 14, 30, 60, 90)
H = B.History()


# 1 ---------------------------------------------------------- who misses together

def together(kind, days):
    """Leave-one-election-out log-likelihood of the states' misses."""
    data = [(y, *B.misses(H, y, days)) for y in YEARS]

    def one(x, y, ix, got):
        own, shared, reach, per_poll = x
        c = H.contests[y]
        p = {"own": own, "similar": 0.0, "length": 1.0}
        if kind == "similar voters":
            p |= {"similar": shared, "length": reach}
        elif kind == "region":
            p |= {"region": shared}
        n = len(ix)
        cov = np.full((n + 1, n + 1), 3.4 ** 2) + np.diag([a["var"] + per_poll ** 2 / a["n_eff"] for a in got])
        cov[:n, :n] += c.around_the_nation(**p)[np.ix_(ix, ix)]
        return B.log_normal(cov, np.array([*H.margin[y][ix], H.nation[y]]) - [a["margin"] for a in got])
    start = [2.0, 3.0, 2.0, 4.0]
    return sum(one(B.climb(lambda x: sum(one(x, *d) for d in data if d is not left), start), *left) for left in data)


# 2 -------------------------------------------------------------- does it help

def recipe(y, days, rng, modest):
    """2026's way: blend each state's polls with its lean plus the national
    polls, then add national, regional and state errors of 2026's sizes."""
    at, c = H.polls[y, days], H.contests[y]
    us, n = at["US"]["margin"], len(c.ids)
    mu, sd = np.zeros(n), np.zeros(n)
    for i, k in enumerate(c.ids):
        parts = [(us + c.lean[i], 4.6)]                        # sd of the swing from the lean, 2004-2024
        if k in at:
            parts.append((at[k]["margin"], math.sqrt(1.6 ** 2 + 6.0 ** 2 / at[k]["n_eff"] + at[k]["var"])))
        w = [1 / s ** 2 for _, s in parts]
        mu[i], sd[i] = sum(a * b for a, (b, _) in zip(w, parts)) / sum(w), sum(w) ** -0.5
    keep = 5.6 ** 2 / (5.6 ** 2 + 3.5 ** 2) if modest else 1.0      # a lead's worth, when margins are modest
    regions = sorted(set(c.region))
    return (mu + (keep - 1) * us + math.sqrt(keep) * 3.5 * B.fat_tailed(rng, B.SIMS, 5)[:, None]
            + 1.5 * rng.standard_normal((B.SIMS, 4))[:, [regions.index(r) for r in c.region]]
            + rng.standard_normal((B.SIMS, n)) * 1.8 + rng.standard_t(6, (B.SIMS, n)) * math.sqrt(4 / 6) * sd)


def model(y, days, rng, fit, **change):
    p = {"prior_sd": change.get("prior_sd", fit["prior_sd"]), "swing": fit["swing"], "polls": fit["polls"]}
    if change.get("apart"):                                    # as much error, but each state's its own
        polls = fit["polls"]
        p["polls"] = {**polls, "similar": 0.0, "own": math.hypot(polls["own"], 0.75 * polls["similar"])}
    return B.forecast(H, y, days, p).draw(B.fat_tailed(rng, B.SIMS, 5), rng)[0]


def score(name):
    fits = yaml.safe_load(B.OUT.read_text())["fit_without"]
    make = {"2026's recipe": lambda y, d, r: recipe(y, d, r, False),
            "2026's recipe, margins modest": lambda y, d, r: recipe(y, d, r, True),
            "this model": lambda y, d, r: model(y, d, r, fits[y]),
            "  margins not assumed modest": lambda y, d, r: model(y, d, r, fits[y], prior_sd=60),
            "  polls miss state by state": lambda y, d, r: model(y, d, r, fits[y], apart=True)}[name]
    out = []
    for y in YEARS:
        close = (abs(H.margin[y]) < B.CLOSE) & np.array([k != "DC" for k in H.states])
        for d in DAYS:
            m = make(y, d, np.random.default_rng(10 * y + d))
            g = B.grade(H, y, m)
            cov = np.cov(m[:, close].T) + 1e-6 * np.eye(close.sum())
            out.append([g["brier"], g["votes_crps"], g["winner_log"],
                        B.log_normal(cov, H.margin[y][close] - m[:, close].mean(axis=0)) / close.sum()])
    return np.mean(out, axis=0)


# 3 ------------------------------------------------- other races in the state

def others():
    races = yaml.safe_load((ROOT / "data" / "2026" / "backtest_statewide.yaml").read_text())["races"]
    rows = []
    for y in (2016, 2020, 2024):
        at = H.polls[y, 1]
        mine = [r for r in races if r["year"] == y and r["state"] in at and r["d_party"] == "D"]
        pres = np.array([H.margin[y][H.states.index(r["state"])] - at[r["state"]]["margin"] for r in mine])
        theirs = np.array([r["error"] for r in mine])
        rows += [(a, b, r["chamber"]) for a, b, r in zip(pres - pres.mean(), theirs - theirs.mean(), mine)
                 if abs(r["actual"]) < 15]
    for ch in ("senate", "governor"):
        a, b = np.array([r[:2] for r in rows if r[2] == ch]).T
        print(f"  {ch:9s} {len(a):3d} races within 15 points: correlation {np.corrcoef(a, b)[0, 1]:+.2f}, "
              f"{a @ b / (a @ a):+.2f} points per point")


# 4 ------------------------------------------------------ a national lead

def leads():
    """Results against FiveThirtyEight's final averages (through zero: no side favored)."""
    result = {y: src.margins(H.results[y])[0] for y in B.NATIONAL}
    lead = {y: result[y] - miss for y, miss in B.NATIONAL.items()}
    for since in (1988, 2000):
        ys = [y for y in lead if y >= since]
        worth = sum(lead[y] * result[y] for y in ys) / sum(lead[y] ** 2 for y in ys)
        print(f"   since {since} ({len(ys)} elections): {worth:.2f} points per point")
    fit = yaml.safe_load(B.OUT.read_text())["fit"]
    a, b = fit["prior_sd"] ** 2, fit["polls"]["national"] ** 2
    print(f"   in the model, on the eve: {a / (a + b):.2f}")


if __name__ == "__main__":
    kinds, names = ("each its own", "region", "similar voters"), (
        "2026's recipe", "2026's recipe, margins modest", "this model", "  margins not assumed modest",
        "  polls miss state by state")
    with ProcessPoolExecutor(4) as pool:
        jobs = [(k, d) for d in (1, 30, 60) for k in kinds]
        ll = dict(zip(jobs, pool.map(together, *zip(*jobs))))
        scores = dict(zip(names, pool.map(score, names)))
    print("1. The states' misses, explained by (log-likelihood of an election left out):")
    print("   days before     " + "".join(f"{k:>16s}" for k in kinds))
    for d in (1, 30, 60):
        print(f"   {d:6d}          " + "".join(f"{ll[k, d]:16.1f}" for k in kinds))
    print("\n2. Forecasts from 90 days to 1 day out (lower is better, but the last):")
    print(f"   {'':32s} state Brier  electoral votes off  winner  close states together")
    for n, s in scores.items():
        print(f"   {n:32s}   {s[0]:.4f}         {s[1]:5.1f}          {s[2]:.3f}        {s[3]:.3f}")
    print("\n3. When the presidential polls miss in a state, do the others there?")
    others()
    print("\n4. What a lead in the final national polls has been worth:")
    leads()
