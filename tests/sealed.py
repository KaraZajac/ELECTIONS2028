"""The forecast of record of 2026, sealed before the polls opened.

    python3 -m tests.sealed DIR      its website files, written to DIR/site/
"""

import contextlib
import io
import json
import shutil
import sys
from pathlib import Path
from unittest import mock

from elections.model import changes
from elections.paths import FORECAST
from elections.pipeline import site_export

PATH = FORECAST / "snapshots" / "2026-11-03T091024Z.json"


def forecast() -> dict:
    return json.loads(PATH.read_text())


def export(to: Path) -> Path:
    """The sealed forecast through `elections export`, away from data/."""
    folder, site = to / "forecast", to / "site"
    (folder / "snapshots").mkdir(parents=True)
    shutil.copy(PATH, folder / "snapshots")
    shutil.copy(PATH, folder / "latest.json")
    (folder / "ledger.json").write_text(json.dumps({"ledgers": {"generic": []}, "trends": {}}))
    with mock.patch.multiple(site_export, FORECAST=folder, SITE=site), \
            mock.patch.object(changes, "PATH", folder / "changes.json"), \
            contextlib.redirect_stdout(io.StringIO()):
        site_export.main()
    return site


if __name__ == "__main__":
    export(Path(sys.argv[1]))
