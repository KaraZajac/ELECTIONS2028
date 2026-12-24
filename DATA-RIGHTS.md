# Data rights and attribution

*Carried over from MIDTERMS2026. Each election's data has its own folder, so
`data/races/` below means `data/2026/races/`, and later `data/2028/races/`.
Terms were checked for 2026; check them again before publishing anything for 2028.*

This repository is original code plus **derived research tables** built from
third-party election data. Rights are layered: the code is [BSD-3-Clause](LICENSE);
the derived data in `data/` is **CC BY-SA 4.0** — share-alike because it
incorporates Wikipedia content and Dave's Redistricting App data, both
licensed CC BY-SA 4.0 — and inherits the attribution requirements below.
Raw sources live only in the gitignored `sources/` directory (regenerable
with `midterms pull`) and are not redistributed here.

| layer | contents | provenance | terms (verified 2026-10-31) |
|---|---|---|---|
| Race pages | `data/races/` (nominees, incumbents), `data/polls/` (poll ledger, apart from the VoteHub rows below), `data/ratings.csv`, `data/averages.csv` | English Wikipedia: the 35 Senate, 36 governor and 51 House race pages, the generic-ballot polling template and the House overview — every page pinned by revision id in `data/meta.yaml` | **CC BY-SA 4.0**. Attribution: "Wikipedia contributors", with page titles and revision ids (`data/meta.yaml`) |
| District presidential results, 2026 lines | `lean` in `data/races/house.csv` and `data/lean/districts.csv` | The Downballot, *2024 and 2020 presidential results by congressional district* (2026 lines and 2024 lines), https://www.the-downballot.com/p/data | "We welcome (almost) any use of our data as long as you cite us and include a link… we ask that you please refrain from reproducing entire spreadsheets." Only the derived lean index is committed — not the per-year district results, which stay in `sources/` |
| 2020 results on redrawn lines | the 2020 component of `lean` for the 173 districts in AL, CA, FL, LA, NC, OH, TN, TX, UT | Dave's Redistricting App block-level election data (`dra2020/block_data`, v07): 2020 presidential votes from the Voting and Election Science Team (VEST); 2024 from the Redistricting Data Hub — aggregated to 2026 districts with the Census Bureau's 120th-Congress block equivalency files | DRA block data **CC BY-SA 4.0**, "you agree not to sell any of this data"; VEST **CC BY 4.0** (doi:10.7910/DVN/K7760H); Redistricting Data Hub: noncommercial, nonpartisan use, and **"This data was generated using data from the Redistricting Data Hub."** Only district aggregates are committed; block files are never redistributed. Census files are public domain |
| Campaign finance | `data/finance.csv` | Federal Election Commission bulk files (`webl26`; `weball18`/`weball22` for the backtest) | **Public domain** (U.S. government). Per the openFEC terms, the FEC is identified as the data source |
| Historical results | backtest inputs (not committed) and `data/backtest.yaml` (derived) | FEC *Federal Elections 2018*, *2020* and *2022*; The Downballot's 2018-lines and 2022-lines presidential sheets | FEC: public domain. The Downballot: as above |
| Historical race pages | `data/backtest_statewide.yaml` (derived: each race's polling average, result and rating, with page title and revision id) | English Wikipedia: every 2014–2024 Senate and governor race page plus the 2025 New Jersey and Virginia governorships (353 pages) | **CC BY-SA 4.0**; revision ids recorded per race |
| Historical generic-ballot polls | `sources/history/` only; derived averages in `data/backtest_statewide.yaml` | FiveThirtyEight's generic-ballot poll archive (2018–2024) as of the March 2025 shutdown, via the Internet Archive | **CC BY 4.0** (fivethirtyeight/data notice); credited to FiveThirtyEight / ABC News |
| Pollster quality | `data/pollster_quality.csv` (derived weights); `data/pollster_ratings/ratings.csv` (the ratings those weights come from: pollster, grade, plus-minus, ban — pinned because Silver Bulletin's file now needs a login) | Silver Bulletin pollster ratings, January 2026; FiveThirtyEight pollster ratings (final, 2024) for pollsters SB doesn't rate | Silver Bulletin: "You are welcome to use this data free of charge for any purpose, but please attribute it to Silver Bulletin." FiveThirtyEight: **CC BY 4.0** |
| VoteHub polls | rows of `data/polls/races.csv` whose `source` is `votehub:<id>` (polls Wikipedia's tables lack) | VoteHub public polls API (`polling.votehub.com/polls`; until late 2026 `api.votehub.com/polls`) | **CC BY 4.0**. Attribution: "Poll data from VoteHub (votehub.com)", with each poll's own source URL in the `url` column |
| Election-night results | `data/site/live.json` (each race's count, share reported and call, with the forecast conditioned on the calls) | civicAPI (`civicapi.org/api/v2/race/search`): counts from secretaries of state; race calls by civicAPI's decision desk | Free for personal, non-commercial and commercial use, including publishing live results; **attribution required**: "Results and race calls: civicAPI (civicapi.org)" |
| Seat holders | `data/holders/holders.csv` (the party holding each seat now: the baseline for seats changing hands) | Clerk of the U.S. House of Representatives, member list (`clerk.house.gov/xml/lists/MemberData.xml`, published October 1, 2026); Senate and governor incumbents from the Wikipedia pages above | Clerk: **public domain** (U.S. government); Wikipedia: CC BY-SA 4.0 |
| Poll closing times | `curated/poll_closing.yaml` | 270toWin, "Poll Closing Times" (`270towin.com/poll-closing-times`) | Facts (closing hours set by state law), entered by hand with the source cited; nothing copied beyond the times |
| Presidential results | `data/2028/history/results.csv`; `lean` and `share` in `data/2028/races/president.csv` | MIT Election Data and Science Lab, *U.S. President 1976–2024*, Harvard Dataverse, doi:10.7910/DVN/42MVDX | **CC0** |
| Past presidential polls | `data/2028/history/averages.csv` (this project's averages, not the polls), `data/2028/backtest_president.yaml` | FiveThirtyEight's poll files for 2016, 2020 and 2024, the last two via the Internet Archive; for 2008 and 2012, polls collected by HuffPost Pollster, as published with The Economist's 2020 model | FiveThirtyEight: **CC BY 4.0**. The Economist's licence (MIT, data CC BY 4.0) excludes third-party data, and HuffPost's own terms weren't checked: those polls stay in `sources/`, and only averages computed from them are kept |
| The seats up in 2028 | `data/2028/races/house.csv`, `senate.csv`, `governor.csv`: who holds each, whether they're running, lean, and last time's result | English Wikipedia's three articles on the 2028 House, Senate and governor elections, pinned by revision in the `source` column, read daily (`read.yaml`); last time's results from the past races below. Two runoffs, in `last` in `curated/2028/election.yaml`, from Wikipedia's article on Louisiana's 2026 House elections | **CC BY-SA 4.0** |
| Lean, 2028 lines | `data/2028/lean/`, and `lean` in `data/2028/races/house.csv` | As for 2026 (above), from The Downballot's sheets on the 2026 and 2024 lines and Dave's Redistricting App's votes by block. Georgia, which goes back to its 2021 map, from the latter alone, added up with the Census Bureau's 118th-Congress block equivalency file | As above; sources with dates and checksums in `data/2028/lean/sources.yaml` |
| Past House races | `data/2028/history/house.csv`: each contested district's margin, lean, incumbent, money and average rating, 2016–2026 | Results: FEC *Federal Elections 2016* to *2022*; 2024's shares from Wikipedia's article on that year's House elections, with the FEC's list of the candidates; 2026's from MIDTERMS2026's scorecard (Wikipedia), two of them from Wikipedia's article on the 2026 House elections (`last` in `curated/2028/election.yaml`). Lean: The Downballot, presidential results by district on the 2018, 2022 and 2024 lines. Money: FEC `weball16`–`weball26`. Ratings: Wikipedia's tables for 2016–2024 | FEC: **public domain**. Wikipedia: **CC BY-SA 4.0**. The Downballot: as above; only the derived lean is kept |
| Past Senate and governor races | `data/2028/history/statewide.csv`; their polls in `race_polls.csv` | English Wikipedia: every race page of 2014–2025 (353), pinned by revision in the `source` column; 2026 from `data/2026/` | **CC BY-SA 4.0**; VoteHub's 2026 polls **CC BY 4.0** |
| Past generic-ballot polls | the `generic:` rows of `data/2028/history/race_polls.csv`; two numbers in `elections/model/backtest_congress.py` | FiveThirtyEight's archive, 2018–2024, via the Internet Archive; for 2014 and 2016, RealClearPolitics' last averages | FiveThirtyEight: **CC BY 4.0**. The two averages are facts, entered by hand with the source cited |
| Primary polls | `data/2028/polls/primaries.csv` | VoteHub public polls API (`polling.votehub.com/polls`) | **CC BY 4.0**, credited as above, with each poll's own URL |
| Past primaries | `data/2028/history/primary_results.csv`; `primary_averages.csv` | Results: seven pages of English Wikipedia, "Results of the … Party presidential primaries" (2008–2024), pinned by revision in `elections/pipeline/primaries.py`. Averages: FiveThirtyEight's, 1980–2024, the last two cycles via the Internet Archive | Wikipedia: **CC BY-SA 4.0**. FiveThirtyEight: **CC BY 4.0** |
| Primary-night results | `data/2028/primaries/results.csv`, `night.json` (from January 2028) | civicAPI, as for election night; anything entered by hand in `curated/2028/primary_results.yaml` names whose call it is | **Attribution required**, as above |
| Primary calendar | `curated/2028/primaries.yaml` | Dates: Wikipedia's 2028 pages. Democratic delegates: Appendix B of the Call for the 2028 Democratic National Convention | Facts, entered by hand with the source cited |
| The website's data | `data/2028/site/*.json` | The rows above, by `elections export`; the credits it must show are in `meta.json` | As above |
| Voter traits | `white`, `college`, `urban`, `black` in `data/2028/races/president.csv` | U.S. Census Bureau: American Community Survey 2020–2024 (tables B03002, B15003) and 2020 Census (P2). This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau | **Public domain** (U.S. government); the sentence is required by the API's terms |
| Original contributions | the pipeline, model and journal code; adjustments, averages, forecasts, the backtest and scorecard | this project | code BSD-3-Clause; data outputs CC BY-SA 4.0 (attribution chains to the sources above) |

## Deliberately not used

| source | why |
|---|---|
| Cook Political Report (direct) | Terms forbid automated access and republication. Cook's ratings enter only as compiled, with attribution, on Wikipedia's pages |
| RealClearPolling | Bot-blocked; terms bar access other than by browser and redistribution. Two of its old averages are quoted, as above; nothing is downloaded |
| FiftyPlusOne, Decision Desk HQ | Paid / bot-blocked APIs whose terms forbid redistribution. Their *published averages* appear only as compiled on Wikipedia, as challengers |
| Silver Bulletin poll files | No license is stated for the poll CSVs (the ratings are explicitly free to use) |
| Kalshi, Polymarket, PredictIt | Developer/ToS terms bar storing or redistributing market data; markets may be compared locally, never committed |
| FRED | Terms prohibit use "in connection with the development or training of any software program or system"; no macroeconomic fundamentals are used |
| Cook PVI | Cook's own scores are proprietary; lean is computed here from presidential results |

## Required citations

- The Downballot, presidential results by congressional district
  (https://www.the-downballot.com/p/data).
- Dave's Redistricting App, block-level election data
  (https://github.com/dra2020/block_data); Voting and Election Science Team,
  *2020 Precinct-Level Election Results*, Harvard Dataverse,
  doi:10.7910/DVN/K7760H; and: *This data was generated using data from the
  Redistricting Data Hub.*
- Wikipedia contributors, the 2026 election pages listed in
  `data/meta.yaml` (CC BY-SA 4.0).
- Federal Election Commission (data source: openFEC / FEC bulk data).
- Silver Bulletin, pollster ratings (January 2026); FiveThirtyEight,
  pollster ratings (CC BY 4.0).
- civicAPI (civicapi.org), election-night results and race calls.
- Clerk of the U.S. House of Representatives, member data; 270toWin,
  poll closing times.
