# How it works

There is no forecast of the 2028 elections here yet. As of December 2026, no major
candidate has declared, there are no nominees, and nobody is polling the general
election in earnest. What this site shows so far is an **early test** of the primary
model, a map of where the states start, and a list of the seats that are up.

All three come from open code and data:
[github.com/KaraZajac/ELECTIONS2028](https://github.com/KaraZajac/ELECTIONS2028).
The research behind them, with every test and its script, is in
[RESEARCH.md](https://github.com/KaraZajac/ELECTIONS2028/blob/main/RESEARCH.md).

## The primary odds

### What the number means

"31%" means: in 31 of 100 simulated primary seasons, that person ends up with
the most delegates. It isn't a share of the vote. Someone at 18% in the polls can
have a 31% chance if everyone else is further back.

The polls and the odds are updated once a day.

**This far out, the odds are little more than a careful reading of the polls.**
Tested on past races, the model does no better than following national polls until
voting starts. Expect the numbers to move a lot.

### From polls to a season

1. **An average of the national polls.** Newer, larger and better polls count for
   more, and a pollster who polls often counts for less each time. A poll loses
   half its weight in three weeks, and in three days once voting is near. People
   who have said they aren't running are left out.
2. **How each state differs.** Before a state votes, the model goes by its own
   polls, by how states with similar voters and in the same region have voted, and
   by home states, where a candidate typically gets about twice the share they
   would elsewhere.
3. **The season, played out 20,000 times.** Contest by contest: opinion drifts,
   early surprises move the national race, candidates who fall behind quit, and
   each vote hands out delegates by the party's rules.
4. **Someone nobody polls yet.** Thirteen months before the 2016 primaries, the
   Republicans' eventual nominee wasn't in any national poll we could find. That's
   one race in the last seven open ones, so 14% is set aside for a person who isn't
   in the polls. It shrinks to nothing as voting nears.

The sizes in all this, such as how fast opinion drifts or how often candidates
quit, are measured on past primaries, not chosen.

### How it did on past races

The model was tested on the seven open races since 2008, each time without having
seen how that race's states differed from the nation.

- **States, the day before they voted:** it called 81% of 299 contests right. The
  leader in national polls won 61%. When it gave someone 90% or more, they won 96%
  of the time.
- **The nomination:** before voting starts it's no better than national polls.
  After Super Tuesday it's clearly better, with an error a third smaller.
- **Its worst miss was 2020.** On the eve of Super Tuesday it gave Joe Biden 12%.
  Three rivals had just quit, and the polls didn't show it yet.
- **Where a state has its own polls,** the model is about as good as those polls,
  not better. What it adds is odds, the states without polls, and the delegate race.

Leads this early haven't meant much, either. Thirteen months before voting, the
national leader went on to win the nomination in four of those seven races, and the
runner-up in two.

## The map

**The map is not a forecast.** It answers a narrower question: if the national
popular vote came out a certain way, who would win each state?

- Every state starts where its last two presidential elections put it against the
  nation. States move from one election to the next, so each gets a range, as wide
  as such moves have been since 2000. States with similar voters move together.
- No polls go into it, and it says nothing about who will win the popular vote.
- At a tied popular vote, the Democrat wins the presidency 27% of the time. Even
  odds take a national lead of about 1.3 points, and Pennsylvania is the state most
  likely to decide it.
- Maine and Nebraska give some of their votes by congressional district, so those
  districts are counted on their own.

Checked against the seven elections since 2000, knowing only the national margin,
the method put the electoral vote inside its 80% range six times.

## The seats

All 435 seats in the House, 35 in the Senate and 11 governors' offices are up in
November 2028. For each, the site says who holds it, whether they are running again,
where the place leans and how it went last time. **None of that is a forecast.**

- **Who holds a seat, and what they've said about running,** comes from Wikipedia,
  read once a day. Anyone can edit Wikipedia, so a change counts here once it has
  stood for a day. Of the last 1,389 edits to such articles 74 were undone, all of
  them within 16 hours.
- **The lean** is how a state or district votes next to the country, from the last
  two presidential elections, with the newer one counting three times as much. "R+5"
  is 5 points more Republican than the nation.
- **Last time** is the gap between the two parties' candidates in a seat's last
  general election, and for senators and governors in their own last race.
- **A district with new lines has no last time.** States can still redraw before 2028.

## What's missing

- **The general election.** The models for president, Congress and governors are
  built and tested on past elections, but they wait for nominees and polls.
- **Most primary dates.** States that haven't set one are marked, and their past
  date is used until they do.
- **The Republicans' delegate rules,** which state parties must file by
  October 1, 2027. Until then they are estimated from past races.
- **The territories.** Their delegates are few and nobody polls them, so delegate
  counts here are a little below the official totals.
- **Everything polls don't show:** money, endorsements, debates, second choices.

The plan is to publish a real primary forecast from October 2027, freeze it before
each day of voting, and grade it in public afterward.

## Where the data comes from

- Primary polls: [VoteHub](https://votehub.com) (CC BY 4.0). Each poll links to its
  source.
- The seats: Wikipedia contributors (CC BY-SA 4.0). How districts voted for president:
  [The Downballot](https://www.the-downballot.com/p/data) and Dave's Redistricting App.
- Past primary results: Wikipedia contributors (CC BY-SA 4.0). Past polling
  averages: FiveThirtyEight (CC BY 4.0).
- Pollster ratings: Silver Bulletin and FiveThirtyEight.
- Presidential results: MIT Election Data and Science Lab. Voters by state: U.S.
  Census Bureau.
- The Democratic calendar and delegates: the party's Call for the 2028 Convention
  and Wikipedia's list of dates.

Terms and credits in full:
[DATA-RIGHTS.md](https://github.com/KaraZajac/ELECTIONS2028/blob/main/DATA-RIGHTS.md).
