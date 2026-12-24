# ELECTIONS2028

An open forecast of the 2028 U.S. elections, by the code that forecast the
[2026 midterms](https://midterms.karazajac.io): the same polls-plus-fundamentals
model, frozen before the polls open and scored after. The website is
**[elections.karazajac.io](https://elections.karazajac.io)**.

**Where it stands (December 2026):** the 2026 code is here with the year taken
out of it, and it still makes the 2026 forecast exactly. The presidential and
primary models are built and tested on 2008–2024, and primary nights have been
rehearsed on 2020 and 2024. The House, Senate and governor models are refitted
on every election since 2014, 2026 included, and all 481 seats up in 2028 are
listed, with who holds each and how it went last time. There is no 2028 forecast
yet, only early odds from testing the primary model: no major candidate has
declared. What was found, what comes next and when is in
[RESEARCH.md](RESEARCH.md).

## How it's laid out

```
curated/2028/election.yaml   the election, written by hand: the date, what's on
                             the ballot, who holds what, the voting rules
curated/2028/primaries.yaml  both parties' calendars, who's out, home states
curated/2028/primary_results.yaml
                             results entered by hand, over the feed's
curated/2028/events.yaml     what happens when, for the website
curated/2026/                the midterms, to check the code against
elections/                   the code: pipeline/ (download, build, results),
                             model/ (averages, simulation), journal/ (scoring)
data/2028/                   what the pipeline builds: so far the presidential
                             contests, primary polls, past results and backtests
data/2028/races/             every seat that's up: who holds it, whether they're
                             running, where it leans, how it went last time
data/2028/primaries/         the primaries' odds; from 2028 also the forecasts
                             frozen before each day of voting, results and grades
data/2028/site/              what the website reads; docs/site-data.md explains it
docs/                        the method in plain language, and the site's data
site/                        the website
data/2026/                   what the 2026 forecast was made from, and that forecast
sim/                         the what-if simulator, for the browser
chat/                        the election chat's server, and a page to try it with
research/                    scripts behind the numbers in RESEARCH.md
tests/                       run on the 2026 data
```

The code never names a year. When something about an election changes, such as a
new special election, a redrawn map or a new voting rule, only its
`election.yaml` changes, and `make verify` checks that it still adds up.

## Using it

```console
$ make help            # every command
$ make verify          # the 2028 definition, any data, and all the tests
$ make reproduce       # does it still make the forecast sealed on Nov 3, 2026?
$ make map             # what the 2028 map says before there are any polls
$ make seats           # who holds each seat, and who is running again
$ make primaries       # both nominations, from the newest polls
$ make freeze          # the evening before a primary: a forecast on record
$ make night           # a primary night: counts, calls and what they change
$ make refresh         # the newest polls, the odds, the seats and the website's data
$ make chat            # the chat, on this computer only
$ make backtest        # fit every model on past elections, and test it on them
$ python3 -m elections --election 2026 forecast     # the same, on the midterms
```

Python 3.11 or later with PyYAML and NumPy. Two settings go in `.env`, which is
never committed:

- `ELECTIONS_CONTACT=https://…`, before the first full `make pull`. Wikipedia
  turns away anonymous clients after a few dozen pages. This project gives its
  own address, https://github.com/KaraZajac/ELECTIONS2028.
- `CENSUS_API_KEY=…`, to download the voter traits again.

## Not here yet

- **Polls for president.** The model takes them, but nothing collects 2028's yet:
  that needs nominees.
- **Primary nights by themselves.** `make night` is run by hand. The rest isn't:
  [once a day](.github/workflows/refresh.yml), GitHub fetches the newest polls and
  updates the odds, the seats and the website's data (`make refresh`), and on each
  of the last three days before a primary it puts a forecast on record. The last
  one counts. The day before alone wouldn't do: GitHub starts these jobs hours
  late, up to a day, and now and then not at all.
- **Election night for president.** The live results and the browser simulator
  don't know the race yet, so they leave a 50–50 Senate "unclear".
- **Candidates and polls for Congress and governor.** Their models and seats are
  ready. `make build`, which read nominees, polls and ratings from each race's page
  in 2026, still has to be fitted to 2028's.

## Licensing

Code: [BSD-3-Clause](LICENSE). Data in `data/`: CC BY-SA 4.0, because it builds on
Wikipedia and Dave's Redistricting App; see [DATA-RIGHTS.md](DATA-RIGHTS.md).
