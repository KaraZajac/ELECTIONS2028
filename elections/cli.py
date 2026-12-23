"""elections — the command line for the whole loop.

    elections pull [--only NAME] [--force]  fetch sources into sources/
    elections build                         sources/ -> data/ tables
    elections verify                        validation gate (data + forecast)
    elections forecast [--sims N] [--snapshot]
                                            run the model -> data/forecast/
    elections backtest                      House fundamentals over past midterms
    elections show RACE                     one race, with every input shown
    elections primaries                     both nominations, from the polls and results so
                                            far; --freeze puts the forecast on record
                                            before a day of voting, --score grades it
    elections night [--every MINUTES]       a primary night: counts, calls, and what they
                                            do to the nominations
    elections map                           the electoral map before any polls: who
                                            wins at each national margin
    elections score                         after results: the arena scorecard
    elections export                        data/site/*.json for the Astro site
    elections cadence                       what this refresh run does, and when
                                            the next one starts (refresh.yml)
    elections live [--out PATH]             election night: results, calls, and the
                                            forecast conditioned on them -> live.json
    elections counties --cache-dir D --out-dir O
                                            county results of the Senate and governor
                                            races (the web server, beside live.json)

`elections --election 2026 COMMAND` runs any of them on another election: its
definition is curated/<id>/election.yaml, its data data/<id>/.
"""

from __future__ import annotations

import argparse
import os
import sys

import elections._env  # noqa: F401  (loads .env)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="elections", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--election", metavar="ID", help="which one, by its folder in curated/ (default: $ELECTION, then the next one)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pull", help="download sources")
    p.add_argument("--only", action="append", help="limit to a source group (repeatable)")
    p.add_argument("--force", action="store_true", help="ignore cached copies")
    p.add_argument("--polls", action="store_true", help="this election's primary polls anew, and nothing else")

    p = sub.add_parser("build", help="sources -> data/")
    p.add_argument("--only", choices=["president", "primaries", "congress", "seats"], help="just the presidential contests "
                   "and history, past primaries, past races for Congress and governor, or who holds the seats that are up")
    sub.add_parser("verify", help="validation gate")

    p = sub.add_parser("forecast", help="run the model")
    p.add_argument("--sims", type=int, default=50_000)
    p.add_argument("--seed", type=int, help="default: Election Day's date as a number")
    p.add_argument("--asof", help="ISO date the forecast is made as of (default today, or Election Day once it has passed)")
    p.add_argument("--snapshot", action="store_true",
                   help="also freeze data/forecast/snapshots/<timestamp>.json")

    p = sub.add_parser("backtest", help="fit the model on past elections, and test it on them")
    p.add_argument("--only", choices=["president", "primaries", "congress"], help="just one model")

    p = sub.add_parser("primaries", help="both parties' nominations, from today's polls")
    p.add_argument("--asof", help="ISO date to stand on (default today)")
    p.add_argument("--sims", type=int, default=20_000)
    p.add_argument("--freeze", action="store_true", help="also keep it as a forecast on record")
    p.add_argument("--freeze-ahead", action="store_true", help="the same, but only in the three days before a contest")
    p.add_argument("--score", action="store_true", help="grade the forecasts on record against the results")

    p = sub.add_parser("night", help="a primary night: results on record, and the nominations with them in")
    p.add_argument("--date", help="ISO date of the voting (default today)")
    p.add_argument("--every", type=float, metavar="MINUTES", help="keep looking until stopped")

    sub.add_parser("map", help="the electoral map before any polls")

    p = sub.add_parser("show", help="one race in detail")
    p.add_argument("race", help="e.g. senate:ME, house:PA-07, governor:AZ")

    p = sub.add_parser("score", help="score the frozen forecast against results")
    p.add_argument("--freeze-ratings", action="store_true",
                   help="write data/ratings_final.csv (each rater's final pre-election rating) "
                        "from the git history of data/ratings.csv; once, by hand")
    sub.add_parser("export", help="site JSON")

    p = sub.add_parser("live", help="election night: civicAPI results -> live.json")
    p.add_argument("--out", help="write here instead of data/site/live.json (the web server)")
    p.add_argument("--previous", help="the last live.json (default: --out without .tmp, "
                                      "then data/site/live.json)")
    p.add_argument("--draws", type=int, help="weighted simulations (default 40000)")
    p.add_argument("--fixture", type=float, metavar="HOUR",
                   help="no fetch: a simulated night at HOUR (Eastern, e.g. 21.5) for testing")
    p.add_argument("--seed", type=int, default=3, help="the simulated night (--fixture)")
    p.add_argument("--check", type=int, metavar="NIGHTS",
                   help="calibration self-check over NIGHTS simulated election nights")

    p = sub.add_parser("counties", help="county results of the statewide races -> one file per race")
    p.add_argument("--cache-dir", required=True,
                   help="where `elections live --out` keeps civicAPI's last search answers")
    p.add_argument("--out-dir", required=True, help="write <chamber>/<slug>.json here")

    p = sub.add_parser("cadence", help="the refresh chain: this run's phase and the next run")
    p.add_argument("--event", default="workflow_dispatch", help="github.event_name")
    p.add_argument("--run-id", type=int, help="github.run_id")
    p.add_argument("--runs", help="`gh run list --json databaseId,event,status,createdAt` output")

    args = ap.parse_args(argv)
    if args.election:                      # before anything below reads a path
        os.environ["ELECTION"] = args.election
    if args.cmd in ("backtest", "primaries", "night", "map", "export"):
        # thousands of small matrices: NumPy's threads would only wait for each other
        import elections.one_thread  # noqa: F401
    from elections.election import election
    if election.frozen and args.cmd in ("build", "backtest"):
        sys.exit(f"data/{election.id}/ is a reference, which `{args.cmd}` would overwrite "
                 f"(frozen in curated/{election.id}/election.yaml)")
    if args.cmd == "pull":
        if args.polls:
            from elections.pipeline import primaries
            sys.exit(0 if primaries.pull_polls() else 1)
        else:
            from elections.pipeline import pull
            pull.main(only=args.only, force=args.force)
    elif args.cmd == "build":
        if args.only:
            from elections.pipeline import congress, president, primaries, seats
            {"president": president, "primaries": primaries, "congress": congress, "seats": seats}[args.only].build()
        else:
            from elections.pipeline import build
            build.main()
    elif args.cmd == "verify":
        from elections.pipeline import validate
        sys.exit(validate.main())
    elif args.cmd == "forecast":
        from elections.model import forecast
        forecast.main(sims=args.sims, seed=args.seed, asof=args.asof, snapshot=args.snapshot)
    elif args.cmd == "backtest":
        from elections.model import backtest_congress, backtest_president, backtest_primaries
        if args.only in (None, "congress"):
            backtest_congress.main()
        if election.president and args.only in (None, "president"):
            backtest_president.main()
        if election.president and args.only in (None, "primaries"):
            backtest_primaries.main()
    elif args.cmd == "primaries":
        from elections.model import nomination
        nomination.main(asof=args.asof, sims=args.sims, freeze=args.freeze, freeze_ahead=args.freeze_ahead, score=args.score)
    elif args.cmd == "night":
        from elections.model import nomination
        nomination.watch(args.every, date=args.date) if args.every else nomination.night(date=args.date)
    elif args.cmd == "map":
        from elections.model import electoral_map
        electoral_map.main()
    elif args.cmd == "show":
        from elections.model import forecast
        forecast.show(args.race)
    elif args.cmd == "score":
        from elections.journal import score
        if args.freeze_ratings:
            score.freeze_ratings()
        else:
            score.main()
    elif args.cmd == "export":
        from elections.paths import FORECAST
        from elections.pipeline import site_early, site_export
        (site_export if (FORECAST / "latest.json").exists() else site_early).main()
    elif args.cmd == "live":
        if args.check:
            import json as _json
            from elections.model import live as _live
            from elections.paths import SITE
            sim = _json.loads((SITE / "sim.json").read_text())
            print(_json.dumps(_live.selfcheck(sim, nights=args.check), indent=1))
        else:
            from elections.pipeline import livefeed
            livefeed.main(out=args.out, previous=args.previous, draws=args.draws, fixture=args.fixture,
                          seed=args.seed)
    elif args.cmd == "counties":
        from elections.pipeline import counties
        counties.main(args.cache_dir, args.out_dir)
    elif args.cmd == "cadence":
        from elections.pipeline import cadence
        cadence.main(event=args.event, run_id=args.run_id, runs_path=args.runs)
