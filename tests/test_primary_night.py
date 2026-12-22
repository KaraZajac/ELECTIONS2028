"""Primary nights: names on ballots, the feed and what's entered by hand, the
record, the grades, and a night from end to end. No network; an invented party
of three in three states. On 2028's data, so in its own process."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ["ELECTION"] = "2028"
import elections.one_thread  # noqa: E402,F401

from elections import paths  # noqa: E402

if paths.ELECTION != "2028":
    raise unittest.SkipTest("run this file by itself (as `make test` does)")

from elections.journal import primaries as J  # noqa: E402
from elections.model import nomination as N  # noqa: E402
from elections.pipeline import primaries as src  # noqa: E402
from elections.pipeline import primary_night as feed  # noqa: E402
from elections.pipeline import validate  # noqa: E402

REAL = N.load()
SPEC = {"D": {
    "contests": [{"date": "2028-01-22", "state": "SC", "delegates": 55}, {"date": "2028-02-01", "state": "NV", "delegates": 37},
                 {"date": "2028-02-01", "state": "NH", "delegates": 23}, {"date": "2028-03-07", "state": "CA", "delegates": 426}],
    "out": {}, "quit": {"Cal Three": "2028-02-02"}, "home": {}, "also": {"Bob Two": ["Zed Two"]}}}


def polls(place, *days, **shares):
    who = {"ann": "Ann One", "bob": "Bob Two", "cal": "Cal Three"}
    return {("D", place): [{"pollster": f"Pollster {i}", "end": d, "n": 800, "shares": {who[k]: v for k, v in shares.items()}}
                           for i, d in enumerate(days)]}


def inputs():
    asked = {**polls("US", "2028-01-10", "2028-01-15", "2028-01-20", "2028-01-30", ann=40, bob=30, cal=20),
             **polls("SC", "2028-01-18", ann=45, bob=25, cal=20)}
    return N.Inputs(copy.deepcopy(SPEC), asked, REAL.params, REAL.states, {}, seed=1)


def race(state, day, votes, winner=None, reporting=100, name="US President Democratic Primary"):
    return {"type": "President", "province": state, "election_date": f"{day}T05:00:00.000Z", "percent_reporting": reporting,
            "election_name": f"{state} {name}",
            "candidates": [{"name": k, "votes": v, "winner": k == winner} for k, v in votes.items()]}


class TestNames(unittest.TestCase):
    def test_ballots_and_polls(self):
        known = {p: REAL.names(p) for p in "DR"}
        for party, ballot, want in (
                ("R", "Donald J. Trump", "Donald Trump"), ("R", "Donald J. Trump, Jr.", "Donald Trump Jr."),
                ("R", "J. D. Vance", "JD Vance"), ("R", "James David Vance", "JD Vance"), ("R", "Rafael Edward Cruz", "Ted Cruz"),
                ("R", "Ronald Dion DeSantis", "Ron DeSantis"), ("R", "Robert F. Kennedy", "Robert F. Kennedy Jr."),
                ("R", "Randal Paul", "Rand Paul"), ("R", "Timothy E. Scott", "Tim Scott"), ("R", "Richard Scott", "Rick Scott"),
                ("D", "Joshua Shapiro", "Josh Shapiro"), ("D", "Peter Buttigieg", "Pete Buttigieg"), ("D", "Andrew Beshear", "Andy Beshear"),
                ("D", "J. B. Pritzker", "JB Pritzker"), ("D", "Jay Robert Pritzker", "JB Pritzker"), ("D", "Philip D. Murphy", "Phil Murphy"),
                ("D", "Alexandria Ocasio Cortez", "Alexandria Ocasio-Cortez"), ("D", "K. Harris", "Kamala Harris")):
            self.assertEqual(feed.match(ballot, known[party]), want, ballot)

    def test_somebody_else_stays_somebody_else(self):
        for party, ballot in (("D", "Vermin Supreme"), ("D", "Roger Harris"), ("D", "Mary Kelly"), ("R", "Harris"), ("R", "Eric Vance"), ("R", "")):
            self.assertEqual(feed.match(ballot, REAL.names(party)), ballot)

    def test_lines_that_are_nobody(self):
        for line in ("Write-in", "Write in", "WRITE-INS", "Uncommitted", "Noncommitted Delegate", "Uninstructed Delegation",
                     "No Preference", "Preference", "None of These Candidates", "Other", "Scattering"):
            self.assertTrue(feed.NOBODY.search(line), line)
        for person in ("Cory Brothers", "Don Blankenship", "Pat Otherton", "Ann Scatterly"):
            self.assertFalse(feed.NOBODY.search(person), person)


class TestFeed(unittest.TestCase):
    def setUp(self):
        self.inp = inputs()
        self.calendar, self.known = self.inp.calendar(), {"D": self.inp.names("D")}

    def parse(self, *races):
        return feed.parse(list(races), self.calendar, self.known)

    def test_a_race(self):
        got, odd = self.parse(race("SC", "2028-01-22", {"Annette One": 600, "Bob Two": 300, "Write-in": 60, "Uncommitted": 40}, "Annette One", 97.24))
        r = got["D", "SC"]
        self.assertEqual((r["votes"], r["winner"], r["reporting"], r["source"]),
                         ({"Ann One": 600, "Bob Two": 300, "Uncommitted": 100}, "Ann One", 97.2, "civicAPI"))
        self.assertAlmostEqual(r["shares"]["Ann One"], 60)
        self.assertEqual(odd, [])

    def test_what_does_not_belong(self):
        got, odd = self.parse(race("SC", "2028-01-22", {"Ann One": 5}, name="US President Republican Primary"),
                              race("GU", "2028-01-22", {"Ann One": 5}), race("NV", "2028-02-05", {"Ann One": 5}),
                              race("NH", "2028-02-01", {"Ann One": 900, "Dee Four": 60, "Ed Five": 9}))
        self.assertEqual(set(got), {("D", "NH")})
        self.assertEqual(len(odd), 2)
        self.assertIn("NV: the feed has it on 2028-02-05, the calendar on 2028-02-01", odd[0])
        self.assertIn("'Dee Four' has 6%", odd[1])

    def test_listed_twice_no_votes_two_winners(self):
        a, b = race("SC", "2028-01-22", {"Ann One": 10}, "Ann One"), race("SC", "2028-01-22", {"Ann One": 70, "Bob Two": 30})
        for order in ((a, b), (b, a)):
            self.assertEqual(sum(self.parse(*order)[0]["D", "SC"]["votes"].values()), 100)
        empty = self.parse(race("SC", "2028-01-22", {"Ann One": None, "Bob Two": "0"}, reporting=None))[0]["D", "SC"]
        self.assertEqual((empty["shares"], empty["winner"], empty["reporting"]), ({}, None, 0.0))
        both = race("SC", "2028-01-22", {"Ann One": 50, "Bob Two": 50})
        for c in both["candidates"]:
            c["winner"] = True
        self.assertIsNone(self.parse(both)[0]["D", "SC"]["winner"])

    def test_the_evening_before(self):
        running = {"D": ["Ann One", "Bob Two", "Cal Three"]}
        races = [race("NH", "2028-02-01", {"Ann One": 0, "Beto Two": 0, "Cal Three": 0})]
        self.assertEqual(feed.check(races, self.calendar, self.known, running, "2028-02-01"),
                         ["D NH: the feed doesn't list Bob Two", "D NV: not in the feed"])
        races = [race("NH", "2028-02-01", {"Ann One": 0, "Zed Two": 0, "Cal Three": 0}), race("NV", "2028-02-08", {"Ann One": 0})]
        self.assertEqual(feed.check(races, self.calendar, self.known, running, "2028-02-01"),
                         ["D NV: the feed has it on 2028-02-08, the calendar on 2028-02-01"])

    def test_pages(self):
        pages = [json.dumps({"count": 3, "races": [1, 2]}), json.dumps({"count": 3, "races": [3]})]
        with mock.patch.object(feed.civic, "_get", side_effect=pages) as get:
            self.assertEqual(feed.fetch("2028-02-01", "2028-02-08"), [1, 2, 3])
        self.assertIn("offset=2", get.call_args[0][0])
        for bad in ("<html>", json.dumps({"races": []}), json.dumps([])):
            with mock.patch.object(feed.civic, "_get", return_value=bad), self.assertRaises(SystemExit):
                feed.fetch("2028-02-01", "2028-02-08")

    def test_by_hand_stands_over_the_feed(self):
        got, _ = self.parse(race("SC", "2028-01-22", {"Ann One": 52, "Bob Two": 48}, "Ann One", 60), race("NV", "2028-02-01", {"Ann One": 0}))
        hand = {("D", "SC"): {"winner": "Bob Two", "source": "AP"}, ("D", "NH"): {"shares": {"Ann One": 40, "Bob Two": 60}, "winner": "Bob Two", "source": "AP"}}
        seen = feed.merge(got, hand, self.calendar)
        sc, nh = seen["D", "SC"], seen["D", "NH"]
        self.assertEqual((sc["winner"], sc["disputed"], sc["source"], sc["status"], sc["votes"]["Ann One"]), ("Bob Two", "Ann One", "AP", "called", 52))
        self.assertEqual((nh["reporting"], nh["status"], nh["date"]), (100.0, "final", "2028-02-01"))
        self.assertNotIn(("D", "NV"), seen)                    # listed, but nothing counted yet


class TestRecord(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.book, self.inp = J.Book(Path(folder.name) / "primaries"), inputs()
        self.calendar, self.known = self.inp.calendar(), {"D": self.inp.names("D")}

    def seen(self, *races, hand=None):
        return feed.merge(feed.parse(list(races), self.calendar, self.known)[0], hand or {}, self.calendar)

    def test_results_come_back_as_they_went_in(self):
        hand = {("D", "NH"): {"winner": "Bob Two", "source": "AP", "delegates": {"Bob Two": 14, "Ann One": 9}}}
        seen = self.seen(race("SC", "2028-01-22", {"Ann One": 600, "Bob Two": 400}, "Ann One"), hand=hand)
        self.book.record(seen, "2028-01-23T02:00:00Z")
        back = self.book.results()
        for at, r in seen.items():
            for k in ("date", "status", "reporting", "winner", "source", "delegates" if at[1] == "SC" else "votes"):
                self.assertEqual(back[at][k], r[k], (at, k))
        self.assertEqual(back["D", "SC"]["shares"], {"Ann One": 60.0, "Bob Two": 40.0})

    def test_what_changed(self):
        kinds = lambda seen, t: [(e["type"], e["winner"]) for e in self.book.record(seen, t)]
        sc = lambda winner, a=600: self.seen(race("SC", "2028-01-22", {"Ann One": a, "Bob Two": 400}, winner, 80))
        self.assertEqual(kinds(sc(None), "t1"), [])
        self.assertEqual(kinds(sc("Ann One"), "t2"), [("call", "Ann One")])
        self.assertEqual(kinds(sc("Ann One"), "t3"), [])
        self.assertEqual(self.book.results()["D", "SC"]["updated"], "t2")                  # nothing new at t3
        self.assertEqual(kinds({}, "t4"), [])                                              # the feed is down: the record stands
        self.assertEqual(self.book.results()["D", "SC"]["winner"], "Ann One")
        self.assertEqual(kinds(sc("Bob Two"), "t5"), [("changed", "Bob Two")])
        self.assertEqual(kinds(sc(None, 390), "t6"), [("retracted", "Bob Two")])

    def test_the_forecast_of_record(self):
        self.assertEqual(J.deadline("2028-01-22"), "2028-01-22T05:00:00Z")
        self.assertEqual(J.deadline("2028-06-06"), "2028-06-06T04:00:00Z")                 # summer time
        self.assertEqual((J.eastern("2028-01-22T04:59:59Z"), J.eastern("2028-01-22T05:00:00Z")), ("2028-01-21", "2028-01-22"))
        self.assertIsNone(self.book.of_record("2028-01-22"))
        for t in ("2028-01-20T12:00:00Z", "2028-01-22T04:59:59Z", "2028-01-22T05:00:00Z"):
            self.book.freeze({"asof": t, "parties": {}}, t)
        self.assertEqual(self.book.of_record("2028-01-22")[1], "2028-01-22T045959Z.json")
        self.assertIsNone(self.book.of_record("2028-01-20"))

    def test_only_a_called_and_counted_state_speaks(self):
        contests = self.inp.contests("D")
        for winner, reporting, day, n in ((None, 90, "2028-01-22", 0), ("Ann One", 10, "2028-01-22", 0), ("Ann One", 60, "2028-01-21", 0), ("Ann One", 60, "2028-01-22", 1)):
            self.book.record(self.seen(race("SC", "2028-01-22", {"Ann One": 600, "Bob Two": 380, "Uncommitted": 20}, winner, reporting)), "t")
            self.assertEqual(len(self.book.voted("D", contests, day)), n, (winner, reporting, day))
        _, shares, delegates = self.book.voted("D", contests, "2028-01-22")[0]
        self.assertEqual(set(shares), {"Ann One", "Bob Two"})
        self.assertAlmostEqual(sum(delegates.values()), 55, delta=0.2)

    def test_the_grades(self):
        said = {"national": {"Bob Two": 40, "Ann One": 35}, "polls": {"SC": {"Ann One": 50, "Bob Two": 30}},
                "states": {"SC": {"date": "2028-01-22", "win": {"Ann One": 0.7, "Bob Two": 0.3}, "share": {"Ann One": 50, "Bob Two": 40}},
                           "NH": {"date": "2028-02-01", "win": {"Ann One": 1.0}, "share": {"Ann One": 60, "Bob Two": 40}}}}
        self.book.freeze({"asof": "2028-01-21", "parties": {"D": said}}, "2028-01-21T20:00:00Z")
        self.book.record(self.seen(race("SC", "2028-01-22", {"Ann One": 600, "Bob Two": 400}, "Ann One"),
                                   race("NH", "2028-02-01", {"Ann One": 400, "Bob Two": 500}, "Bob Two", 60),
                                   race("NV", "2028-02-01", {"Ann One": 1, "Bob Two": 5}, "Bob Two")), "t")
        out = self.book.score()
        self.assertEqual(out["without_a_forecast"], ["D:NV"])
        sc, nh = out["races"]
        self.assertEqual((sc["state"], sc["right"], sc["p_winner"], sc["log_loss"], sc["brier"]), ("SC", True, 0.7, 0.357, 0.18))
        self.assertEqual((sc["off"], sc["polls_leader"], sc["national_leader"]), (4.4, "Ann One", "Bob Two"))
        self.assertEqual((nh["right"], nh["p_winner"], nh["brier"], nh["off"]), (False, 0.0, 2.0, None))      # 60% in: too early for shares
        self.assertEqual(out["scores"]["both"]["called_right"], "1/2")
        self.assertEqual(out["scores"]["both"]["national_leader_right"], "1/2")
        self.assertNotIn("R", out["scores"])


class TestNight(unittest.TestCase):
    """From the freeze to the grade, through the commands."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder, self.inp, self.now, self.answer = Path(folder.name), inputs(), "2028-01-22T03:00:00Z", []
        patches = [mock.patch.object(N, "FOLDER", self.folder), mock.patch.object(N, "NIGHT", self.folder / "night.json"),
                   mock.patch.object(N, "LATEST", self.folder / "latest.json"), mock.patch.object(N, "load", lambda: self.inp),
                   mock.patch.object(N.fetch, "now_utc", lambda: self.now), mock.patch.object(feed, "BY_HAND", self.folder / "by_hand.yaml"),
                   mock.patch.object(feed, "fetch", self.fetch)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, start, end):
        self.asked = (start, end)
        if self.answer is None:
            raise SystemExit("civicapi: no answer")
        return self.answer

    def test_before_and_after(self):
        self.assertIsNone(N.night())                                     # January 21 in the East: nobody has voted
        N.main(freeze=True, sims=1500)
        self.assertEqual(self.asked, ("2028-01-21", "2028-01-29"))       # is the feed ready for tomorrow?
        self.now = "2028-01-23T01:00:00Z"
        self.answer = [race("SC", "2028-01-22", {"Ann One": 20, "Bob Two": 55, "Cal Three": 25}, None, 20)]
        out = N.night(sims=1500)
        self.assertEqual([(c["state"], c["status"]) for c in out["contests"]], [("SC", "counting")])
        self.assertFalse((self.folder / "scorecard.yaml").exists())
        self.answer = [race("SC", "2028-01-22", {"Ann One": 200, "Bob Two": 550, "Cal Three": 250}, "Bob Two", 99.5)]
        out = N.night(sims=1500)
        odds = {c["name"]: (c["before"], c["now"], c["delegates"]) for c in out["nomination"]["D"]}
        self.assertGreater(odds["Bob Two"][1], odds["Bob Two"][0] + 0.15)       # Two beat expectations by far
        self.assertGreater(odds["Bob Two"][2], 25)
        self.assertEqual([e["type"] for e in out["events"]], ["call"])
        self.assertEqual(json.loads((self.folder / "night.json").read_text())["contests"][0]["winner"], "Bob Two")
        card = N.main(score=True)
        self.assertEqual((card["contests"], card["races"][0]["snapshot"]), (1, "2028-01-22T030000Z.json"))

    def test_the_feed_is_down(self):
        self.now, self.answer = "2028-01-23T01:00:00Z", None
        out = N.night(sims=500)
        self.assertEqual((out["trouble"], out["date"]), (["civicapi: no answer"], None))
        entry = "{party: D, state: SC, winner: Bob Two, source: AP, shares: {Ann One: 40, Bob Two: 45, Cal Three: 15}}"
        feed.BY_HAND.write_text(f"results:\n  - {entry}\n")
        out = N.night(sims=500)
        self.assertEqual([(c["winner"], c["source"], c["status"]) for c in out["contests"]], [("Bob Two", "AP", "final")])

    def test_a_slip_in_the_file_does_not_stop_the_night(self):
        self.now = "2028-01-23T01:00:00Z"
        self.answer = [race("SC", "2028-01-22", {"Ann One": 600, "Bob Two": 400}, "Ann One")]
        for text, words in (("results:\n  - {party: D, state: SC, winner: Two, source: AP}\n", "D SC: not a name the polls use: Two"),
                            ("results:\n  - {party: D, state: SC, winner: Bob Two\n", "can't be read"), ("results: [SC]\n", "can't be read"),
                            ("results:\n  - {state: SC, winner: Bob Two, source: AP}\n", "None SC: no such contest")):
            feed.BY_HAND.write_text(text)
            out = N.night(sims=200)
            self.assertIn(words, out["trouble"][0], text)
            self.assertEqual(out["contests"][0]["winner"], "Ann One")

    def test_the_watch_goes_on(self):
        looks = mock.Mock(side_effect=[ValueError("a bug"), {"date": None}, None])
        with mock.patch.object(N, "night", looks), mock.patch.object(N.time, "sleep") as sleep:
            N.watch(3)
        self.assertEqual((looks.call_count, sleep.call_args_list), (3, [mock.call(180), mock.call(180)]))

    def test_the_daily_job_freezes_in_the_days_before(self):
        frozen = lambda: len(list((self.folder / "snapshots").glob("*")))
        for self.now, want in (("2028-01-18T10:17:00Z", 0), ("2028-01-19T10:17:00Z", 1), ("2028-01-20T10:17:00Z", 2), ("2028-01-21T10:17:00Z", 3),
                               ("2028-01-22T10:17:00Z", 3), ("2028-01-28T10:17:00Z", 3), ("2028-01-29T10:17:00Z", 4)):
            N.main(freeze_ahead=True, sims=200)
            self.assertEqual(frozen(), want, self.now)
        self.assertEqual(J.Book(self.folder).of_record("2028-01-22")[1], "2028-01-21T101700Z.json")

    def test_the_daily_job_starts_late(self):
        """As late as GitHub has started one: 14 hours, 18, and 21, which on the last day is after midnight in the East."""
        for self.now, want in (("2028-01-20T00:17:00Z", "2028-01-20T001700Z.json"), ("2028-01-21T04:17:00Z", "2028-01-21T041700Z.json"),
                               ("2028-01-22T07:17:00Z", "2028-01-21T041700Z.json")):
            N.main(freeze_ahead=True, sims=200)
            self.assertEqual(J.Book(self.folder).of_record("2028-01-22")[1], want, self.now)

    def test_a_contest_the_calendar_has_later(self):
        self.now = "2028-01-23T01:00:00Z"
        self.answer = [race("NV", "2028-01-22", {"Ann One": 60, "Bob Two": 40}, "Ann One")]
        out = N.night(sims=300)
        self.assertEqual(out["trouble"], ["D NV: the feed has it on 2028-01-22, the calendar on 2028-02-01"])
        self.assertIsNone(out["date"])

    def test_a_reminder_to_freeze(self):
        said = lambda: "\n".join(str(c.args[0]) for c in shown.call_args_list if c.args)
        with mock.patch("builtins.print") as shown:
            N.main(sims=300)
        self.assertIn("The forecast on record for it doesn't exist yet", said())
        N.main(freeze=True, sims=300)
        with mock.patch("builtins.print") as shown:
            N.main(sims=300)
        self.assertIn("is from January 21, 2028", said())

    def test_a_settled_state_is_not_asked_about_again(self):
        self.now = "2028-02-02T01:00:00Z"
        self.answer = [race("SC", "2028-01-22", {"Ann One": 600, "Bob Two": 400}, "Ann One"), race("NV", "2028-02-01", {"Ann One": 6, "Bob Two": 4}, None, 5)]
        N.night(sims=300)
        self.assertEqual(self.asked, ("2028-01-22", "2028-02-01"))
        N.night(sims=300)
        self.assertEqual(self.asked, ("2028-02-01", "2028-02-01"))

    def test_a_look_back_changes_nothing(self):
        N.main(asof="2028-01-20", sims=300)
        self.assertEqual(list(self.folder.iterdir()), [])
        with self.assertRaises(SystemExit):
            N.main(asof="2028-01-20", freeze=True)


class TestSeason(unittest.TestCase):
    def test_what_a_day_knows(self):
        inp = inputs()
        with tempfile.TemporaryDirectory() as folder:
            book = J.Book(Path(folder))
            seen = feed.merge(feed.parse([race("SC", "2028-01-22", {"Ann One": 60, "Bob Two": 40}, "Ann One")], inp.calendar(), {"D": inp.names("D")})[0], {}, inp.calendar())
            book.record(seen, "t")
            s = N.season(inp, "D", "2028-02-01", book)
            self.assertEqual([v.contest.state for v in s.voted], ["SC"])
            self.assertEqual(max(s.voted[0].expected, key=s.voted[0].expected.get), "Ann One")       # its polls, on its eve
            self.assertEqual({c.state for c in s.ahead}, {"NV", "NH", "CA"})
            self.assertEqual((set(s.national), s.freed), ({"Ann One", "Bob Two", "Cal Three"}, {}))
            s = N.season(inp, "D", "2028-02-03", book)                                                # Three quit on the 2nd
            self.assertEqual(set(s.national), {"Ann One", "Bob Two"})
            self.assertAlmostEqual(s.freed["US"], 20 / 90, places=3)
            self.assertEqual({c.date for c in s.ahead}, {"2028-02-03", "2028-03-07"})                 # NV and NH: no result yet, still to come
            self.assertEqual(N.season(inp, "D", "2028-01-22", J.Book(Path(folder) / "empty")).voted, [])


class TestChecks(unittest.TestCase):
    def errors(self, rows):
        g = validate.Gate()
        with mock.patch.object(feed, "entries", lambda: rows):
            validate.check_primaries(g, src.definition())
        return g.errors

    def test_entries_by_hand(self):
        good = {"party": "D", "state": "NH", "winner": "Jon Ossoff", "source": "AP", "shares": {"Jon Ossoff": 31.2, "Pete Buttigieg": 27.0},
                "delegates": {"Jon Ossoff": 14, "Pete Buttigieg": 9}}
        self.assertEqual(self.errors([good]), [])
        for bad, words in (({"winner": "Ossoff"}, "not a name the polls use: Ossoff"), ({"state": "PR"}, "no such contest"), ({"source": ""}, "no source"),
                           ({"shares": {"Jon Ossoff": 80, "Pete Buttigieg": 27}}, "add up to 107"), ({"delegates": {"Jon Ossoff": 24}}, "23 delegates, not 24"),
                           ({"winner": None, "shares": {}}, "neither")):
            got = self.errors([{**good, **bad}])
            self.assertTrue(got and any(words in e for e in got), (bad, got))
        self.assertTrue(any("twice" in e for e in self.errors([good, good])))


if __name__ == "__main__":
    unittest.main()
