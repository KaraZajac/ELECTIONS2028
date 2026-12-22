"""The primaries on the record: a forecast frozen before each day of voting,
what happened, and how the forecast did.

data/<election>/primaries/
  snapshots/<UTC time>.json   the forecasts, as frozen (`elections primaries --freeze`)
  results.csv                 each state's vote and call (`elections night`)
  scorecard.yaml              the grades (`elections primaries --score`)

The forecast of record for a contest is the last one frozen before midnight
Eastern as its day begins: before anyone votes, New Hampshire's midnight
towns included. A later one can't count, and commits date them all.

Graded, once a contest is called: the chance given to the winner (log loss,
Brier), whether the favorite won, and, when the count is in, how far off the
shares were. Beside it, on the same contests: the leader in the state's own
polls and in the national ones, as they stood in that same forecast.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
from pathlib import Path

import numpy as np
import yaml

from elections.election import EASTERN, UTC
from elections.model import primaries as M

COLS = ["party", "date", "state", "status", "reporting", "winner", "candidate", "votes", "share", "delegates",
        "source", "updated"]
ENOUGH = 25              # % reporting for a called state to inform the model
SHARES_IN = 95           # ... and to grade the shares


def deadline(date: str) -> str:
    """Midnight Eastern as a day begins, in UTC ('…Z')."""
    d = dt.date.fromisoformat(date)
    return dt.datetime(d.year, d.month, d.day, tzinfo=EASTERN).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def eastern(now: str) -> str:
    """The date in the East at a UTC time."""
    return dt.datetime.fromisoformat(now.replace("Z", "+00:00")).astimezone(EASTERN).date().isoformat()


class Book:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.snapshots, self.results_path = folder / "snapshots", folder / "results.csv"
        self.scorecard = folder / "scorecard.yaml"

    # ------------------------------------------------------------ results

    def results(self) -> dict[tuple[str, str], dict]:
        """{(party, state): {date, status, reporting, winner, votes, shares, delegates, source, updated}}"""
        out: dict[tuple, dict] = {}
        if self.results_path.exists():
            with open(self.results_path, newline="") as f:
                for r in csv.DictReader(f):
                    x = out.setdefault((r["party"], r["state"]), {
                        "date": r["date"], "status": r["status"], "reporting": float(r["reporting"]),
                        "winner": r["winner"] or None, "source": r["source"], "updated": r["updated"],
                        "votes": {}, "shares": {}, "delegates": {}})
                    if r["candidate"]:
                        x["votes"][r["candidate"]] = int(r["votes"] or 0)
                        x["shares"][r["candidate"]] = float(r["share"] or 0)
                        if r["delegates"]:
                            x["delegates"][r["candidate"]] = float(r["delegates"])
        return out

    def record(self, got: dict[tuple, dict], now: str) -> list[dict]:
        """Add what came in to results.csv, keeping whatever this run doesn't
        have. Returns what changed: new calls, changed calls, retractions."""
        known, events = self.results(), []
        for at, r in got.items():
            was = known.get(at, {})
            if r["winner"] != was.get("winner"):
                kind = "call" if not was.get("winner") else "changed" if r["winner"] else "retracted"
                events.append({"t": now, "party": at[0], "state": at[1], "type": kind, "winner": r["winner"] or was["winner"],
                               "source": r["source"], "reporting": r["reporting"]})
            same = all(was.get(k) == r[k] for k in ("status", "reporting", "winner", "votes"))
            known[at] = {**r, "updated": was["updated"] if same and was else now}
        rows = []
        for (party, state), r in sorted(known.items(), key=lambda kv: (kv[1]["date"], kv[0])):
            base = {**r, "party": party, "state": state, "winner": r["winner"] or ""}
            for c in sorted(r["shares"], key=lambda c: -r["shares"][c]) or [""]:
                rows.append({**base, "candidate": c, "votes": r["votes"].get(c, ""),
                             "share": round(r["shares"][c], 2) if c else "", "delegates": r["delegates"].get(c, "")})
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.results_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return events

    # ---------------------------------------------------------- forecasts

    def freeze(self, estimate: dict, now: str) -> Path:
        self.snapshots.mkdir(parents=True, exist_ok=True)
        path = self.snapshots / f"{now.replace(':', '')}.json"
        path.write_text(json.dumps({"generated": now, **estimate}, separators=(",", ":"), ensure_ascii=False))
        return path

    def of_record(self, date: str) -> tuple[dict, str] | None:
        """The last forecast frozen before a voting day began, and its file."""
        cut = deadline(date).replace(":", "")
        before = sorted(p for p in self.snapshots.glob("*.json") if p.stem < cut)
        return (json.loads(before[-1].read_text()), before[-1].name) if before else None

    def voted(self, party: str, contests: dict[str, M.Contest], day: str) -> list[tuple[M.Contest, dict, dict]]:
        """What a party's contests have said by a day: (contest, shares,
        delegates) of those called with enough of the vote counted."""
        out = []
        for (who, state), r in self.results().items():
            if who != party or state not in contests or not r["winner"] or r["reporting"] < ENOUGH or r["date"] > day:
                continue
            shares = {k: v for k, v in r["shares"].items() if k != "Uncommitted"}
            out.append((contests[state], shares, r["delegates"] or estimated(shares, party, contests[state])))
        return out

    # -------------------------------------------------------------- score

    def score(self) -> dict:
        rows, missing = [], []
        for (party, state), r in self.results().items():
            if not r["winner"]:
                continue
            found = self.of_record(r["date"])
            x = found and found[0]["parties"].get(party)
            if not x or state not in x["states"]:
                missing.append(f"{party}:{state}")
                continue
            rows.append(grade(party, state, r, x, found[1]))
        out = {"rule": "the last forecast frozen before midnight Eastern as the voting day began",
               "contests": len(rows), "without_a_forecast": sorted(missing),
               "scores": {k: summary([x for x in rows if k in ("both", x["party"])]) for k in ("both", "D", "R")
                          if any(k in ("both", x["party"]) for x in rows)},
               "races": rows}
        self.folder.mkdir(parents=True, exist_ok=True)
        self.scorecard.write_text(yaml.safe_dump(out, sort_keys=False, allow_unicode=True))
        return out


def estimated(shares: dict[str, float], party: str, c: M.Contest) -> dict[str, float]:
    """A state's delegates by the party's rule, until the count is official."""
    who = list(shares)
    v = np.array([[shares[k] for k in who]]) / max(sum(shares.values()), 1e-9)
    won = c.delegates * M.allocate(v, party, M.late(c.date))[0]
    return {k: round(float(x), 1) for k, x in zip(who, won) if x >= 0.05}


def off(said: dict[str, float], was: dict[str, float]) -> float | None:
    """Root-mean-square miss on the shares, over the candidates in both."""
    both = [k for k in said if k in was]
    if len(both) < 2:
        return None
    a, b = (np.array([x[k] for k in both]) / sum(x[k] for k in both) * 100 for x in (said, was))
    return round(float(np.sqrt(np.mean((a - b) ** 2))), 1)


def grade(party: str, state: str, r: dict, x: dict, snapshot: str) -> dict:
    """One contest against its forecast of record."""
    s, winner = x["states"][state], r["winner"]
    odds = s["win"]
    leader = lambda shares: max(shares, key=shares.get) if shares else None
    favorite, polls = leader(odds), x.get("polls", {}).get(state) or {}
    # odds below 0.5% aren't kept in a forecast: such a winner had at most that
    p = max(odds.get(winner, 0.0), 0.002)
    counted = r["reporting"] >= SHARES_IN
    return {"party": party, "date": r["date"], "state": state, "winner": winner, "favorite": favorite,
            "favorite_p": round(odds[favorite], 3), "p_winner": round(odds.get(winner, 0.0), 3), "right": favorite == winner,
            "log_loss": round(-math.log(p), 3),
            "brier": round(sum((v - (k == winner)) ** 2 for k, v in odds.items()) + (0 if winner in odds else 1), 3),
            "off": off(s["share"], r["shares"]) if counted else None,
            "polls_leader": leader(polls), "polls_off": off(polls, r["shares"]) if counted and polls else None,
            "national_leader": leader(x["national"]), "snapshot": snapshot}


def summary(rows: list[dict]) -> dict:
    """The forecasts' grades, and on the contests with state polls, both ways."""
    mean = lambda k, v: round(float(np.mean([x[k] for x in v if x[k] is not None])), 3) if any(x[k] is not None for x in v) else None
    called = lambda v, k: f"{sum(x[k] == x['winner'] for x in v)}/{len(v)}"
    polled = [x for x in rows if x["polls_leader"]]
    out = {"contests": len(rows), "called_right": called(rows, "favorite"), "national_leader_right": called(rows, "national_leader"),
           "log_loss": mean("log_loss", rows), "brier": mean("brier", rows), "shares_off": mean("off", rows)}
    if polled:
        out["where_polled"] = {"contests": len(polled), "called_right": called(polled, "favorite"),
                               "polls_right": called(polled, "polls_leader"), "shares_off": mean("off", polled),
                               "polls_off": mean("polls_off", polled)}
    return out
