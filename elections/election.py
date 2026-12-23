"""The election being forecast.

Whatever changes from one election to the next is written down once, by hand,
in curated/<id>/election.yaml: the date, what is on the ballot, who holds the
seats that aren't, the voting rules, the pages and files to read. The rest of
the code asks for it here and never names a year.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from elections.paths import CURATED, ELECTION

EASTERN = ZoneInfo("America/New_York")
UTC = dt.timezone.utc


class Election:
    def __init__(self, id: str = ELECTION) -> None:
        self.id = id
        self.dir: Path = CURATED / id
        path = self.dir / "election.yaml"
        if not path.exists():
            known = ", ".join(sorted(p.parent.name for p in CURATED.glob("*/election.yaml")))
            raise SystemExit(f"no election {id!r} (curated/ has {known})")
        d = yaml.safe_load(path.read_text())

        self.name: str = d["name"]
        self.model: str = d["model"]                    # the version stamped on every forecast
        self.frozen: bool = bool(d.get("frozen"))       # its data is a reference: never rebuilt
        self.site: str = d["site"]
        self.repo: str | None = d.get("repo")

        self.day: str = d["day"]                        # Election Day, 'YYYY-MM-DD'
        self.deadline: str = d["deadline"]              # polls open, 'YYYY-MM-DDTHH:MM:SSZ'
        date = dt.date.fromisoformat(self.day)
        self.year = date.year
        self.eve = (date - dt.timedelta(days=1)).isoformat()
        self.seed = int(self.day.replace("-", ""))      # 20281107
        self.midnight = dt.datetime(date.year, date.month, date.day, tzinfo=EASTERN).astimezone(UTC)

        self.chambers: dict[str, dict] = d["chambers"]  # in ballot order: it fixes the order of the draws
        self.president: dict | None = d.get("president")

        v = d.get("voting") or {}
        self.ranked_choice = set(v.get("ranked_choice") or [])      # states
        self.plurality = set(v.get("plurality") or [])              # races there that don't rank choices
        self.majority = set(v.get("majority") or [])                # states: under 50% means a runoff
        self.first_round: dict | None = v.get("first_round")        # {races, runoff, note}
        self.race_notes: dict[str, str] = v.get("notes") or {}

        pages = d.get("pages") or {}
        self.generic_ballot: str = pages.get("generic_ballot") or f"{self.year} United States elections polling"
        self.house_split: dict[str, list[str]] = pages.get("house_split") or {}
        self.lean: dict = d["lean"]
        last = d.get("last")                            # this project's forecast before this one
        self.last: dict | None = last and {**last, "id": str(last["id"]), "year": int(last["day"][:4])}

    def eastern(self, iso: str) -> dt.datetime:
        """A UTC time ('…Z') on the Eastern clock."""
        return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(EASTERN)


election = Election()
