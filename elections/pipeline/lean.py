"""Partisan lean of every district (this election's lines) and state.

lean = w * (district 2024 two-party margin - national 2024)
     + (1 - w) * (district 2020 two-party margin - national 2020),  w = 0.75

(the 75/25 weighting Cook uses for its 2025 PVI; two-party margins in
points, D minus R). Where a district has no 2020 figure on its new lines,
lean is 2024-only and flagged.

Sources, in order of preference:
  2024, all 435 districts   The Downballot, presidential results by
                            congressional district on this election's
                            lines (the definition's lean.lines)
  2020, unchanged lines     the same sheet
  2020, redrawn but some    The Downballot's sheet on the previous lines
    districts unchanged     (lean.before), for districts whose 2024 votes
                            are identical on both maps
  2020, the rest            Dave's Redistricting App block-level 2020
                            presidential votes (VEST) aggregated to the
                            new districts with the Census Bureau's block
                            equivalency file for that Congress

The Downballot asks that its spreadsheets not be reproduced wholesale, so
raw copies stay in sources/ (gitignored); data/ carries only the derived
margins and leans, with attribution.
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections import defaultdict

from elections.election import election
from elections.paths import SOURCES
from elections.pipeline import fetch

LINES, BEFORE = (f"{election.lean[k]['id']}-lines" for k in ("lines", "before"))      # '2026-lines'
SHEET, SHEET_BEFORE = (SOURCES / "lean" / f"downballot-{k}.csv" for k in (LINES, BEFORE))
CD = f"cd{election.lean['congress']}"
DRA = "https://data.dra2020.net/file/dra-block-data/Election_Data_Block_{st}.v07.zip"
REDRAWN = election.lean["redrawn"]
FIPS = {"AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10",
        "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20",
        "KY": "21", "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27", "MS": "28",
        "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33", "NJ": "34", "NM": "35", "NY": "36",
        "NC": "37", "ND": "38", "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45",
        "SD": "46", "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53", "WV": "54",
        "WI": "55", "WY": "56"}

# National presidential popular vote (two-party), FEC official results
NATIONAL = {2024: (75_017_613, 77_302_580), 2020: (81_283_501, 74_223_975)}
W24 = 0.75


def two_party(d: float, r: float) -> float:
    return 100.0 * (d - r) / (d + r)


def national_margin(year: int) -> float:
    d, r = NATIONAL[year]
    return two_party(d, r)


def pull(force: bool = False) -> None:
    print("lean: presidential results by district")
    for key, lines, path in (("lines", LINES, SHEET), ("before", BEFORE, SHEET_BEFORE)):
        fetch.fetch_to(f"downballot-pres-by-cd-{lines}", election.lean[key]["url"], f"lean/{path.name}", force=force)
    fetch.fetch_to(f"census-{CD}-bef", election.lean["blocks"], f"blocks/{CD}.zip", force=force)
    for st in REDRAWN:
        fetch.fetch_to(f"dra-blocks-{st}", DRA.format(st=st), f"blocks/dra-{st}.zip", force=force)


def _num(x: str) -> int | None:
    x = (x or "").replace(",", "").strip()
    try:
        return int(x) if x else None
    except ValueError:
        return None


def read_downballot(path) -> dict:
    """district -> {'d24','r24','t24','d20','r20','t20'} (ints or None)."""
    out = {}
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
        # the sheets don't all start in the same column
        d24, d20 = next((r.index("Harris"), r.index("Biden")) for r in rows if "Harris" in r and "Biden" in r)
        for row in rows:
            if not row or "-" not in row[0] or len(row[0]) > 6:
                continue
            st, _, n = row[0].partition("-")
            if len(st) != 2 or not (n == "AL" or n.isdigit()):
                continue
            g = row + [""] * 17
            out[row[0]] = {"d24": _num(g[d24]), "r24": _num(g[d24 + 1]), "t24": _num(g[d24 + 2]),
                           "d20": _num(g[d20]), "r20": _num(g[d20 + 1]), "t20": _num(g[d20 + 2]),
                           "incumbent": g[1], "party": g[2].strip("()")}
    return out


def aggregate_blocks(states: list[str]) -> dict:
    """district -> {'d20','r20','d24','r24'} from DRA block data + the BEF."""
    bef = SOURCES / "blocks" / f"{CD}.zip"
    want = {FIPS[s]: s for s in states}
    blk2cd: dict[str, str] = {}
    with zipfile.ZipFile(bef) as z:
        names = z.namelist()
        for fips, st in want.items():
            # one file per state (CD120_48.txt); fall back to the national file
            name = next((n for n in names if n.endswith(f"{CD.upper()}_{fips}.txt")), None) or \
                next(n for n in names if "national" in n.lower())
            with z.open(name) as f:
                t = io.TextIOWrapper(f, encoding="utf-8")
                next(t)
                for line in t:
                    p = line.rstrip("\n").split(",")
                    if len(p) > 5 and p[1] == fips:
                        blk2cd[p[0]] = f"{st}-" + ("AL" if p[5] == "00" else p[5])
    fields = ["E_20_PRES_Dem", "E_20_PRES_Rep", "E_24_PRES_Dem", "E_24_PRES_Rep"]
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for st in states:
        path = SOURCES / "blocks" / f"dra-{st}.zip"
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith(".csv"))
            with z.open(name) as f:
                r = csv.reader(io.TextIOWrapper(f, encoding="utf-8"))
                hdr = next(r)
                idx = [hdr.index(c) for c in fields]
                for row in r:
                    if not row:
                        continue
                    cd = blk2cd.get(row[0])
                    if cd is None:
                        continue
                    a = agg[cd]
                    for i, j in enumerate(idx):
                        a[i] += int(float(row[j] or 0))
    return {cd: {"d20": a[0], "r20": a[1], "d24": a[2], "r24": a[3]} for cd, a in agg.items()}


def build() -> tuple[dict, dict]:
    """(district rows, state rows) keyed 'TX-28' / 'TX'."""
    now, before = read_downballot(SHEET), read_downballot(SHEET_BEFORE)
    if len(now) != 435:
        raise SystemExit(f"downballot {LINES} sheet: {len(now)} districts, want 435")
    need_blocks = sorted({cd.split("-")[0] for cd, v in now.items() if v["d20"] is None})
    have_blocks = all((SOURCES / "blocks" / f"dra-{st}.zip").exists() for st in need_blocks) \
        and (SOURCES / "blocks" / f"{CD}.zip").exists()
    blocks = aggregate_blocks(need_blocks) if (need_blocks and have_blocks) else {}
    n24, n20 = national_margin(2024), national_margin(2020)
    rows = {}
    for cd, v in sorted(now.items()):
        m24 = two_party(v["d24"], v["r24"])
        src20 = f"downballot-{LINES}"
        d20, r20 = v["d20"], v["r20"]
        if d20 is None:
            old = before.get(cd)
            if old and (old["d24"], old["r24"]) == (v["d24"], v["r24"]) and old["d20"]:
                d20, r20, src20 = old["d20"], old["r20"], f"downballot-{BEFORE} (unchanged)"
            elif cd in blocks:
                d20, r20, src20 = blocks[cd]["d20"], blocks[cd]["r20"], "dra-blocks"
            else:
                src20 = ""
        m20 = two_party(d20, r20) if d20 is not None else None
        rel24 = m24 - n24
        if m20 is not None:
            lean = W24 * rel24 + (1 - W24) * (m20 - n20)
        else:
            lean = rel24
        rows[cd] = {"pres24_margin": round(m24, 2), "pres20_margin": "" if m20 is None else round(m20, 2),
                    "lean": round(lean, 2), "lean_basis": "2024+2020" if m20 is not None else "2024-only",
                    "pres20_source": src20,
                    "_votes": (v["d24"], v["r24"], d20, r20)}
    # states: sum their districts (districts partition each state exactly)
    st_sum = defaultdict(lambda: [0, 0, 0, 0, True])
    for cd, row in rows.items():
        d24, r24, d20, r20 = row["_votes"]
        s = st_sum[cd.split("-")[0]]
        s[0] += d24
        s[1] += r24
        if d20 is None:
            s[4] = False
        else:
            s[2] += d20
            s[3] += r20
    states = {}
    for st, (d24, r24, d20, r20, ok20) in sorted(st_sum.items()):
        m24 = two_party(d24, r24)
        m20 = two_party(d20, r20) if ok20 else None
        lean = W24 * (m24 - n24) + (1 - W24) * (m20 - n20) if m20 is not None else m24 - n24
        states[st] = {"pres24_margin": round(m24, 2),
                      "pres20_margin": "" if m20 is None else round(m20, 2),
                      "lean": round(lean, 2)}
    for row in rows.values():
        row.pop("_votes")
    return rows, states
