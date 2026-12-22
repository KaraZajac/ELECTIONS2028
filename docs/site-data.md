# Site data: `data/2028/site/*.json`

The website (elections.karazajac.io, built from `site/`) reads these files and
`docs/method.md`, nothing else. `elections export` writes them from the committed
odds, polls and calendar, and `make verify` fails when they don't match those. A job
on GitHub commits a new set once a day (`make refresh`). It's due at 10:17 UTC, but
GitHub starts it hours late, at no fixed time, so a set up to two days old is normal.

There is no forecast yet, so this is the early set (`elections/pipeline/site_early.py`).
Once there is one, `elections/pipeline/site_export.py` writes the folder, with the
midterms' files (`summary.json`, `races.json`, `polls.json` and so on); these stay.

**In every file**

- `generated` (UTC) is when the odds were run, `asof` the day they are as of.
- Chances are 0 to 1. Shares of the vote and of polls are 0 to 100.
- Candidates are written as the polls write them, the same way everywhere.
- States are two letters, with `DC`; `US` is the nation.

## meta.json

```jsonc
{
  "name": "2028 U.S. elections", "model": "elections2028-0.1",
  "phase": "early",                      // no forecast yet
  "election_day": "2028-11-07",
  "polls": {"n": 323, "pollsters": 45, "latest": "2026-12-14"},
  "events": [{                           // by date; from curated/2028/events.yaml
    "date": "2027-06-01", "end": "2027-06-30",       // `end` only if it isn't one day
    "approx": "June 2027",               // print this instead: the day isn't set
    "kind": "party",                     // vote, party, office or law
    "what": "The first of 12 planned Democratic debates"}],
  "license": {…}, "repo": "https://…", "site": "https://…",
  "attribution": ["…"]                   // the credits the site must show
}
```

## primaries.json

```jsonc
{
  "status": "test",                      // say so wherever the odds are shown
  "parties": {"D": {
    "first": "2028-01-22", "first_assumed": false,
    "delegates": 3825, "needed": 1913,   // the 50 states and D.C.; the territories are left out
    "n_polls": 27,                       // national polls in today's average
    "latest_poll": "2026-12-14",
    "assumed_dates": 33,                 // contests whose date isn't set
    "newcomer": 0.139,                   // most delegates for someone the polls don't ask about yet
    "no_majority": 0.039,                // nobody gets `needed`
    "candidates": [{                     // likeliest first; with `newcomer`, `most` adds up to 1
      "name": "Kamala Harris", "polls": 18.5, "most": 0.312, "majority": 0.302, "home": "CA"}],
    "out": [{"name": "…", "why": "running for the Senate", "polls": 11.8}],   // polls: null if not asked lately
    "declared": [{"name": "…", "date": "2027-03-01"}],     // who in the polls has declared, first to last; often empty
    "checked": "2026-12-21",             // the day `out` and `declared` were last checked, by hand
    "contests": [{                       // by date
      "state": "NH", "date": "2028-02-08", "assumed": false, "caucus": false, "delegates": 23,
      "win": {"Kamala Harris": 0.324},   // from 0.005
      "share": {"Kamala Harris": 22.5},  // expected, from 1
      "polls": {"Pete Buttigieg": 24.0}, // the state's own average, or null
      "n_polls": 2}],
    "trend": {                           // the national average, weekly, ending on `asof`
      "dates": ["2024-11-25", "…"],
      "avg": {"Kamala Harris": [40.0, null, 18.5]}}    // null: hardly asked about then
  }, "R": {…}},
  "tests": [{                            // seven past open races: the eventual nominee's chance
    "race": "2008D", "year": 2008, "party": "D", "nominee": "Obama",
    "d90": 0.15, "eve": 0.14,            // 90 days, and the day, before the first contest
    "before_super": 0.43, "after_super": 0.56}],
  "state_test": {                        // their states, called the day before
    "n": 299, "right": 0.806, "national_leader_right": 0.612,
    "favorites": [{"said": "90%-100%", "n": 116, "happened": 0.957}]}
}
```

`win`, `share` and `polls` are sorted, highest first. `trend` includes people who are
out now, if they were ever at 3% or more. A contest's `win` leaves `newcomer` out of
account: those are the odds among the people in the polls.

## primary_polls.json

```jsonc
{"polls": [{                             // newest first
  "party": "D", "place": "US", "pollster": "Echelon Insights",
  "start": "2026-12-10", "end": "2026-12-14",
  "n": 514,                              // null: not given
  "population": "LV",                    // LV likely voters, RV registered, A adults
  "url": "https://…",                    // the pollster's own page; null for one poll
  "shares": [["Kamala Harris", 21.0], ["Gavin Newsom", 16.0]]}]}
```

Every poll we have, not only the ones still in the average.

## map.json

```jsonc
{
  "what": "…",
  "margins": [-8, -7, …, 7, 8],          // the national popular vote, D minus R, in points
  "d_wins_at_national_margin": {"0": {
    "D": 0.266, "tie": 0.011,            // the chance of 270, and of 269-269
    "votes": [231, 256, 283]}},          // electoral votes: 10%, 50%, 90%
  "d_lead_needed": {"p10": -1.4, "p50": 1.3, "p90": 4.0},    // the national lead a Democrat needs
  "tipping": {"PA": 0.17},               // how often each decides it, from 0.01
  "contests": [{                         // 56: the states, D.C., and five districts
    "id": "NE-02", "state": "NE", "votes": 1,
    "lean": 5.1,                         // against the nation, D minus R, in points
    "p": [0.323, 0.382, …, 0.982]}]      // the chance it goes Democratic, one per `margins`
}
```

`ME` and `NE` are the statewide votes, two each; `ME-01`, `ME-02`, `NE-01`, `NE-02`
and `NE-03` are their districts. The map isn't a forecast: each margin is an "if".
