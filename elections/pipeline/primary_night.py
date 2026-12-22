"""Primary nights: each state's count and call, as they come in.

From civicAPI (see civic.py), which lists a presidential primary as a race of
type 'President' for each state and party, with every candidate's votes, the
share counted and the winner once its desk calls it. In 2024 it had few of
them, but in 2026 it had contested primaries in 34 of the 35 states electing
senators. check() says, the evening before, what it doesn't have.

curated/<election>/primary_results.yaml is the backup, by hand: a call or a
result entered there, with who made it, stands over the feed's. Delegates too:
nobody publishes them in a form to read, so until they're entered they are
estimated from the vote by the party's rule (model/primaries.allocate).
"""

from __future__ import annotations

import json
import re
import time
from urllib.parse import urlencode

import yaml

from elections.election import election
from elections.pipeline import civic
from elections.pipeline.primaries import key

PARTY = {"Democratic": "D", "Republican": "R"}
BY_HAND = election.dir / "primary_results.yaml"
COUNTED = 99             # % reporting at which a called contest is final
NOTABLE = 3              # % of a state's vote from which an unknown name is worth a look
JUNIOR = {"jr", "sr", "ii", "iii", "iv"}
# lines on a ballot that aren't candidates
NOBODY = re.compile(r"\b(write-?\s?ins?|un-?committed|non-?committed|uninstructed|unpledged|(no )?preference|none of|"
                    r"others?|blank|scatter(ed|ing)s?)\b", re.I)
# short for a first name, but not how it begins
SHORT = {"andy": "andrew", "bernie": "bernard", "bill": "william", "bob": "robert", "jim": "james", "katie": "katherine",
         "mike": "michael", "rick": "richard", "steve": "stephen", "ted": "edward", "tom": "thomas"}


def fetch(start: str, end: str, budget: float = civic.BUDGET) -> list[dict]:
    """civicAPI's presidential races from one day to another. Raises
    SystemExit when it doesn't answer within the budget."""
    races, until = [], time.monotonic() + budget
    while True:
        q = {"startDate": start, "endDate": end, "country": "US", "type": "President", "limit": civic.PAGE,
             "offset": len(races)}
        try:
            page = json.loads(civic._get(f"{civic.SEARCH}?{urlencode(q)}", until))
            batch, count = page["races"], int(page["count"])
        except (ValueError, KeyError, TypeError) as e:
            raise SystemExit(f"civicapi: unreadable answer for {start} to {end}: {e}")
        races += batch
        if not batch or len(races) >= count:
            return races


# ------------------------------------------------------------------- names

def parts(name: str) -> tuple[str, str, bool]:
    """(first name, surname, a Jr. or the like?)"""
    words = key(name).split()
    left = [w for w in words if w not in JUNIOR] or words or [""]
    return (left[0] if len(left) > 1 else ""), left[-1], len(left) < len(words)


def alike(a: str, b: str) -> bool:
    """Two spellings of one first name? 'Josh' and 'Joshua', 'K' and 'Kamala',
    'Andy' and 'Andrew'; not 'Mark' and 'Mary'."""
    return bool(a and b) and any(x.startswith(y) or y.startswith(x) for x in (a, SHORT.get(a, a)) for y in (b, SHORT.get(b, b)))


def match(name: str, known: dict[str, str]) -> str:
    """A ballot's name as our polls write it: 'Donald J. Trump' is Donald
    Trump and not Donald Trump Jr., 'Joshua Shapiro' is Josh. Anyone who is
    nobody in the polls stays as written; spellings this can't see through go
    under `also` in primaries.yaml. `known`: pipeline/primaries.spellings()."""
    if key(name) in known:
        return known[key(name)]
    first, last, junior = parts(name)
    fits = {}
    for n in set(known.values()):
        f, surname, jr = parts(n)
        if surname == last and alike(first, f):
            fits[n] = jr
    if len(fits) > 1:
        fits = {n: jr for n, jr in fits.items() if jr == junior}
    return next(iter(fits)) if len(fits) == 1 else name


# ----------------------------------------------------------------- results

def parse(races: list[dict], contests: dict[tuple[str, str], str],
          known: dict[str, dict[str, str]]) -> tuple[dict[tuple, dict], list[str]]:
    """The contests of a calendar (`contests`: (party, state) -> date) as the
    feed has them: {(party, state): …}, and what doesn't fit, in words."""
    out, odd = {}, []
    for r in races:
        party = next((p for name, p in PARTY.items() if name in (r.get("election_name") or "")), None)
        at, day = (party, (r.get("province") or "").upper()), str(r.get("election_date") or "")[:10]
        if at not in contests:
            continue
        if day != contests[at]:
            odd.append(f"{party} {at[1]}: the feed has it on {day}, the calendar on {contests[at]}")
            continue
        votes, won = {}, []
        for c in r.get("candidates") or []:
            name = c.get("name") or ""
            name = "Uncommitted" if NOBODY.search(name) else match(name, known[party])
            votes[name] = votes.get(name, 0) + civic._votes(c)
            if c.get("winner") is True:
                won.append(name)
        total = sum(votes.values())
        shares = {k: 100 * v / total for k, v in votes.items()} if total else {}
        if at in out and total <= sum(out[at]["votes"].values()):
            continue                                       # a race listed twice: the fuller one
        out[at] = {"votes": votes, "shares": shares, "reporting": round(float(r.get("percent_reporting") or 0), 1),
                   "winner": won[0] if len(won) == 1 else None, "source": "civicAPI", "delegates": {}}
        odd += [f"{party} {at[1]}: {n!r} has {v:.0f}% and isn't in the polls; if it's another spelling, add it to `also`"
                for n, v in shares.items() if v >= NOTABLE and n != "Uncommitted" and n not in known[party].values()]
    return out, odd


def check(races: list[dict], contests: dict[tuple[str, str], str], known: dict[str, dict[str, str]],
          running: dict[str, list[str]], day: str) -> list[str]:
    """What could go wrong with the feed on a day of voting: a contest it
    doesn't have, has on another day, or has without one of the candidates."""
    got, odd = parse(races, contests, known)
    for (party, state), date in sorted(contests.items()):
        if date != day or any(o.startswith(f"{party} {state}:") for o in odd):
            continue
        if (party, state) not in got:
            odd.append(f"{party} {state}: not in the feed")
        elif missing := [c for c in running[party] if c not in got[party, state]["votes"]]:
            odd.append(f"{party} {state}: the feed doesn't list {', '.join(missing)}")
    return odd


def entries() -> list[dict]:
    return ((yaml.safe_load(BY_HAND.read_text()) or {}).get("results") or []) if BY_HAND.exists() else []


def wrong(r: dict, delegates: dict[tuple, int], known: dict[str, dict[str, str]]) -> str | None:
    """Why an entry can't be used, if it can't. `delegates`: what each contest
    of the calendar has."""
    at, shares, won = (r.get("party"), r.get("state")), r.get("shares") or {}, r.get("delegates") or {}
    if at not in delegates:
        return "no such contest"
    if not r.get("source"):
        return "no source"
    if not (r.get("winner") or shares):
        return "neither a winner nor shares"
    if strange := ({r.get("winner")} | set(shares) | set(won)) - set(known[at[0]].values()) - {None, "Uncommitted"}:
        return f"not a name the polls use: {', '.join(sorted(map(str, strange)))}"
    if sum(shares.values()) > 100.5 or min(shares.values(), default=0) < 0:
        return f"shares add up to {sum(shares.values()):g}"
    if sum(won.values()) > delegates[at]:
        return f"it has {delegates[at]} delegates, not {sum(won.values()):g}"
    return None


def by_hand(delegates: dict[tuple, int], known: dict[str, dict[str, str]]) -> tuple[dict[tuple, dict], list[str]]:
    """The entries of primary_results.yaml, {(party, state): {winner, source,
    and shares, delegates or reporting where given}}, and what's wrong with
    the ones left out. A slip on a busy night mustn't stop the count."""
    out, bad = {}, []
    try:
        for r in entries():
            at = (r.get("party"), r.get("state"))
            why = "entered twice; the first one stands" if at in out else wrong(r, delegates, known)
            if why:
                bad.append(f"{BY_HAND.name}, {at[0]} {at[1]}: {why}")
            else:
                out[at] = r
    except (yaml.YAMLError, AttributeError, TypeError) as e:
        bad.append(f"{BY_HAND.name} can't be read: {' '.join(str(e).split())}")
    return out, bad


def status(r: dict) -> str:
    if not r.get("winner"):
        return "counting" if r.get("shares") else "waiting"
    return "final" if r.get("reporting", 0) >= COUNTED else "called"


def merge(feed: dict[tuple, dict], hand: dict[tuple, dict], contests: dict[tuple, str]) -> dict[tuple, dict]:
    """What is known of each contest that has anything to show. What a person
    entered wins, with its source; where the feed calls it for someone else,
    `disputed` names that. Shares entered without `reporting` are complete."""
    out = {}
    for at, date in contests.items():
        r, h = feed.get(at), hand.get(at)
        if not r and not h:
            continue
        r = {"votes": {}, "shares": {}, "reporting": 0.0, "winner": None, "delegates": {}, **(r or {}), "date": date}
        if h:
            if h.get("winner") and r["winner"] not in (None, h["winner"]):
                r["disputed"] = r["winner"]
            if h.get("shares"):
                r.update(votes={}, reporting=100.0)
            r.update({k: h[k] for k in ("winner", "shares", "delegates", "reporting", "source") if h.get(k) is not None})
        r["status"] = status(r)
        if r["status"] != "waiting":
            out[at] = r
    return out
