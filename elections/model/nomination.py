"""This election's two nominations: the odds from the polls and results so far
(`elections primaries`), and a primary night (`elections night`).

The national average of every candidate still in, the states' own polls and
the results on record go into the model (primaries.py), which plays both
seasons forward. curated/<election>/primaries.yaml has the calendars, who is
out and when others quit; the record is journal/primaries.py's.

A day of voting goes like this. The day before, `primaries --freeze` puts the
forecast on record and asks the feed whether it's ready: the daily job in the
morning, and anyone with newer polls until midnight Eastern. On the night,
`night` records counts and calls, plays the rest of the season with them in,
and grades the forecast.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import time
from dataclasses import dataclass, field

import yaml

from elections.election import election
from elections.journal.primaries import Book, eastern
from elections.model import pollsters as PQ
from elections.model import polls as P
from elections.model import primaries as M
from elections.model.forecast import PARAMS
from elections.paths import DATA
from elections.pipeline import fetch
from elections.pipeline import primaries as src
from elections.pipeline import primary_night as feed
from elections.pipeline.president import CONTESTS

FOLDER = DATA / "primaries"
LATEST, NIGHT = FOLDER / "latest.json", FOLDER / "night.json"
PARTY = {"D": "Democrats", "R": "Republicans"}
EARLY = 400              # days before voting that `newcomer` was measured at
VOTING = 14              # days before the first contest from which polls age faster
RECOUNT = 45             # days a state's count is followed after it votes
SOON = 7                 # days ahead of a contest that the feed should have it
AHEAD = 3                # days before a contest that the daily job freezes a forecast on: GitHub starts it up to a day late


@dataclass
class Inputs:
    """What the odds rest on, besides the record."""
    spec: dict                          # {party: {contests, out, quit, home, also}}
    polls: dict                         # {(party, place): [{pollster, end, n, shares}]}
    params: dict
    states: M.States
    quality: dict
    seed: int = election.seed
    seen: dict = field(default_factory=dict)         # averages() already worked out

    def contests(self, party: str) -> dict[str, M.Contest]:
        return {c["state"]: M.Contest(c["date"], c["state"], c["delegates"], bool(c.get("caucus")))
                for c in self.spec[party]["contests"]}

    def calendar(self) -> dict[tuple[str, str], str]:
        return {(p, c["state"]): c["date"] for p in self.spec for c in self.spec[p]["contests"]}

    def names(self, party: str) -> dict[str, str]:
        """Every spelling of a candidate -> the one the polls use."""
        return src.spellings(self.spec[party], sorted({c for (who, _), v in self.polls.items() if who == party
                                                       for p in v for c in p["shares"]}))


def params() -> dict:
    """params.yaml's, with the backtest's measurements in place of its own."""
    p = {k: v["value"] for k, v in yaml.safe_load(PARAMS.read_text())["primaries"].items()}
    path = DATA / "backtest_primaries.yaml"
    if path.exists():
        p |= yaml.safe_load(path.read_text())["fit"]
    return p


def quality_of(polls: dict) -> dict:
    ratings = PQ.load_ratings(PQ.read_rating_rows(DATA / "pollster_ratings" / "ratings.csv"))
    return {P.canonical_pollster(q["pollster"]): q["weight"]
            for q in PQ.quality_table({x["pollster"] for v in polls.values() for x in v}, ratings)}


def load() -> Inputs:
    if not src.definition():
        raise SystemExit(f"no curated/{election.id}/primaries.yaml")
    if not src.POLLS.exists():
        raise SystemExit("no primary polls — run `elections pull --only primaries`, then `elections build --only primaries`")
    polls = src.read_polls()
    with open(CONTESTS, newline="") as f:
        states = M.States([r for r in csv.DictReader(f) if "-" not in r["id"]])
    return Inputs(src.definition(), polls, params(), states, quality_of(polls))


def weighed(inp: Inputs, party: str, day: str) -> dict[str, list[tuple[dict, float]]]:
    """{'US' or a state: [(poll, what it counts for)]} on a day."""
    p = inp.params
    near = M.days_between(day, min(c["date"] for c in inp.spec[party]["contests"])) <= VOTING
    half_life = p["half_life_voting" if near else "half_life_days"]
    return {place: M.weigh(v, day, inp.quality, half_life, p["max_age_days"])
            for (who, place), v in inp.polls.items() if who == party}


def averages(inp: Inputs, party: str, day: str) -> tuple[dict, dict]:
    """The polls as they stood on a day: ({'US' or a state: {candidate still
    in: average}}, {place: how much of it is with people no longer in})"""
    if (party, day) not in inp.seen:
        spec, polls = inp.spec[party], weighed(inp, party, day)
        gone = set(spec["out"]) | {c for c, quit in (spec.get("quit") or {}).items() if str(quit) <= day}
        inp.seen[party, day] = (
            {place: {c: x for c, x in M.average(v).items() if c not in gone} for place, v in polls.items()},
            {place: x for place, v in polls.items() if (x := M.freed(v, gone))})
    return inp.seen[party, day]


def season(inp: Inputs, party: str, asof: str, book: Book) -> M.Season:
    """What is known on a day. A state whose day has come but whose result
    isn't in yet still counts as ahead."""
    contests, (average, freed), voted = inp.contests(party), averages(inp, party, asof), []
    for c, shares, delegates in book.voted(party, contests, asof):
        then = averages(inp, party, src.shift(c.date, -1))[0]            # what it was expected to do, on its eve
        voted.append(M.Voted(c, shares, then.get("US") or shares, then.get(c.state, {}), delegates))
    done = {v.contest.state for v in voted}
    return M.Season(
        party=party, day=asof, first=min(c.date for c in contests.values()), national=average.get("US", {}),
        ahead=[M.Contest(max(c.date, asof), c.state, c.delegates, c.caucus) for c in contests.values() if c.state not in done],
        voted=voted, polls={k: v for k, v in average.items() if k != "US" and len(v) > 1}, home=inp.spec[party]["home"],
        freed=freed)


def estimate(inp: Inputs, book: Book, asof: str, sims: int) -> dict:
    """Both parties' odds. `most`: of having the most delegates at the end,
    after `newcomer`, the chance it's someone the polls don't ask about yet."""
    out = {"asof": asof, "parties": {}}
    for party in inp.spec:
        s = season(inp, party, asof, book)
        if not s.national:
            continue
        got = M.play(s, inp.states, inp.params, sims=sims, seed=inp.seed)
        new = inp.params["newcomer"] * min(max(M.days_between(asof, s.first), 0) / EARLY, 1.0)
        held = {}
        for v in s.voted:
            for c, n in v.delegates.items():
                held[c] = held.get(c, 0) + n
        dates, done = {c.state: c.date for c in inp.contests(party).values()}, sorted(v.contest.state for v in s.voted)
        out["parties"][party] = {
            "first": s.first, "latest_poll": max((x["end"] for x in inp.polls[party, "US"] if x["end"] <= asof), default=None),
            "assumed_dates": sum(bool(c.get("assumed")) for c in inp.spec[party]["contests"]),
            "newcomer": round(new, 3), "no_majority": round(got["no_majority"], 4), "voted": done,
            "national": {c: round(v, 1) for c, v in s.national.items() if v >= 0.5},
            "polls": {st: {c: round(v, 1) for c, v in a.items() if v >= 0.5} for st, a in s.polls.items() if st not in done},
            "candidates": [{"name": c, "polls": round(s.national[c], 1), "delegates": round(held.get(c, 0), 1),
                            "most": round(got["most"][c] * (1 - new), 4), "majority": round(got["majority"][c] * (1 - new), 4)}
                           for c in sorted(got["candidates"], key=lambda c: (-got["most"][c], -s.national[c]))],
            # by state: the odds of winning (from 0.5%) and the share to expect (from 1%)
            "states": {st: {"date": dates[st], "win": {c: round(x, 3) for c, x in v["win"].items() if x >= 0.005},
                            "share": {c: round(x, 1) for c, x in v["share"].items() if x >= 1}}
                       for st, v in sorted(got["states"].items(), key=lambda kv: (dates[kv[0]], kv[0]))}}
    return out


# ------------------------------------------------------ `elections primaries`

def main(*, asof: str | None = None, sims: int = 20_000, freeze: bool = False, freeze_ahead: bool = False, score: bool = False) -> dict:
    book = Book(FOLDER)
    if score:
        out = book.score()
        show_scores(out)
        return out
    if (freeze or freeze_ahead) and asof:
        raise SystemExit("a forecast is frozen as of now: --freeze takes no --asof")
    inp, now = load(), fetch.now_utc()
    out = estimate(inp, book, asof or eastern(now), sims)
    freeze = freeze or freeze_ahead and any(0 < M.days_between(out["asof"], d) <= AHEAD for d in inp.calendar().values())
    show(out)
    if not asof:                                  # a look back leaves the latest alone
        FOLDER.mkdir(parents=True, exist_ok=True)
        LATEST.write_text(json.dumps({"generated": now, **out}, indent=1, ensure_ascii=False))
    if freeze:
        path = book.freeze(out, now)
        print(f"\n✓ frozen: {fetch.shown(path)} — commit it, so its date can't be doubted")
    if not asof:
        look_ahead(inp, book, out, freeze)
    return out


def look_ahead(inp: Inputs, book: Book, out: dict, frozen: bool) -> None:
    """The next day of voting: is there a forecast on record for it, and, once
    one is frozen, is the feed ready?"""
    calendar, asof = inp.calendar(), out["asof"]
    nxt = min((d for d in calendar.values() if d > asof), default=None)
    if not nxt or not (frozen or M.days_between(asof, nxt) <= SOON):
        return
    voting = ", ".join(f"{p} {st}" for (p, st), d in sorted(calendar.items()) if d == nxt)
    if not frozen:
        last = book.of_record(nxt)
        return print(f"\nNext, {day(nxt)}: {voting}. The forecast on record for it "
                     + (f"is from {day(last[0]['asof'])}" if last else "doesn't exist yet")
                     + "; `make freeze` replaces it until midnight Eastern as the day begins.")
    print(f"  on record for {day(nxt)} ({voting}), unless a later one is frozen by midnight Eastern as it begins")
    if M.days_between(asof, nxt) > SOON:
        return
    running = {p: [c["name"] for c in x["candidates"] if c["polls"] >= feed.NOTABLE] for p, x in out["parties"].items()}
    try:
        races = feed.fetch(asof, src.shift(nxt, SOON))
    except SystemExit as e:
        return print(f"  ! {e}\n    results may have to be entered by hand: {fetch.shown(feed.BY_HAND)}")
    problems = feed.check(races, calendar, {p: inp.names(p) for p in inp.spec}, running, nxt)
    print("\n".join(f"  ! {x}" for x in problems) or "  the feed has every one of them, with every candidate at "
          f"{feed.NOTABLE}% or more")


def day(d: str) -> str:
    return f"{dt.date.fromisoformat(d):%B} {int(d[8:])}, {d[:4]}"


def show(out: dict) -> None:
    print(f"{election.year} nominations, as of {day(out['asof'])}")
    early = False
    for party, x in out["parties"].items():
        left, voting = M.days_between(out["asof"], x["first"]), bool(x["voted"])
        early = early or left > 120
        when = f"first vote {day(x['first'])}, {left} days away" if left > 0 else f"{len(x['voted'])} of the states are in"
        print(f"\n{PARTY[party]}: {when}; latest poll {day(x['latest_poll'])}")
        row = lambda name, polls, held, most: print(f"  {name:28s}{polls:>9s}" + (f"{held:>11s}" if voting else "") + f"{most:>17.0%}")
        print(f"  {'':28s}{'polls now':>9s}" + (f"{'delegates':>11s}" if voting else "") + f"{'most delegates':>17s}")
        for c in x["candidates"][:7]:
            row(c["name"], f"{c['polls']:.0f}%", f"{c['delegates']:.0f}", c["most"])
        row("anyone else in the polls", "", "", sum(c["most"] for c in x["candidates"][7:]))
        if x["newcomer"] >= 0.005:
            row("someone not in them yet", "", "", x["newcomer"])
        print(f"  Nobody with a majority of delegates: {x['no_majority']:.0%}")
        nxt = min((v["date"] for v in x["states"].values() if v["date"] >= out["asof"]), default=None)
        if nxt and M.days_between(out["asof"], nxt) <= SOON:
            print(f"  Next, {day(nxt)}:")
            for st, v in x["states"].items():
                if v["date"] == nxt:
                    print(f"    {st}  " + ", ".join(f"{c} {p:.0%}" for c, p in sorted(v["win"].items(), key=lambda kv: -kv[1])[:3]))
    if early:
        print("\nThis far out, treat it as a test of the model and not as a forecast: leads this early have been")
        print("worth little, who runs isn't settled, and most dates and delegate rules are assumed.")


def show_scores(out: dict) -> None:
    if not out["contests"]:
        return print("nothing to score yet: no contest has both a result and a forecast frozen before its day")
    names = {"both": "Both parties", **PARTY}
    for k, s in out["scores"].items():
        if k == "both" and len(out["scores"]) == 2:
            continue                                                 # only one party has voted
        print(f"{names[k]}: {s['called_right']} called right (the national leader won {s['national_leader_right']}); "
              f"log loss {s['log_loss']}" + (f", shares off by {s['shares_off']}" if s["shares_off"] is not None else ""))
        if w := s.get("where_polled"):
            print(f"  where there were state polls: {w['called_right']} against the polls' {w['polls_right']}"
                  + (f"; shares off by {w['shares_off']} against {w['polls_off']}" if w["polls_off"] is not None else ""))
    if out["without_a_forecast"]:
        print(f"no forecast was frozen in time for {', '.join(out['without_a_forecast'])}")


# ---------------------------------------------------------- `elections night`

def night(*, date: str | None = None, sims: int = 4000) -> dict | None:
    """One look at the results: the feed's and the ones entered by hand, on
    record; the nominations with them in; the forecast graded. Writes
    night.json."""
    inp, book, now = load(), Book(FOLDER), fetch.now_utc()
    today, calendar, old = date or eastern(now), inp.calendar(), book.results()
    come = {at: d for at, d in calendar.items() if d <= today}
    if not come:
        first = min(calendar.values())
        return print(f"nobody has voted yet: {', '.join(f'{p} {st}' for (p, st), d in calendar.items() if d == first)} "
                     f"on {day(first)}")
    due = [d for at, d in come.items() if M.days_between(d, today) <= RECOUNT and (old.get(at) or {}).get("status") != "final"]
    got, trouble, known = {}, [], {p: inp.names(p) for p in inp.spec}
    if due:
        try:
            got, trouble = feed.parse(feed.fetch(min(due), today), calendar, known)
        except SystemExit as e:              # its last word stands, and by hand still works
            trouble = [str(e)]
    hand, bad = feed.by_hand({(p, c.state): c.delegates for p in inp.spec for c in inp.contests(p).values()}, known)
    trouble += bad
    out = report(inp, book, feed.merge(got, hand, come), today, now, sims)
    out["trouble"] = trouble
    NIGHT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    show_night(out)
    return out


def report(inp: Inputs, book: Book, seen: dict, today: str, now: str, sims: int) -> dict:
    """Record what was seen, and say what it means."""
    events = book.record(seen, now)
    results = book.results()
    date = max((r["date"] for r in results.values() if r["date"] <= today), default=None)
    before = date and book.of_record(date)
    odds = estimate(inp, book, today, sims)
    out = {"generated": now, "date": date, "forecast": before and before[1], "events": events, "contests": [], "nomination": {}}
    for (party, state), r in sorted(results.items()):
        if r["date"] == date:
            said = ((before[0]["parties"].get(party) or {}).get("states", {}) if before else {}).get(state)
            out["contests"].append({"party": party, "state": state, **{k: r[k] for k in ("status", "reporting", "winner", "shares", "source")},
                                    "disputed": (seen.get((party, state)) or {}).get("disputed"),
                                    "forecast": said and {"win": said["win"], "share": said["share"]}})
    for party, x in odds["parties"].items():
        was = {c["name"]: c["most"] for c in (before[0]["parties"].get(party) or {}).get("candidates", [])} if before else {}
        out["nomination"][party] = [{"name": c["name"], "delegates": c["delegates"], "before": was.get(c["name"]), "now": c["most"]}
                                    for c in x["candidates"][:12]]
    if any(r["winner"] for r in results.values()):
        book.score()
    return out


def show_night(out: dict) -> None:
    for t in out["trouble"]:
        print(f"  ! {t}")
    if not out["date"]:
        return print("no results yet")
    print(f"{day(out['date'])}, as of {out['generated']}" + ("" if out["forecast"] else " (no forecast was frozen before it)"))
    for c in out["contests"]:
        top = ", ".join(f"{k} {v:.0f}%" for k, v in sorted(c["shares"].items(), key=lambda kv: -kv[1])[:3])
        call = f"{c['winner']} wins" if c["winner"] else "not called"
        had = c["forecast"] and c["winner"] and f"; had {c['forecast']['win'].get(c['winner'], 0):.0%}"
        print(f"  {c['party']} {c['state']}  {c['reporting']:3.0f}% in  {call} ({c['source']}{had or ''})  {top}"
              + (f"  DISPUTED: the feed says {c['disputed']}" if c["disputed"] else ""))
    for party, v in out["nomination"].items():
        moved = [f"{c['name']} {'' if c['before'] is None else format(c['before'], '.0%') + ' → '}{c['now']:.0%}" for c in v[:4]]
        print(f"  {PARTY[party]}, most delegates: " + ", ".join(moved))


def watch(minutes: float, **kw) -> None:
    """The night, looked at every few minutes, until it's stopped. One look
    going wrong doesn't end it."""
    try:
        while True:
            try:
                if night(**kw) is None:
                    return
            except Exception as e:
                print(f"  ! this look failed ({type(e).__name__}: {e}); the next is in {minutes:g} minutes")
            time.sleep(60 * minutes)
    except KeyboardInterrupt:
        print()
