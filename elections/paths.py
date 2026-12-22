"""Where everything lives.

One election at a time: `elections --election 2026 …` (or ELECTION in the
environment) picks it, and all it reads and writes is under its own id, so
checking the code against 2026 can't touch 2028.

    curated/<id>/   the election's definition, written by hand (election.py)
    sources/<id>/   raw downloads (gitignored; ELECTIONS_SOURCES overrides)
    data/<id>/      everything built from them
"""

import os
from pathlib import Path

DEFAULT = "2028"
ELECTION = os.environ.get("ELECTION") or DEFAULT

ROOT = Path(__file__).resolve().parent.parent
CURATED = ROOT / "curated"          # hand-maintained facts (never generated)
SOURCES = Path(os.environ.get("ELECTIONS_SOURCES") or ROOT / "sources" / ELECTION)
DATA = ROOT / "data" / ELECTION
RACES = DATA / "races"              # one table per chamber
POLLS = DATA / "polls"              # normalized poll records
FORECAST = DATA / "forecast"        # model output: latest + dated snapshots
SITE = DATA / "site"                # JSON export for the Astro site
