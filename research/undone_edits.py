"""How long does an edit to Wikipedia's articles on the elections stand before it is
undone? The daily job takes a change to a seat once it has stood for a day
(elections/pipeline/seats.py). This is why a day, and not an hour or a week.

An edit is undone when a later version of the article is, to the letter, one from
before that edit. The newest 500 edits of each article.

    python3 research/undone_edits.py
"""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import elections._env  # noqa: E402,F401
from elections.election import election  # noqa: E402
from elections.pipeline import fetch, states, wiki  # noqa: E402

LAST = states.OVERVIEW["house"].replace(str(election.year), str(election.last["year"]))        # a busy one, for comparison


def undone(title: str) -> tuple[int, list[float]]:
    """How many edits, and how many hours those that were undone had stood."""
    got = fetch.get_json(wiki.API, params={"action": "query", "prop": "revisions", "titles": title, "rvprop": "timestamp|sha1", "rvlimit": "500",
                                           "format": "json", "formatversion": "2"})
    edits = [(dt.datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00")), r["sha1"])
             for r in reversed(got["query"]["pages"][0]["revisions"]) if "sha1" in r]
    stood = []
    for i, (when, _) in enumerate(edits[1:], 1):
        before = {text for _, text in edits[:i]}
        if edits[i][1] not in before and (back := next((t for t, text in edits[i + 1:] if text in before), None)):
            stood.append((back - when).total_seconds() / 3600)
    return len(edits) - 1, sorted(stood)


every = []
for title in [*states.OVERVIEW.values(), LAST]:
    n, stood = undone(title)
    every += stood
    print(f"{title}: {n} edits, {len(stood)} undone" + (f", half of them within {stood[len(stood) // 2]:.1f} hours, the last after {stood[-1]:.0f}" if stood else ""))
print("\nof the undone, still standing after")
for hours in (1, 6, 12, 24, 48, 72):
    print(f"  {hours:2d} hours: {sum(h > hours for h in every):3d} of {len(every)}")
