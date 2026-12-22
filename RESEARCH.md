# ELECTIONS2028: research notes

*December 21, 2026. Election Day is Tuesday, November 7, 2028, 687 days away.
These notes cover what carries over from MIDTERMS2026, what has to be new, and
what could change before 2028. The groundwork is done: the 2026 code runs here
with the year taken out of it ([README](README.md)). The chat has a prototype.*

## In short

- **Most of MIDTERMS2026 carries over.** The big new pieces are a presidential
  model with an electoral map, a primary model, and the chat.
- **Track early, forecast late.** Until about September, the leader in a close
  state's polls has gone on to win only about seven times in ten. Publish a
  tracker from 2027, the primary forecast from October 2027, and the general
  election forecast after both conventions.
- **Both nominations look wide open.** A national leader at 40% or more a month
  before voting has usually won. Today's leaders are at 19% and 31%.
- **The rules aren't settled.** A compact that would hand the presidency to the
  popular-vote winner is 48 electoral votes short, with five newly Democratic
  states able to close the gap. Several states may also redraw House maps.
- **The results feed is the biggest election-night risk.** civicAPI struggled
  on Nov 3 and has almost no presidential track record.
- **The chat has a working prototype.** It runs through the website, with no
  accounts.
- **November 2, 2027 is the dress rehearsal** for live results and chat.

## What's on the ballot

| | 2026 | 2028 | Going in |
|---|---:|---:|---|
| President | – | 56 contests | 50 states, DC, and the 5 districts of Maine and Nebraska; 270 of 538 to win |
| House | 435 | 435 | D 260, R 175 |
| Senate | 35 | 35 | 34 regular seats plus a Tennessee special (Marsha Blackburn's seat). D defend 16, R 19 |
| Governors | 36 | 11 | D: DE, NC, WA. R: IN, MO, MT, NH, ND, UT, VT, WV |

- **Senate math.** 40 seats on the Democratic side and 25 Republican seats
  aren't up. Democrats need 11 of the 35 races, or 10 with the vice
  presidency. Republicans need 26, or 25 with it. So the tie-break has to come
  from the same simulation as the presidency; in 2026 it was a constant.
- **2027 can still change this.** Minnesota votes in November 2027 on the rest
  of Amy Klobuchar's term. That seat isn't up in 2028, but its holder counts.
- **A 269–269 tie** goes to the House, one vote per state delegation. The model
  already simulates every House seat, so it can answer that too.

## What carries over

| Piece | State for 2028 |
|---|---|
| Poll parser | Works today, unchanged, on Wikipedia's 2028 pages: 99 general-election and 385 primary poll entries |
| House, Senate, governor models | Carry over. Refit with 2026 as a third midterm |
| Simulator | Needs the presidency as a fourth body, with electoral votes instead of seats |
| Site | Same design. New: president and primary pages, electoral map, chat panel |
| Live results, county maps | The code carries over; the data source is the question (below). County outlines are missing for IN, MO, ND, UT and WA, which had no statewide race in 2026 |
| Snapshots, sealed forecast, scorecard | As they are |

**The first job is done: the year is out of the code.** One file per election,
`curated/2028/election.yaml`, now holds the date, the ballot, the electoral
votes and the voting rules, and the code reads it from there. With the 2026 file
it still makes the forecast sealed on November 3, digit for digit, and a test
keeps it that way (`make reproduce`). The website isn't copied yet.

**What 2026 taught us** (final scorecard, 487 races):

- The model beat the three big raters: Brier score 0.045 against Sabato's
  0.049, Cook's 0.055 and Inside Elections' 0.060 (lower is better).
- Adding expert ratings made it slightly worse: 0.0451 with them, 0.0433
  without. Test their weight before reusing it.
- Democrats beat the polls by 3.8 points on average in the 64 polled Senate and
  governor races. Refusing to guess the direction of the polling error was right.
- Pages move and files vanish mid-season. Keep the rule that a failed download
  falls back to the last good copy.

## What changed since November

- **VoteHub moved its API.** The address MIDTERMS2026 uses now returns an error.
  The new one, `polling.votehub.com/polls`, has the same polls under the same
  ids, 500 at a time, still free under CC BY 4.0. The code here uses it. It has
  330 presidential primary polls and no 2028 general-election matchups yet.
- **VoteHub now grades pollsters**, under the same licence. It covers only 40,
  so it can't fully replace Silver Bulletin's 540, which went behind a login on
  Nov 1.
- **Wikipedia turns away unidentified clients.** It refused my anonymous
  requests after about 20. MIDTERMS2026 named itself and had no trouble. This
  project needs a contact address in `.env` first (`ELECTIONS_CONTACT`), such as
  its repository's.
- **Snapshots are heavy.** 2026 made 81 MB of them in two days. For a long
  campaign: one a day, compressed, until the last weekend.

## The presidential model

I measured FiveThirtyEight's polling averages against official results
([script](research/polling_error.py)). Positive means the Democrat did better
than the polls.

| Final averages | National miss | Average state miss | Typical miss, close states |
|---|---:|---:|---:|
| 2000 | +4.5 | +1.2 | 2.8 |
| 2004 | −0.8 | −0.2 | 2.6 |
| 2008 | 0.0 | +0.7 | 2.8 |
| 2012 | +3.6 | +1.9 | 3.1 |
| 2016 | −2.2 | −3.9 | 4.0 |
| 2020 | −4.3 | −5.4 | 4.9 |
| 2024 (27 states) | −2.8 | −2.5 | 2.2 |

How early polls did, in states decided by under 10 points, 2000–2024:

| Days out | On the 2028 calendar | Typical miss | Leader won |
|---:|---|---:|---:|
| 250 | March 2 | 7.3 | 64% |
| 150 | June 10 | 6.0 | 68% |
| 90 | August 9 | 5.7 | 73% |
| 60 | September 8 | 5.1 | 69% |
| 30 | October 8 | 4.0 | 80% |
| 7 | October 31 | 3.6 | 82% |
| 1 | November 6 | 3.3 | 86% |

What that means for the design:

1. **Launch after the conventions**, in late August or September 2028. Before
   that, show polls and say plainly how little they predict.
2. **Shared national error of 3 to 3.5 points, no direction assumed.** It is
   about 3 since 2000, and it has flipped sign repeatedly. 2026's 3.5 holds up.
3. **Link states by similarity, not just region.** Census regions explained
   about 1 point of the state misses, against about 4 left over. FiveThirtyEight
   and The Economist link states by demographics and past votes instead.
4. **Keep economic inputs small.** There are only about 20 postwar elections to
   learn from. FRED's terms rule it out, but BEA and BLS publish the same series
   in the public domain.
5. **Make the electoral rules data, not code**, since they may change (next
   section). Maine and Alaska use ranked-choice voting for president.

Everything a backtest needs is free to use: MEDSL's 1976–2024 results by state
(CC0), FiveThirtyEight's polls and averages (CC BY, via the Internet Archive),
and The Economist's 2020 model code (MIT).

## The primaries

Both parties have open races. Primaries need a model of their own: many
candidates, one state after another for months, decided by delegates.

**What the past says** ([script](research/primary_polls.py), from
FiveThirtyEight's data):

- Primary polls miss by twice as much. In the last three weeks they were off by
  8 to 9 points on the margin, against 4 in general elections.
- The size of the lead matters more than having one:

| National polls, 16 open races since 1980 | Leader became the nominee |
|---|---:|
| 75 days before the first contest | 10 of 16 |
| 30 days before | 10 of 16 |
| – with the leader at 40% or more | 8 of 9 |
| – with the leader below 40% | 2 of 7 |
| 40 days after the first contest | 14 of 15 |

**Where it stands**, averaging each pollster's latest poll since the midterms
(VoteHub):

- Democrats: Harris 19, Newsom 12, Ocasio-Cortez 12, Ossoff 11, Buttigieg 10.
  Ocasio-Cortez is running for the Senate instead, so her share will move.
- Republicans: Vance 31, Rubio 28, DeSantis 11, Trump Jr. 10.

**The rules**, from each party's rulebook:

- Democrats: every state splits its delegates in proportion among candidates
  with at least 15%, statewide and in each district.
- Republicans: proportional before March 15, with a cutoff of up to 20%. After
  that each state chooses, winner-take-all included. States must file their
  rules by October 1, 2027. The party gave later states more flexibility in
  September 2026, and the published rulebook may not show that yet.

**The model:**

1. Play the calendar in order, thousands of times. Each contest gets a result,
   hands out delegates by its own rule, shifts the contests after it, and can
   end a campaign.
2. Answer two questions: who wins each state, and who gets a majority of
   delegates, including the chance that nobody does.
3. Fit the error on past primaries. Expect about twice the general election's.
4. For states without polls, use national polls, region, demographics and home
   states.
5. Freeze it before every primary day and score it after, as in November 2026.

**Still to find:** a clean, open set of past primary results by state.
FiveThirtyEight's file has only the top two candidates of each polled contest.
Wikipedia's results tables are the fallback.

## Rules that could change before 2028

**The National Popular Vote compact.** States holding 222 electoral votes have
agreed to give them to the national popular-vote winner, once states with 270
have joined. Virginia joined in April 2026. Arizona, Michigan, Nevada,
Pennsylvania and Wisconsin hold 61 more, and Democrats won full control of all
five in November. It counts for 2028 only if it reaches 270 by July 20, 2028,
and lawsuits are likely. The model should compute the winner both ways and use
whichever rule is in force.

**House maps:**

| State | Status, December 2026 |
|---|---|
| Maryland | Voters approved an amendment; the legislature hasn't drawn a map |
| New York | Needs a 2027 referendum |
| Wisconsin | Governor-elect Crowley says he would sign a new map |
| Mississippi | Republicans plan to redraw |
| South Carolina, Indiana, Virginia | Possible |
| Colorado, Georgia, Missouri | Attempts failed; current maps stay |

**Smaller ones.** Nebraska's attempts to go winner-take-all have failed so far,
and none reached the November ballot, but it could try again. Alaska voters
kept ranked-choice voting in November.

## Election night: where results come from

civicAPI is free and covered every 2026 race, but:

- its searches failed repeatedly on Nov 3–4, including a 15-minute full outage,
  and its race calls ran behind the networks;
- its archive holds the 2024 presidential race for only eight states and DC,
  and the 2024 primaries for only nine places, so its presidential coverage is
  unproven. The first real look is the primaries, from January 2028.

The plan:

1. Ask civicAPI early whether it will cover all 56 presidential contests,
   including Maine's and Nebraska's districts.
2. Line up a second source before November 2028.
3. Let a few trusted friends enter calls they see on TV, with the network's
   name, shown as such. On Nov 3 the feed's own desk was the bottleneck, and
   the people in the chat will be watching anyway.
4. Run it all from the server. GitHub's chain of runs stopped for four hours on
   Nov 4.

## Chat

Decided December 21: it runs through the website, anyone who can open the site
can talk, and rIRCd stays off.

**There is a working prototype** in [`chat/`](chat/). To try it, run this and
open the address it prints in a normal window and a private one, to be two
people:

    python3 chat/server.py

- `server.py` is one small server, about 300 lines, with nothing to install.
- `panel.html` is the panel, in the midterms site's colours, light and dark.
- `test_chat.py` has 10 tests.

**What it does.** Pick a name and talk. Race calls appear as cards that open the
race. You can delete your own messages. Anyone who joins late or loses the
connection gets what they missed.

**Tested** in two real Chromium windows, through a server restart, with HTML
pasted in to try to break it. With 60 people and 40 messages, every copy
arrived, typically in about 30 ms, using about 30 MB of memory.

**Quiet safeguards**, because the site is public and bots may find it: a speed
limit (six messages at once, then one every two seconds), a private link that
lets you delete anything, and an off switch, since stopping the chat leaves the
rest of the site alone.

**To put it live:**

1. Turn the panel into a component beside the results. On a phone it's a tab.
2. Run the server on astrophage the way `midterms-live` runs: its own user, able
   to write only to its own folder.
3. Have Caddy pass `/chat/` to it, on the site and the onion, with the visitor's
   address from `CF-Connecting-IP` in `X-Forwarded-For`. Without that, everyone
   shares one speed limit. The onion needs a fixed value, because a visitor there
   could fake the header.
4. Post race calls from `live.json`, which already lists each one with its
   winner, time and new odds.
5. Check on the server that Cloudflare passes messages on as they are sent. The
   chat already sends a keep-alive every 20 seconds, because Cloudflare is
   reported to drop connections that stay quiet for about 100.

## Calendar

| Date | Event |
|---|---|
| January 2027 | Klobuchar and Blackburn become governors; their Senate replacements take over |
| 2027 sessions | States act on the popular-vote compact and House maps |
| June 2027 | First of 12 planned Democratic debates |
| October 1, 2027 | Republican states' delegate rules due; the primary forecast starts |
| **November 2, 2027** | **Kentucky and Mississippi governors, Minnesota Senate special: the dress rehearsal** |
| January 22, 2028 | First Democratic primary, South Carolina, then NV, NH, NM, MI and VA by February 29. New Hampshire and Iowa may try to go earlier |
| Date not set | First Republican contest, Iowa, then NH, NV, SC |
| March 7, 2028 | Super Tuesday. Democratic states vote by June 13 |
| July 20, 2028 | Last day for the popular-vote compact to count |
| August 7–10, 2028 | Democratic convention, Philadelphia. The Republican one is in Houston, date not set |
| **November 7, 2028** | **Election Day** |
| December 19, 2028 | Electors vote |
| January 6 and 20, 2029 | Congress counts the votes; inauguration |

No major candidate had declared as of December 20, 2026.

## Plan

1. **The foundation: done** on December 21, 2026. The code is copied, the year is
   out of it, VoteHub is fixed, and it still makes the 2026 forecast exactly.
2. **By mid-2027: the president.** Backtest 2000–2024, then the electoral-vote
   simulator. Put up a tracker: polls, candidates, maps and the compact.
3. **By October 2027: the primary model**, backtested on the open races since
   1980, then published.
4. **November 2, 2027: rehearsal.** Live results and chat with friends, on real
   races with nothing at stake.
5. **January–June 2028: primary nights.** Forecast, results and chat, and a
   first look at civicAPI's presidential coverage.
6. **After the conventions: the general election forecast.** Freeze it the
   weekend before, as in 2026.
7. **November 7, 2028.**

## Decisions

Decided on December 21, 2026:

- **Chat:** through the website, open to anyone on it, no accounts, no rIRCd.
- **Primaries:** forecast them, as well as the general election.

Still open: the address. `elections.karazajac.io` fits the pattern, and the
wildcard DNS and certificate already cover it, so it's the default.

## Sources

Facts here were checked on December 21, 2026. Wikipedia pages change daily, so
recheck before relying on them.

- Ballot: Wikipedia on the 2028 [Senate](https://en.wikipedia.org/wiki/2028_United_States_Senate_elections),
  [House](https://en.wikipedia.org/wiki/2028_United_States_House_of_Representatives_elections),
  [governors](https://en.wikipedia.org/wiki/2028_United_States_gubernatorial_elections) and
  [presidential](https://en.wikipedia.org/wiki/2028_United_States_presidential_election) elections;
  [Minnesota's Senate seat](https://www.cbsnews.com/minnesota/news/gov-elect-amy-klobuchar-to-appoint-rep-kelly-morrison-to-senate/)
  and [its special election](https://mprnews.org/story/2026/11/23/minnesota-will-have-a-2027-us-senate-election-to-fill-amy-klobuchar-seat);
  [Tennessee's](https://www.axios.com/local/nashville/2026/09/07/sen-marsha-blackburn-governor-tennessee-senate-appoint);
  [2027 governors](https://en.wikipedia.org/wiki/2027_United_States_gubernatorial_elections)
- Calendar: [Democratic primaries](https://en.wikipedia.org/wiki/2028_Democratic_Party_presidential_primaries),
  [Republican primaries](https://en.wikipedia.org/wiki/2028_Republican_Party_presidential_primaries),
  [DNC delegate rules](https://democrats.org/wp-content/uploads/2026/11/Adopted-2028-Delegate-Selection-Rules.pdf),
  [Republican Party rules](https://prod-static.gop.com/media/Rules_Of_The_Republican_Party.pdf),
  [DNC on Philadelphia](https://democrats.org/dnc-announces-philadelphia-to-host-2028-democratic-national-convention/),
  [who has declared](https://2028tracker.com/)
- Rules: [the compact](https://en.wikipedia.org/wiki/National_Popular_Vote_Interstate_Compact) and
  [its state-by-state status](https://www.nationalpopularvote.com/state-status);
  [redistricting before 2028](https://rollcall.com/2026/11/09/redistricting-house-congress-maps-2028-elections/);
  [Alaska's vote](https://alaskapublic.org/news/politics/elections/2026-11-03/early-results-show-alaskans-rejecting-ranked-choice-voting-repeal);
  [Nebraska's 2026 ballot](https://en.wikipedia.org/wiki/2026_United_States_ballot_measures)
- Data: [VoteHub API](https://votehub.com/polls/api/), [civicAPI](https://civicapi.org/),
  [MEDSL results](https://doi.org/10.7910/DVN/42MVDX),
  [FiveThirtyEight data](https://github.com/fivethirtyeight/data),
  [The Economist's 2020 model](https://github.com/TheEconomist/us-potus-model)
- 2026 figures: `~/Projects/MIDTERMS2026` (scorecard, live results, changelog)
