# ELECTIONS2028: research notes

*December 21, 2026. Election Day is Tuesday, November 7, 2028, 687 days away.
These notes cover what carries over from MIDTERMS2026, what has to be new, and
what could change before 2028. The groundwork is done, the presidential and primary
models are built and tested, and the website is live with the chat in it, at
[elections.karazajac.io](https://elections.karazajac.io) ([README](README.md)).*

## In short

- **Most of MIDTERMS2026 carries over.** The big new pieces are the presidential
  model, the primary model and the chat, which now exist.
- **The map leans slightly Republican.** Judged by the last two elections, a
  Democrat needs to win the popular vote by about 1.3 points for even odds.
  Pennsylvania is the likeliest tipping point (`make map`).
- **Track early, forecast late.** Until about September, the leader in a close
  state's polls has gone on to win only about seven times in ten. So for now the
  website tracks polls; the primary forecast starts in October 2027, and the
  general election forecast after both conventions.
- **Both nominations look wide open.** A national leader at 40% or more a month
  before voting has usually won. Today's leaders are at 19% and 31%.
- **The rules aren't settled.** A compact that would hand the presidency to the
  popular-vote winner is 48 electoral votes short, with five newly Democratic
  states able to close the gap. Georgia is going back to an older House map, and
  several states may redraw theirs.
- **The results feed is the biggest election-night risk.** civicAPI struggled
  on Nov 3 and has almost no presidential track record.
- **The chat is live** on the website, with no accounts.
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
  presidency. Republicans need 26, or 25 with it. So the tie-break comes from
  the same simulation as the presidency; in 2026 it was a constant.
- **2027 can still change this.** Minnesota votes in November 2027 on the rest
  of Amy Klobuchar's term. That seat isn't up in 2028, but its holder counts.
- **A 269–269 tie** goes to the House, one vote per state delegation. The model
  simulates every House seat, so it answers that too.

## What carries over

| Piece | State for 2028 |
|---|---|
| Poll parser | Works today, unchanged, on Wikipedia's 2028 pages: 99 general-election and 385 primary poll entries |
| House, Senate, governor models | Carried over and [refitted](#congress-and-governors) on every election since 2014, 2026 included |
| Simulator | Has the presidency now. The browser's copy and the live view don't yet |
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
  without. Tested on six elections instead of one, they are worth keeping, but
  [not as they were used](#congress-and-governors).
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

So: **launch after the conventions**, in late August or September 2028. Before
that, show polls and say plainly how little they predict.

### The model, built in December 2026

[`president.py`](elections/model/president.py) estimates all 56 contests at once
instead of one at a time. It starts each state from its last two elections, moves
it by the polls, and lets three findings shape the errors
([script](research/president_models.py)):

- **A national lead is worth about 0.7 of what it looks like,** even on the eve.
  Since 1988, five of the six final leads over 4 points shrank in the count, for
  either party, and one held. So the model treats modest margins as normal and
  shrinks big leads.
- **States with similar voters miss together.** How white, how college-educated
  and how urban a state is explains shared misses far better than its region.
  Tested on elections left out of the fit, that held on the eve, 30 days out and
  60 days out.
- **Senate polls miss with the state's presidential polls,** by about 0.6 points
  per point (40 close races, correlation 0.74). Governors' polls don't (only 14
  races, so that's weaker evidence).

**The test.** Each election was forecast from the polls of the day by a model
fitted on the other four (`elections backtest --only president`):

| Democrat's chance | 2008 | 2012 | 2016 | 2020 | 2024 |
|---|---:|---:|---:|---:|---:|
| 60 days out | 72% | 67% | 78% | 79% | 46% |
| 30 days out | 81% | 89% | 84% | 88% | 48% |
| On the eve | 96% | 73% | 81% | 90% | 36% |
| Won? | yes | yes | **no** | yes | no |

- It would have missed 2016, at 81%, along with nearly everyone.
- On the eve, the electoral vote landed inside the 80% range in 4 of 5
  elections, and in 3 of 5 a month or more out. Five elections can't say much more.
- States it gave 90% or better went that way 98% of the time.
- **It beats 2026's recipe,** but mostly because it doesn't take big leads at face
  value. Give 2026's recipe that one change and it picks states as well, or
  slightly better. What linking similar states adds is getting the close ones
  right *together*, which matters for the electoral vote, ties and election night.

**What it can answer:** the winner, the electoral votes, the tipping point, the
popular vote and the chance that they split, a 269–269 tie (settled by the House
elected in the same simulation, one vote per state), and who holds the White
House, House and Senate together. A 50–50 Senate goes with the presidency.

**The map before any polls** (`make map`): with a tied popular vote, a Democrat
wins 27% of the time; at +2 it's 63%, at +4 it's 90%. Given only the national
margin, that method put the electoral vote inside its 80% range in 6 of the 7
elections since 2000.

**Left out on purpose, for now:**

- *Expert ratings.* They haven't been tested for president.
- *The economy.* There are only about 20 postwar elections to learn from. FRED's
  terms rule it out, but BEA and BLS publish the same series in the public domain.
- *Ranked choice.* Maine and Alaska rank choices for president. It matters only if
  a third candidate does well there.

## Congress and governors

[`backtest_congress.py`](elections/model/backtest_congress.py) fits the House, Senate
and governor models on 2,675 past races: every contested House seat since 2016 and
every Senate and governor race since 2014, with 2026's final results. 2026's own model
had learned the House from two midterms, and took most of its Senate and governor
numbers from the literature. What the races say ([script](research/congress_races.py)):

- **Ratings are worth having, as a ranking.** 2026 alone said to drop them. But in
  every year since 2018, Cook, Inside Elections and Sabato told close House races apart
  better than lean, incumbents and money do. Their overall level is another matter: in
  2026 it was 8.6 points too low for Democrats in those races. So the forecast now takes
  that level out and leaves the national mood to the polls. (2026 also stretched House
  ratings by a number measured on statewide races, which made it worse.)
- **Surprises come back.** If a member did 10 points better than the district's lean,
  the member's incumbency and money and that year's mood explain, expect about 5 of
  them again: between 0.38 and 0.57 of the surprise in each of four pairs of elections.
  For governors it's about three quarters, for senators, six years on, about a quarter.
  A newcomer inherits about a quarter from the last candidate.
- **Raters know that already.** With ratings in hand, last time's result makes margins
  better but doesn't help to call House winners. Before there are ratings, it does.
- **Incumbents:** worth 2.6 points in the House, 4.6 in the Senate (2026 assumed 2.5) and
  6 for governor (2026 assumed 4).
- **Two assumptions held up.** The House shares 0.76 of a year's polling miss (assumed:
  0.7) and about half of its district's swing for president (0.57 in 2016, 0.43 in 2024;
  assumed: 0.5).
- **Whole years miss by 4.2 points,** not the 3.5 that 2026 used, which came from
  midterms only. The polls were furthest off in 2020.

*Corrected on December 23, 2026.* Reading the tables line by line turned up 17 incumbents
in New York, Connecticut and Nebraska who weren't marked as such, five races missing, four
without their polls, five without ratings, and one 2026 margin that was 3 points off
because of a typo on Wikipedia. With those put right, a senator is worth 4.6 points instead
of 4, and nothing else here moved by much.

**The test.** Each election was forecast from three days before it, by the forecast's own
code with everything fitted on the others (`elections backtest --only congress`):

| | House | Senate | Governors |
|---|---:|---:|---:|
| Typical miss in a race, 2026's recipe | 8.5 | 5.3 | 7.4 |
| Typical miss in a race, now | 4.9 | 4.6 | 6.6 |
| Chances (log loss, lower is better), 2026's recipe | 0.106 | 0.145 | 0.170 |
| Chances, now | 0.098 | 0.144 | 0.167 |

- The miss leaves out what a whole year was off by. 2026's recipe has an edge here,
  because some of its numbers were fitted on these very years. On 2026 itself, which
  neither fit had seen, the House went from 0.183 to 0.122 and governors from 0.151 to
  0.141, while the Senate got worse, from 0.226 to 0.250.
- Democrats' seats landed inside the 80% range 17 times out of 19. The two misses were
  the House in 2020 and the Senate in 2026.
- **What still goes wrong is whole years.** When polls miss everywhere at once, as in
  2020 and 2026, nothing learned about single races helps. That's why the ranges are wide.
- Other sensible settings score the same to within the noise, so there is nothing left
  to tune here.

**Tried and left out:** moving House races with the swing that presidential polls show in
their state (the typical state's miss went from 2.1 points to 2.0); an error that polls,
ratings and fundamentals all share (no difference); and the extra point 2026 gave members
seeking their first re-election (they did a point *worse* than others).

## The seats

Who holds all 481, whether they're running again, where the seat leans and how it went
last time is in [`data/2028/races/`](data/2028/races), from Wikipedia's articles and the past
races above. The daily job updates it (`make seats` does so by hand). Anyone can edit
those articles, so a change counts once it has stood for a day: of the last 1,389 edits to
them and to 2026's article on the House, 74 were undone, three in four of them within the
hour and the last after 15 ([script](research/undone_edits.py)). As of December 23, 2026:

- **Hardly anyone has said.** In the House, two members are running, and three are leaving:
  Ocasio-Cortez and Burchett, both for the Senate, and Joe Wilson. In the Senate ten are
  running and Schumer isn't. For governor three are, Utah's Cox isn't, and Montana's
  Gianforte can't. Until they say otherwise, members count as running, because more than
  four in five do.
- **Democrats have the seats to lose.** They hold 260 in the House, 42 of them in districts
  that lean Republican by more than 5 points. Republicans hold none that lean Democratic.
  Democrats won 23 of theirs by less than 5 points in 2026, Republicans 42.
- **The closest last time:** in the Senate Nevada (0.8), Georgia and Wisconsin (both 1.0),
  Florida (2.9) and North Carolina (3.3). For governor only New Hampshire (4.3) was under 5.
- **Three lists agree on who holds the House:** Wikipedia's, The Downballot's and 2026's
  results, in all 435 seats. Minnesota's 3rd is about to be empty: Kelly Morrison goes to
  the Senate, and a special election follows in 2027.

**What if?** With only that to go by, no polls and no ratings, this is what the models make
of it ([script](research/even_year.py)). Each line is an "if", not a forecast:

| The nation votes | House Democrats, of 435 | Chance of a majority | Senate Democrats, of 100 |
|---|---:|---:|---:|
| Democratic by 6 | 240 (229–252) | 99% | 57 (55–58) |
| Democratic by 3 | 227 (216–238) | 86% | 56 (54–57) |
| Democratic by 1 | 218 (207–229) | 53% | 55 (53–56) |
| Even | 214 (202–225) | 32% | 54 (52–56) |
| Republican by 3 | 200 (188–211) | 2% | 53 (51–55) |

So Democrats would need to win the nation by about a point for even odds of keeping the
House. The Senate is harder to lose: only 16 of their 56 seats are up, 11 of them in
states that lean their way.

**Georgia votes on other House lines than in 2026.** The 2023 law with today's map says that
elections go by the 2021 map whenever that "may lawfully be implemented". In August 2026
the 11th Circuit threw out the ruling against it, and in December it dismissed the last
appeals. So unless a court or the legislature steps in, 2028 is on the 2021 map, as Loyola
Law School's tracker says too. Nine of Georgia's 14 districts are then different ones. Two
trade places: the 6th goes from leaning Democratic by 50 points to Republican by 16, and
the 7th from Republican by 22 to Democratic by 24. Their leans are added up from votes by
census block, which gives The Downballot's own figures to within 0.2 points where it has
them. They have no "last time", and who will run where isn't clear yet.

When another state redraws, its new lines go in `election.yaml` the same way.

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

**The rules**, from each party's rulebook:

- Democrats: every state splits its delegates in proportion among candidates
  with at least 15%, statewide and in each district.
- Republicans: proportional before March 15, with a cutoff of up to 20%. After
  that each state chooses, winner-take-all included. State parties must file their
  rules by October 1, 2027. The party gave later states more flexibility in
  September 2026, and the published rulebook may not show that yet.

### The model, built in December 2026

[`primaries.py`](elections/model/primaries.py) plays the rest of a season forward,
contest by contest, thousands of times. Each vote hands out delegates by the
party's rules, moves the national race and may end a campaign. Everything it needs
to know about primaries was measured on past ones (`elections backtest --only
primaries`):

- **Support drifts like a random walk:** a candidate's share typically moves by
  about 13% of itself in two weeks, whether that's one month before voting or six.
  It moves twice as fast in the first six weeks of voting, then settles.
- **Early surprises carry.** On the first two days of voting, a candidate who beats
  expectations keeps about 40% of the surprise in national polls a week later.
  After that it's about 12%, plus a little for winning.
- **States with similar voters move together** here too: how Black, how
  college-educated and how urban, plus the region. So each result teaches the model
  about states still to vote.
- **A home state is worth about double.**
- **A state's own polls keep their value for two months,** then fade. After six
  months they say no more than having none.
- **Trailing candidates quit** at about one in ten per day of voting, almost
  whatever their standing.
- **Nobody knows where a quitter's voters will go.** For every 10% of the vote set
  free, the others' shares have moved by about 7% of themselves. So the odds widen
  when someone quits, most of all in states where that person was strong.
- **Delegates follow simple curves.** The Democrats' 15% rule, applied to the
  statewide vote, lands within 4 points of the real split. Republican states before
  March 15 have split about by the square of the vote; after it, close to
  winner-take-all.

**Test 1: who wins each state?** Seven open races since 2008, each by a model that
never saw how its states differed ([script](research/primary_models.py)):

| The day before, knowing | Called right, of 299 |
|---|---:|
| National polls only | 63% |
| … and the results so far | 72% |
| … and the state's own polls | 73% |
| Everything | 81% |

The odds are honest: favorites given 90% or more won 96% of the time, and those
given 50–70% won 66%.

**Test 2: who wins the nomination?** The eventual nominee's chance:

| | 2008 D | 2008 R | 2012 R | 2016 D | 2016 R | 2020 D | 2024 R |
|---|---:|---:|---:|---:|---:|---:|---:|
| | Obama | McCain | Romney | Clinton | Trump | Biden | Trump |
| 90 days before voting | 15% | 15% | 55% | 81% | 57% | 52% | 92% |
| Eve of the first contest | 14% | 13% | 50% | 71% | 90% | 57% | 96% |
| Eve of Super Tuesday | 43% | 86% | 81% | 85% | 96% | 12% | 100% |
| After Super Tuesday | 56% | 94% | 78% | 80% | 94% | 32% | 100% |

- **Before voting starts, all this machinery adds nothing** to watching national
  polls drift. It pays off once states vote: after Super Tuesday its error is a
  third smaller.
- **Its worst miss is Biden in 2020:** 12% on the eve of Super Tuesday. Three rivals
  had quit in the three days before, two of them to back Biden, and the polls didn't
  show it yet. Read any favorite's odds in a crowded field with that in mind.

**What a lead means this early.** Thirteen months before voting, the national leader
became the nominee in 4 of the 7 open races since 2008, and the runner-up in 2. In
2016 the eventual nominee wasn't in a single poll
([script](research/primary_early.py)). So the model keeps 14% for someone nobody
polls yet, shrinking to nothing as voting starts.

**Where it stands** (`make primaries`, polls through December 14, 2026). An early
test of the model, not yet a forecast:

| Democrats | Polls | Most delegates | Republicans | Polls | Most delegates |
|---|---:|---:|---|---:|---:|
| Harris | 18% | 31% | Vance | 32% | 41% |
| Buttigieg | 11% | 16% | Rubio | 28% | 33% |
| Newsom | 12% | 15% | DeSantis | 11% | 8% |
| Ossoff | 10% | 14% | Anyone else in the polls | | 4% |
| Anyone else in the polls | | 10% | Someone not in them yet | | 14% |
| Someone not in them yet | | 14% | | | |

People who say they aren't running are left out: Ocasio-Cortez, Whitmer, Trump Jr.,
Haley and Bannon.

**The 2028 calendar** is [`primaries.yaml`](curated/2028/primaries.yaml). 18
Democratic contests have dates. The other 33, and all 51 Republican ones, are past
dates moved forward (2024's, or 2016's where a state had no 2024 contest to go by)
and marked `assumed`. Democratic delegates are official, from the convention call.
Republican delegates and rules are 2024's until the state parties file theirs, by
October 1, 2027.

**Before publishing it, by October 2027:** the real Republican dates and rules.

### Primary nights, built in December 2026

1. **The day before,** the daily job on GitHub puts a forecast on record. If there
   are newer polls by the evening, `make freeze` does it again: the one that counts
   is the last one frozen before midnight Eastern as the day of voting begins. It
   also asks the results feed whether it has every contest, on the right day, with
   every serious candidate.
2. **On the night,** `make night` looks at the feed every three minutes. It records
   counts and calls, plays the rest of the season with them in, and shows both
   parties' odds before and now.
3. **As states are called,** it grades the forecast on record against the leader in
   national polls and in the state's own (`elections primaries --score`).

If the feed is down, late or wrong, results go into
[`primary_results.yaml`](curated/2028/primary_results.yaml) by hand, with who called
them, and stand over the feed's. Delegates are estimated from the vote until
someone enters the official split.

**Can the feed do it?** Probably. civicAPI had contested primaries in 34 of the 35
states electing senators in 2026 and 32 of the 36 electing governors, and called
nearly all of them. For president in 2024 it had few, but the eight Republican
results it has match Wikipedia's to within 0.2 points.

**Two dress rehearsals** ([script](research/rehearse_primaries.py)) ran the 2020
Democratic and 2024 Republican seasons through the same code, from the polls of the
time: a freeze before each day of voting, its results after.

| The evening before | 2020 Democrats | 2024 Republicans |
|---|---:|---:|
| States called right | 22 of 28 | 21 of 23 |
| The leader in national polls won | 15 of 28 | 21 of 23 |
| With state polls: called right by the model | 22 of 28 | 17 of 18 |
| – by the leader in those polls | 23 of 28 | 17 of 18 |
| – shares off by, the model | 5.0 points | 6.0 points |
| – shares off by, the polls | 5.2 points | 5.6 points |

- **Where a state has its own polls, the model is as good as they are, no better.**
  What it adds is odds, the states without polls, and the race for delegates.
- **It can still be too sure when a race turns within days.** On Super Tuesday 2020 it
  gave Biden 5% or less in Massachusetts, Maine and Minnesota, and Biden won all
  three. Its favorites at 90% or more won 33 of 37.

They also changed the model:

- Voters set free by people who have quit now count as uncertain (above). Before,
  that was so only for people who quit inside the simulation.
- Polls age faster once voting is on: they lose half their weight in 3 days
  instead of 21. In 2020 that beat a week on every measure; in 2024 it hardly
  mattered.
- The parser had read Washington, D.C. as Washington state. All seven races have
  D.C. now, and so does the 2028 Republican calendar.
- *Tried and dropped:* letting the national average miss by the same amount in all
  of a day's states. It fits the past much better, but predicts a race it hasn't
  seen no better.

## Rules that could change before 2028

**The National Popular Vote compact.** States holding 222 electoral votes have
agreed to give them to the national popular-vote winner, once states with 270
have joined. Virginia joined in April 2026. Arizona, Michigan, Nevada,
Pennsylvania and Wisconsin hold 61 more, and Democrats won full control of all
five in November. It counts for 2028 only if it reaches 270 by July 20, 2028,
and lawsuits are likely. The model reports the popular-vote winner alongside the
electoral-vote winner, so it can use whichever rule is in force.

**House maps:**

| State | Status, December 2026 |
|---|---|
| Georgia | Back to its 2021 map, unless a court or the legislature steps in ([above](#the-seats)) |
| Maryland | Voters approved an amendment; the legislature hasn't drawn a map |
| New York | Needs a 2027 referendum |
| Wisconsin | Governor-elect Crowley says he would sign a new map, and the state's Supreme Court has heard two suits against today's |
| Mississippi | Republicans plan to redraw. In December they redrew the state legislature's districts |
| Alabama | Uses the legislature's 2023 map; the case against it goes on |
| Utah | Uses a map a judge picked, "at least for" 2026 |
| South Carolina, Indiana, Virginia | Possible |
| Colorado, Missouri | Attempts failed; current maps stay |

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

**It's live**, beside the front page of [the website](https://elections.karazajac.io)
and on [a page of its own](https://elections.karazajac.io/chat/), and it is always open.
How it runs is in [docs/deploy.md](docs/deploy.md). To try it on your own computer, run
this and open the address it prints in a normal window and a private one, to be two
people:

    python3 chat/server.py

- [`chat/server.py`](chat/) is one small server with nothing to install, and `site/`
  has the panel. `chat/panel.html` is only for trying the server.
- **What it does.** Pick a name and talk. You can delete your own messages. Anyone who
  joins late or loses the connection gets what they missed. Race calls can appear as
  cards that open the race or the state.
- **Quiet safeguards**, because the site is public and bots may find it: a speed limit
  (six messages at once, then one every two seconds), at most 20 open pages per
  visitor, and an off switch, since stopping the chat leaves the rest of the site alone.
- **The host** has a private link that can delete anything, or remove a person: all of
  their messages go, and they stay out for a day.
- **Tested** in separate Chromium windows, through restarts and a flood, with HTML
  pasted in to try to break it. With 60 people and 40 messages, every copy arrived,
  typically in about 30 ms, using about 30 MB of memory.

**Still to do:** post race calls by themselves on primary nights, from what `make night`
records.

## Calendar

| Date | Event |
|---|---|
| January 2027 | The new Congress meets on the 3rd; once the House Clerk lists it, `python3 -m elections.pipeline.holders` records who holds each seat, for election night. Klobuchar and Blackburn become governors; their Senate replacements take over |
| 2027 sessions | States act on the popular-vote compact and House maps |
| June 2027 | First of 12 planned Democratic debates |
| October 1, 2027 | Republican state parties' delegate rules due; the primary forecast starts |
| **November 2, 2027** | **Kentucky and Mississippi governors, Minnesota Senate special: the dress rehearsal** |
| January 22, 2028 | First Democratic primary, South Carolina, then NV, NH, NM, MI and VA by February 29. New Hampshire and Iowa may try to go earlier |
| Date not set | First Republican contest, Iowa, then NH, NV, SC |
| March 7, 2028 | Super Tuesday. Democratic states vote by June 13 |
| July 20, 2028 | Last day for the popular-vote compact to count |
| August 7–10, 2028 | Democratic convention, Philadelphia. The Republican one is in Houston, date not set |
| **November 7, 2028** | **Election Day** |
| December 19, 2028 | Electors vote |
| January 6, 2029 | Congress counts the votes |
| January 20, 2029 | The next president takes office |

No major candidate had declared as of December 20, 2026.

## Plan

1. **The foundation: done** on December 21, 2026. The code is copied, the year is
   out of it, VoteHub is fixed, and it still makes the 2026 forecast exactly.
2. **The president: the model is done**, on December 21, 2026, tested on
   2008–2024. Collecting 2028's polls waits for nominees.
   **The House, Senate and governors: refitted** on December 22, 2026, on every
   election since 2014, and [the seats collected](#the-seats) the day after. The daily job
   keeps those up to date. Next: their candidates and polls, once there are some. `make
   build` read those in 2026. For 2028 it has to start from the seats, and not take a race
   with one nominee so far for an uncontested one.
3. **The primaries: model and primary nights built** on December 21, 2026, tested
   on the open races since 2008 and rehearsed on 2020 and 2024. By October 2027,
   once Republican states have filed their rules: finish the calendar and publish.
   The website has been up since December 21, 2026: both parties' polls, the
   calendar, the map and the chat. Still to add in 2027: the compact, and who has
   declared.
4. **November 2, 2027: rehearsal.** Live results and chat with friends, on real
   races with nothing at stake.
5. **January–June 2028: primary nights.** Forecast, results and chat on the
   website, and a first look at civicAPI's presidential coverage.
6. **After the conventions: the general election forecast.** Freeze it the
   weekend before, as in 2026.
7. **November 7, 2028.**

## Decisions

Decided on December 21, 2026:

- **Chat:** through the website, open to anyone on it, no accounts, no rIRCd.
- **Primaries:** forecast them, as well as the general election.
- **The site:** `elections.karazajac.io`, built like the midterms', live as soon as
  it's ready, with the chat always open. It shows the primary odds from the start,
  marked as an early test of the model. What it reads:
  [docs/site-data.md](docs/site-data.md).
- **The code:** public on GitHub, like MIDTERMS2026.
- **Updates:** once a day, by a job on GitHub.

## Sources

Facts here were checked on December 21, 2026, and the seats and House maps on
December 23. Wikipedia pages change daily, so recheck before relying on them.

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
- Georgia's House map: [the 2023 law](https://gov.georgia.gov/document/2023-special-session-signed-legislation/sb-3ex/download)
  (SB 3EX, section 2), [Loyola Law School's tracker](https://redistricting.lls.edu/state/georgia/),
  [the December rulings](https://citylandnyc.org/ny-elections-census-and-redistricting-update-week-of-12-21-26)
- Other maps: Loyola's pages on [Alabama](https://redistricting.lls.edu/state/alabama/),
  [Mississippi](https://redistricting.lls.edu/state/mississippi/) and [Utah](https://redistricting.lls.edu/state/utah/);
  Wikipedia on [Wisconsin's 2028 House elections](https://en.wikipedia.org/wiki/2028_United_States_House_of_Representatives_elections_in_Wisconsin)
- Data: [VoteHub API](https://votehub.com/polls/api/), [civicAPI](https://civicapi.org/),
  [MEDSL results](https://doi.org/10.7910/DVN/42MVDX),
  [Census Bureau](https://www.census.gov/data/developers.html),
  [FiveThirtyEight data](https://github.com/fivethirtyeight/data),
  [The Economist's 2020 model](https://github.com/TheEconomist/us-potus-model)
- 2026 figures: `~/Projects/MIDTERMS2026` (scorecard, live results, changelog)
