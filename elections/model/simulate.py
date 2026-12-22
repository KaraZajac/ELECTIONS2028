"""Correlated Monte Carlo over every race on the ballot.

Each race arrives with an expected two-party margin `mu` (D-side minus
R-side, in points) and a race-level standard deviation `sd` — the error of
that estimate *excluding* the error everything shares. The simulator
supplies the shared part, the way FiveThirtyEight's models did:

    margin[s, r] = mu[r]
                 + lam[r] * national[s]            fat-tailed (Student t)
                 + region[s, region(r)]            Census-region swing
                 + state[s, state(r)]              statewide swing (House
                                                   districts share it with
                                                   their state's Senate and
                                                   governor races)
                 + idio[s, r]                      fat-tailed, race-specific

The race-specific scale is chosen so the *total* spread of each race equals
sqrt(sd^2 + lam^2 sd_nat^2 + sd_region^2 + sd_state^2) — i.e. `sd` is
preserved exactly and the shared terms add correlation, not double counting.

Races decided before Election Day (uncontested; same-party top-two generals)
carry `fixed`: the party that will win with certainty.

In a presidential year the 56 contests come as one estimate (`president`, a
president.Joint) and are drawn together, from the same national error as
every other race. What a state then does by itself for president, its Senate
and House races partly do too, in place of some of their own region's and
state's error: the spread of each race stays what it was. A president needs
270 electoral votes; if nobody has them, the new House chooses, one vote per
state. The winner's vice president breaks ties in the Senate.

Outputs are summaries: per-race win probabilities and margin quantiles, the
seat-count distribution per chamber, control probabilities, tipping-point
frequencies, and joint House x Senate outcomes. Draws are processed in
chunks so memory stays flat at any simulation count.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, field

import numpy as np

REGIONS = {  # Census regions
    "Northeast": "CT ME MA NH RI VT NJ NY PA",
    "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
    "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX",
    "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA",
}
STATE_REGION = {s: r for r, ss in REGIONS.items() for s in ss.split()}
QUANTILES = [1, 5, 10, 25, 50, 75, 90, 95, 99]


@dataclass
class Race:
    id: str
    chamber: str               # house | senate | governor
    state: str
    mu: float = 0.0            # expected D-side minus R-side margin (points)
    sd: float = 6.0            # race-level sd (excluding shared error)
    lam: float = 1.0           # loading on the national error
    fixed: str | None = None   # 'D' / 'R' / other: decided with certainty
    d_side: str = "D"          # party of the D-side candidate ('D', or 'I' e.g. Osborn)
    r_side: str = "R"
    votes: int = 1             # what it is worth: a seat, or electoral votes


@dataclass
class Shared:
    sd_national: float = 2.8   # national environment / systematic poll error
    nu_national: float = 5.0   # t degrees of freedom (fat tails)
    sd_region: float = 1.5
    sd_state: float = 1.8
    nu_race: float = 6.0
    floor_idio: float = 0.5
    # an extra shared shift per chamber, e.g. {'house': 2.1}: the year-to-year
    # instability of the national-vote -> district-baseline translation
    sd_chamber: dict = field(default_factory=dict)
    # points a chamber's races move per point their state's presidential
    # margin moves beyond the national error, e.g. {'senate': 0.6}
    with_state: dict = field(default_factory=dict)


@dataclass
class Chamber:
    """How seats roll up into control for one chamber."""
    name: str
    seats_not_up: dict = field(default_factory=dict)   # party -> count
    majority: int = 218
    tie_breaker: str | None = None   # party that wins a tie (Senate: VP's party), or 'president'
    caucus: dict = field(default_factory=dict)          # party -> caucus ('I' -> 'D')
    alt_caucus: dict | None = None   # a second mapping to report control under


def _control(totals: dict, ch: "Chamber", caucus: dict, S: int, president: np.ndarray | None = None):
    """Roll party seat totals into blocs and decide control per simulation.
    `president`: each simulation's winner ('D', 'R' or '?'), whose vice
    president breaks a Senate tie."""
    blocs = {}
    for p, cnt in totals.items():
        b = caucus.get(p, p)
        blocs[b] = blocs.get(b, 0) + cnt
    zero = np.zeros(S, dtype=int)
    dseats = blocs.get("D", zero) + zero
    rseats = blocs.get("R", zero) + zero
    maj = ch.majority
    d_ctrl = dseats >= maj
    r_ctrl = rseats >= maj
    if ch.tie_breaker:
        half = maj - 1   # e.g. 50 of 100
        tie = (dseats == half) & (rseats == half)
        if ch.tie_breaker == "president":
            if president is not None:
                d_ctrl = d_ctrl | (tie & (president == "D"))
                r_ctrl = r_ctrl | (tie & (president == "R"))
        elif ch.tie_breaker == "D":
            d_ctrl = d_ctrl | tie
        else:
            r_ctrl = r_ctrl | tie
    return dseats, rseats, d_ctrl, r_ctrl


def _t(rng: np.random.Generator, nu: float, size) -> np.ndarray:
    """Student-t draws rescaled to unit variance."""
    if not np.isfinite(nu) or nu > 200:
        return rng.standard_normal(size)
    return rng.standard_t(nu, size) * np.sqrt((nu - 2.0) / nu)


def _decisive(margins: np.ndarray, votes: np.ndarray, d_wins: np.ndarray, need: int) -> np.ndarray:
    """The tipping point where contests differ in votes: line them up from
    the winner's best, and it's the one that brings the count to `need`."""
    order = np.argsort(np.where(d_wins[:, None], -margins, margins), axis=1)
    k = (np.cumsum(votes[order], axis=1) >= need).argmax(axis=1)
    return order[np.arange(len(margins)), k]


def _by_the_house(wins: np.ndarray, d: int, r: int, state: np.ndarray) -> np.ndarray:
    """No majority of electoral votes: the new House chooses, one vote per
    state's delegation, 26 to win. `wins`: each House seat's winning party."""
    lead = ((wins == d).astype(int) - (wins == r).astype(int)) @ np.eye(state.max() + 1, dtype=int)[state]
    for_d, for_r = (lead > 0).sum(axis=1), (lead < 0).sum(axis=1)
    return np.where(for_d >= 26, "D", np.where(for_r >= 26, "R", "?"))


def simulate(races: list[Race], shared: Shared, chambers: dict[str, Chamber], *,
             n_sims: int = 40_000, seed: int, chunk: int = 5_000,
             keep_hist: bool = True, president=None) -> dict:
    rng = np.random.default_rng(seed)
    R = len(races)
    states = sorted({r.state for r in races})
    regions = sorted(set(REGIONS))
    s_idx = np.array([states.index(r.state) for r in races])
    g_idx = np.array([regions.index(STATE_REGION.get(r.state, "South")) for r in races])
    mu = np.array([r.mu for r in races], dtype=np.float64)
    lam = np.array([r.lam for r in races], dtype=np.float64)
    sd = np.array([r.sd for r in races], dtype=np.float64)
    sd_idio = np.maximum(sd, shared.floor_idio)
    fixed_mask = np.array([r.fixed is not None for r in races])
    # +inf/-inf margins encode certain D-side / R-side wins
    fixed_val = np.array([(np.inf if r.fixed == r.d_side else -np.inf) if r.fixed else 0.0
                          for r in races])

    by_chamber = {c: np.array([r.chamber == c for r in races]) for c in chambers}
    # seat accounting per chamber: winners' parties, as small int codes
    all_parties = sorted({r.d_side for r in races} | {r.r_side for r in races}
                         | {p for ch in chambers.values() for p in ch.seats_not_up})
    pcode = {p: i for i, p in enumerate(all_parties)}
    d_party = np.array([pcode[r.d_side] for r in races], dtype=np.int16)
    r_party = np.array([pcode[r.r_side] for r in races], dtype=np.int16)
    votes = np.array([r.votes for r in races])
    if president is not None:
        if [r.id for r in races if r.chamber == "president"] != [f"president:{c}" for c in president.ids]:
            raise ValueError("the presidential contests and their estimate differ")
        at = {c: k for k, c in enumerate(president.ids)}
        # the other races that follow their state, by how much, and how much
        # of their region's and state's own error that leaves
        follow = np.array([i for i, r in enumerate(races) if r.chamber != "president" and r.state in at
                           and shared.with_state.get(r.chamber)], dtype=int)
        their = np.array([at[races[i].state] for i in follow], dtype=int)
        own = math.hypot(shared.sd_region, shared.sd_state)
        away_sd = np.sqrt((president.root ** 2).sum(axis=1))[their]
        part = np.minimum([shared.with_state[races[i].chamber] for i in follow], own / away_sd)
        left = np.sqrt(np.maximum(1 - (part * away_sd / own) ** 2, 0.0))
        nation, gap, by_house, three = [], [], {"D": 0, "R": 0, "?": 0}, {}
        popular = {"D": 0, "R": 0, "D_only": 0, "R_only": 0}

    win_sum = np.zeros(R)
    margin_samples = []               # thin sample for quantiles
    keep_every = max(1, n_sims // 10000)
    seat_hist = {c: {} for c in chambers}
    control = {c: {} for c in chambers}
    control_alt: dict = {}
    party_seats: dict = {}
    tipping = {c: np.zeros(R) for c in chambers}
    joint = {}
    national_draws = []

    done = 0
    while done < n_sims:
        S = min(chunk, n_sims - done)
        nat = _t(rng, shared.nu_national, S) * shared.sd_national
        reg = rng.standard_normal((S, len(regions))) * shared.sd_region
        st = rng.standard_normal((S, len(states))) * shared.sd_state
        idio = _t(rng, shared.nu_race, (S, R)) * sd_idio
        m = mu + lam * nat[:, None] + reg[:, g_idx] + st[:, s_idx] + idio
        for cname, sdc in shared.sd_chamber.items():
            cmask = by_chamber.get(cname)
            if cmask is not None and sdc > 0:
                m[:, cmask] += (rng.standard_normal(S) * sdc)[:, None]
        if president is not None:
            drawn, away = president.draw(nat / shared.sd_national, rng)
            m[:, follow] += away[:, their] * part + (left - 1) * (reg[:, g_idx[follow]] + st[:, s_idx[follow]])
            m[:, by_chamber["president"]] = drawn
        m[:, fixed_mask] = fixed_val[fixed_mask]
        dwin = m > 0
        win_sum += dwin.sum(axis=0)
        margin_samples.append(np.where(np.isfinite(m[::keep_every]), m[::keep_every], np.nan))
        national_draws.append(nat)

        outcome, house_wins = {}, None
        for cname, ch in chambers.items():
            mask = by_chamber[cname]
            if not mask.any():
                continue
            wins_party = np.where(dwin[:, mask], d_party[mask], r_party[mask])  # S x Rc
            totals = {}
            for p in all_parties:
                totals[p] = (wins_party == pcode[p]) @ votes[mask] + ch.seats_not_up.get(p, 0)
            dseats, rseats, d_ctrl, r_ctrl = _control(totals, ch, ch.caucus, S, outcome.get("president"))
            maj = ch.majority
            # histogram of D-bloc seats
            vals, cnts = np.unique(dseats, return_counts=True)
            for v, c in zip(vals.tolist(), cnts.tolist()):
                seat_hist[cname][v] = seat_hist[cname].get(v, 0) + c
            other = ~(d_ctrl | r_ctrl)
            if cname == "president":
                tp = np.flatnonzero(mask)[_decisive(drawn, votes[mask], d_ctrl, maj)]
                np.add.at(tipping[cname], tp, 1)
                us = drawn @ president.share
                nation.append(us)
                gap.append(us - m[np.arange(S), tp])
                popular["D"] += int((us > 0).sum())
                popular["R"] += int((us < 0).sum())
                popular["D_only"] += int(((us > 0) & r_ctrl).sum())
                popular["R_only"] += int(((us < 0) & d_ctrl).sum())
                if other.any() and house_wins is not None:
                    chosen = np.full(S, "?")
                    chosen[other] = _by_the_house(house_wins[other], pcode["D"], pcode["R"], s_idx[by_chamber["house"]])
                    for key in by_house:
                        by_house[key] += int((chosen[other] == key).sum())
                    d_ctrl, r_ctrl = d_ctrl | (chosen == "D"), r_ctrl | (chosen == "R")
                    other = ~(d_ctrl | r_ctrl)
            for key, arr in (("D", d_ctrl), ("R", r_ctrl), ("unclear", other)):
                control[cname][key] = control[cname].get(key, 0) + int(arr.sum())
            if ch.alt_caucus is not None:     # e.g. 'if Osborn caucuses with D'
                _, _, ad, ar = _control(totals, ch, ch.alt_caucus, S, outcome.get("president"))
                alt = control_alt.setdefault(cname, {})
                for key, arr in (("D", ad), ("R", ar), ("unclear", ~(ad | ar))):
                    alt[key] = alt.get(key, 0) + int(arr.sum())
            for p, cnt in totals.items():     # seats won by each party label
                if p not in ("D", "R"):
                    party_seats.setdefault(cname, {}).setdefault(p, 0)
                    party_seats[cname][p] += int(cnt.sum()) if hasattr(cnt, "sum") else cnt * S
            outcome[cname] = np.where(d_ctrl, "D", np.where(r_ctrl, "R", "?"))
            if cname == "house":
                house_wins = wins_party
            if cname == "president":
                continue
            # tipping point: the race whose outcome delivers the decisive seat.
            # Order this chamber's races by D margin; the decisive race for D
            # is the k-th best, k = majority - D seats not up for election.
            sub = m[:, mask]
            k_d = maj - sum(n for p, n in ch.seats_not_up.items() if ch.caucus.get(p, p) == "D")
            k_r = maj - sum(n for p, n in ch.seats_not_up.items() if ch.caucus.get(p, p) == "R")
            if ch.tie_breaker == "R":
                k_r -= 1
            if ch.tie_breaker == "D":
                k_d -= 1
            order = np.argsort(-sub, axis=1)          # best-for-D first
            nrc = sub.shape[1]
            idx_c = np.flatnonzero(mask)
            pick = np.where(d_ctrl, np.clip(k_d - 1, 0, nrc - 1),
                            np.clip(nrc - k_r, 0, nrc - 1))
            tp = order[np.arange(S), pick]
            np.add.at(tipping[cname], idx_c[tp], 1)
        if "house" in outcome and "senate" in outcome:
            pairs = np.char.add(outcome["house"].astype(str), outcome["senate"].astype(str))
            vals, cnts = np.unique(pairs, return_counts=True)
            for v, c in zip(vals.tolist(), cnts.tolist()):
                joint[v] = joint.get(v, 0) + c
            if "president" in outcome:            # president, House, Senate: 'DDD' is a trifecta
                vals, cnts = np.unique(np.char.add(outcome["president"].astype(str), pairs), return_counts=True)
                for v, c in zip(vals.tolist(), cnts.tolist()):
                    three[v] = three.get(v, 0) + c
        done += S

    ms = np.concatenate(margin_samples, axis=0)
    with warnings.catch_warnings():          # fixed races are all-NaN columns
        warnings.simplefilter("ignore", RuntimeWarning)
        qs = np.nanpercentile(ms, QUANTILES, axis=0)
        mean_m = np.nanmean(ms, axis=0)
        sd_m = np.nanstd(ms, axis=0)
    q = qs[[QUANTILES.index(10), QUANTILES.index(50), QUANTILES.index(90)]]
    nat_all = np.concatenate(national_draws)
    out = {
        "n_sims": n_sims,
        "seed": seed,
        "races": {},
        "chambers": {},
        "joint": {k: v / n_sims for k, v in sorted(joint.items())},
        "national_error": {
            "p10": float(np.percentile(nat_all, 10)),
            "p90": float(np.percentile(nat_all, 90)),
        },
    }
    for i, r in enumerate(races):
        out["races"][r.id] = {
            "p_d_side": float(win_sum[i] / n_sims),
            "margin_mean": None if r.fixed else float(mean_m[i]),
            "margin_sd": None if r.fixed else float(sd_m[i]),
            "margin_q": None if r.fixed else {f"q{k:02d}": round(float(qs[j, i]), 2)
                                              for j, k in enumerate(QUANTILES)},
            "margin_p10": None if r.fixed else float(q[0, i]),
            "margin_p50": None if r.fixed else float(q[1, i]),
            "margin_p90": None if r.fixed else float(q[2, i]),
            "tipping": {c: float(tipping[c][i] / n_sims) for c in chambers if by_chamber[c][i]},
        }
    for cname, ch in chambers.items():
        hist = seat_hist[cname]
        if not hist:
            continue
        xs = np.array(sorted(hist))
        ps = np.array([hist[x] for x in xs]) / n_sims
        cdf = np.cumsum(ps)
        def qx(p):
            return int(xs[np.searchsorted(cdf, p)])
        out["chambers"][cname] = {
            "d_seats_mean": float((xs * ps).sum()),
            "d_seats_p10": qx(0.10),
            "d_seats_p50": qx(0.50),
            "d_seats_p90": qx(0.90),
            "hist": {int(x): float(p) for x, p in zip(xs, ps)},
            "p_control": {k: v / n_sims for k, v in control[cname].items()},
            "majority": ch.majority,
        }
        if cname == "president":
            us, lead = np.concatenate(nation), np.concatenate(gap)
            out["president"] = {
                "popular_vote": {"mean": float(us.mean()), "sd": float(us.std()),
                                 **{f"p{k}": float(np.percentile(us, k)) for k in (10, 50, 90)}},
                "p_popular": {k: popular[k] / n_sims for k in ("D", "R")},
                # wins the popular vote and loses the presidency's 270
                "p_popular_only": {k: popular[f"{k}_only"] / n_sims for k in ("D", "R")},
                # how far ahead nationally the Democrat has to be to win the deciding contest
                "d_lead_needed": {"p50": float(np.percentile(lead, 50)), "p10": float(np.percentile(lead, 10)),
                                  "p90": float(np.percentile(lead, 90))},
                "p_no_majority": sum(p for x, p in zip(xs, ps) if x < ch.majority and x > int(votes[by_chamber[cname]].sum()) - ch.majority),
                "p_chosen_by_house": {k: v / n_sims for k, v in by_house.items()},
                "with_house_and_senate": {k: v / n_sims for k, v in sorted(three.items())},
            }
        if cname in control_alt:
            out["chambers"][cname]["p_control_alt"] = {
                k: v / n_sims for k, v in control_alt[cname].items()}
        if cname in party_seats:
            out["chambers"][cname]["other_seats_mean"] = {
                p: v / n_sims - ch.seats_not_up.get(p, 0)
                for p, v in party_seats[cname].items()}
    return out
