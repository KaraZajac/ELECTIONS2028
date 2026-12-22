"""State reference data and the Wikipedia page titles the pipeline reads."""

from __future__ import annotations

from elections.election import election

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}
ABBR = {v: k for k, v in STATES.items()}
AT_LARGE = {"AK", "DE", "ND", "SD", "VT", "WY"}


def house_titles(st: str) -> list[str]:
    if st in AT_LARGE:
        return [f"{election.year} United States House of Representatives election in {STATES[st]}"]
    base = f"{election.year} United States House of Representatives elections in {STATES[st]}"
    if st in election.house_split:
        return [f"{base} {part}" for part in election.house_split[st]]
    return [base]


def senate_title(st: str, special: bool = False) -> str:
    kind = "special election" if special else "election"
    return f"{election.year} United States Senate {kind} in {STATES[st]}"


def governor_title(st: str) -> str:
    return f"{election.year} {STATES[st]} gubernatorial election"


def race_pages() -> list[tuple[str, str, str]]:
    """(race id, chamber, page title) for every statewide race, and
    (state, 'house', title) for each state's House page."""
    senate, governor = election.chambers.get("senate", {}), election.chambers.get("governor", {})
    out = []
    for st in senate.get("up", []):
        out.append((f"senate:{st}", "senate", senate_title(st)))
    for st in senate.get("specials", []):
        out.append((f"senate:{st}-special", "senate", senate_title(st, special=True)))
    for st in governor.get("up", []):
        out.append((f"governor:{st}", "governor", governor_title(st)))
    for st in STATES if "house" in election.chambers else ():
        for title in house_titles(st):
            out.append((f"house:{st}", "house", title))
    return out


GENERIC_BALLOT = election.generic_ballot
APPROVAL = "Opinion polling on the second Trump presidency"
OVERVIEW = {
    "house": f"{election.year} United States House of Representatives elections",
    "senate": f"{election.year} United States Senate elections",
    "governor": f"{election.year} United States gubernatorial elections",
}
