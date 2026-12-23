"""The forecast: inputs -> per-race estimates -> correlated simulation.

Three versions, as FiveThirtyEight published them:

  lite     polls; where a race has none, its partisan lean plus the
           national environment (the generic ballot) — nothing else
  classic  lite + fundamentals: incumbency, fundraising, lean
  deluxe   classic + expert ratings (Cook, Sabato, Inside Elections)

The presidential race is estimated as a whole instead (president.py): `lite`
ignores the past where there are polls, and `deluxe` is `classic`, because
ratings haven't been tested for it.

Within a version, each available component is an independent noisy
measurement of the race's two-party margin and they are precision-weighted.
The simulator then adds the error the races share (national, regional,
state). `deluxe` is the headline, as it was at 538; all three are written so
the scorecard can show what each layer of information bought.

Two things were learned after 2026 (backtest_congress.py), and work only
where its fit says so, so that 2026's forecast stays what it was. How a race
went last time, against what was to be expected then, says something about
this time. And ratings know which races are stronger than they look, but not
the nation's mood, so their own level is taken out.
"""

from __future__ import annotations

import copy
import csv
import datetime
import json
import math
import warnings
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from elections.election import election
from elections.model import polls as P
from elections.model import president as Q
from elections.model import ratings as R
from elections.model.simulate import Chamber, Race, Shared, simulate
from elections.paths import DATA, FORECAST, POLLS, RACES, ROOT

PARAMS = Path(__file__).with_name("params.yaml")
VERSIONS = ("lite", "classic", "deluxe")
Z80 = 1.2816    # half-width of an 80% normal band, in sds
TREND_DAYS = 120


def _v(params: dict, *keys):
    node = params
    for k in keys:
        node = node[k]
    return node["value"] if isinstance(node, dict) and "value" in node else node


def _csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _f(x) -> float | None:
    try:
        return None if x in (None, "") else float(x)
    except ValueError:
        return None


# ------------------------------------------------------------------ inputs

def load_inputs() -> dict:
    races = []
    for chamber in election.chambers:
        for r in _csv(RACES / f"{chamber}.csv"):
            r["chamber"] = chamber
            races.append(r)
    polls = defaultdict(list)
    for r in _csv(POLLS / "races.csv"):
        d, rr = _f(r["d"]), _f(r["r"])
        if d is None or rr is None or d + rr <= 0:
            continue
        polls[r["race"]].append(P.Poll(
            race=r["race"], pollster=r["pollster"], start=r["start"] or None, end=r["end"],
            n=int(r["n"]) if r.get("n") else None, population=r.get("population") or None,
            partisan=r.get("partisan") or None, d=d, r=rr, margin=P.two_party(d, rr),
            source=r.get("source", ""), url=r.get("url", "")))
    generic = []
    for r in _csv(POLLS / "generic.csv"):
        d, rr = _f(r["d"]), _f(r["r"])
        if d is None or rr is None:
            continue
        generic.append(P.Poll(
            race="generic", pollster=r["pollster"], start=r["start"] or None, end=r["end"],
            n=int(r["n"]) if r.get("n") else None, population=r.get("population") or None,
            partisan=r.get("partisan") or None, d=d, r=rr, margin=P.two_party(d, rr),
            source=r.get("source", ""), url=r.get("url", "")))
    ratings = defaultdict(list)
    for r in _csv(DATA / "ratings.csv"):
        s = _f(r.get("scale"))
        if s is not None:
            ratings[r["race"]].append({"rater": r["rater"], "scale": s,
                                       "label": r.get("rating", ""), "asof": r.get("asof", "")})
    finance = defaultdict(dict)
    for r in _csv(DATA / "finance.csv"):
        # an unmatched nominee is *unknown* money, not zero: fundamentals()
        # skips the money term unless both sides are known
        if r.get("fec_id"):
            finance[r["race"]][r["side"]] = _f(r.get("receipts")) or 0.0
    quality = {}
    for r in _csv(DATA / "pollster_quality.csv"):
        quality[P.canonical_pollster(r["pollster"])] = float(r["weight"])
    president = None
    if election.president and (RACES / "president.csv").exists():
        president = {"contests": _csv(RACES / "president.csv"), "day": election.day,
                     "polls": [P.Poll(race=r["race"], pollster=r["pollster"], start=r["start"] or None, end=r["end"],
                                      n=int(r["n"]) if r.get("n") else None, population=r.get("population") or None,
                                      partisan=r.get("partisan") or None, d=float(r["d"]), r=float(r["r"]),
                                      margin=P.two_party(float(r["d"]), float(r["r"])),
                                      source=r.get("source", ""), url=r.get("url", ""))
                               for r in _csv(POLLS / "president.csv")]}
    return {"races": races, "polls": polls, "generic": generic, "ratings": ratings, "president": president,
            "finance": finance, "quality": quality,
            "chambers": election.chambers,
            "meta": yaml.safe_load((DATA / "meta.yaml").read_text()) if (DATA / "meta.yaml").exists() else {}}


# --------------------------------------------------------------- national

def national(inp: dict, asof: str, params: dict, adj: P.Adjustments) -> dict:
    hl = _v(params, "national", "generic_half_life_days")
    gb = P.average(inp["generic"], asof, adj, half_life=hl, quality=inp["quality"],
                   max_age=120, sd_nonsampling=0.0, sd_floor=0.0)
    start = (datetime.date.fromisoformat(asof) - datetime.timedelta(days=150)).isoformat()
    series = P.daily_series(inp["generic"], adj, start, asof, half_life=hl,
                            quality=inp["quality"], max_age=120, sd_nonsampling=0.0, sd_floor=0.0)
    return {
        "generic_ballot": {"margin": gb.margin, "n_polls": gb.n_polls, "n_eff": gb.n_eff,
                           "latest": gb.latest, "pollsters": gb.pollsters,
                           "sampling_sd": gb.sd},
        "_ledger": ledger(gb),
        "environment": {"mu": gb.margin, "sd": _v(params, "national", "sd")},
        "series": {d: round(v[0], 3) for d, v in series.items()},
        "_band": {d: [round(v[0], 2), round(v[0] - Z80 * v[3], 2), round(v[0] + Z80 * v[3], 2)]
                  for d, v in series.items()},
    }


# ------------------------------------------------------------- components

def fundamentals(race: dict, nat_mu: float, params: dict, finance: dict) -> dict | None:
    lean = _f(race.get("lean"))
    if lean is None:
        return None
    ch = race["chamber"]
    b = _v(params, ch, "lean_coef")
    lam = _v(params, ch, "national_coef") if ch == "governor" else 1.0
    parts = {"lean": round(b * lean, 2), "national": round(lam * nat_mu, 2)}
    if "level" in params[ch]:
        parts["level"] = _v(params, ch, "level")
    inc_party = race.get("inc_party", "")
    running = race.get("inc_running", "") in ("yes", "both")
    inc = 0.0
    if race.get("inc_running") == "both":
        pass                                  # two incumbents: no net advantage
    elif running and inc_party:
        size = _v(params, ch, "incumbency")
        if ch == "house" and race.get("first_elected") == str(election.year - 2):
            size += _v(params, "house", "freshman_bonus")
        if inc_party == race.get("d_side", "D"):
            inc = size
        elif inc_party == "R":
            inc = -size
    parts["incumbency"] = inc
    money = 0.0
    if ch == "house":
        f = finance.get(race["id"], {})
        if f.get("D") is not None and f.get("R") is not None:
            money = money_term(math.log2((f.get("D", 0) + 5000) / (f.get("R", 0) + 5000)), params["house"])
    parts["fundraising"] = round(money, 2)
    before = last_time(race, params)
    if before is not None:
        parts["last_time"] = round(before, 2)
    mu = sum(parts.values())
    key = "sd_fundamentals" + ("_open" if ch == "house" and not running else "")
    return {"mu": mu, "sd": _v(params, ch, key + ("" if before is None else "_last_time")), "parts": parts}


def last_time(race: dict, params: dict) -> float | None:
    """What a race's last result adds: how far it was from what its lean (as
    it is now), its incumbent and money and that year's level said, times the
    part of such a surprise that comes back. A race's `last_*` fields say how
    it went: `last_who` is 'same' if today's incumbent ran. None if that says
    nothing: for the Senate and governors, when it was somebody else."""
    p, margin = params[race["chamber"]], _f(race.get("last_margin"))
    levels = p.get("levels", {}).get("value", {})
    year = int(race.get("last_year") or 0)
    back = p.get("comes_back", {}).get("value", {}).get(race.get("last_who") or "other")
    if margin is None or year not in levels or back is None:
        return None
    usual = (levels[year] + _v(p, "lean_coef") * _f(race["lean"]) + _v(p, "incumbency") * float(race.get("last_inc") or 0)
             + money_term(float(race.get("last_money") or 0), p))
    return back * (margin - usual)


def money_term(doublings: float, p: dict) -> float:
    """Points for having raised 2 ** doublings times as much, capped."""
    if "money_coef" not in p:
        return 0.0
    cap = _v(p, "money_cap")
    return max(-cap, min(cap, _v(p, "money_coef") * doublings))


def lite_prior(race: dict, nat_mu: float, params: dict) -> dict | None:
    """Lite's stand-in for an unpolled race: lean + national environment."""
    lean = _f(race.get("lean"))
    if lean is None:
        return None
    ch = race["chamber"]
    lam = _v(params, ch, "national_coef") if ch == "governor" else 1.0
    sd = (_v(params, "house", "sd_fundamentals_open") if ch == "house"
          else _v(params, ch, "sd_fundamentals")) + 0.5
    return {"mu": _v(params, ch, "lean_coef") * lean + lam * nat_mu, "sd": sd}


def poll_average(race: dict, polls: list, asof: str, adj, params: dict, quality: dict, trend) -> P.Average:
    lam = _v(params, "governor", "national_coef") if race["chamber"] == "governor" else 1.0
    key = "sd_nonsampling_house" if race["chamber"] == "house" else "sd_nonsampling"
    return P.average(polls, asof, adj, half_life=_v(params, "polls", "half_life_days"),
                     max_age=_v(params, "polls", "max_age_days"), quality=quality,
                     trend=trend, lam=lam * _v(params, "polls", "trend_lambda"),
                     sd_nonsampling=_v(params, "polls", key),
                     sd_partisan=_v(params, "polls", "sd_partisan"),
                     sd_per_poll=_v(params, "polls", "sd_per_poll"))


def poll_component(race: dict, polls: list, asof: str, adj, params: dict,
                   quality: dict, trend) -> dict | None:
    if not polls:
        return None
    a = poll_average(race, polls, asof, adj, params, quality, trend)
    if a.margin is None:
        return None
    return {"mu": a.margin, "sd": a.sd, "n_polls": a.n_polls, "n_eff": round(a.n_eff, 2),
            "latest": a.latest, "pollsters": a.pollsters,
            "partisan_share": round(a.partisan_share, 3), "_ledger": ledger(a)}


def race_trend(race: dict, polls: list, asof: str, adj, params: dict, quality: dict,
               trend) -> list:
    """[[date, average, lo80, hi80], ...] — the race's polling average as of
    each day from its first poll (at most TREND_DAYS back) to `asof`."""
    first = min(p.end for p in polls)
    start = max(first, (datetime.date.fromisoformat(asof)
                        - datetime.timedelta(days=TREND_DAYS)).isoformat())
    if start > asof:
        return []
    lam = _v(params, "governor", "national_coef") if race["chamber"] == "governor" else 1.0
    series = P.daily_series(polls, adj, start, asof,
                            half_life=_v(params, "polls", "half_life_days"),
                            max_age=_v(params, "polls", "max_age_days"), quality=quality,
                            trend=trend, lam=lam * _v(params, "polls", "trend_lambda"))
    return [[d, round(m, 2), round(m - Z80 * se, 2), round(m + Z80 * se, 2)]
            for d, (m, _sd, _n, se) in sorted(series.items())]


def ledger(a) -> list[dict]:
    """Each poll in an average with its normalized weight and adjusted margin
    (the site's poll table; kept out of the snapshots)."""
    sw = sum(w for _, w, _ in a.weights) or 1.0
    rows = []
    for p, w, m in sorted(a.weights, key=lambda x: x[0].end, reverse=True):
        rows.append({"pollster": p.pollster, "partisan": p.partisan or "", "start": p.start,
                     "end": p.end, "n": p.n, "population": p.population or "",
                     "d": p.d, "r": p.r, "margin": round(p.margin, 2),
                     "adjusted": round(m, 2), "weight": round(w / sw, 4),
                     "url": p.url or None,
                     "via": "votehub" if p.source.startswith("votehub:") else "wikipedia"})
    return rows


def rating_component(race_ratings: list, params: dict, has_polls: bool, chamber: str = "") -> dict | None:
    core = set(params["ratings"]["raters"])
    latest: dict[str, dict] = {}
    for r in race_ratings:
        if r["rater"] in core:
            cur = latest.get(r["rater"])
            if cur is None or r["asof"] > cur["asof"]:
                latest[r["rater"]] = r
    if not latest:
        return None
    s = sum(r["scale"] for r in latest.values()) / len(latest)
    sd, k = _v(params, "ratings", "sd"), _v(params, "ratings", "k")
    if own_level(params):
        k = k[LEVEL.get(chamber, chamber)]
    elif has_polls:
        sd *= 1.3                                                    # raters read polls too
    return {"mu": R.implied_margin(s, k=k), "sd": sd, "scale": round(s, 3),
            "raters": {k: v["label"] for k, v in latest.items()}}


LEVEL = {"senate": "statewide", "governor": "statewide"}      # races whose ratings share a level; the House has its own
SAFE = 2.75                      # rated safe by all, or nearly


def own_level(params: dict) -> bool:
    return bool(params["ratings"].get("own_level", {}).get("value"))


def take_out_the_level(rated: list[tuple[dict, dict]]) -> float:
    """Shift ratings so that, over the races not called safe, they are on
    average as kind to Democrats as the rest of the estimate: they rank races
    well and read the national mood badly. `rated`: (rating component, blend
    without it). Returns the shift."""
    apart = [E["mu"] - rest["mu"] for E, rest in rated if abs(E["scale"]) < SAFE]
    shift = -sum(apart) / len(apart) if apart else 0.0
    for E, _ in rated:
        E["mu"] += shift
    return shift


def says_more(E: dict, rest: dict) -> bool:
    """Is a rating worth adding? 'Safe' has no upper end, so where the rest
    of the estimate is already past it on the same side, it says nothing."""
    return abs(E["scale"]) < SAFE or E["mu"] * rest["mu"] < 0 or abs(E["mu"]) > abs(rest["mu"])


def combine(named: list[tuple[str, dict | None]]) -> dict:
    """Precision-weighted blend of named components; weights keyed by name."""
    comps = [(n, c) for n, c in named if c]
    prec = [(n, 1.0 / c["sd"] ** 2) for n, c in comps]
    tot = sum(p for _, p in prec)
    mu = sum(p * c["mu"] for (_, p), (_, c) in zip(prec, comps)) / tot
    return {"mu": mu, "sd": tot ** -0.5, "weights": {n: round(p / tot, 3) for n, p in prec}}


# ------------------------------------------------------------------- run

def presidential(inp: dict, asof: str, params: dict, adj: P.Adjustments) -> tuple[dict, dict]:
    """The presidential contests: ({contest: what it rests on}, {version: Joint})."""
    pres = inp["president"]
    c = Q.Contests(pres["contests"])
    p = {k: _v(params, "president", k) for k in ("prior_sd", "swing", "polls")}
    avg = Q.averages(pres["polls"], adj, asof, inp["quality"], _v(params, "president", "half_life_days"),
                     _v(params, "president", "max_age_days")) if pres["polls"] else {}
    us = avg.pop("US", None)
    states = {v: Q.estimate(c, us, avg, p, P.days_between(asof, pres["day"]), ignore_past_where_polled=(v == "lite"))
              for v in VERSIONS}
    basis = {i: {"lean": float(r["lean"]), "polls": avg.get(i),
                 "versions": {v: {"mu": round(float(j.mu[k]), 3), "sd": round(float(j.sd[k]), 3)}
                              for v, j in states.items()}}
             for k, (i, r) in enumerate(zip(c.ids, pres["contests"]))}
    return {"national_polls": us, "contests": basis}, states


def chambers_from(cur: dict, president: bool = False) -> dict:
    # 'IND' = an independent who has not said whom they would caucus with
    # (Nebraska's Osborn, 2026). Headline control counts them as neither; the
    # alt tally reports control if they sided with Democrats.
    out = {name: Chamber(name, seats_not_up=dict(c.get("seats_not_up") or {}),
                         majority=c["majority"], tie_breaker=c.get("tie_breaker"),
                         caucus=dict(c.get("caucus") or {}),
                         alt_caucus={**c["caucus"], "IND": "D"} if c.get("caucus") else None)
           for name, c in cur.items()}
    if not president:
        return out
    # after the House, which settles a tie, and before the Senate, whose ties it settles
    house = {"house": out.pop("house")} if "house" in out else {}
    return {**house, "president": Chamber("president", majority=270), **out}


def estimate_races(inp: dict, asof: str, params: dict, adj: P.Adjustments, nat: dict, trends: bool = True) -> dict:
    """Every race by itself, before the errors they share: {detail, races:
    {version: the simulator's}, ledgers, trends (unless not wanted: they take
    most of the time), levels}."""
    nat_mu, trend = nat["environment"]["mu"], P.make_trend(nat["series"])
    detail, ledgers, lines, seen = {}, {}, {}, {}
    for race in inp["races"]:
        rid = race["id"]
        if race.get("fixed"):
            continue
        F = fundamentals(race, nat_mu, params, inp["finance"])
        Pc = poll_component(race, inp["polls"].get(rid, []), asof, adj, params,
                            inp["quality"], trend)
        if Pc:
            ledgers[rid] = Pc.pop("_ledger")
            if trends:
                lines[rid] = race_trend(race, inp["polls"][rid], asof, adj, params,
                                        inp["quality"], trend)
        E = rating_component(inp["ratings"].get(rid, []), params, Pc is not None, race["chamber"])
        L = lite_prior(race, nat_mu, params)
        seen[rid] = (F, Pc, E, [("polls", Pc)] if Pc else [("lean", L)])
    levels = {}
    if own_level(params):
        rated = defaultdict(list)
        for rid, (F, Pc, E, base) in seen.items():
            if E:
                chamber = rid.split(":")[0]
                rated[LEVEL.get(chamber, chamber)].append((E, combine([("fundamentals", F), ("polls", Pc)] if F else base)))
        levels = {k: round(take_out_the_level(v), 3) for k, v in rated.items()}

    sim_races = {v: [] for v in VERSIONS}
    for race in inp["races"]:
        rid, fixed = race["id"], race.get("fixed") or None
        # loading of the shared national *error* (the mean's national
        # coefficient is a separate thing, in fundamentals())
        same = {"id": rid, "chamber": race["chamber"], "state": race["state"], "d_side": race.get("d_side") or "D",
                "lam": _v(params, "national", "loading")[race["chamber"]]}
        if fixed:
            for v in VERSIONS:
                sim_races[v].append(Race(**same, fixed=fixed))
            detail[rid] = {"fixed": fixed}
            continue
        F, Pc, E, base = seen[rid]
        classic = combine([("fundamentals", F), ("polls", Pc)] if F else base)
        use = E if E and (not own_level(params) or says_more(E, classic)) else None
        versions = {
            "lite": combine(base),
            "classic": classic,
            "deluxe": (combine([("fundamentals", F), ("polls", Pc), ("ratings", use)])
                       if (F or Pc or use) else combine(base)),
        }
        detail[rid] = {"fundamentals": F, "polls": Pc, "ratings": E,
                       "versions": {k: {"mu": round(v["mu"], 3), "sd": round(v["sd"], 3),
                                        "weights": v["weights"]} for k, v in versions.items()}}
        for v in VERSIONS:
            sim_races[v].append(Race(**same, mu=versions[v]["mu"], sd=versions[v]["sd"]))
    return {"detail": detail, "races": sim_races, "ledgers": ledgers, "trends": lines, "levels": levels}


def shared_errors(params: dict, president: bool = False) -> Shared:
    """What the simulator needs to know of the errors races share."""
    return Shared(sd_national=_v(params, "national", "sd"),
                  nu_national=_v(params, "national", "nu"),
                  sd_region=_v(params, "shared", "sd_region"),
                  sd_state=_v(params, "shared", "sd_state"),
                  nu_race=_v(params, "shared", "nu_race"),
                  sd_chamber={"house": _v(params, "house", "translation_sd")},
                  with_state=_v(params, "president", "with_state") if president else {})


def run(inp: dict, asof: str, params: dict, *, sims: int, seed: int) -> dict:
    all_polls = [p for ps in inp["polls"].values() for p in ps] + inp["generic"]
    if inp.get("president"):
        all_polls = all_polls + inp["president"]["polls"]
    adj = P.fit_adjustments(all_polls)
    nat = national(inp, asof, params, adj)
    nat_mu = nat["environment"]["mu"]
    shared = shared_errors(params, president=bool(inp.get("president")))
    chambers = chambers_from(inp["chambers"], president=bool(inp.get("president")))
    ledgers = {"generic": nat.pop("_ledger")}
    trends = {"generic": [[d, *b] for d, b in sorted(nat.pop("_band").items())]}
    est = estimate_races(inp, asof, params, adj, nat)
    detail, sim_races = est["detail"], est["races"]
    ledgers |= est["ledgers"]
    trends |= est["trends"]
    basis, states = presidential(inp, asof, params, adj) if inp.get("president") else (None, {})
    for v, joint in states.items():
        sim_races[v] += [Race(f"president:{c['id']}", "president", c["state"], votes=int(c["votes"]))
                         for c in inp["president"]["contests"]]
    # the versions run side by side; each has its own random stream, so the
    # numbers are the same as one after another
    with warnings.catch_warnings(), ThreadPoolExecutor(len(VERSIONS)) as pool:
        warnings.simplefilter("ignore", RuntimeWarning)      # simulate()'s all-NaN fixed races
        out_versions = dict(zip(VERSIONS, pool.map(
            lambda v: simulate(sim_races[v], shared, chambers, n_sims=sims, seed=seed, president=states.get(v)),
            VERSIONS)))
    for v in VERSIONS:
        nat_q = out_versions[v].pop("national_error")
        out_versions[v]["popular_vote"] = {
            "mu": nat_mu, "p10": nat_mu + nat_q["p10"], "p90": nat_mu + nat_q["p90"]}
    out = {"national": nat, "adjustments": adj.as_dict(), "detail": detail,
           "versions": out_versions, "_ledgers": ledgers, "_trends": trends}
    if est["levels"]:
        out["rating_levels"] = est["levels"]     # points taken out of the ratings, D side minus R side
    if basis:                                    # the contests have a place of their own
        for v in VERSIONS:
            races = out_versions[v]["races"]
            out_versions[v]["president"]["contests"] = {
                c: races.pop(f"president:{c}") for c in basis["contests"]}
        out["president"] = basis
    return out


def overlay(params: dict, fitted: dict) -> dict:
    """A copy of the parameters with fitted ones ({part: {name: value}}) in place."""
    out = copy.deepcopy(params)
    for part, values in fitted.items():
        out[part] |= {name: {"value": v, "basis": "fit"} for name, v in values.items()}
    return out


def load_params(data: Path = DATA) -> dict:
    """params.yaml, with what the backtests fitted in place: 2028's in
    backtest_congress.yaml and backtest_president.yaml, 2026's in
    backtest.yaml (the House's) and backtest_statewide.yaml."""
    params = yaml.safe_load(PARAMS.read_text())
    del params["primaries"]                  # another model's (primaries.py)
    if not election.president:
        del params["president"]
    elif (data / "backtest_president.yaml").exists():
        for key, val in yaml.safe_load((data / "backtest_president.yaml").read_text())["fit"].items():
            params["president"][key] = {"value": val, "basis": "fit"}
    if (data / "backtest_congress.yaml").exists():
        return overlay(params, yaml.safe_load((data / "backtest_congress.yaml").read_text())["fit"])
    bt_path = data / "backtest.yaml"
    if bt_path.exists():
        fit = yaml.safe_load(bt_path.read_text())["fit"]
        h = params["house"]
        for key, val in (("lean_coef", fit["lean_coef"]), ("incumbency", fit["incumbency"]),
                         ("money_coef", fit["money_coef"]),
                         ("sd_fundamentals", fit["sd_incumbent"]),
                         ("sd_fundamentals_open", fit["sd_open"])):
            h[key] = {"value": val, "basis": "fit"}
        offs = list(fit["intercept_minus_national"].values())
        mean = sum(offs) / len(offs)
        sd = (sum((o - mean) ** 2 for o in offs) / len(offs)) ** 0.5
        params["house"]["translation_sd"] = {"value": round(sd, 2), "basis": "fit"}
    sw = data / "backtest_statewide.yaml"
    if sw.exists():
        doc = yaml.safe_load(sw.read_text())
        fit = doc.get("fit") or {}
        for key in ("sd_nonsampling", "sd_per_poll"):
            if key in fit:
                params["polls"][key] = {"value": fit[key], "basis": "fit"}
        rf = doc.get("ratings_fit") or {}
        if rf:   # k is a scale calibration; the rating sd stays a prior (see sd_note)
            params["ratings"]["k"] = {"value": rf["k"], "basis": "fit"}
    return params


def main(*, sims: int = 50_000, seed: int | None = None, asof: str | None = None,
         snapshot: bool = False) -> dict:
    seed = election.seed if seed is None else seed
    params = load_params()
    inp = load_inputs()
    if not inp["races"]:
        raise SystemExit(f"no races in data/{election.id}/races/ — run `elections build` first")
    if not inp["generic"]:
        raise SystemExit(f"no generic-ballot polls in data/{election.id}/polls/ yet, so nothing to tell the nation's mood by")
    for name in ("backtest_congress.yaml", "backtest_president.yaml") if election.president else ("backtest.yaml", "backtest_statewide.yaml"):
        if not (DATA / name).exists():
            print(f"! no data/{election.id}/{name}: parameters it would fit stay at params.yaml's "
                  "priors — run `elections backtest`")
    asof = asof or min(datetime.date.today().isoformat(), election.day)
    res = run(inp, asof, params, sims=sims, seed=seed)
    ledgers = res.pop("_ledgers")
    trends = res.pop("_trends")
    generated = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    races_meta = {r["id"]: {k: r.get(k, "") for k in
                            ("chamber", "state", "label", "d_cand", "r_cand", "d_side",
                             "incumbent", "inc_party", "inc_running", "fixed", "lean")}
                  for r in inp["races"]}
    doc = {"generated": generated, "asof": asof, "headline": "deluxe",
           "model": election.model, "n_sims": sims, "seed": seed,
           "sources": inp["meta"].get("sources_digest"),
           "params": {k: {kk: _v(params, k, kk) for kk in v} if isinstance(v, dict) else v
                      for k, v in params.items()},
           "races": races_meta, **res}
    FORECAST.mkdir(parents=True, exist_ok=True)
    from elections.model import changes
    try:                             # the forecast this one replaces, for the updates feed
        old = json.loads((FORECAST / "latest.json").read_text())
        old_ledger = json.loads((FORECAST / "ledger.json").read_text())
    except (OSError, ValueError):
        old = old_ledger = None
    changes.record(old, old_ledger, doc, {"ledgers": ledgers})
    (FORECAST / "latest.json").write_text(json.dumps(doc, indent=1, sort_keys=True))
    (FORECAST / "ledger.json").write_text(json.dumps(
        {"generated": generated, "asof": asof, "ledgers": ledgers, "trends": trends},
        sort_keys=True))
    if snapshot:
        snap = FORECAST / "snapshots"
        snap.mkdir(exist_ok=True)
        (snap / f"{generated.replace(':', '')}.json").write_text(json.dumps(doc, sort_keys=True))
    summarize(doc)
    update_readme(doc)
    from elections.pipeline import site_export
    site_export.main()               # data/site/ always matches latest.json
    return doc


CONTROL = {"house": "House ({majority} for control)", "senate": "Senate ({majority}; VP breaks ties)",
           "governor": "Governorships ({majority} of {seats})"}


def update_readme(doc: dict) -> None:
    """Rewrite the README's <!-- forecast:ID:start/end --> block (ID: this
    election's) so the headline numbers on GitHub are always the latest run's."""
    path = ROOT / "README.md"
    if not path.exists():
        return
    text = path.read_text()
    a, b = f"<!-- forecast:{election.id}:start -->", f"<!-- forecast:{election.id}:end -->"
    if a not in text or b not in text:
        return
    v = doc["versions"][doc["headline"]]
    gb = doc["national"]["generic_ballot"]["margin"]

    def row(name: str, label: str) -> str:
        c = v["chambers"][name]
        p = c["p_control"].get("D", 0)
        bold = "**" if name != "governor" else ""
        return (f"| {label} | {bold}{p:.1%}{bold} | {c['d_seats_p50']} | "
                f"{c['d_seats_p10']}–{c['d_seats_p90']} |")

    def tips(ch: str, n: int = 3) -> str:
        rs = sorted(((r["tipping"].get(ch, 0), rid) for rid, r in v["races"].items()
                     if ch in r["tipping"]), reverse=True)[:n]
        return ", ".join(doc["races"][rid]["label"].replace(" (special)", " (special)") for _, rid in rs)

    block = "\n".join([
        a,
        f"**Forecast as of {doc['asof']}** (deluxe version, {doc['n_sims']:,} simulations) · "
        f"generic ballot D{gb:+.1f} (two-party)",
        "",
        "| | Democrats win | Median D seats | 80% interval |",
        "|---|---:|---:|---:|",
        *(row(name, CONTROL[name].format(**c)) for name, c in election.chambers.items()),
        "",
        f"House tipping points: {tips('house')}. Senate: {tips('senate')}.",
        b,
    ])
    start, end = text.index(a), text.index(b) + len(b)
    text = text[:start] + block + text[end:]
    # the inventory table, from data/meta.yaml counts
    a2, b2 = f"<!-- counts:{election.id}:start -->", f"<!-- counts:{election.id}:end -->"
    meta_path = DATA / "meta.yaml"
    if a2 in text and b2 in text and meta_path.exists():
        c = (yaml.safe_load(meta_path.read_text()) or {}).get("counts", {})
        n_races = c.get("house_races", 0) + c.get("senate_races", 0) + c.get("governor_races", 0)
        bt = DATA / "backtest.yaml"
        sw = DATA / "backtest_statewide.yaml"
        house_bt = yaml.safe_load(bt.read_text()) if bt.exists() else {}
        state_bt = yaml.safe_load(sw.read_text()) if sw.exists() else {}
        house_years = " + ".join(str(y) for y in house_bt.get("sample", {}))
        state_years = "–".join(str(f(state_bt["by_year"])) for f in (min, max)) if state_bt else ""
        rows = [
            (f"Races modeled ({c.get('house_races')} House, {c.get('senate_races')} Senate, "
             f"{c.get('governor_races')} governor)", f"{n_races:,}"),
            (f"General-election head-to-head polls, in {c.get('polled_races')} races"
             + (f" ({c['votehub_polls']} of them from VoteHub)" if c.get("votehub_polls") else ""),
             f"{c.get('race_polls', 0):,}"),
            ("Generic-ballot polls", f"{c.get('generic_polls', 0):,}"),
            ("Handicapper ratings (Cook, Sabato, Inside Elections and more)", f"{c.get('ratings', 0):,}"),
            ("Nominees matched to FEC filings", f"{c.get('finance_matched')} / {c.get('finance_rows')}"),
            (f"Contested House districts in the fundamentals backtest ({house_years})",
             f"{house_bt['fit']['n'] if house_bt else '—'}"),
            (f"Senate and governor races in the polling backtest ({state_years})",
             f"{state_bt.get('n_races', '—')}"),
            ("Latest poll in the data", f"{c.get('latest_poll', '—')}"),
        ]
        tbl = "\n".join([a2, "| | |", "|---|---:|"] + [f"| {k} | **{v}** |" for k, v in rows] + [b2])
        s2, e2 = text.index(a2), text.index(b2) + len(b2)
        text = text[:s2] + tbl + text[e2:]
    path.write_text(text)


def summarize(doc: dict) -> None:
    d = doc["versions"][doc["headline"]]
    nat = doc["national"]["generic_ballot"]
    print(f"\n{election.name}: forecast as of {doc['asof']}  ({doc['n_sims']:,} simulations)")
    if nat["margin"] is not None:
        print(f"  generic ballot: D{nat['margin']:+.1f} (two-party) from {nat['n_polls']} polls, "
              f"latest {nat['latest']}")
    if d.get("president"):
        c, x = d["chambers"]["president"], d["president"]
        print(f"  President D votes {c['d_seats_p50']} (80%: {c['d_seats_p10']}–{c['d_seats_p90']})"
              f"   P(D wins) {c['p_control'].get('D', 0):.1%}  P(R) {c['p_control'].get('R', 0):.1%}"
              f"   popular vote D{x['popular_vote']['p50']:+.1f}")
    names = {"house": "House", "senate": "Senate", "governor": "Governors"}
    for cname in election.chambers:
        if cname not in d["chambers"]:
            continue
        c = d["chambers"][cname]
        pc = c["p_control"]
        extra = f"  unclear {pc['unclear']:.1%}" if pc.get("unclear", 0) > 0.0005 else ""
        print(f"  {names[cname]:9s} D seats {c['d_seats_p50']} (80%: {c['d_seats_p10']}–{c['d_seats_p90']})"
              f"   P(D majority) {pc.get('D', 0):.1%}  P(R) {pc.get('R', 0):.1%}{extra}")
    for v in VERSIONS:
        ch = doc["versions"][v]["chambers"]
        print(f"    {v:8s}" + "  ".join(f" {names[c]} D {ch[c]['p_control'].get('D', 0):.1%}"
                                       for c in ("house", "senate") if c in ch))


def show(rid: str) -> None:
    if not (FORECAST / "latest.json").exists():
        raise SystemExit(f"no forecast in data/{election.id}/forecast/ — run `elections forecast` first")
    doc = json.loads((FORECAST / "latest.json").read_text())
    contest = rid.removeprefix("president:")
    if rid.startswith("president:") and contest in (doc.get("president") or {}).get("contests", {}):
        print(json.dumps({"contest": contest, "basis": doc["president"]["contests"][contest],
                          "result": {v: doc["versions"][v]["president"]["contests"][contest] for v in VERSIONS}}, indent=1))
        return
    meta = doc["races"].get(rid)
    if not meta:
        raise SystemExit(f"no race {rid!r}; ids look like house:PA-07, senate:ME, governor:AZ, president:NE-02")
    print(json.dumps({"race": meta, "detail": doc["detail"].get(rid),
                      "result": {v: doc["versions"][v]["races"][rid] for v in VERSIONS}},
                     indent=1))
