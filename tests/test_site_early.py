"""What the website reads before there is a forecast: the committed files are
the ones this code makes, and they say what docs/site-data.md promises. On
2028's data, so in its own process."""

import copy
import datetime as dt
import json
import os
import re
import unittest
from unittest import mock

os.environ["ELECTION"] = "2028"
import elections.one_thread  # noqa: E402,F401

from elections import paths  # noqa: E402

if paths.ELECTION != "2028":
    raise unittest.SkipTest("run this file by itself (as `make test` does)")

from elections.pipeline import site_early, validate  # noqa: E402

DOCS = {name: json.loads((paths.SITE / f"{name}.json").read_text()) for name in site_early.FILES}


class TestSite(unittest.TestCase):
    def test_the_committed_files_are_this_codes(self):
        self.assertEqual(json.loads(json.dumps(site_early.build())), DOCS)

    def test_the_contract(self):
        """Every key in the files is explained in docs/site-data.md, and every
        key it explains is there."""
        text = (paths.ROOT / "docs" / "site-data.md").read_text()
        for name, doc in DOCS.items():
            told = set(re.findall(r'"(\w+)":', text.split(f"## {name}.json")[1].split("\n## ")[0])) | {"generated", "asof"}
            d = doc["parties"]["D"] if name == "primaries" else {}
            lists = {"meta": [doc, doc["polls"], *doc["events"]] if name == "meta" else [],
                     "primaries": [doc, d, *(x for k in ("candidates", "out", "contests") for x in d.get(k, [])), d.get("trend", {}),
                                   *doc.get("tests", []), doc.get("state_test", {})],
                     "primary_polls": [doc, *(doc["polls"] if name == "primary_polls" else [])],
                     "map": [doc, *doc.get("contests", []), *doc.get("d_wins_at_national_margin", {}).values()],
                     "seats": [doc, *doc.get("chambers", {}).values(), *doc.get("maps", []), *doc.get("seats", []),
                               *(y for x in doc.get("seats", []) for y in (*x["holders"], x["last"] or {}))]}[name]
            keys = {k for x in lists for k in x}
            self.assertLessEqual(keys, told, f"{name}: not in the contract")
            values = {"D", "R", "I", "Kamala Harris", "Pete Buttigieg", "PA", "0", "p10", "p50", "p90", "said", "n", "happened", "pollsters", "latest", "senate"}
            self.assertLessEqual(told - values, keys, f"{name}: in the contract, not in the file")

    def test_the_odds_are_marked_as_a_test(self):
        self.assertEqual((DOCS["primaries"]["status"], DOCS["meta"]["phase"]), ("test", "early"))

    def test_a_party(self):
        for party, n, first in (("D", 51, "SC"), ("R", 51, "IA")):
            x = DOCS["primaries"]["parties"][party]
            self.assertEqual((len(x["contests"]), x["contests"][0]["state"], x["contests"][0]["date"]), (n, first, x["first"]))
            self.assertEqual(x["needed"], x["delegates"] // 2 + 1)
            self.assertEqual(x["contests"][0]["assumed"], x["first_assumed"])
            now = {c: v[-1] for c, v in x["trend"]["avg"].items()}                    # the trend ends at today's average
            for c in x["candidates"][:4]:
                self.assertAlmostEqual(now[c["name"]], c["polls"], delta=0.051)
            for c in x["out"]:
                self.assertNotIn(c["name"], [y["name"] for y in x["candidates"]])
        self.assertIn("Alexandria Ocasio-Cortez", DOCS["primaries"]["parties"]["D"]["trend"]["avg"])      # out, but still in the polls
        days = [dt.date.fromisoformat(d) for d in DOCS["primaries"]["parties"]["R"]["trend"]["dates"]]
        self.assertEqual({(b - a).days for a, b in zip(days, days[1:])}, {7})

    def test_who_has_declared(self):
        for party in "DR":
            self.assertRegex(DOCS["primaries"]["parties"][party]["checked"], r"^20\d\d-\d\d-\d\d$")
        inp = site_early.N.load()
        inp.spec["D"]["declared"] = {"Jon Ossoff": "2027-04-02", "Gavin Newsom": dt.date(2027, 3, 1)}       # quoted or not
        got = site_early.one_party(inp, "D", json.loads(site_early.N.LATEST.read_text())["parties"]["D"], "2026-12-21")["declared"]
        self.assertEqual(got, [{"name": "Gavin Newsom", "date": "2027-03-01"}, {"name": "Jon Ossoff", "date": "2027-04-02"}])

    def test_past_races(self):
        tests = {t["race"]: t for t in DOCS["primaries"]["tests"]}
        self.assertEqual({k: t["nominee"] for k, t in tests.items()}, {"2008D": "Obama", "2008R": "McCain", "2012R": "Romney", "2016D": "Clinton",
                                                                        "2016R": "Trump", "2020D": "Biden", "2024R": "Trump"})
        self.assertLess(tests["2020D"]["before_super"], 0.2)                          # its worst miss isn't left out

    def test_polls_newest_first(self):
        polls = DOCS["primary_polls"]["polls"]
        self.assertEqual([p["end"] for p in polls], sorted((p["end"] for p in polls), reverse=True))
        self.assertEqual((len(polls), polls[0]["end"]), (DOCS["meta"]["polls"]["n"], DOCS["meta"]["polls"]["latest"]))
        for p in polls:
            self.assertEqual([v for _, v in p["shares"]], sorted((v for _, v in p["shares"]), reverse=True))

    def test_events_are_the_calendar_in_the_notes(self):
        notes = (paths.ROOT / "RESEARCH.md").read_text().split("## Calendar")[1].split("\n## ")[0]
        for e in DOCS["meta"]["events"]:
            if "approx" not in e:
                day = dt.date.fromisoformat(e["date"])
                self.assertIn(f"{day:%B} {day.day}", notes, e)

    def test_every_seat(self):
        doc = DOCS["seats"]
        self.assertEqual({c: x["up"] for c, x in doc["chambers"].items()}, {"house": 435, "senate": 35, "governor": 11})
        for c, x in doc["chambers"].items():
            self.assertEqual((sum(x["held"].values()) + x["empty"], x["up"] + sum(x["not_up"].values())), (x["up"], x["seats"]), c)
            self.assertEqual(sum(s["chamber"] == c for s in doc["seats"]), x["up"])
        for s in doc["seats"]:
            self.assertEqual(s["leaving"] is not None, s["running"] is False, s["id"])
            self.assertTrue(s["holders"] or s["running"] is None, s["id"])
            self.assertTrue(s["last"] is None if s["new_lines"] else s["last"] is None or ("margin" in s["last"]) != ("why" in s["last"]), s["id"])
        self.assertEqual({s["state"] for s in doc["seats"] if s["new_lines"]}, {m["state"] for m in doc["maps"]})

    def test_a_place_leans_the_same_on_every_page(self):
        lean, n = {c["id"]: c["lean"] for c in DOCS["map"]["contests"]}, 0
        for s in DOCS["seats"]["seats"]:
            place = s["label"].removesuffix("-AL") if s["chamber"] == "house" else s["state"]          # Alaska's one district is Alaska
            if place in lean:
                self.assertAlmostEqual(s["lean"], lean[place], delta=0.011, msg=s["id"])
                n += 1
        self.assertEqual(n, 35 + 11 + 6 + 5)                 # senators, governors, at-large districts, and Maine's and Nebraska's

    def test_a_seat(self):
        row = {"id": "house:AL-02", "chamber": "house", "state": "AL", "label": "AL-02", "incumbent": "Shomari Figures", "inc_party": "D", "inc_running": "yes",
               "status": "Incumbent's intent unknown", "first_elected": "2024", "notes": "", "changed": "", "lean": "-13.04", "lines": "",
               "last_year": "2026", "last_margin": "7.59", "last_d": "Shomari Figures", "last_r": "Rhett Marques"}
        x = site_early.seat(row)
        self.assertEqual((x["party"], x["holders"], x["running"], x["lean"]), ("D", [{"name": "Shomari Figures", "party": "D", "first_elected": 2024}], None, -13.04))
        self.assertEqual(x["last"], {"year": 2026, "margin": 7.59, "d": "Shomari Figures", "r": "Rhett Marques"})
        self.assertEqual({k for k in ("leaving", "changed", "note") if x[k] is not None}, set())
        x = site_early.seat({**row, "inc_running": "no", "status": "Incumbent retiring to run for governor", "changed": "2027-03-02"})
        self.assertEqual((x["running"], x["leaving"], x["changed"]), (False, "retiring to run for governor", "2027-03-02"))
        x = site_early.seat({**row, "incumbent": "Shomari Figures & Barry Moore", "inc_party": "D & R", "inc_running": "both", "first_elected": "2024 & ",
                             "status": "Incumbent running; Incumbent's intent unknown", "lines": "new", "last_year": ""})
        self.assertEqual((x["party"], x["running"], x["new_lines"], x["last"]), (None, True, True, None))
        self.assertEqual([tuple(h.values()) for h in x["holders"]], [("Shomari Figures", "D", 2024), ("Barry Moore", "R", None)])
        x = site_early.seat({**row, "incumbent": "A B & C D", "inc_party": "R", "first_elected": "2010 & 2012"})
        self.assertEqual([h["party"] for h in x["holders"]], ["R", "R"])
        x = site_early.seat({**row, "incumbent": "", "inc_party": "R", "inc_running": "no", "first_elected": "", "notes": "to be appointed"})
        self.assertEqual((x["party"], x["holders"], x["running"], x["leaving"], x["note"]), ("R", [], None, None, "to be appointed"))

    def test_what_the_checks_catch(self):
        def errors(change):
            docs = copy.deepcopy(DOCS)
            change(docs)
            g = validate.Gate()
            with mock.patch.object(site_early, "FILES", tuple(docs)), mock.patch.object(validate.json, "loads", side_effect=lambda text, real=json.loads: next(
                    (docs[n] for n, d in DOCS.items() if real(text) == d), real(text))):
                validate.check_site_early(g)
            return g.errors
        self.assertEqual(errors(lambda d: None), [])
        contest = lambda d: d["primaries"]["parties"]["D"]["contests"][0]
        for change, words in ((lambda d: d["meta"].update(generated="2026-01-01T00:00:00Z"), "isn't from the latest odds"),
                              (lambda d: contest(d).update(date="2028-01-23"), "not the calendar"),
                              (lambda d: d["primaries"].update(status="forecast"), "isn't marked as a test"),
                              (lambda d: d["primaries"]["parties"]["D"]["trend"]["avg"].update({"JD Vance": d["primaries"]["parties"]["D"]["trend"]["avg"]["Kamala Harris"]}), "from the other party"),
                              (lambda d: d["primary_polls"]["polls"].pop(), "not every poll"),
                              (lambda d: d["seats"]["seats"][0].update(running=False), "isn't the seats in races/")):
            got = errors(change)
            self.assertTrue(got and any(words in e for e in got), (words, got))


if __name__ == "__main__":
    unittest.main()
