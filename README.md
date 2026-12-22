# ELECTIONS2028

An open forecast of the 2028 U.S. elections, by the code that forecast the
[2026 midterms](https://midterms.karazajac.io): the same polls-plus-fundamentals
model, frozen before the polls open and scored after.

**Where it stands (December 2026):** the groundwork. The 2026 code is here with
the year taken out of it, and it still makes the 2026 forecast exactly. There is
no 2028 forecast yet, because there are no nominees and hardly any polls. What
comes next, and when, is in [RESEARCH.md](RESEARCH.md).

## How it's laid out

```
curated/2028/election.yaml   the election, written by hand: the date, what's on
                             the ballot, who holds what, the voting rules
curated/2026/                the midterms, to check the code against
elections/                   the code: pipeline/ (download, build, results),
                             model/ (averages, simulation), journal/ (scoring)
data/2028/                   what the pipeline builds (nothing yet)
data/2026/                   what the 2026 forecast was made from, and that forecast
sim/                         the what-if simulator, for the browser
chat/                        the election chat (prototype)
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
$ make chat            # the chat, on this computer only
$ python3 -m elections --election 2026 forecast     # the same, on the midterms
```

Python 3.11 or later with PyYAML and NumPy. Before the first full `make pull`,
put a contact address in `.env` (`ELECTIONS_CONTACT=https://…`): Wikipedia turns
away anonymous clients after a few dozen pages.

## Not here yet

- **The president.** The electoral votes are in the 2028 definition, but the
  model doesn't have the race. Until it does, a 50–50 Senate counts as "unclear",
  because the new vice president breaks the tie.
- **The primaries.**
- **The website,** the method notes and the scheduled refresh, which are still in
  [MIDTERMS2026](https://github.com/KaraZajac/MIDTERMS2026).
- **Refitted parameters.** 2028 needs its own backtest, with the 2026 results
  added. Until that has been run, a 2028 forecast warns that it's using unfitted
  values.

## Licensing

Code: [MIT](LICENSE). Data in `data/`: CC BY-SA 4.0, because it builds on
Wikipedia and Dave's Redistricting App; see [DATA-RIGHTS.md](DATA-RIGHTS.md).
