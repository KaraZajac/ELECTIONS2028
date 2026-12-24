# Site data: `data/2028/site/*.json`

The website (elections.karazajac.io, built from `site/`) reads these files and
`docs/method.md`, nothing else. `elections export` writes them from the committed
odds, polls, calendar and seats, and `make verify` fails when they don't match those. A job
on GitHub commits a new set once a day (`make refresh`). It's due at 10:17 UTC, but
GitHub starts it hours late, at no fixed time, so a set up to two days old is normal.

There is no forecast yet, so this is the early set (`elections/pipeline/site_early.py`).
Once there is one, `elections/pipeline/site_export.py` writes the folder, with the
midterms' files (`summary.json`, `races.json`, `polls.json` and so on); these stay.

The site is also in nine other languages, made from the finished English pages. A
sentence whose words change, here or in `docs/method.md`, shows in English there until
it's translated again. Numbers, dates and names can change freely. So reword in one
go, not bit by bit.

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
    "lean": 5.12,                        // against the nation, D minus R, in points
    "p": [0.323, 0.382, …, 0.982]}]      // the chance it goes Democratic, one per `margins`
}
```

`ME` and `NE` are the statewide votes, two each; `ME-01`, `ME-02`, `NE-01`, `NE-02`
and `NE-03` are their districts. The map isn't a forecast: each margin is an "if".

## seats.json

Every seat in Congress and every governor's office that is up in November 2028.

```jsonc
{
  "chambers": {"senate": {               // and house, governor
    "seats": 100, "majority": 51,
    "up": 35,                            // specials included
    "held": {"D": 16, "R": 19},          // the seats that are up, by who holds them
    "empty": 0,                          // and those nobody does; with `held` it makes `up`
    "not_up": {"D": 38, "I": 2, "R": 25},          // I: independents, who sit with the Democrats
    "checked": "2026-12-23",             // the day Wikipedia was last read
    "article": "https://en.wikipedia.org/wiki/…"}},
  "maps": [{                             // states on another House map than last time
    "state": "GA", "what": "Georgia goes back to its 2021 map, …"}],
  "seats": [{                            // the House by district, then senators and governors by state
    "id": "house:AL-05", "chamber": "house", "state": "AL",
    "label": "AL-05",                    // for a state: "Ohio", "Tennessee (special)"
    "party": "R",                        // who holds it: D, R or IND; null if nobody does, or one of each
    "holders": [{"name": "Dale Strong", "party": "R", "first_elected": 2022}],
    "running": null,                     // true, false, or null: they haven't said, or nobody holds it
    "leaving": "retiring to run for Senate",       // why not, if `running` is false
    "changed": "2027-01-08",             // the day we saw it change hands, or them say so; null: never did
    "note": "special election in 2027",  // or null
    "lean": -29.02,                      // against the nation, D minus R, in points; a state's is the same as on the map
    "new_lines": false,                  // true: not the district it was last time
    "last": {"year": 2026, "margin": -6.38, "d": "Andrew Sneed", "r": "Dale Strong"}}]
}
```

- **Who holds a seat** is as of January 2027, when the new Congress and governors take
  office. Usually that's one person. It can be nobody (an empty seat, a district with new
  lines, a senator still to be appointed: then `party` may be there without a name), or
  two, when new lines put two members in one district.
- **`last`** is the last general election for the seat, or a senator's or governor's own
  last race: the margin is D minus R, in points, of the votes for those two. Without a
  margin it's `{"year": 2026, "why": "no Republican was on the ballot"}`. It is null in a
  district with new lines. An independent in the Democrat's place has `(IND)` after the name.
- **`lean`** is where the last two presidential elections put the state or district
  against the nation, the newer one counting three times as much. It isn't a forecast.
- **A change on Wikipedia counts once it has stood for a day,** so news arrives here a day
  or two late. If an article can't be read, its chamber stays as it was, and `checked` says
  since when.
