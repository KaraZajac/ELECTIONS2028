"""The presidential race: every state at once.

A House or Senate race is estimated on its own, and the simulator then adds
the errors races share. For president that loses too much: when polls miss in
one state they miss the same way where the voters are alike, and a poll of
Wisconsin says something about Minnesota. So the 56 contests are one
multivariate normal, updated once by everything known about them:

    what the past says    margin = N + lean + swing
        N       the national margin: Normal(0, prior_sd), so a big lead in the
                polls is trusted a little less than it looks, either way
        lean    the state against the nation in the last two elections
        swing   how far states move from it: each on its own, together with
                states whose voters are alike, and with their Census region

    what the polls say    average = margin + miss
        miss    national (every poll, state or national, shares it), alike
                states', the state's own, and one each poll carries alone
                (it shrinks with n_eff)

"Alike" is measured on three things the Census counts: how white (and not
Hispanic), how college-educated and how urban a state is. The correlation of
two states is exp(-(d / length)^2), d the root-mean-square gap in those,
each in standard deviations across the 50 states. On polls of 2008-2024 this
explains the misses far better than region does (backtest_president.py, which
fits every size here; data/<election>/backtest_president.yaml).

Maine and Nebraska give a vote to each district's winner. Their districts are
contests of their own, and the statewide result is their average, by votes
cast, in the estimate and in every simulation.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from elections.model import polls as P
from elections.model.simulate import STATE_REGION

TRAITS = ("white", "college", "urban")


@dataclass
class Joint:
    """The estimate, ready to draw from: margins = mu + loading * z + root @ e,
    z the shared national error (unit variance) and e independent normals."""
    ids: list[str]
    mu: np.ndarray
    sd: np.ndarray                    # total, the national error included
    loading: np.ndarray               # points per standard deviation of the national error
    root: np.ndarray
    share: np.ndarray                 # of the national vote; 0 for a district
    nation: tuple[float, float]       # the national margin: mean, sd

    def draw(self, z: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
        """(simulations x contests) margins, and the part of each that isn't
        the national error: what the state did by itself."""
        away = rng.standard_normal((len(z), self.root.shape[1])) @ self.root.T
        return self.mu + z[:, None] * self.loading + away, away


class Contests:
    """The contests and what is known about them before any poll. `rows`: id
    ('PA', 'ME-02'), votes (electoral), lean, share (of the national vote),
    and the three traits; a district's id starts with its state's."""

    def __init__(self, rows: list[dict]) -> None:
        self.ids = [r["id"] for r in rows]
        self.index = {c: i for i, c in enumerate(self.ids)}
        self.votes = np.array([int(r["votes"]) for r in rows])
        self.lean = np.array([float(r["lean"]) for r in rows])
        self.region = [STATE_REGION[c[:2]] for c in self.ids]
        share = np.array([float(r["share"]) for r in rows])
        state = np.array(["-" not in c for c in self.ids])
        # the nation is its states; a split state is its districts
        self.share = np.where(state, share, 0.0) / share[state].sum()
        parts = {c: [i for i, d in enumerate(self.ids) if d.startswith(c + "-")] for c in self.ids}
        self.units = [i for i, c in enumerate(self.ids) if not parts[c]]          # what is drawn
        self.whole = np.zeros((len(rows), len(self.units)))                      # units -> contests
        for i, c in enumerate(self.ids):
            for j, u in enumerate(self.units):
                if u == i:
                    self.whole[i, j] = 1.0
                elif u in parts[c]:
                    self.whole[i, j] = share[u] / share[parts[c]].sum()
            if parts[c]:                      # districts measured apart from their state: line them up
                w = share[parts[c]] / share[parts[c]].sum()
                self.lean[parts[c]] += self.lean[i] - w @ self.lean[parts[c]]
        self.lean -= self.share @ self.lean                          # leans are around the nation
        x = np.array([[float(r[t]) for t in TRAITS] for r in rows])
        base = x[[i for i, c in enumerate(self.ids) if state[i] and c != "DC"]]
        x = (x - base.mean(axis=0)) / base.std(axis=0)
        self.gap2 = ((x[:, None] - x[None]) ** 2).mean(axis=-1)

    def alike(self, length: float) -> np.ndarray:
        return np.exp(-self.gap2 / length ** 2)

    def around_the_nation(self, own: float, similar: float, length: float, region: float = 0.0) -> np.ndarray:
        """Covariance of something each state does around the national figure:
        alone, with alike states and with its region. Weighted by votes it
        cancels out, and a split state does what its districts do."""
        same = np.array([[a == b for b in self.region] for a in self.region], dtype=float)
        c = own ** 2 * np.eye(len(self.ids)) + similar ** 2 * self.alike(length) + region ** 2 * same
        c = self.whole @ c[np.ix_(self.units, self.units)] @ self.whole.T
        w = c @ self.share
        return c - np.outer(w, w) / (self.share @ w)


def averages(polls: list[P.Poll], adj: P.Adjustments, asof: str, quality: dict, half_life: float,
             max_age: int) -> dict[str, dict]:
    """The polling average of every contest polled, and of the nation ('US'),
    as of a date: model/polls.py's, with state polls moved along the national
    trend. Each poll's `race` is its contest."""
    by = defaultdict(list)
    for p in polls:
        by[p.race].append(p)
    kw = {"half_life": half_life, "max_age": max_age, "quality": quality, "sd_nonsampling": 0.0, "sd_floor": 0.0}
    start = (dt.date.fromisoformat(asof) - dt.timedelta(days=max_age)).isoformat()
    trend = P.make_trend({d: v[0] for d, v in P.daily_series(by["US"], adj, start, asof, **kw).items()})
    out = {}
    for c, ps in by.items():
        a = P.average(ps, asof, adj, trend=None if c == "US" else trend, **kw)
        if a.margin is not None:
            out[c] = {"margin": a.margin, "var": a.samp_var, "n_eff": a.n_eff, "n_polls": a.n_polls,
                      "latest": a.latest, "pollsters": a.pollsters}
    return out


FULL_GROWN = 120


def growth(p: dict, days: float) -> float:
    """How much larger the polls' misses are `days` before the election than
    on its eve (a factor on their sds). The variance grows evenly with time,
    as a random walk's does, until FULL_GROWN days out: earlier polls have
    been no worse than that."""
    return math.sqrt(1 + p["growth"] * min(max(days, 0.0), FULL_GROWN) / FULL_GROWN)


def miss_cov(c: Contests, polled: list[int], noise: np.ndarray, p: dict, days: float) -> np.ndarray:
    """Covariance of the averages' misses: the polled contests', then the
    national average's. `noise`: each one's own variance (sampling, staleness,
    and what its polls carry alone)."""
    g = growth(p, days) ** 2
    m = np.zeros((len(polled) + 1, len(polled) + 1))
    m[:-1, :-1] = g * c.around_the_nation(p["own"], p["similar"], p["length"])[np.ix_(polled, polled)]
    return m + g * p["national"] ** 2 + np.diag(noise)


def estimate(c: Contests, national: dict | None, averages: dict[str, dict], p: dict, days: float,
             ignore_past_where_polled: bool = False) -> Joint:
    """The contests given the polls, `days` before the election. `national`
    and each of `averages` (by contest id) is a polling average: margin, var
    (its sampling error and staleness) and n_eff."""
    n = len(c.ids)
    mean = c.lean.copy()                                     # around a national margin of 0
    cov = p["prior_sd"] ** 2 + c.around_the_nation(**p["swing"])
    if national is not None:
        polled = [i for i, k in enumerate(c.ids) if k in averages]
        if ignore_past_where_polled:
            cov = cov + np.diag([30.0 ** 2 if i in polled else 0.0 for i in range(n)])
        got = [averages[c.ids[i]] for i in polled] + [national]
        see = np.vstack([np.eye(n)[polled], c.share])
        noise = np.array([a["var"] + p["polls"]["per_poll"] ** 2 / a["n_eff"] for a in got])
        both = see @ cov @ see.T + miss_cov(c, polled, noise, p["polls"], days)
        gain = np.linalg.solve(both, see @ cov).T
        mean = mean + gain @ (np.array([a["margin"] for a in got]) - see @ mean)
        cov = cov - gain @ see @ cov
    cov = (cov + cov.T) / 2
    nation_sd = math.sqrt(c.share @ cov @ c.share)
    loading = cov @ c.share / nation_sd
    val, vec = np.linalg.eigh(cov - np.outer(loading, loading))
    return Joint(ids=c.ids, mu=mean, sd=np.sqrt(np.diag(cov)), loading=loading,
                 root=vec * np.sqrt(np.clip(val, 0.0, None)), share=c.share,
                 nation=(float(c.share @ mean), nation_sd))
