"""data/<election>/site/: every file the website reads, from the sealed forecast."""

import json
import tempfile
import unittest
from pathlib import Path

from tests import sealed


class TestExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.site = {p.stem: json.loads(p.read_text()) for p in sealed.export(Path(tmp.name)).glob("*.json")}

    def test_every_file(self):
        self.assertEqual(set(self.site), {"summary", "races", "polls", "generic", "history", "changes", "sim",
                                          "backtest", "meta"})
        for name, doc in self.site.items():
            self.assertEqual((doc["generated"], doc["asof"]), ("2026-11-03T09:10:24Z", "2026-11-03"), name)

    def test_what_the_definition_says(self):
        s = self.site["summary"]
        self.assertEqual((s["election_day"], s["deadline"], s["seed"]),
                         ("2026-11-03", "2026-11-03T10:00:00Z", 20261103))
        house, senate, governor = (s["chambers"][c] for c in ("house", "senate", "governor"))
        self.assertEqual((house["seats"], house["majority"], house["seats_not_up"]), (435, 218, {}))
        self.assertEqual((senate["seats"], senate["majority"], senate["tie_breaker"], senate["caucus"]),
                         (100, 51, "R", {"I": "D"}))
        self.assertIn("Vice President Vance's tiebreak", senate["note"])
        self.assertEqual((governor["seats"], governor["not_up"]["KY"], "note" in governor), (50, "D", False))
        self.assertEqual(self.site["meta"]["site"], "https://midterms.karazajac.io")

    def test_the_voting_rules_by_race(self):
        rules = {r["id"]: r["rules"] for r in self.site["races"]["races"]}
        self.assertEqual(len(rules), 506)
        self.assertEqual({k: v for k, v in rules.items() if v and not k.startswith("house:LA-")}, {
            "senate:ME": "Ranked-choice voting", "house:ME-01": "Ranked-choice voting",
            "house:ME-02": "Ranked-choice voting",
            **{k: "Top-four primary, ranked-choice general" for k in ("senate:AK", "governor:AK", "house:AK-AL")},
            **{k: "Majority required; runoff Dec 1 if no one clears 50%" for k in ("senate:GA", "governor:GA")}})
        self.assertEqual({v for k, v in rules.items() if k.startswith("house:LA-")},
                         {"Majority-vote first round Nov 3; runoff Dec 12"})

    def test_the_simulators_chambers(self):
        ch = self.site["sim"]["chambers"]
        self.assertEqual(ch["senate"], {"majority": 51, "seats_not_up": {"R": 31, "D": 32, "I": 2},
                                        "tie_breaker": "R", "caucus": {"I": "D"},
                                        "alt_caucus": {"I": "D", "IND": "D"}})
        self.assertEqual(ch["house"], {"majority": 218, "seats_not_up": {}, "tie_breaker": None, "caucus": {},
                                       "alt_caucus": None})


if __name__ == "__main__":
    unittest.main()
