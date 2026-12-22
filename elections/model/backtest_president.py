"""`elections backtest --only president`: size the presidential model, then
test it on the five elections there are full polls for, 2008-2024.

Each size is fitted on its own evidence, never on the test's score:

  prior_sd   the national margin's: its root mean square since 1988
  swing      how states left their lean, 2000-2024 (maximum likelihood)
  national   the national average's miss on the eve since 1988 (NATIONAL)
  the rest   our own averages' misses in the states and the nation, 2008-2024,
             at DAYS before each election (maximum likelihood); growth, how
             much larger they are early on, is set, not fitted (params.yaml)

The test leaves an election out, fits everything on the others, and forecasts
the one left out from the averages as they stood that day. Maine and Nebraska
count as one contest each: their districts' past results aren't in the tables.

The map alone gets a test too (`elections map`): each election since 2000
from the two before it and its own national margin, without any poll.

Reads data/<election>/history/ and races/president.csv (pipeline/president.py),
writes data/<election>/backtest_president.yaml.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import yaml

from elections.model import president as Q
from elections.model.forecast import PARAMS
from elections.paths import DATA
from elections.pipeline import president as src

OUT = DATA / "backtest_president.yaml"
SWINGS = range(2000, 2025, 4)
CLOSE = 10              # a close state was decided by under 10 points
FAR = 25                # averages beyond this are left out of the fit: safe states' polls
                        # miss by more, through undecideds, and it never matters
SIMS = 20000
# The final national average's miss (result minus average, points): FiveThirty-
# Eight's averages against MEDSL's results, printed by research/polling_error.py.
NATIONAL = {1988: 3.6, 1992: -2.1, 1996: -5.5, 2000: 4.5, 2004: -0.8, 2008: 0.0, 2012: 3.6, 2016: -2.2,
            2020: -4.3, 2024: -2.8}
# Electoral votes by census: 1990's (2000), 2000's (2004, 2008), 2010's (2012-2020);
# 2024 has today's.
VOTES = {
    2000: "AL9 AK3 AZ8 AR6 CA54 CO8 CT8 DE3 DC3 FL25 GA13 HI4 ID4 IL22 IN12 IA7 KS6 KY8 LA9 ME4 MD10 MA12 MI18 "
          "MN10 MS7 MO11 MT3 NE5 NV4 NH4 NJ15 NM5 NY33 NC14 ND3 OH21 OK8 OR7 PA23 RI4 SC8 SD3 TN11 TX32 UT5 VT3 "
          "VA13 WA11 WV5 WI11 WY3",
    2008: "AL9 AK3 AZ10 AR6 CA55 CO9 CT7 DE3 DC3 FL27 GA15 HI4 ID4 IL21 IN11 IA7 KS6 KY8 LA9 ME4 MD10 MA12 MI17 "
          "MN10 MS6 MO11 MT3 NE5 NV5 NH4 NJ15 NM5 NY31 NC15 ND3 OH20 OK7 OR7 PA21 RI4 SC8 SD3 TN11 TX34 UT5 VT3 "
          "VA13 WA11 WV5 WI10 WY3",
    2012: "AL9 AK3 AZ11 AR6 CA55 CO9 CT7 DE3 DC3 FL29 GA16 HI4 ID4 IL20 IN11 IA6 KS6 KY8 LA8 ME4 MD10 MA11 MI16 "
          "MN10 MS6 MO10 MT3 NE5 NV6 NH4 NJ14 NM5 NY29 NC15 ND3 OH18 OK7 OR7 PA20 RI4 SC9 SD3 TN11 TX38 UT6 VT3 "
          "VA13 WA12 WV5 WI10 WY3"}


class History:
    def __init__(self) -> None:
        self.results = src.read_results()
        with open(src.CONTESTS, newline="") as f:
            rows = {r["id"]: r for r in csv.DictReader(f)}
        self.states = [c for c in rows if "-" not in c]
        votes = {y: {x[:2]: int(x[2:]) for x in t.split()} for y, t in VOTES.items()}
        if any(sum(v.values()) != 538 for v in votes.values()):
            raise ValueError("a past map's electoral votes don't sum to 538")
        votes |= {2016: votes[2012], 2020: votes[2012], 2004: votes[2008]}
        votes[2024] = {c: sum(int(r["votes"]) for r in rows.values() if r["state"] == c) for c in self.states}
        self.contests, self.margin, self.nation = {}, {}, {}
        for y in SWINGS:
            table = src.state_table(self.results, y)
            self.contests[y] = Q.Contests([{**rows[c], **table[c], "votes": votes[y][c]}
                                           for c in self.states])
            self.nation[y], m = src.margins(self.results[y])
            self.margin[y] = np.array([m[c] for c in self.states])
        self.polls: dict[tuple, dict] = defaultdict(dict)          # (year, days) -> contest -> average
        with open(src.AVERAGES, newline="") as f:
            for r in csv.DictReader(f):
                self.polls[int(r["year"]), int(r["days"])][r["contest"]] = {
                    k: float(r[k]) for k in ("margin", "var", "n_eff")}


# -------------------------------------------------------------------- fits

def log_normal(cov: np.ndarray, e: np.ndarray) -> float:
    root = np.linalg.cholesky(cov)
    z = np.linalg.solve(root, e)
    return float(-0.5 * z @ z - np.log(np.diag(root)).sum() - 0.5 * len(e) * math.log(2 * math.pi))


def climb(f, start: list[float]) -> list[float]:
    """Maximize f over positive sizes: one at a time, up or down, by smaller
    and smaller factors. Slow and dependable, and there are only a few."""
    x, step = np.log(start), 0.4
    best = f(np.exp(x))
    while step > 0.03:
        moved = False
        for i in range(len(x)):
            for s in (step, -step):
                y = x.copy()
                y[i] = min(max(y[i] + s, -3.0), 3.5)
                got = f(np.exp(y))
                if got > best + 1e-6:
                    x, best, moved = y, got, True
                    break
        if not moved:
            step /= 2
    return [float(v) for v in np.exp(x)]


SWING, MISS = ("own", "similar", "length", "region"), ("similar", "length", "own", "per_poll")


def swing_fit(h: History, years: list[int]) -> dict:
    use = np.array([c != "DC" for c in h.states])               # DC, 85 points from the nation, is no guide

    def f(x):
        total = 0.0
        for y in years:
            c = h.contests[y]
            w = c.share[use]
            cov = c.around_the_nation(**dict(zip(SWING, x)))[np.ix_(use, use)]
            # weighted by votes, swings cancel out: that direction says nothing, so give it a fixed spread
            cov = cov + np.outer(w, w) / (w @ w) + 1e-6 * np.eye(len(w))
            total += log_normal(cov, h.margin[y][use] - h.nation[y] - c.lean[use])
        return total
    return dict(zip(SWING, climb(f, [4.0, 5.0, 1.6, 2.5])))


def misses(h: History, year: int, days: int):
    """(contests polled within FAR, their averages and the national one)"""
    at = h.polls[year, days]
    c = h.contests[year]
    ids = [k for k, a in at.items() if k in c.index and k != "DC" and abs(a["margin"]) < FAR]
    return [c.index[k] for k in ids], [at[k] for k in ids] + [at["US"]]


def miss_fit(h: History, years: list[int], national: float, growth: float) -> dict:
    data = [(y, d, *misses(h, y, d)) for y in years for d in src.DAYS if "US" in h.polls[y, d]]

    def f(x):
        p = {"national": national, "growth": growth, **dict(zip(MISS, x))}
        return sum(log_normal(
            Q.miss_cov(h.contests[y], ix, np.array([a["var"] + p["per_poll"] ** 2 / a["n_eff"] for a in got]), p, d),
            np.array([*h.margin[y][ix], h.nation[y]]) - [a["margin"] for a in got]) for y, d, ix, got in data)
    return {"national": national, "growth": growth, **dict(zip(MISS, climb(f, [3.5, 2.2, 1.5, 4.5])))}


def rms(xs) -> float:
    xs = list(xs)
    return math.sqrt(sum(x * x for x in xs) / len(xs))


def fit(leave: int | None = None) -> dict:
    """Every size, from every election but `leave`."""
    h = History()
    growth = yaml.safe_load(PARAMS.read_text())["president"]["polls"]["value"]["growth"]
    return {"prior_sd": rms(src.margins(h.results[y])[0] for y in NATIONAL if y != leave),
            "swing": swing_fit(h, [y for y in SWINGS if y != leave]),
            "polls": miss_fit(h, [y for y in src.DATES if y != leave],
                              rms(m for y, m in NATIONAL.items() if y != leave), growth)}


# -------------------------------------------------------------------- test

def forecast(h: History, year: int, days: int, p: dict) -> Q.Joint:
    at = h.polls[year, days]
    return Q.estimate(h.contests[year], at["US"], {k: a for k, a in at.items() if k in h.states}, p, days)


def fat_tailed(rng: np.random.Generator, n: int, nu: float) -> np.ndarray:
    return rng.standard_t(nu, n) * math.sqrt((nu - 2) / nu)


def grade(h: History, year: int, m: np.ndarray) -> dict:
    """Simulated margins (simulations x states) against what happened."""
    won, votes = h.margin[year] > 0, h.contests[year].votes
    p = (m > 0).mean(axis=0).clip(1e-4, 1 - 1e-4)
    ev, actual = (m > 0) @ votes, int(won @ votes)
    close = abs(h.margin[year]) < CLOSE
    lo, mid, hi = (int(np.percentile(ev, q)) for q in (10, 50, 90))
    p_d = float((ev >= 270).mean())
    return {"p_d": p_d, "d_votes": {"p10": lo, "p50": mid, "p90": hi, "actual": actual}, "in_band": bool(lo <= actual <= hi),
            "winner_log": -math.log(max(p_d if actual >= 270 else float((ev < 269).mean()), 1e-3)),
            "states_right": int(((p > 0.5) == won).sum()), "brier": float(((p - won) ** 2).mean()),
            "brier_close": float(((p - won) ** 2)[close].mean()),
            "log_loss": float(-np.log(np.where(won, p, 1 - p)).mean()),
            # how far the whole distribution of electoral votes is from the count (0 is perfect)
            "votes_crps": float(np.abs(ev - actual).mean()
                                - 0.5 * np.abs(ev - np.random.default_rng(0).permutation(ev)).mean()),
            "p": p, "won": won}


SCORES = ("brier", "brier_close", "log_loss", "votes_crps", "winner_log")


def summarize(graded: dict[tuple, dict]) -> dict:
    """{(year, days): grade()} -> averages by days before the election."""
    out = {}
    for d in sorted({d for _, d in graded}):
        g = [v for (_, k), v in graded.items() if k == d]
        out[d] = {k: round(float(np.mean([x[k] for x in g])), 4) for k in SCORES}
        out[d]["in_band"] = f"{sum(x['in_band'] for x in g)}/{len(g)}"
    return out


def main() -> dict:
    h = History()
    years = list(src.DATES)
    with ProcessPoolExecutor(3) as pool:
        full, *held = pool.map(fit, [None, *years])
    nu = yaml.safe_load(PARAMS.read_text())["national"]["nu"]["value"]
    graded = {}
    for y, p in zip(years, held):
        for d in src.DAYS:
            if "US" in h.polls[y, d]:
                rng = np.random.default_rng(10 * y + d)
                graded[y, d] = grade(h, y, forecast(h, y, d, p).draw(fat_tailed(rng, SIMS, nu), rng)[0])
    swing_without = dict(zip(years, (p["swing"] for p in held)))
    alone = {}
    for y in SWINGS:
        rng = np.random.default_rng(y)
        p = {"prior_sd": full["prior_sd"], "swing": swing_without.get(y) or swing_fit(h, [k for k in SWINGS if k != y])}
        j = Q.estimate(h.contests[y], None, {}, p, 0)
        alone[y] = grade(h, y, j.draw(np.full(SIMS, (h.nation[y] - j.nation[0]) / j.nation[1]), rng)[0])
    bins = defaultdict(list)
    for (y, d), g in graded.items():
        if d <= 90:
            for p, w in zip(g["p"], g["won"]):
                bins[min(9, int(p * 10))].append((p, w))
    neat = lambda p: {"prior_sd": round(p["prior_sd"], 2),
                      **{k: {a: round(b, 2) for a, b in p[k].items()} for k in ("swing", "polls")}}
    out = {
        "generated_by": "python3 -m elections backtest --only president",
        "what": "each election 2008-2024 forecast from our polling averages of the day, by a model fitted on the others",
        "fit": neat(full), "fit_without": {y: neat(p) for y, p in zip(years, held)},
        "scores": summarize(graded),
        "elections": {y: {d: {"p_d": round(graded[y, d]["p_d"], 3), "d_votes": graded[y, d]["d_votes"],
                              "states_right": f"{graded[y, d]['states_right']}/{len(h.states)}"}
                          for d in src.DAYS if (y, d) in graded} for y in years},
        "map_alone": {y: {"national_margin": round(h.nation[y], 2), "p_d": round(g["p_d"], 3), "d_votes": g["d_votes"],
                          "in_band": g["in_band"]} for y, g in alone.items()},
        "calibration": [{"bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}", "n": len(v),
                         "forecast": round(float(np.mean([p for p, _ in v])), 3),
                         "happened": round(float(np.mean([w for _, w in v])), 3)} for b, v in sorted(bins.items())]}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False))
    show(out)
    return out


def show(out: dict) -> None:
    f = out["fit"]
    print(f"president: national margins sd {f['prior_sd']}; swings {f['swing']}; polls {f['polls']}")
    print("  days   " + "".join(f"{y:>8}" for y in out["elections"]) + "     state Brier  electoral votes off  in 80% band")
    for d, s in out["scores"].items():
        p = "".join(f"{e[d]['p_d']:8.0%}" if d in e else "       —" for e in out["elections"].values())
        print(f"  {d:4d}   {p}        {s['brier']:.4f}         {s['votes_crps']:5.1f}           {s['in_band']}")
    print("  (chance of a Democratic win; 2016 and 2024 went Republican)")
    m = out["map_alone"]
    print("  the map alone, given the national margin: " + ", ".join(
        f"{y} {v['d_votes']['p50']} votes (was {v['d_votes']['actual']})" for y, v in m.items())
        + f"; in the 80% band {sum(v['in_band'] for v in m.values())}/{len(m)}")
