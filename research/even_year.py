"""What 2028's seats look like before there are nominees, polls or ratings: how
many Democrats would win at each national margin, by the forecast's own code.
Only what is known now goes in: where a seat leans, who holds it, and how it went
last time. Everyone who hasn't said is taken to be running again, and both sides
to raise the same money. The error is that of races and of the House as a whole,
not of the nation, whose margin is given. Not a forecast: each line is an "if".

    python3 research/even_year.py            (needs data/2028/races/, 10 seconds)
"""

import dataclasses
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import elections.one_thread  # noqa: E402,F401

from elections.election import election  # noqa: E402
from elections.model import forecast as F  # noqa: E402
from elections.model.simulate import Chamber, simulate  # noqa: E402

MARGINS = (-6, -3, 0, 1, 3, 6, 9)
inp, params = F.load_inputs(), F.load_params()
shared = dataclasses.replace(F.shared_errors(params), sd_national=1e-6)
chambers = {c: Chamber(c, majority=v["majority"] if c == "house" else 1) for c, v in election.chambers.items()}
safe = {c: sum(n for p, n in (v.get("seats_not_up") or {}).items() if p != "R") for c, v in election.chambers.items()}
now = {c: safe[c] + sum(r["inc_party"] in ("D", "IND") for r in inp["races"] if r["chamber"] == c) for c in election.chambers}

print("Democrats' seats (independents who sit with them included), and in 8 of 10 cases")
print("nation     " + "".join(f"{c:>20s}" for c in chambers) + "    chance of a House majority")
for m in MARGINS:
    est = F.estimate_races({**inp, "ratings": {}, "polls": {}}, election.day, params, F.P.Adjustments(),
                           {"environment": {"mu": m}, "series": {}}, trends=False)
    if m == 0:
        even = est["detail"]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        out = simulate(est["races"]["classic"], shared, chambers, n_sims=4_000, seed=election.seed)["chambers"]
    print(f"D{m:+3d}       " + "".join(f"{f'{out[c]["d_seats_p50"] + safe[c]} ({out[c]["d_seats_p10"] + safe[c]}-{out[c]["d_seats_p90"] + safe[c]})':>20s}" for c in chambers)
          + f"    {out['house']['p_control']['D']:.0%}")

print("\nIn an even year, the seats the other side would be favored to win (expected margin):")
for c in chambers:
    turn = []
    for r in inp["races"]:
        mu = even[r["id"]]["versions"]["classic"]["mu"]
        if r["chamber"] == c and r["inc_party"] and (mu > 0) != (r["inc_party"] != "R"):
            turn.append((abs(mu), r["label"], r["inc_party"]))
    for p in "DR":
        got = sorted((x for x in turn if (x[2] == "R") == (p == "R")), reverse=True)
        print(f"  {c}, held by {'Republicans' if p == 'R' else 'Democrats'}: {len(got)}: " + ", ".join(f"{lab} {m:.0f}" for m, lab, _ in got[:14]))
