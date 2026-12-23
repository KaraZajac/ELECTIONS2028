"""What past House, Senate and governor races say about forecasting the next.

    python3 research/congress_races.py          (about 20 seconds)

1. Does a surprise come back? If a race went better for one side than its lean,
   incumbent, money and year said, does it the next time?
2. What do expert ratings know: which races are close, or how the year will go?
3. Do House races follow their district's swing for president, and would the
   presidential polls have shown it in time?
4. When fundamentals and ratings disagree about a House seat, who is right?

Runs on data/2028/history/ (`elections build --only congress`); question 3
also needs The Downballot's sheets (`elections pull --only congress`).
"""

import csv
import math
import os
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import yaml

os.environ["ELECTION"] = "2028"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import elections.one_thread  # noqa: E402,F401
from elections.model import backtest_congress as B  # noqa: E402
from elections.model import backtest_president as Pr  # noqa: E402
from elections.model import forecast as F  # noqa: E402
from elections.model.polls import two_party  # noqa: E402
from elections.paths import DATA, ROOT  # noqa: E402
from elections.pipeline import congress as src  # noqa: E402

OLD = F.load_params(ROOT / "data" / "2026")


def slope(x, y, w=None):
    """(how much of x shows up in y, its standard error, y's spread before and after)"""
    x, y, w = np.array(x, float), np.array(y, float), np.ones(len(x)) if w is None else np.array(w, float)
    x, y = x - np.average(x, weights=w), y - np.average(y, weights=w)
    b = (w * x * y).sum() / (w * x * x).sum()
    rest = y - b * x
    sd = lambda v: math.sqrt(np.average(v * v, weights=w))
    return b, sd(rest) / math.sqrt(np.average(x * x, weights=w) * len(x)), sd(y), sd(rest)


def surprises(past):
    print("1. Does a surprise come back? (share of it, and the typical miss without and with it)")
    for c in B.CHAMBERS:
        rows = [x for x in past.races.values() if x["chamber"] == c and x["year"] != 2025]
        f = B.formula(rows, 2028, None)
        cut = lambda m: max(-B.DOUBLINGS, min(B.DOUBLINGS, m))
        usual = lambda q, lean: f["level"][q["year"]] + f["lean_coef"] * lean + f["incumbency"] * q["incumbent"] + f.get("money_coef", 0) * cut(q["money"])
        got = defaultdict(lambda: ([], []))
        for x in rows:
            if x["was"]:
                pair = f"{x['was']['year']}→{x['year']}" if c == "house" else "all years"
                a, b = got[pair, x["who"]]
                a.append(x["was"]["margin"] - usual(x["was"], x["lean"]))
                b.append(x["margin"] - usual(x, x["lean"]))
        if c == "house":
            first = [x["miss"] * x["incumbent"] for x in rows if x["who"] == "same" and x["was"]["incumbent"] != x["incumbent"]]
            print(f"   (a member's first re-election: {np.mean(first):+.1f}±{np.std(first) / math.sqrt(len(first)):.1f} points for them, n={len(first)})")
        for (pair, who), (a, b) in sorted(got.items()):
            s = slope(a, b)
            print(f"   {c:8s} {pair} {'the same incumbent' if who == 'same' else 'somebody new':18s} n={len(a):3d}  {s[0]:.2f}±{s[1]:.2f}  {s[2]:.1f} → {s[3]:.1f}")


def estimates(year):
    """A year's races not rated safe, as the forecast's own code sees them:
    (chamber, fundamentals or polls, ratings as they are, ratings with their
    own level out, result)."""
    past = B.Past()
    campaigns = {y: B.campaign(y, OLD) if y == year else None for y in B.YEARS}
    at = {i: a for y, c in campaigns.items() if c for i, a in c["polled"].items()}
    params = F.overlay(OLD, yaml.safe_load(B.OUT.read_text())["fit"])
    est = F.estimate_races(past.inputs(year), B.eve(year), params, campaigns[year]["adj"], campaigns[year]["nat"], trends=False)
    out = []
    for i, d in est["detail"].items():
        x, E = past.races[i], d["ratings"]
        if E and abs(E["scale"]) < F.SAFE:
            level = est["levels"]["house" if x["chamber"] == "house" else "statewide"]
            rest = at[i]["margin"] if i in at and x["chamber"] != "house" else d["fundamentals"]["mu"]
            out.append((x["chamber"], rest, E["mu"] - level, E["mu"], x["margin"]))
    return year, out


def ratings():
    print("2. What do ratings know? Races not rated safe: how far off (result minus estimate) the year as a whole was,\n"
          "   and how well each tells the races apart (correlation with the results, the year's level aside)")
    with ProcessPoolExecutor(4) as pool:
        years = dict(pool.map(estimates, B.YEARS))
    for name, pick, other in (("House", lambda c: c == "house", "fundamentals"), ("Senate, governors", lambda c: c != "house", "polls")):
        for y, rows in years.items():
            v = np.array([r[1:] for r in rows if pick(r[0])])
            if len(v) and (name != "House" or y >= 2018):
                same = lambda k: np.corrcoef(v[:, k], v[:, 3])[0, 1]
                print(f"   {name:17s} {y} n={len(v):3d}  ratings {np.mean(v[:, 3] - v[:, 1]):+5.1f}, {other} {np.mean(v[:, 3] - v[:, 0]):+5.1f}"
                      f"   |  ratings {same(1):.2f}, {other} {same(0):.2f}")
    print("4. House seats where fundamentals and ratings disagree: how far from the ratings towards the fundamentals the result was")
    v = np.array([(y, *r[1:]) for y, rows in years.items() if y >= 2018 for r in rows if r[0] == "house"])
    gap, off = v[:, 1] - v[:, 3], v[:, 4] - v[:, 3]
    for y in np.unique(v[:, 0]):
        off[v[:, 0] == y] -= (off - 0.25 * gap)[v[:, 0] == y].mean()
    for a, b in ((0, 4), (4, 8), (8, 50)):
        k = (abs(gap) >= a) & (abs(gap) < b)
        share = (gap[k] @ off[k]) / (gap[k] @ gap[k])
        print(f"   {a}-{b if b < 50 else ''} points apart: n={k.sum():3d}  {share:.2f}")


def president(past):
    print("3. The House and the presidential race: how much of a swing (a place against the nation and its own lean) it shares")
    B.formula([x for x in past.races.values() if x["chamber"] == "house"], 2028, None)      # leaves each race's miss
    for year, sheet, nation in ((2016, "-2018", src.NATION[2016]), (2024, "-2024", src.lean.NATIONAL[2024])):
        path = src.RAW / f"downballot-pres{sheet}-lines.csv"
        if not path.exists():
            print(f"   {path.name} isn't here: `elections pull --only congress`")
            continue
        with open(path, newline="") as fh:
            now = {r[0]: two_party(src._num(r[3]), src._num(r[4])) - two_party(*nation) for r in csv.reader(fh) if len(r) > 4 and src._num(r[3]) and src._num(r[4])}
        rows = [x for x in past.of(year) if x["chamber"] == "house" and x["district"] in now]
        s = slope([now[x["district"]] - x["lean"] for x in rows], [x["miss"] for x in rows])
        print(f"   {year} in fact:     {s[0]:.2f}±{s[1]:.2f} by district (n={len(rows)}), typical miss {s[2]:.1f} → {s[3]:.1f}")
    h, fits = Pr.History(), yaml.safe_load((DATA / "backtest_president.yaml").read_text())["fit_without"]
    for year in (2020, 2024):
        j = Pr.forecast(h, year, 60, fits[year])
        swing = {i[:2]: m - j.nation[0] - l for i, m, l in zip(j.ids, j.mu, h.contests[year].lean) if len(i) == 2}
        by = defaultdict(list)
        for x in past.of(year):
            if x["chamber"] == "house" and x["state"] in swing:
                by[x["state"]].append(x["miss"])
        s = slope([swing[k] for k in by], [np.mean(v) for v in by.values()], [len(v) for v in by.values()])
        print(f"   {year} by the polls, 60 days out: {s[0]:.2f}±{s[1]:.2f} by state (n={len(by)}), typical miss {s[2]:.2f} → {s[3]:.2f}")


if __name__ == "__main__":
    P = B.Past()
    surprises(P)
    ratings()
    president(P)
