"""A party's primaries: the rest of the season, played forward many times.

Support is kept in logs, centered over the candidates still running, so what
matters is ratios: someone going from 10% to 20% has moved as far as from 20%
to 40%. When a candidate quits, their share spreads over the others.

    a state's vote   = national support + how that state differs + its own noise
    national support   drifts day by day, faster once voting starts, and moves
                       with early surprises and wins
    a state differs    by candidate: alike in states with similar voters and in
                       one region, more in a caucus, much more at home

How states differ is known the way the general election's map is (president.py):
one normal for each candidate over every state, updated by the states' own
polls and by every state that has voted. National polls already count every
state, so whoever does better than them in some states does worse in others.
"Similar voters" here means how Black, how college-educated and how urban a
state is.

A season is then played contest by contest. Each vote hands out delegates by
the party's rule, moves the national race, and may end a campaign. What comes
out: each candidate's chance in every state, and of having the most delegates,
or a majority of them.

Every size is fitted on the open primaries since 1980 (backtest_primaries.py;
data/<election>/backtest_primaries.yaml).
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field

import numpy as np

from elections.model import polls as P
from elections.model.simulate import STATE_REGION

TRAITS = ("black", "college", "urban")
FLOOR = 0.01                 # a share below this counts as this: its log would run away
LATE = (3, 15)               # Republican states may give the winner everything from March 15 on


@dataclass
class Contest:
    date: str
    state: str
    delegates: int
    caucus: bool = False


@dataclass
class Voted:
    contest: Contest
    shares: dict[str, float]          # the result
    national: dict[str, float]        # the national average on its eve
    expected: dict[str, float] = field(default_factory=dict)     # the state's own average then, if any
    delegates: dict[str, float] = field(default_factory=dict)


@dataclass
class Season:
    """What is known on a day."""
    party: str                               # 'D' or 'R'
    day: str
    first: str                               # the date of the first contest
    national: dict[str, float]               # the national average, candidates still running
    ahead: list[Contest]
    voted: list[Voted] = field(default_factory=list)
    polls: dict[str, dict[str, float]] = field(default_factory=dict)     # state -> its average
    home: dict[str, str] = field(default_factory=dict)                   # candidate -> state
    # 'US' or a state -> how much of its average (0-1) is with people no longer
    # running: where it goes, the polls can't say yet
    freed: dict[str, float] = field(default_factory=dict)


class States:
    """The states, how alike they are to a party's voters, and how much of
    the party's vote each one casts."""

    def __init__(self, rows: list[dict]) -> None:
        self.ids = [r["id"] for r in rows]
        self.at = {s: i for i, s in enumerate(self.ids)}
        x = np.array([[math.sqrt(float(r["black"])), float(r["college"]), float(r["urban"])] for r in rows])
        x = (x - x.mean(axis=0)) / x.std(axis=0)
        self.gap2 = ((x[:, None] - x[None]) ** 2).mean(axis=-1)
        region = [STATE_REGION[s] for s in self.ids]
        self.same = np.array([[a == b for b in region] for a in region], dtype=float)
        share, lean = (np.array([float(r[k]) for r in rows]) for k in ("share", "lean"))
        cast = {"D": share * (50 + lean / 2), "R": share * (50 - lean / 2)}         # lean: D minus R, in points
        self.weight = {party: w / w.sum() for party, w in cast.items()}

    def differ(self, p: dict, party: str) -> np.ndarray:
        """Covariance of how a candidate's support in the states differs from
        the national average's. Weighted by the party's voters the differences
        cancel out, but for `level`: what the average itself gets wrong."""
        c = (p["own"] ** 2 * np.eye(len(self.ids)) + p["similar"] ** 2 * np.exp(-self.gap2 / p["length"] ** 2)
             + p["region"] ** 2 * self.same)
        w = c @ self.weight[party]
        return c - np.outer(w, w) / (self.weight[party] @ w) + p["level"] ** 2

    def at_home(self, state: str, party: str, bonus: float) -> np.ndarray:
        """What a home state adds there, and so takes from the rest."""
        m = np.zeros(len(self.ids))
        m[self.at[state]] = bonus
        return m - self.weight[party] @ m


def centered(shares) -> np.ndarray:
    v = np.log(np.maximum(np.asarray(shares, dtype=float), FLOOR * 100))
    return v - v.mean()


def days_between(a: str, b: str) -> int:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def weigh(polls: list[dict], asof: str, quality: dict, half_life: float, max_age: int) -> list[tuple[dict, float]]:
    """[(poll, weight)] with the weights of model/polls.py: recent, large and
    good polls count for more, and a pollster's many for less each. `polls`:
    {pollster, end, n, shares}."""
    use = [p for p in polls if 0 <= days_between(p["end"], asof) <= max_age]
    who = [P.canonical_pollster(p["pollster"]) for p in use]
    return [(p, 0.5 ** (days_between(p["end"], asof) / half_life) * math.sqrt(min(max(p["n"] or 500, 200), 3000) / 600)
             * quality.get(w, 0.75) / math.sqrt(who.count(w))) for p, w in zip(use, who)]


def average(weighed: list[tuple[dict, float]]) -> dict[str, float]:
    """Each candidate's average share over the polls that asked about them. A
    name that polls making up under a fifth of the weight asked about is left
    out."""
    out, total = {}, sum(w for _, w in weighed)
    for c in {c for p, _ in weighed for c in p["shares"]}:
        asked = sum(w for p, w in weighed if c in p["shares"])
        if asked >= 0.2 * total > 0:
            out[c] = sum(w * p["shares"][c] for p, w in weighed if c in p["shares"]) / asked
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def freed(weighed: list[tuple[dict, float]], gone: set[str]) -> float:
    """How much of the polls' vote (0-1) is with people who aren't running."""
    total = sum(w * sum(p["shares"].values()) for p, w in weighed)
    return sum(w * v for p, w in weighed for c, v in p["shares"].items() if c in gone) / total if total else 0.0


def difference(shares: dict, against: dict, who: list[str]) -> dict[str, float]:
    """How one set of shares differs from another, in centered logs, over the
    candidates of `who` that are in both."""
    both = [c for c in who if c in shares and against.get(c, 0) > 0]
    if len(both) < 2:
        return {}
    return dict(zip(both, centered([shares[c] for c in both]) - centered([against[c] for c in both])))


FRESH = 60                   # days a state's polls keep their value


def miss_of_polls(p: dict, days: int) -> float:
    """Variance of a state average's miss, `days` before the state votes: the
    same for two months, then it grows, until after half a year the average
    says no more than having none."""
    return p["poll"] ** 2 + p["poll_stale"] * max(days - FRESH, 0)


def by_state(s: Season, states: States, who: list[str], p: dict) -> tuple[np.ndarray, np.ndarray]:
    """(mean, root) of how each candidate does in each state, against the
    national average: candidates x states, and candidates x states x states."""
    k, n = p[s.party], len(states.ids)
    prior = states.differ(k, s.party)
    votes = [(states.at[v.contest.state], difference(v.shares, v.national, who),
              k["caucus"] ** 2 if v.contest.caucus else 0.0) for v in s.voted if v.contest.state in states.at]
    left = {c.state: c for c in s.ahead}
    polls = [(states.at[st], difference(q, s.national, who),
              miss_of_polls(p, days_between(s.day, left[st].date)) + (k["caucus"] ** 2 if left[st].caucus else 0.0))
             for st, q in s.polls.items() if st in left and st in states.at]
    mean, root = np.zeros((len(who), n)), np.zeros((len(who), n, n))
    for j, c in enumerate(who):
        m, v = np.zeros(n), prior.copy()
        if s.home.get(c) in states.at:
            i = states.at[s.home[c]]
            m = states.at_home(s.home[c], s.party, p["home"])
            v[i, i] += p["home_sd"] ** 2
        seen = [(i, d[c], noise) for i, d, noise in votes + polls if c in d]
        if seen:
            ix = np.array([i for i, _, _ in seen])
            both = v[np.ix_(ix, ix)] + np.diag([noise + 1e-6 for _, _, noise in seen])
            gain = np.linalg.solve(both, v[ix]).T
            m = m + gain @ (np.array([z for _, z, _ in seen]) - m[ix])
            v = v - gain @ v[ix]
        mean[j], root[j] = m, np.linalg.cholesky((v + v.T) / 2 + 1e-9 * np.eye(n))
    return mean, root


def momentum(p: dict, nth: int) -> tuple[float, float]:
    """What a day's surprise, and its wins, do to national support: a surprise
    counts for most on the first two days of voting."""
    return (p["surprise_early"] if nth < 2 else p["surprise"]), p["win"]


WEEK = 7                     # days the national average takes to show what has happened


def catching_up(s: Season, who: list[str], p: dict) -> np.ndarray:
    """What the last week's results will still do to the national average."""
    out = np.zeros(len(who))
    for nth, day in enumerate(sorted({v.contest.date for v in s.voted})):
        left = 1 - days_between(day, s.day) / WEEK
        if left <= 0:
            continue
        votes = [v for v in s.voted if v.contest.date == day]
        surprise = [difference(v.shares, v.expected or v.national, who) for v in votes]
        wins = np.mean([[max(v.shares, key=v.shares.get) == c for c in who] for v in votes], axis=0)
        a, b = momentum(p, nth)
        out += left * (a * np.mean([[d.get(c, 0.0) for c in who] for d in surprise], axis=0) + b * (wins - wins.mean()))
    return out


def allocate(shares: np.ndarray, party: str, late: bool) -> np.ndarray:
    """Delegate shares from vote shares (simulations x candidates).

    Democrats everywhere split them in proportion among those with 15%, a
    third by the state's vote and the rest by district; someone near 15% makes
    it in some districts. Republican states differ. Before March 15 delegates
    have gone about as the square of the vote, with a cutoff near 10%; after,
    close to all to the winner. Against the real splits of 2008-2024 these
    are off by 4 and 10 points."""
    top = shares.max(axis=1, keepdims=True)
    if party == "D":
        bar = np.where(top < 0.15, top / 2, 0.15)
        state = np.where(shares >= bar, shares, 0.0)
        z = (np.log(np.maximum(shares, 1e-6)) - np.log(bar)) / 0.3
        district = shares / (1 + np.exp(-1.7 * np.clip(z, -30, 30)))
        return 0.35 * state / state.sum(axis=1, keepdims=True) + 0.65 * district / district.sum(axis=1, keepdims=True)
    w = np.where(shares >= np.minimum(0.10, top), shares / top, 0.0) ** (6 if late else 2)
    return w / w.sum(axis=1, keepdims=True)


def late(date: str) -> bool:
    """Is this day late enough for a Republican state to give the winner all?"""
    return tuple(int(x) for x in date[5:].split("-")) >= LATE


def _spread(p: dict, first: str, a: str, b: str) -> float:
    """Variance of national support's drift from day a to day b."""
    settled = (dt.date.fromisoformat(first) + dt.timedelta(days=p["settling_days"])).isoformat()
    clamp = lambda d, lo, hi: min(max(d, lo), hi)
    before = days_between(a, clamp(first, a, b))
    during = days_between(clamp(first, a, b), clamp(settled, a, b))
    after = days_between(clamp(settled, a, b), b)
    return p["drift"] ** 2 * before + p["drift_voting"] ** 2 * during + p["drift_late"] ** 2 * after


def _shares(support: np.ndarray, running: np.ndarray) -> np.ndarray:
    x = np.where(running, support, -np.inf)
    x = np.exp(x - x.max(axis=1, keepdims=True))
    return x / x.sum(axis=1, keepdims=True)


def _fat(rng: np.random.Generator, size: tuple, nu: float) -> np.ndarray:
    return rng.standard_t(nu, size) * math.sqrt((nu - 2) / nu)


def play(s: Season, states: States, p: dict, *, sims: int = 4000, seed: int = 1) -> dict:
    """The season from `s.day` on. Odds of each candidate: `most` (delegates
    at the end), `majority`, and by state (`states`: chance of winning it, and
    the mean share), with `no_majority` for the race."""
    rng = np.random.default_rng(seed)
    who = [c for c in s.national if s.national[c] >= p["least"]]
    n = len(who)
    held = np.array([sum(v.delegates.get(c, 0) for v in s.voted) for c in who], dtype=float)
    total = float(sum(sum(v.delegates.values()) for v in s.voted) + sum(c.delegates for c in s.ahead))
    if n == 0:
        raise ValueError(f"no candidate at {p['least']}% or more")
    if n == 1:
        return {"candidates": who, "most": {who[0]: 1.0}, "majority": {who[0]: 1.0}, "no_majority": 0.0, "states": {}}
    mean, root = by_state(s, states, who, p)
    apart = np.stack([rng.standard_normal((sims, len(states.ids))) @ root[j].T for j in range(n)], axis=1)
    support = (centered([s.national[c] for c in who]) + catching_up(s, who, p)
               + rng.standard_normal((sims, n)) * p["average"])
    # where the voters of those who quit will go: to the same people in every
    # state, and the further the more of them a state had
    gains, freed_us = rng.standard_normal((sims, n)) * p["regroup"], s.freed.get("US", 0.0)
    support = support + gains * freed_us
    running, got = np.ones((sims, n), dtype=bool), np.tile(held, (sims, 1))
    nth, day, out = len({v.contest.date for v in s.voted}), s.day, {}
    caucus = p[s.party]["caucus"]
    for date in sorted({c.date for c in s.ahead}):
        support = support + _fat(rng, (sims, n), p["nu"]) * math.sqrt(_spread(p, s.first, day, date) * n / (n - 1))
        today = [c for c in s.ahead if c.date == date]
        surprise, wins = np.zeros((sims, n)), np.zeros((sims, n))
        for c in today:
            i = states.at.get(c.state)
            noise = (apart[:, :, i] if i is not None else 0.0) + gains * (s.freed.get(c.state, freed_us) - freed_us)
            if c.caucus:
                noise = noise + rng.standard_normal((sims, n)) * caucus
            vote = _shares(support + (mean[:, i] if i is not None else 0.0) + noise, running)
            got += c.delegates * allocate(vote, s.party, late(date))
            first = vote.argmax(axis=1)
            wins[np.arange(sims), first] += 1 / len(today)
            surprise += noise / len(today)
            out[c.state] = {"date": date, "win": np.bincount(first, minlength=n) / sims, "share": vote.mean(axis=0)}
        a, b = momentum(p, nth)
        still = running.sum(axis=1, keepdims=True)
        support = (support + a * (surprise - np.where(running, surprise, 0.0).sum(axis=1, keepdims=True) / still)
                   + b * (wins - 1 / still))
        # who quits: the leader doesn't; anyone behind may, the further back the likelier
        lead = np.where(running, support, -np.inf).max(axis=1, keepdims=True)
        quits = running & (support < lead) & (
            rng.random((sims, n)) < 1 / (1 + np.exp(-(p["quit"] + p["quit_behind"] * (lead - support)))))
        freed = (_shares(support, running) * quits).sum(axis=1, keepdims=True)
        running &= ~quits
        # their voters don't spread evenly: whoever gains, gains more the more there are
        support = support + rng.standard_normal((sims, n)) * p["regroup"] * freed
        nth, day = nth + 1, date
    best = got.argmax(axis=1)
    most = np.bincount(best, minlength=n) / sims
    over = got[np.arange(sims), best] > total / 2
    return {"candidates": who, "most": dict(zip(who, most.tolist())),
            "majority": {c: float(((best == j) & over).mean()) for j, c in enumerate(who)},
            "no_majority": float(1 - over.mean()),
            "delegates": {c: [float(np.percentile(got[:, j], q)) for q in (10, 50, 90)] for j, c in enumerate(who)},
            "states": {st: {"date": v["date"], "win": dict(zip(who, v["win"].tolist())),
                            "share": dict(zip(who, (100 * v["share"]).tolist()))} for st, v in out.items()}}
