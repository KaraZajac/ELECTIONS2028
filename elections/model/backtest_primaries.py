"""`elections backtest --only primaries`: measure how primaries behave, then
test the model on the seven open ones there are full results for, 2008-2024.

Measured from the past, each on its own:

  how states differ   by party, maximum likelihood on results against the
                      national average of the day before
  drift               how far national support moves, 1980-2024
  surprise, win       what a day's results did to it over the next week
  quit                when candidates who trailed gave up
  regroup             how far the others moved then, by how much was set free
  poll, poll_stale    how state averages missed, and how that grew with time
  home                what a home state was worth

Set, not measured (params.yaml): the national average's own error, and the shape
of the drift's tails.

The test leaves a race out, measures how states differ on the others, and asks
two things. Every state, the day before it voted: who wins? And from looks(),
eight days along the season: who ends up with the most delegates? `drift alone`
is the yardstick for the second: the national average and its drift, nothing
about states, on all 16 open races since 1980.

Reads data/<election>/history/primary_*.csv (pipeline/primaries.py) and
races/president.csv, writes data/<election>/backtest_primaries.yaml.
"""

from __future__ import annotations

import bisect
import csv
import math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import yaml

from elections.model import primaries as M
from elections.model.backtest_president import climb, log_normal
from elections.model.forecast import PARAMS
from elections.paths import DATA
from elections.pipeline import primaries as src
from elections.pipeline.president import CONTESTS

OUT = DATA / "backtest_primaries.yaml"
KNOWN = 5.0          # candidates below this in the national average say little about how states differ
KERNEL = ("own", "similar", "length", "region", "level", "caucus")


class History:
    def __init__(self) -> None:
        self.results, self._avg = src.read_results(), src.read_averages()
        self._days = {(r, p): sorted(days) for r, places in self._avg.items() for p, days in places.items()}
        with open(CONTESTS, newline="") as f:
            self.states = M.States([r for r in csv.DictReader(f) if "-" not in r["id"]])

    def average(self, race: str, place: str, day: str) -> dict[str, float]:
        """The last average on or before a day ({} if none)."""
        days = self._days.get((race, place), [])
        i = bisect.bisect_right(days, day)
        return self._avg[race][place][days[i - 1]] if i else {}

    def freed(self, race: str, place: str, day: str) -> float:
        """How much of an average was with those who quit in the last week."""
        out = 0.0
        for c, quit in src.QUIT[race].items():
            left = 1 - M.days_between(quit, day) / M.WEEK
            if quit <= day and left > 0:
                had = self.average(race, place, src.shift(quit, -1))
                out += left * had.get(c, 0.0) / max(sum(had.values()), 1e-9)
        return out

    def season(self, race: str, day: str, only_next: bool = False) -> M.Season:
        """What was known on the evening of a day."""
        contests = self.results[race]
        ahead = [c for c in contests if c["date"] > day]
        if only_next:
            ahead = [c for c in ahead if c["date"] == ahead[0]["date"]]
        running = lambda shares: {c: v for c, v in shares.items() if src.QUIT[race].get(c, "9999") > day}
        contest = lambda c: M.Contest(c["date"], c["state"], sum(c["delegates"].values()) or 25, c["caucus"])
        eve = lambda c: src.shift(c["date"], -1)
        return M.Season(
            party=race[4], day=day, first=contests[0]["date"], national=running(self.average(race, "US", day)),
            ahead=[contest(c) for c in ahead],
            voted=[M.Voted(contest(c), c["shares"], self.average(race, "US", eve(c)),
                           self.average(race, c["state"], eve(c)), c["delegates"]) for c in contests if c["date"] <= day],
            polls={c["state"]: q for c in ahead if (q := running(self.average(race, c["state"], day)))},
            home=src.HOME.get(race, {}),
            freed={place: x for place in ["US", *(c["state"] for c in ahead)] if (x := self.freed(race, place, day))})


# ---------------------------------------------------------------- measures

def differences(h: History, race: str, home: float) -> list[tuple]:
    """[(candidate's states, how they differed, caucus?, home?)], the home
    state's usual bonus taken off"""
    by = defaultdict(dict)
    for c in h.results[race]:
        us = {k: v for k, v in h.average(race, "US", src.shift(c["date"], -1)).items() if v >= KNOWN}
        for who, d in M.difference(c["shares"], us, list(us)).items():
            at_home = src.HOME.get(race, {}).get(who) == c["state"]
            if c["state"] in h.states.at and not (c["state"] in by[who] and c["caucus"]):
                by[who][c["state"]] = (d - home * at_home, c["caucus"], at_home)
    return [(np.array([h.states.at[s] for s in v]), *(np.array(x, dtype=float) for x in zip(*v.values())))
            for v in by.values() if len(v) >= 8]


def kernel(h: History, races: list[str], home: float, home_sd: float) -> dict:
    data = [d for r in races for d in differences(h, r, home)]

    def f(x):
        p = dict(zip(KERNEL, x))
        c = h.states.differ(p, races[0][4])
        return sum(log_normal(c[np.ix_(ix, ix)] + np.diag(p["caucus"] ** 2 * caucus + home_sd ** 2 * at_home), d)
                   for ix, d, caucus, at_home in data)
    return dict(zip(KERNEL, climb(f, [0.3, 0.4, 1.5, 0.2, 0.1, 0.4])))


def rms(xs) -> float:
    return float(np.sqrt(np.mean(np.square(list(xs)))))


def home_bonus(h: History) -> tuple[float, float]:
    d = []
    for race, homes in src.HOME.items():
        for c in h.results[race]:
            us = {k: v for k, v in h.average(race, "US", src.shift(c["date"], -1)).items() if v >= KNOWN}
            diff = M.difference(c["shares"], us, list(us))
            d += [diff[who] for who, s in homes.items() if s == c["state"] and who in diff]
    return float(np.mean(d)), float(np.std(d))


def poll_miss(h: History, leave: str | None = None) -> dict:
    """How far off the states' averages were about a state's lead or lag on
    the nation: from looks() and the state's own eve."""
    days, e = [], []
    for race, contests in h.results.items():
        for c in contests if race != leave else []:
            eve = src.shift(c["date"], -1)
            for day in {eve, *src.looks(contests).values()}:
                q, us, then = h.average(race, c["state"], day), h.average(race, "US", day), h.average(race, "US", eve)
                if c["caucus"] or not q or day > eve:
                    continue
                who = [k for k in q if min(us.get(k, 0), then.get(k, 0)) >= KNOWN and k in c["shares"]]
                said, was = M.difference(q, us, who), M.difference(c["shares"], then, who)
                days += [M.days_between(day, c["date"])] * len(said)
                e += [was[k] - said[k] for k in said]
    days, e = np.array(days), np.array(e)
    fresh = rms(e[days <= M.FRESH])
    late = days[days > M.FRESH] - M.FRESH
    return {"poll": fresh, "poll_stale": float(late @ (e[days > M.FRESH] ** 2 - fresh ** 2) / (late @ late))}


def drift(h: History, start: int, stop: int, days: int = 14) -> float:
    """How far support at 5% or more moved in `days`, per square-root day, over
    this stretch of the season (days from the first contest)."""
    e = []
    for race, (first, _) in src.OPEN.items():
        for t in range(start, stop, 7):
            a, b = (h._avg[race]["US"].get(src.shift(first, x), {}) for x in (t, t + days))
            who = [c for c in a if a[c] >= KNOWN and b.get(c, 0) >= 1]
            e += M.difference(b, a, who).values()
    return rms(e) / math.sqrt(days)


def reactions(h: History) -> dict:
    """What results did to the national average over the next week, by least
    squares on each candidate's surprise and wins, on the first eight days of
    voting; and how far it moved besides, per square-root day."""
    rows = []
    for race, contests in h.results.items():
        for nth, day in enumerate(sorted({c["date"] for c in contests})[:8]):
            today = [c for c in contests if c["date"] == day]
            a = h.average(race, "US", src.shift(day, -1))
            b = h._avg[race]["US"].get(src.shift(day, 6), {})
            who = [c for c in a if a[c] >= 3 and c in b and all(c in x["shares"] for x in today)]
            if len(who) < 2:
                continue
            moved = M.difference(b, a, who)
            surprise = [M.difference(c["shares"], {**a, **h.average(race, c["state"], src.shift(day, -1))}, who) for c in today]
            wins = np.mean([[max(c["shares"], key=c["shares"].get) == k for k in who] for c in today], axis=0)
            rows += [(nth < 2, np.mean([s[k] for s in surprise]), w, moved[k]) for k, w in zip(who, wins - wins.mean())]
    early, surprise, win, moved = np.array(rows, dtype=float).T
    x = np.column_stack([surprise * early, surprise * (1 - early), win])
    beta, *_ = np.linalg.lstsq(x, moved, rcond=None)
    return {"surprise_early": float(beta[0]), "surprise": float(beta[1]), "win": float(beta[2]),
            "drift_voting": rms(moved - x @ beta) / math.sqrt(7)}


def quitting(h: History) -> dict:
    """Logistic fit of giving up before the next day of voting, for those
    behind: a constant, and how far behind (in logs)."""
    x, y = [], []
    for race, contests in h.results.items():
        days = sorted({c["date"] for c in contests}) + ["9999"]
        for day, following in zip(days, days[1:]):
            us = {c: v for c, v in h.average(race, "US", src.shift(day, 1)).items()
                  if src.QUIT[race].get(c, "9999") >= day and v >= 0.5}
            for c, v in us.items():
                if v < max(us.values()):
                    x.append([1.0, math.log(max(us.values()) / v)])
                    y.append(day <= src.QUIT[race].get(c, "9999") < following)
    x, y, b = np.array(x), np.array(y, dtype=float), np.zeros(2)
    for _ in range(30):
        q = 1 / (1 + np.exp(-x @ b))
        b += np.linalg.solve((x * (q * (1 - q))[:, None]).T @ x, x.T @ (y - q))
    return {"quit": float(b[0]), "quit_behind": float(b[1])}


def quits(h: History) -> list[tuple]:
    """[(race, day, share set free (0-1), how far the others moved, days, how
    many others)]: the national average from the day before a quitting to ten
    days on. Quittings within five days of each other count as one."""
    out = []
    for race in h.results:
        groups: list[list[str]] = []
        for day in sorted(set(src.QUIT[race].values())):
            if groups and M.days_between(groups[-1][-1], day) <= 5:
                groups[-1].append(day)
            else:
                groups.append([day])
        for g in groups:
            a, b = h.average(race, "US", src.shift(g[0], -1)), h._avg[race]["US"].get(src.shift(g[-1], 9), {})
            gone = {c for c, day in src.QUIT[race].items() if day in g}
            freed = sum(v for c, v in a.items() if c in gone) / max(sum(a.values()), 1e-9)
            who = [c for c in a if c not in gone and a[c] >= KNOWN and b.get(c, 0) >= 1]
            if len(who) >= 2 and freed >= 0.005:
                out.append((race, g[0], freed, rms(M.difference(b, a, who).values()), M.days_between(g[0], g[-1]) + 10, len(who)))
    return out


def regrouping(h: History) -> dict:
    """How far the others move for each 100% set free, next to what they'd
    have drifted anyway. Maximum likelihood."""
    freed, moved, days, n = np.array([x[2:] for x in quits(h)], dtype=float).T

    def f(x):
        var = x[0] ** 2 * freed ** 2 + x[1] ** 2 * days
        return -float(np.sum((n - 1) * np.log(var) + n * moved ** 2 / var)) / 2
    return {"regroup": climb(f, [1.0, 0.06])[0]}


def measure(h: History) -> dict:
    home, home_sd = home_bonus(h)
    return {"home": home, "home_sd": home_sd, **poll_miss(h), "drift": drift(h, -200, -14),
            "drift_late": drift(h, 45, 120), **reactions(h), **quitting(h), **regrouping(h)}


# -------------------------------------------------------------------- test

def fixed() -> dict:
    """What params.yaml sets."""
    return {k: v["value"] for k, v in yaml.safe_load(PARAMS.read_text())["primaries"].items()}


def drift_alone(h: History, race: str, day: str, p: dict, rng: np.random.Generator, sims: int = 20000) -> dict:
    """The yardstick: national support drifts until voting has settled the
    race, and whoever is ahead then is the nominee."""
    first = src.OPEN[race][0]
    us = {c: v for c, v in h.average(race, "US", day).items()
          if v >= p["least"] and src.QUIT.get(race, {}).get(c, "9999") > day}
    n = len(us)
    total = drift(h, 0, p["settling_days"])                        # momentum included
    var = (p["drift"] ** 2 * max(M.days_between(day, first), 0)
           + total ** 2 * min(max(M.days_between(day, first) + p["settling_days"], 0), p["settling_days"]))
    x = M.centered(list(us.values())) + M._fat(rng, (sims, n), p["nu"]) * math.sqrt(var * n / max(n - 1, 1))
    return dict(zip(us, np.bincount(x.argmax(axis=1), minlength=n) / sims))


def test(race: str) -> dict:
    """One race by a model that never saw how its states differed."""
    h = History()
    p = {**fixed(), **measure(h), **poll_miss(h, leave=race)}
    others = [r for r in h.results if r[4] == race[4] and r != race]
    p[race[4]] = kernel(h, others, p["home"], p["home_sd"])
    states = []
    for day in sorted({c["date"] for c in h.results[race]}):
        s = h.season(race, src.shift(day, -1), only_next=True)
        if len([c for c in s.national.values() if c >= p["least"]]) < 2:
            continue
        got = M.play(s, h.states, p, sims=4000, seed=7)["states"]
        for c in h.results[race]:
            if c["date"] != day or c["state"] not in got:
                continue
            odds, winner = got[c["state"]]["win"], max(c["shares"], key=c["shares"].get)
            share = {k: v for k, v in got[c["state"]]["share"].items() if k in c["shares"]}
            cut = sum(c["shares"][k] for k in share)
            top = max(odds, key=odds.get)
            states.append({"state": c["state"], "p": odds.get(winner, 0.0), "top": odds[top], "right": top == winner,
                           "off": rms(share[k] / sum(share.values()) * 100 - 100 * c["shares"][k] / cut for k in share),
                           "national": max(s.national, key=s.national.get) == winner})
    nominee, seasons = src.OPEN[race][1], {}
    for label, day in src.looks(h.results[race]).items():
        got = M.play(h.season(race, day), h.states, p, sims=4000, seed=3)
        top = max(got["most"], key=got["most"].get)
        seasons[label] = {"nominee": got["most"].get(nominee, 0.0), "favorite": top, "favorite_p": got["most"][top],
                          "no_majority": got["no_majority"],
                          "drift_alone": drift_alone(h, race, day, p, np.random.default_rng(5)).get(nominee, 0.0)}
    return {"race": race, "nominee": nominee, "states": states, "season": seasons,
            "fit": {"poll": p["poll"], "poll_stale": p["poll_stale"], race[4]: p[race[4]]}}


def surprise_of(ps) -> float:
    """Average log loss; nobody's odds count as less than 1 in 500."""
    return float(-np.mean([math.log(max(p, 0.002)) for p in ps]))


def bins(pairs: list[tuple[float, bool]], edges: list[float]) -> list[dict]:
    out = []
    for lo, hi in zip(edges, edges[1:]):
        v = [(p, w) for p, w in pairs if lo <= p < hi or (hi == 1.0 and p == 1.0)]
        if v:
            out.append({"said": f"{lo:.0%}-{hi:.0%}", "n": len(v), "average": round(float(np.mean([p for p, _ in v])), 3),
                        "happened": round(float(np.mean([w for _, w in v])), 3)})
    return out


def main() -> dict:
    h = History()
    p = {**fixed(), **measure(h)}
    fit = {k: round(v, 5 if k == "poll_stale" else 3) for k, v in measure(h).items()}
    with ProcessPoolExecutor(4) as pool:
        tests = list(pool.map(test, h.results))
    for party in "DR":
        fit[party] = {k: round(v, 2) for k, v in
                      kernel(h, [r for r in h.results if r[4] == party], p["home"], p["home_sd"]).items()}
    every = [s for t in tests for s in t["states"]]
    labels = list(tests[0]["season"])
    alone = []
    for race, (first, nominee) in src.OPEN.items():
        for days in (90, 60, 30, 10, 1):
            odds = drift_alone(h, race, src.shift(first, -days), p, np.random.default_rng(days))
            alone += [(q, c == nominee) for c, q in odds.items()]
    out = {
        "generated_by": "python3 -m elections backtest --only primaries",
        "what": "seven open primaries, 2008-2024, each by a model that never saw how its states differed",
        "fit": fit,
        "fit_without": {t["race"]: t["fit"] for t in tests},
        "states_on_the_eve": {
            "n": len(every), "right": round(float(np.mean([s["right"] for s in every])), 3),
            "national_leader_right": round(float(np.mean([s["national"] for s in every])), 3),
            "log_loss": round(surprise_of(s["p"] for s in every), 3),
            "share_off": round(float(np.mean([s["off"] for s in every])), 1),
            "by_race": {t["race"]: f"{sum(s['right'] for s in t['states'])}/{len(t['states'])}" for t in tests},
            "favorites": bins([(s["top"], s["right"]) for s in every], [0.0, 0.5, 0.7, 0.9, 1.0])},
        "nomination": {
            "log_loss": {k: round(surprise_of(t["season"][k]["nominee"] for t in tests), 2) for k in labels},
            "log_loss_drift_alone": {k: round(surprise_of(t["season"][k]["drift_alone"] for t in tests), 2) for k in labels},
            "races": {t["race"]: {"nominee": t["nominee"], **{
                k: {"nominee": round(v["nominee"], 3), "favorite": f"{v['favorite']} {v['favorite_p']:.0%}",
                    "no_majority": round(v["no_majority"], 3)} for k, v in t["season"].items()}} for t in tests}},
        "drift_alone_1980_2024": bins(alone, [0.0, 0.05, 0.15, 0.3, 0.5, 0.7, 0.9, 1.0])}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False, allow_unicode=True))
    show(out)
    return out


def show(out: dict) -> None:
    s, n = out["states_on_the_eve"], out["nomination"]
    print("primaries: " + ", ".join(f"{k} {v}" for k, v in out["fit"].items() if not isinstance(v, dict)))
    print(f"  each state the day before: {s['right']:.0%} of {s['n']} called right (the national leader won "
          f"{s['national_leader_right']:.0%}); shares off by {s['share_off']}")
    print("  favorites given " + ", ".join(f"{b['said']}: won {b['happened']:.0%} of {b['n']}" for b in s["favorites"]))
    print("  the eventual nominee's odds" + " " * 10 + "".join(f"{r:>7}" for r in n["races"]) + "   log loss (drift alone)")
    for k in n["log_loss"]:
        print(f"    {k:32s}" + "".join(f"{r[k]['nominee']:7.0%}" for r in n["races"].values())
              + f"     {n['log_loss'][k]:.2f} ({n['log_loss_drift_alone'][k]:.2f})")
