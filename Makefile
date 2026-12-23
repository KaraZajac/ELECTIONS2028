# ELECTIONS2028: pipeline, model and checks. See README.md.
# Everything works on 2028 unless told otherwise:  make verify ELECTION=2026

ELECTION ?= 2028
export ELECTION

.PHONY: help pull build verify test reproduce web-test map seat-tables seats primary-polls primaries freeze night refresh forecast snapshot backtest score export chat install-hooks

help:                ## list targets
	@grep -hE '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | sort

pull:                ## download every source into sources/ (polls, ratings, FEC, history)
	@python3 -m elections pull

build:               ## sources/ -> data/ (races, polls, ratings, finance, history)
	@python3 -m elections build

verify:              ## validation gate: the definition, data and forecast checks, then the tests
	@python3 -m elections verify
	@$(MAKE) -s test

test:                ## every test, four files at a time (they run on 2026's data)
	@ls tests/test_*.py chat/test_*.py | xargs -P 4 -n 1 python3 -m unittest -q -b

reproduce:           ## does the code still make the forecast sealed on Election Day 2026?
	@python3 -m unittest -v tests/test_sealed.py

web-test:            ## the browser simulator must reproduce the Python forecast (2026's)
	@dir=$$(mktemp -d); trap "rm -r $$dir" EXIT; \
	 python3 -m tests.sealed $$dir && node sim/simulator.test.mjs $$dir/site

map:                 ## the 2028 electoral map before any polls
	@python3 -m elections map
	@python3 -m elections export

seat-tables:
	@python3 -m elections pull --only seats
	@python3 -m elections build --only seats

seats: seat-tables   ## who holds each 2028 seat, who is running again, and how it went last time
	@python3 -m elections export

primary-polls:
	@python3 -m elections pull --polls || true
	@python3 -m elections build --only primaries

primaries: primary-polls  ## both 2028 nominations, from the newest primary polls
	@python3 -m elections primaries
	@python3 -m elections export

freeze: primary-polls     ## the evening before a primary: the newest polls, and a forecast on record
	@python3 -m elections primaries --freeze
	@python3 -m elections export

refresh:             ## the daily job: the newest polls or nothing, the odds, the seats, the website's data, the checks
	@python3 -m elections pull --polls
	@python3 -m elections build --only primaries
	@python3 -m elections primaries --freeze-ahead
	@$(MAKE) -s seat-tables || echo "  ! some seats stay as they were, and the rest goes on"
	@python3 -m elections export
	@python3 -m elections verify

night:               ## a primary night: counts, calls and the nominations, every 3 minutes until Ctrl-C
	@python3 -m elections night --every 3

forecast:            ## run the model -> data/<election>/forecast/latest.json
	@python3 -m elections forecast

snapshot:            ## run the model and freeze a dated snapshot
	@python3 -m elections forecast --snapshot

backtest:            ## refit the model on past elections, and test it on them
	@python3 -m elections backtest

score:               ## after results land: Brier/log score vs every challenger
	@python3 -m elections score

export:              ## write data/<election>/site/*.json (the website's data contract)
	@python3 -m elections export

chat:                ## the election chat, on this computer only
	@python3 chat/server.py

install-hooks:       ## run `make verify` before every commit in this clone
	@git config core.hooksPath .githooks
	@echo "✓ pre-commit gate installed. Bypass once with: git commit --no-verify"
