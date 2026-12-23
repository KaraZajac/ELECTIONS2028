"""`elections map`: what the electoral map says before there are any polls.

Every state starts where its last two presidential elections put it against
the nation, give or take how far states have moved between elections since
2000 (president.py). That says nothing about who will win the popular vote,
only what each popular vote would be worth.
"""

from __future__ import annotations

import csv
import json

import numpy as np

from elections.election import election
from elections.model import president as Q
from elections.model.forecast import _v, load_params
from elections.model.simulate import _decisive
from elections.paths import DATA, RACES
from elections.pipeline import fetch

OUT = DATA / "map.json"
SIMS = 100_000
NEAR = 8            # states within this many points of the nation
MARGINS = range(-8, 9)      # national margins looked at, D minus R


def build(rows: list[dict], params: dict, seed: int) -> dict:
    c = Q.Contests(rows)
    lean = [float(r["lean"]) for r in rows]          # as anyone can work it out; the model's own add up to the nation, 0.1 away
    p = {k: _v(params, "president", k) for k in ("prior_sd", "swing", "polls")}
    states = Q.estimate(c, None, {}, p, 0)
    at, p_d = {}, []
    for margin in MARGINS:          # the same draws at each, so that only the margin makes a difference
        m, _ = states.draw(np.full(SIMS, (margin - states.nation[0]) / states.nation[1]), np.random.default_rng(seed))
        votes = (m > 0) @ c.votes
        at[margin] = {"D": float((votes >= 270).mean()), "tie": float((votes == 269).mean()),
                      "votes": [int(np.percentile(votes, q)) for q in (10, 50, 90)]}
        p_d.append((m > 0).mean(axis=0))
    p_d = np.array(p_d)
    # over national margins of every likely size
    rng = np.random.default_rng(seed)
    m, _ = states.draw(rng.standard_normal(SIMS), rng)
    tip = _decisive(m, c.votes, (m > 0) @ c.votes >= 270, 270)
    needed = m @ c.share - m[np.arange(SIMS), tip]
    often = np.bincount(tip, minlength=len(c.ids)) / SIMS
    return {
        "what": "each state where its last two presidential elections put it; no polls",
        "margins": list(MARGINS),
        "d_wins_at_national_margin": at,
        "d_lead_needed": dict(zip(("p10", "p50", "p90"), (round(float(x), 2) for x in np.percentile(needed, [10, 50, 90])))),
        "tipping": {c.ids[i]: round(float(often[i]), 4) for i in np.argsort(-often) if often[i] >= 0.01},
        "contests": [{"id": c.ids[i], "state": c.ids[i][:2], "votes": int(c.votes[i]), "lean": round(lean[i], 2),
                      "p": [round(float(x), 3) for x in p_d[:, i]]}
                     for i in sorted(range(len(c.ids)), key=lambda i: (lean[i], c.ids[i]), reverse=True)]}


def main() -> None:
    path = RACES / "president.csv"
    if not path.exists():
        raise SystemExit(f"no {fetch.shown(path)} — run `elections pull --only president`, then "
                         "`elections build --only president`" if election.president else "this election has no presidential race")
    with open(path, newline="") as f:
        out = build(list(csv.DictReader(f)), load_params(), election.seed)
    OUT.write_text(json.dumps(out, indent=1))
    need = out["d_lead_needed"]
    print(f"{election.name}: the map before any polls, from each state's last two elections\n")
    print("  if the popular vote is    a Democrat wins    their electoral votes (80%)")
    for k, v in out["d_wins_at_national_margin"].items():
        if k % 2 == 0:
            lo, mid, hi = v["votes"]
            label = "tied" if k == 0 else f"D+{k}" if k > 0 else f"R+{-k}"
            print(f"  {label:>8s}                  {v['D']:4.0%}               {mid} ({lo}–{hi})")
    print(f"\n  Even odds take a Democratic lead of {need['p50']:+.1f} points (80%: {need['p10']:+.1f} to {need['p90']:+.1f}).")
    print("  Most often decisive: " + ", ".join(f"{k} {p:.0%}" for k, p in list(out["tipping"].items())[:8]))
    close = [f"{x['id']} {x['lean']:+.1f}" for x in out["contests"] if abs(x["lean"]) < NEAR]
    print(f"  Within {NEAR} points of the nation (D−R): " + ", ".join(close))
