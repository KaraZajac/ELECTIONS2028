"""`elections backtest --only congress`: fit the House, Senate and governor
models on every race since 2014 (the House's since 2016), then test them on
each election in turn.

What is fitted (`fit`, whose values replace params.yaml's):

  the formula   least squares, each year with a level of its own: what lean, an
                incumbent and money are worth, and how much of a race's last
                surprise comes back. The nearer a year, the more it counts
  the errors    how far fundamentals, polls and ratings are off: the sizes that
                make the results likeliest, given the blend the forecast makes
                of them. (An error they all share was tried, and changed nothing)
  the nation    how far a whole year's polls have been off, and how much of
                that the House shares

The test leaves an election out, fits all of it on the others, and has the
forecast's own code (forecast.py, simulate.py) forecast the one left out from
what was known three days before. Beside it, on the same races: 2026's recipe
(which has an edge: its numbers were fitted on some of these very years), and
this one without last time's result, without ratings, and with neither.

Reads data/<election>/history/ (pipeline/congress.py), writes
data/<election>/backtest_congress.yaml.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import yaml

from elections.election import election
from elections.model import forecast as F
from elections.model import pollsters as PQ
from elections.model import polls as P
from elections.model import ratings as R
from elections.model.backtest_president import climb
from elections.model.simulate import Chamber, simulate
from elections.paths import DATA
from elections.pipeline import congress as src

OUT = DATA / "backtest_congress.yaml"
CHAMBERS = ("house", "senate", "governor")
YEARS = tuple(y for y in src.DAY if y % 2 == 0)
TESTED = {"house": tuple(src.HOUSE_YEARS[1:]), "senate": YEARS, "governor": YEARS}       # the House's first has no polls for the nation
RECIPE = f"{election.last['id']}'s recipe" if election.last else ""
BEFORE = 3                       # days before the election that the test stands on
HALF_LIFE = 8                    # years over which an election's weight in the fit halves
DOUBLINGS = 4                    # raising more than 2 ** 4 times as much adds nothing
SIMS = 5_000
# The generic ballot where there are no polls of it in the archive: RealClearPolitics' last averages (D, R).
GENERIC = {2014: (43.2, 45.6), 2016: (46.0, 45.4)}


# ------------------------------------------------------------------- data

class Past:
    """Past races as the forecast's inputs, and what came of them."""

    def __init__(self) -> None:
        self.races: dict[str, dict] = {}
        for r in src._csv(src.HOUSE):
            self._add(f"house:{r['district']}:{r['year']}", r, "house", r["district"][:2], "D")
        for r in src._csv(src.STATEWIDE):
            self._add(r["id"], r, r["chamber"], r["state"], r["d_party"])
        for i, x in self.races.items():
            at = f"house:{x['district']}:{x['year'] - 2}" if x["chamber"] == "house" else x["last"]
            x["was"] = self.races.get(at) if x["last"] else None
            x["who"] = x["last"] if x["chamber"] == "house" else "same"
        self.polls: dict[str, list[P.Poll]] = defaultdict(list)
        for p in src._csv(src.POLLS):
            d, r = float(p["d"]), float(p["r"])
            self.polls[p["race"]].append(P.Poll(
                race=p["race"], pollster=p["pollster"], start=p["start"] or None, end=p["end"], n=int(p["n"]) if p["n"] else None,
                population=p["population"] or None, partisan=p["partisan"] or None, d=d, r=r, margin=P.two_party(d, r)))
        self.ratings = PQ.load_ratings(PQ.read_rating_rows(DATA / "pollster_ratings" / "ratings.csv"))

    def _add(self, i: str, r: dict, chamber: str, state: str, d_side: str) -> None:
        x = {"id": i, "chamber": chamber, "state": state, "d_side": d_side, "year": int(r["year"]), "margin": float(r["margin"]),
             "lean": float(r["lean"]), "incumbent": int(r["incumbent"]), "money": float(r.get("money") or 0), "last": r["last"],
             "district": r.get("district")}
        # a district nobody rated was safe, for the side it leans to
        x["rating"] = float(r["rating"]) if r["rating"] else math.copysign(3, x["lean"] + 5 * x["incumbent"]) if chamber == "house" else None
        self.races[i] = x

    def of(self, year: int) -> list[dict]:
        return [x for x in self.races.values() if x["year"] == year]

    def inputs(self, year: int, last_time: bool = True) -> dict:
        """One year's races as forecast.load_inputs() would give them, three
        days before the election."""
        asof = eve(year)
        races, money, rated = [], {}, {}
        for x in self.of(year):
            r = {"id": x["id"], "chamber": x["chamber"], "state": x["state"], "lean": x["lean"], "d_side": x["d_side"],
                 "inc_running": "yes" if x["incumbent"] else "no",
                 "inc_party": {1: x["d_side"], -1: "R", 0: ""}[x["incumbent"]]}
            if x["was"] and last_time:
                w = x["was"]
                r |= {"last_margin": w["margin"], "last_year": w["year"], "last_inc": w["incumbent"], "last_money": w["money"],
                      "last_who": x["who"]}
            races.append(r)
            if x["chamber"] == "house":               # dollars that make the same number of doublings
                more = 5000 * (2 ** abs(x["money"]) - 1)
                money[x["id"]] = {"D": more if x["money"] > 0 else 0.0, "R": more if x["money"] < 0 else 0.0}
            if x["rating"] is not None:
                rated[x["id"]] = [{"rater": R.CORE[0], "scale": x["rating"], "label": "", "asof": ""}]
        ids = {x["id"] for x in races}
        now = {i: [p for p in ps if p.end <= asof] for i, ps in self.polls.items() if i in ids}
        generic = [p for p in self.polls[f"generic:{year}"] if p.end <= asof]
        if year in GENERIC:
            d, r = GENERIC[year]
            generic = [P.Poll(race="generic", pollster="RealClearPolitics", start=asof, end=asof, n=3000, d=d, r=r, margin=P.two_party(d, r))]
        polls = {i: ps for i, ps in now.items() if ps}
        names = {p.pollster for ps in [*polls.values(), generic] for p in ps}
        return {"races": races, "polls": polls, "generic": generic, "ratings": rated, "finance": money,
                "quality": {P.canonical_pollster(q["pollster"]): q["weight"] for q in PQ.quality_table(names, self.ratings)}}


def eve(year: int) -> str:
    return (dt.date.fromisoformat(src.DAY[year]) - dt.timedelta(days=BEFORE)).isoformat()


def campaign(year: int, params: dict) -> dict:
    """A year's polls on the eve, as forecast.run() would have them: `adj` and
    `nat`, the pollsters' adjustments and the national average (none in 2025),
    and `polled`: {race: margin, n_eff, var (all but the polls' own error)}.
    Slow, and the same whatever is fitted."""
    past, asof = Past(), eve(year)
    inp = past.inputs(year)
    adj = P.fit_adjustments([p for ps in inp["polls"].values() for p in ps] + inp["generic"])
    nat = F.national(inp, asof, params, adj) if inp["generic"] else None
    trend, polled = P.make_trend(nat["series"]) if nat else None, {}
    for race in inp["races"]:
        a = F.poll_average(race, inp["polls"].get(race["id"], []), asof, adj, params, inp["quality"], trend)
        if a.margin is not None:
            polled[race["id"]] = {"margin": a.margin, "n_eff": a.n_eff, "var": a.samp_var}
    return {"adj": adj, "nat": nat, "polled": polled}


def eves(campaigns: dict[int, dict]) -> dict[str, dict]:
    """{race: its average}, and {'generic:<year>': the nation's}"""
    return {i: a for c in campaigns.values() for i, a in c["polled"].items()} | \
        {f"generic:{y}": {"margin": c["nat"]["environment"]["mu"]} for y, c in campaigns.items() if c["nat"]}


# -------------------------------------------------------------------- fits

def weight(year: int, toward: int) -> float:
    return 0.5 ** (abs(toward - year) / HALF_LIFE)


def formula(rows: list[dict], toward: int, without: int | None) -> dict:
    """What a chamber's margins are made of. A surprise is measured with the
    very formula it is part of, so the two are fitted in turns."""
    house = rows[0]["chamber"] == "house"
    years = sorted({x["year"] for x in rows})
    cut = lambda m: max(-DOUBLINGS, min(DOUBLINGS, m))
    y = np.array([x["margin"] for x in rows])
    w = np.sqrt([weight(x["year"], toward) for x in rows])
    who = ("same", "other") if house else ("same",)
    was = [x["was"] if x["was"] and x["was"]["year"] in years and x["was"]["year"] != without else None for x in rows]
    slopes, level, back = [0.85, 3.0] + [1.0] * house, None, np.zeros(len(who))
    for _ in range(12):
        gone = np.zeros((len(rows), len(who)))
        if level:
            for i, (x, q) in enumerate(zip(rows, was)):
                if q:
                    usual = level[q["year"]] + slopes[0] * x["lean"] + slopes[1] * q["incumbent"] + (slopes[2] * cut(q["money"]) if house else 0)
                    gone[i, who.index(x["who"])] = q["margin"] - usual
        X = np.column_stack([[x["year"] == k for x in rows] for k in years]
                            + [[x["lean"] for x in rows], [x["incumbent"] for x in rows]]
                            + ([[cut(x["money"]) for x in rows]] if house else []) + [gone[:, k] for k in range(len(who))]).astype(float)
        beta = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)[0]
        new = {k: float(b) for k, b in zip(years, beta)}
        slopes = [float(b) for b in beta[len(years):len(years) + 2 + house]]
        back = beta[len(years) + 2 + house:]
        if level and max(abs(new[k] - level[k]) for k in years) < 1e-3:
            break
        level = new
    out = {"level": new, "lean_coef": slopes[0], "incumbency": slopes[1], "comes_back": dict(zip(who, map(float, back)))}
    if house:
        out["money_coef"] = slopes[2]
    miss = y - X @ beta
    for x, e, q in zip(rows, miss, was):
        x["miss"], x["knew"] = float(e), q is not None
    return out


NU = 6.0                         # the simulator's tails for a race
KINDS = [(c, knew) for c in CHAMBERS for knew in (False, True)]          # by whether last time is known


def errors(rows: list[dict], at: dict, toward: int, shared: float) -> dict:
    """How far each source is off, and what a rating is worth in points: the
    sizes under which the results are likeliest around the forecast's blend.
    Each source's level that year is taken out first; `shared` is the variance
    of what races of a state and region share.

    Only races with polls, or rated less than safe, have a say: that is where
    there is something to weigh. The rest are four in five House seats, whose
    fundamentals miss by less, and they would make them look too good."""
    rows = [x for x in rows if x["id"] in at or x["rating"] is not None and abs(x["rating"]) < F.SAFE]
    kind = np.array([KINDS.index((x["chamber"], x["knew"])) for x in rows])
    house = np.array([x["chamber"] == "house" for x in rows])
    w = np.array([weight(x["year"], toward) for x in rows])
    miss = np.array([x["miss"] for x in rows])
    margin = np.array([x["margin"] for x in rows])
    has = np.array([x["id"] in at for x in rows])
    poll = np.array([margin[i] - at[x["id"]]["margin"] if has[i] else 0.0 for i, x in enumerate(rows)])
    n = np.array([at[x["id"]]["n_eff"] if has[i] else 1.0 for i, x in enumerate(rows)])
    var = np.array([at[x["id"]]["var"] if has[i] else 0.0 for i, x in enumerate(rows)])
    close = np.array([x["rating"] is not None and abs(x["rating"]) < F.SAFE for x in rows])
    points = np.array([R.implied_margin(x["rating"]) if c else 0.0 for x, c in zip(rows, close)])
    group = np.array([x["year"] * 2 + (x["chamber"] == "house") for x in rows])

    def level_out(v, on):
        v = v.copy()
        for g in np.unique(group[on]):
            k = on & (group == g)
            v[k] -= v[k].mean()
        return v
    poll = level_out(poll, has)

    def likelihood(q):
        rating, per_poll, k_h, k_s, *own = q
        k = np.where(house, k_h, k_s)
        rated = level_out(margin - k * points, close)
        a, b, c = 1 / np.array(own)[kind] ** 2, has / (per_poll ** 2 / n + var), close / rating ** 2
        total = a + b + c
        off = (a * miss + b * poll + c * rated) / total
        spread = 1 / total + shared
        return float(np.sum(w * (-0.5 * np.log(spread) - (NU + 1) / 2 * np.log1p(off ** 2 / ((NU - 2) * spread)))))
    best = climb(likelihood, [5.0, 7.0, 0.8, 1.0] + [6.0] * 4 + [11.0] * 2)
    # where there are always polls, "ignore the fundamentals" fits as well as any size: no more than they have been off
    most = [float(np.sqrt(np.average(miss[kind == k] ** 2, weights=w[kind == k]))) if (kind == k).any() else math.inf for k in range(len(KINDS))]
    return dict(zip(("rating", "per_poll", "k_house", "k_statewide"), best)) | \
        {"own": {k: min(b, m) for k, b, m in zip(KINDS, best[4:], most)}}


def nation(rows: list[dict], at: dict, level: dict[int, float]) -> dict:
    """How far whole years were off: the statewide polls, the House against the
    generic ballot, and how much of the first the second shares."""
    off = defaultdict(list)
    for x in rows:
        if x["chamber"] != "house" and x["id"] in at:
            off[x["year"]].append(x["margin"] - at[x["id"]]["margin"])
    noise = float(np.mean([np.var(v, ddof=1) for v in off.values() if len(v) > 9]))
    polls = {y: float(np.mean(v)) for y, v in sorted(off.items())}
    sd = math.sqrt(max(np.mean([m * m - noise / len(off[y]) for y, m in polls.items()]), 1.0))
    house = {y: v - at[f"generic:{y}"]["margin"] for y, v in level.items() if y not in GENERIC}
    x, z = (np.array([v[y] for y in house]) for v in (polls, house))
    part = float(x @ z / (x @ x))
    return {"polls": polls, "house": house, "sd": sd, "loading": part,
            "rest": math.sqrt(float(((z - part * x) ** 2).sum()) / (len(z) - 1))}


def fit(past: Past, at: dict, params: dict, without: int | None = None) -> dict:
    """Everything, on every year but one."""
    toward = without or election.year
    rows = [x for x in past.races.values() if x["year"] != without]
    f = {c: formula([x for x in rows if x["chamber"] == c and x["year"] != 2025], toward, without) for c in CHAMBERS}
    fitted = [x for x in rows if x["year"] != 2025]
    shared = F._v(params, "shared", "sd_region") ** 2 + F._v(params, "shared", "sd_state") ** 2
    e = errors(fitted, at, toward, shared)
    n = nation(rows, at, f["house"]["level"])
    neat = lambda v, k=2: round(float(v), k)
    out = {c: {"lean_coef": neat(f[c]["lean_coef"], 3), "incumbency": neat(f[c]["incumbency"]),
               "comes_back": {k: neat(v) for k, v in f[c]["comes_back"].items()},
               "levels": {y: neat(v) for y, v in f[c]["level"].items()}} for c in CHAMBERS}
    for (c, knew), sd in e["own"].items():
        for vacant in ("", "_open") if c == "house" else ("",):
            out[c]["sd_fundamentals" + vacant + "_last_time" * knew] = neat(sd)
    m = f["house"]["money_coef"]
    out["house"] |= {"money_coef": neat(m), "money_cap": neat(DOUBLINGS * m), "freshman_bonus": 0.0, "translation_sd": neat(n["rest"])}
    # a governor's race follows the nation, but starts from somewhere else
    g, lam = f["governor"]["level"], F._v(params, "governor", "national_coef")
    out["governor"]["level"] = neat(np.mean([v - lam * at[f"generic:{y}"]["margin"] for y, v in g.items()]))
    out["national"] = {"sd": neat(n["sd"]), "loading": {"house": neat(n["loading"]), "senate": 1.0, "governor": 1.0}}
    out["polls"] = {"sd_nonsampling": 0.0, "sd_nonsampling_house": 0.0, "sd_per_poll": neat(e["per_poll"])}
    out["ratings"] = {"own_level": True, "sd": neat(e["rating"]), "k": {"house": neat(e["k_house"]), "statewide": neat(e["k_statewide"])}}
    return {"fit": out, "nation": n}


# -------------------------------------------------------------------- test

def replay(past: Past, year: int, campaign: dict, params: dict, versions: tuple = ("deluxe",), last_time: bool = True) -> list[dict]:
    """What the forecast's own code would have said of one past election: each
    version's score()."""
    est = F.estimate_races(past.inputs(year, last_time), eve(year), params, campaign["adj"], campaign["nat"], trends=False)
    chambers = {c: Chamber(c, majority=1) for c in CHAMBERS if year in TESTED[c]}
    return [score(past, simulate([r for r in est["races"][v] if r.chamber in chambers], F.shared_errors(params), chambers,
                                 n_sims=SIMS, seed=year)) for v in versions]


def score(past: Past, sims: dict) -> dict[str, dict]:
    """{chamber: how a year's forecast did}"""
    out = {}
    for c, seats in sims["chambers"].items():
        x = [(sims["races"][i]["p_d_side"], r["margin"], sims["races"][i]["margin_mean"]) for i, r in past.races.items()
             if i in sims["races"] and r["chamber"] == c]
        p, m, mean = map(np.array, zip(*x))
        won, q = (m > 0).astype(float), np.clip(p, 1e-4, 1 - 1e-4)
        out[c] = {"n": len(x), "log_loss": float(-(won * np.log(q) + (1 - won) * np.log(1 - q)).mean()), "brier": float(((p - won) ** 2).mean()),
                  "right": int(((p > .5) == (m > 0)).sum()), "off": float(np.sqrt(np.mean((m - mean - (m - mean).mean()) ** 2))),
                  "won": int(won.sum()), "seats": seats["d_seats_p50"], "band": [seats["d_seats_p10"], seats["d_seats_p90"]],
                  "p": p.round(4).tolist(), "happened": won.astype(int).tolist()}
    return out


def one_year(year: int | None, campaigns: dict[int, dict], old: dict) -> tuple[int | None, dict, dict]:
    """Leave a year out (or none), fit, and forecast it several ways."""
    past = Past()
    got = fit(past, eves(campaigns), old, year)
    if year is None:
        return None, got, {}
    new, now = F.overlay(old, got["fit"]), campaigns[year]
    full, classic = replay(past, year, now, new, ("deluxe", "classic"))
    bare, neither = replay(past, year, now, new, ("deluxe", "classic"), last_time=False)
    return year, got, {"new": full, "without last time": bare, "without ratings": classic, "with neither": neither,
                       RECIPE: replay(past, year, now, old)[0]}


def main() -> dict:
    old = F.load_params(src.OWN)                             # the last forecast's recipe, and where the fit starts from
    years, held = [*YEARS, 2025], [None, *YEARS]
    with ProcessPoolExecutor(4) as pool:
        campaigns = dict(zip(years, pool.map(campaign, years, [old] * len(years))))
        done = list(pool.map(one_year, held, [campaigns] * len(held), [old] * len(held)))
    full, held = done[0][1], done[1:]
    tests = {y: s for y, _, s in held}
    names = list(tests[YEARS[-1]])
    mean = lambda name, c, k: round(float(np.average([tests[y][name][c][k] for y in TESTED[c]], weights=[tests[y][name][c]["n"] for y in TESTED[c]])), 4)
    bins = defaultdict(list)
    for y, s in tests.items():
        for c in s["new"].values():
            for p, w in zip(c["p"], c["happened"]):
                bins[min(9, int(p * 10))].append((p, w))
    n = full["nation"]
    neat = lambda d: {y: round(v, 2) for y, v in d.items()}
    out = {
        "generated_by": "python3 -m elections backtest --only congress",
        "what": f"every contested House race {src.HOUSE_YEARS[0]}-{YEARS[-1]} and Senate and governor race {YEARS[0]}-{YEARS[-1]} (one-party "
                "races and Louisiana's left out); each election forecast from three days before it, by a model fitted on the others",
        "fit": full["fit"],
        "races": {c: len([1 for x in Past().races.values() if x["chamber"] == c]) for c in CHAMBERS},
        "missed_by": {"statewide_polls": neat(n["polls"]), "house_against_generic_ballot": neat(n["house"])},
        "scores": {name: {c: {k: mean(name, c, k) for k in ("log_loss", "brier", "off")} for c in CHAMBERS} for name in names},
        "elections": {c: {y: {**{k: tests[y]["new"][c][k] for k in ("n", "right", "won", "seats", "band")},
                              "log_loss": {name: round(tests[y][name][c]["log_loss"], 4) for name in names}} for y in TESTED[c]} for c in CHAMBERS},
        "calibration": [{"bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}", "n": len(v), "forecast": round(float(np.mean([p for p, _ in v])), 3),
                         "happened": round(float(np.mean([w for _, w in v])), 3)} for b, v in sorted(bins.items())]}
    OUT.write_text(yaml.safe_dump(out, sort_keys=False))
    show(out)
    return out


def show(out: dict) -> None:
    print(f"Congress and governors: {out['races']} past races")
    for part, values in out["fit"].items():
        print(f"  {part}: " + ", ".join(f"{k} {v}" for k, v in values.items() if k != "levels"))
    print("  a year's polls were off by: " + ", ".join(f"{y} {v:+.1f}" for y, v in out["missed_by"]["statewide_polls"].items()))
    print("  the House, against the generic ballot: " + ", ".join(f"{y} {v:+.1f}" for y, v in out["missed_by"]["house_against_generic_ballot"].items()))
    print("each election forecast by a model fitted on the others (log loss; how far off a race, its year's level aside):")
    for name, s in out["scores"].items():
        print(f"  {name:18s} " + "   ".join(f"{c} {v['log_loss']:.4f} ({v['off']:.1f})" for c, v in s.items()))
    for c, years in out["elections"].items():
        inside = sum(v["band"][0] <= v["won"] <= v["band"][1] for v in years.values())
        print(f"  {c}: Democrats' seats in the 80% range {inside} times of {len(years)}: "
              + ", ".join(f"{y} {v['won']} ({v['band'][0]}-{v['band'][1]})" for y, v in years.items()))
