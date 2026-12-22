"""The election definitions, and that the code names no year of its own."""

import io
import json
import tokenize
import unittest

from elections.election import Election
from elections.paths import ROOT
from elections.pipeline import cadence, lean, states, validate


class TestDefinitions(unittest.TestCase):
    def test_they_add_up(self):
        for path in sorted((ROOT / "curated").glob("*/election.yaml")):
            g = validate.Gate()
            validate.check_definition(g, Election(path.parent.name))
            self.assertEqual(g.errors, [])

    def test_a_wrong_one_is_caught(self):
        e = Election("2028")
        e.chambers["senate"]["up"].remove("AK")
        e.chambers["governor"]["not_up"]["KY"] = "R"
        e.president["votes"]["TX"] += 1
        g = validate.Gate()
        validate.check_definition(g, e)
        self.assertEqual(len(g.errors), 4, g.errors)      # Senate seats, governors' tally, votes twice

    def test_2028(self):
        e = Election("2028")
        self.assertEqual((e.year, e.eve, e.seed), (2028, "2028-11-06", 20281107))
        senate, governor = e.chambers["senate"], e.chambers["governor"]
        self.assertEqual((len(senate["up"]), senate["specials"], len(governor["up"])), (34, ["TN"], 11))
        # Democrats hold 56 seats and defend 16 of them
        self.assertEqual(senate["seats_not_up"], {"D": 38, "I": 2, "R": 25})
        self.assertIsNone(e.first_round)

    def test_the_eastern_clock(self):
        # Eastern time is UTC-5 on Election Day 2028, but UTC-4 on Nov 2, 2027:
        # the clocks go back on Nov 7 that year
        e = Election("2028")
        self.assertEqual(e.midnight.isoformat(), "2028-11-07T05:00:00+00:00")
        self.assertEqual(e.eastern("2027-11-02T23:00:00Z").hour, 19)
        self.assertEqual(e.eastern("2028-11-07T23:00:00Z").hour, 18)

    def test_no_such_election(self):
        with self.assertRaisesRegex(SystemExit, "2026, 2028"):
            Election("1788")


class TestNoYears(unittest.TestCase):
    # a data file's name and label, and which election is the default
    ALLOWED = {"silver-bulletin-2026-01", "pollsters/silver-bulletin-2026-01.xlsx",
               "silver-bulletin-2026-01.xlsx", "2028"}

    def test_only_definitions_name_the_election(self):
        """No string or number in the code (comments and docstrings aside)
        holds an election's year or date."""
        found = []
        for path in sorted((ROOT / "elections").rglob("*.py")):
            before = None
            for t in tokenize.generate_tokens(io.StringIO(path.read_text(encoding="utf-8")).readline):
                doc = t.string.startswith(('"""', "'''")) and before in (None, tokenize.INDENT, tokenize.NEWLINE)
                if (t.type in (tokenize.STRING, tokenize.NUMBER, tokenize.FSTRING_MIDDLE) and not doc
                        and ("2026" in t.string or "2028" in t.string) and t.string.strip("\"'") not in self.ALLOWED):
                    found.append(f"{path.relative_to(ROOT)}:{t.start[0]} {t.string[:60]}")
                if t.type not in (tokenize.NL, tokenize.COMMENT):
                    before = t.type
        self.assertEqual(found, [])


class TestDerived(unittest.TestCase):
    """What follows from the definition (the tests run on 2026)."""

    def test_the_refresh_clock(self):
        self.assertEqual([p[0] and p[0].strftime("%m-%d %H:%M") for p in cadence.PHASES],
                         [None, "11-03 09:30", "11-03 10:00", "11-03 23:00", "11-04 14:00", "11-06 00:00",
                          "11-10 00:00"])

    def test_race_pages(self):
        pages = states.race_pages()
        self.assertEqual(len(pages), 35 + 36 + 51)        # California's House races fill two pages
        self.assertIn(("senate:OH-special", "senate", "2026 United States Senate special election in Ohio"), pages)

    def test_state_codes(self):
        """The Census codes, against the county shapes' own."""
        for path in (ROOT / "site" / "src" / "data" / "county-shapes").glob("*.json"):
            first = json.loads(path.read_text())["counties"][0][0]
            self.assertEqual(str(first)[:2], lean.FIPS[path.stem], path.stem)
        self.assertEqual(set(lean.FIPS), set(states.STATES))


if __name__ == "__main__":
    unittest.main()
