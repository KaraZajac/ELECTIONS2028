"""The primaries: how states differ, the party's rules, a season played out,
and the 2028 calendar. On 2028's data, so in its own process."""

import copy
import csv
import os
import tempfile
import unittest
from pathlib import Path

os.environ["ELECTION"] = "2028"
import elections.one_thread  # noqa: E402,F401

import numpy as np  # noqa: E402

from elections import paths  # noqa: E402
from elections.journal.primaries import Book  # noqa: E402

if paths.ELECTION != "2028":
    raise unittest.SkipTest("run this file by itself (as `make test` does)")

from elections.model import backtest_primaries as B  # noqa: E402
from elections.model import nomination, primaries as M  # noqa: E402
from elections.pipeline import primaries as src  # noqa: E402
from elections.pipeline import validate  # noqa: E402
from elections.pipeline.president import CONTESTS  # noqa: E402

with open(CONTESTS, newline="") as _f:
    STATES = M.States([r for r in csv.DictReader(_f) if "-" not in r["id"]])
P = nomination.params()


def season(national, ahead, **kw):
    return M.Season(**{"party": "D", "day": "2028-02-01", "first": "2028-01-22", "national": national, "ahead": ahead, **kw})


class TestStates(unittest.TestCase):
    def test_differences_cancel_out_across_the_party(self):
        for party in "DR":
            c, w = STATES.differ(P[party], party), STATES.weight[party]
            self.assertAlmostEqual(float(w @ c @ w), P[party]["level"] ** 2, places=9)
            self.assertAlmostEqual(float(w @ STATES.at_home("CA", party, 0.7)), 0.0, places=9)
        self.assertGreater(STATES.weight["D"][STATES.at["MA"]], STATES.weight["R"][STATES.at["MA"]])

    def test_a_result_speaks_for_states_with_similar_voters(self):
        """A surprise in New Hampshire says something about Vermont and Maine,
        and little about Mississippi."""
        us = {"A": 30.0, "B": 30.0}
        nh = M.Voted(M.Contest("2028-01-25", "NH", 23), {"A": 60.0, "B": 40.0}, us)
        mean, _ = M.by_state(season(us, [M.Contest("2028-03-07", s, 20) for s in ("VT", "ME", "MS")], voted=[nh]), STATES, ["A", "B"], P)
        a = {s: float(mean[0, STATES.at[s]]) for s in ("NH", "VT", "ME", "MS")}
        self.assertGreater(a["NH"], a["VT"])
        self.assertGreater(min(a["VT"], a["ME"]), 0.03)
        self.assertLess(a["MS"], min(a["VT"], a["ME"]) / 3)

    def test_state_polls_go_stale(self):
        self.assertEqual(M.miss_of_polls(P, 1), M.miss_of_polls(P, 60))
        self.assertGreater(M.miss_of_polls(P, 200), 2 * M.miss_of_polls(P, 60))
        said = []
        for date in ("2028-02-08", "2028-10-01"):
            s = season({"A": 30.0, "B": 30.0}, [M.Contest(date, "NH", 23)], polls={"NH": {"A": 40.0, "B": 20.0}})
            said.append(float(M.by_state(s, STATES, ["A", "B"], P)[0][0, STATES.at["NH"]]))
        self.assertGreater(said[0], 1.5 * said[1])


class TestDelegates(unittest.TestCase):
    def give(self, shares, party, late=False):
        return M.allocate(np.array([shares], dtype=float), party, late)[0]

    def test_democrats_split_among_those_with_15_percent(self):
        self.assertTrue(np.allclose(self.give([0.6, 0.4], "D"), [0.6, 0.4], atol=0.01))
        a = self.give([0.5, 0.4, 0.1], "D")
        self.assertLess(a[2], 0.03)
        self.assertTrue(np.allclose(a[:2] / a[:2].sum(), [5 / 9, 4 / 9], atol=0.01))
        # nobody at 15%: the bar is half the leader's share
        self.assertGreater(self.give([0.14, 0.13, 0.12, 0.11, 0.1, 0.1, 0.1, 0.1, 0.1], "D").min(), 0.02)

    def test_republicans_by_date(self):
        early, late = self.give([0.45, 0.35, 0.2], "R"), self.give([0.45, 0.35, 0.2], "R", late=True)
        self.assertTrue(0.5 < early[0] < 0.65)
        self.assertGreater(late[0], 0.8)
        for x in (early, late):
            self.assertAlmostEqual(float(x.sum()), 1.0)

    def test_against_real_splits(self):
        """2008-2024: close on average, in each party's own way."""
        off = {"D": [], "R": []}
        for race, contests in src.read_results().items():
            for c in contests:
                total = sum(c["delegates"].values())
                if total >= 5 and not (race == "2012R" and c["date"] < "2012-03-01"):       # beauty contests, mostly
                    got = self.give([v / 100 for v in c["shares"].values()], race[4], c["date"][5:] >= "03-15")
                    real = np.array([c["delegates"][k] / total for k in c["shares"]])
                    off[race[4]].append(abs(got - real).sum() / 2)
        self.assertLess(np.mean(off["D"]), 0.05)
        self.assertLess(np.mean(off["R"]), 0.12)


class TestPlay(unittest.TestCase):
    def test_a_walkover_and_delegates_already_won(self):
        ahead = [M.Contest("2028-03-07", s, 100) for s in ("CA", "TX", "NC")]
        out = M.play(season({"A": 90.0, "B": 3.0}, ahead), STATES, P, sims=1000)
        self.assertGreater(out["most"]["A"], 0.99)
        self.assertGreater(out["states"]["CA"]["win"]["A"], 0.98)
        banked = M.Voted(M.Contest("2028-01-22", "SC", 1000), {"A": 45.0, "B": 55.0}, {"A": 90.0, "B": 3.0}, delegates={"A": 100, "B": 900})
        out = M.play(season({"A": 90.0, "B": 3.0}, ahead, voted=[banked]), STATES, P, sims=1000)
        self.assertGreater(out["majority"]["B"], 0.99)                      # 900 of 1,300 can't be caught

    def test_a_three_way_tie_can_end_without_a_majority(self):
        spec = src.definition()["D"]
        ahead = [M.Contest(c["date"], c["state"], c["delegates"]) for c in spec["contests"]]
        even = M.play(season(dict.fromkeys("ABC", 30.0), ahead, day="2028-01-21"), STATES, P, sims=1500)
        self.assertTrue(all(0.27 < p < 0.40 for p in even["most"].values()), even["most"])
        two = M.play(season(dict.fromkeys("AB", 45.0), ahead, day="2028-01-21"), STATES, P, sims=1500)
        self.assertGreater(even["no_majority"], two["no_majority"])
        self.assertAlmostEqual(sum(even["states"]["SC"]["win"].values()), 1.0)

    def test_time_widens_the_race(self):
        ahead = [M.Contest("2028-03-07", s, 100) for s in ("CA", "TX", "NC")]
        soon, early = (M.play(season({"A": 40.0, "B": 20.0}, ahead, day=d, first="2028-03-07"), STATES, P, sims=3000)["most"]["A"]
                       for d in ("2028-03-06", "2027-01-01"))
        self.assertGreater(soon, early + 0.05)
        self.assertGreater(early, 0.5)

    def test_nobody_knows_where_a_quitters_voters_go(self):
        """The more of them, and the more in a state, the less certain it is."""
        ahead = [M.Contest("2028-02-02", "MN", 75), M.Contest("2028-02-02", "GA", 105)]
        odds = lambda **freed: {st: v["win"]["A"] for st, v in M.play(
            season({"A": 40.0, "B": 25.0}, ahead, freed=freed), STATES, P, sims=8000, seed=4)["states"].items()}
        none, us, mn = odds(), odds(US=0.4), odds(US=0.4, MN=0.8)
        self.assertLess(us["MN"], none["MN"] - 0.03)
        self.assertLess(mn["MN"], us["MN"] - 0.03)
        self.assertAlmostEqual(mn["GA"], us["GA"], delta=0.02)

    def test_same_seed_same_season(self):
        s = season({"A": 40.0, "B": 30.0, "C": 10.0}, [M.Contest("2028-02-08", "NH", 23), M.Contest("2028-03-07", "CA", 426)])
        self.assertEqual(M.play(s, STATES, P, sims=300, seed=5), M.play(s, STATES, P, sims=300, seed=5))


class TestPolls(unittest.TestCase):
    def test_average(self):
        polls = [{"pollster": "One", "end": "2026-12-14", "n": 600, "shares": {"A": 30.0, "B": 20.0}},
                 {"pollster": "Two", "end": "2026-11-02", "n": 600, "shares": {"A": 10.0, "B": 20.0}},
                 {"pollster": "Two", "end": "2025-11-02", "n": 600, "shares": {"A": 90.0, "Old": 9.0}}]
        a = M.average(M.weigh(polls, "2026-12-14", {}, 21, 120))
        self.assertEqual(list(a), ["A", "B"])                               # by size; the old poll is out
        self.assertAlmostEqual(a["A"], (30 + 0.25 * 10) / 1.25)            # two half-lives ago: a quarter
        rare = [{**polls[0], "pollster": f"P{i}", "shares": {"A": 30.0, **({"C": 9.0} if i == 0 else {})}} for i in range(9)]
        self.assertNotIn("C", M.average(M.weigh(rare, "2026-12-14", {}, 21, 120)))   # one poll in nine asked

    def test_voters_of_people_no_longer_running(self):
        weighed = [({"shares": {"A": 30.0, "B": 20.0, "Gone": 50.0}}, 1.0), ({"shares": {"A": 60.0, "B": 40.0}}, 3.0)]
        self.assertAlmostEqual(M.freed(weighed, {"Gone"}), 50 / 400)       # new polls without them count
        self.assertEqual((M.freed(weighed, set()), M.freed([], {"Gone"})), (0.0, 0.0))

    def test_names(self):
        self.assertEqual(src.key("Alexandria Ocasio Cortez"), src.key("Alexandria Ocasio-Cortez"))
        self.assertEqual(src.key("J.B. Pritzker"), src.key("JB Pritzker"))
        self.assertEqual(src.key("J. B. Pritzker"), src.key("JB Pritzker"))
        self.assertEqual(src.key("Raúl Labrador"), "raul labrador")
        self.assertEqual(src.key("X Y"), "x y")
        for name, want in {"Hillary Rodham Clinton": "Clinton", "Jon M. Huntsman, Jr.": "Huntsman", "Nikki Haley (withdrawn)": "Haley",
                           "Joseph R. Biden Jr.": "Biden"}.items():
            self.assertEqual(src.surname(name), want)

    def test_a_poll_filed_under_the_wrong_party(self):
        """VoteHub had McLaughlin's Republican poll of November 2026 twice, once
        as a Democratic one, with nearly as many names as the real one."""
        ask = lambda id, subject, names: {"id": id, "subject": subject, "pollster": "Z", "start_date": "2026-11-01", "end_date": "2026-11-05",
                                          "population": "lv", "sample_size": 500, "answers": [{"choice": n, "pct": 5} for n in names]}
        dems, reps = ["Kamala Harris", "Gavin Newsom", "Jon Ossoff"], ["JD Vance", "Marco Rubio", "Ron DeSantis", "Ted Cruz", "Somebody New"]
        spelled = {p: src.spellings(x) for p, x in src.definition().items()}
        rows = src.polls_table([ask("a", "2028 Democratic", dems), ask("b", "2028 Democratic", reps), ask("c", "2028 Republican", reps),
                                ask("d", "2028 New Hampshire Democratic", ["All", "New", "Names"])], spelled)
        self.assertEqual({r["source"] for r in rows}, {"votehub:a", "votehub:c", "votehub:d"})

    def test_a_list_cut_short_is_not_believed(self):
        table = lambda n: [{"race": "2028D", "place": "US", "source": f"votehub:{i}"} for i in range(n) for _ in "ab"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "primaries.csv"
            self.assertEqual(src.believable(table(100), path), 100)                 # nothing to compare with
            src._write(path, table(100), ["race", "place", "source"])
            self.assertEqual((src.believable(table(103), path), src.believable(table(95), path)), (103, 95))
            with self.assertRaisesRegex(SystemExit, "lists 60 primary polls, and there were 100"):
                src.believable(table(60), path)

    def test_votehub_questions(self):
        ask = lambda *names, **kw: {"id": "x", "subject": "2028 Democratic", "pollster": "Z", "start_date": "2026-12-01", "end_date": "2026-12-03",
                                    "population": "lv", "sample_size": 500, "answers": [{"choice": n, "pct": 10} for n in names], **kw}
        rows = src.polls_table([ask("A", "B", "Undecided"), ask("A", "B", "Ocasio Cortez", "Someone else", id="y"),
                                ask("A", "B", "C", subject="2028 New Hampshire Democratic"), ask("A", "B", "C", subject="2032 Democratic")],
                               {"D": {src.key("Ocasio-Cortez"): "Ocasio-Cortez"}})
        self.assertEqual({(r["place"], r["source"]) for r in rows}, {("US", "votehub:y"), ("NH", "votehub:x")})
        self.assertIn("Ocasio-Cortez", {r["candidate"] for r in rows})
        # a correction for one party leaves the other's polls alone
        both = [ask("A", "B", "Sarah Huckabee Sanders"), ask("A", "B", "Sarah Huckabee Sanders", id="z", subject="2028 Republican")]
        got = {r["race"]: r["candidate"] for r in src.polls_table(both, {p: src.spellings(x) for p, x in src.definition().items()})
               if "Sanders" in r["candidate"]}
        self.assertEqual(got, {"2028D": "Bernie Sanders", "2028R": "Sarah Huckabee Sanders"})


class TestPast(unittest.TestCase):
    def test_results_tables(self):
        head = ["Dates", "Contest", "Donald Trump", "Ted Cruz", "Total"]
        got = src.parse_results("2016R", [head, ["Feb 1, 2016", "Iowa[B] Binding precinct caucuses", "24% (7 delegates) (45,429 votes)", "28% (8 delegates) (51,666 votes)", "30"],
                                          ["Mar 8, 2016", "Guam", "50%", "50%", ""], ["", "Popular votes", "44%", "25%", ""]])
        self.assertEqual([(c["date"], c["state"], c["caucus"], c["delegates"]) for c in got], [("2016-02-01", "IA", "yes", {"Trump": 7, "Cruz": 8})])
        self.assertAlmostEqual(got[0]["shares"]["Trump"], 100 * 45429 / (45429 + 51666))
        self.assertEqual(src._cell("51.0% 20 delegates 56,243 votes"), (51.0, 56243, 20))
        self.assertEqual(src._cell("Not on ballot"), (None, None, 0))

    def test_known_results(self):
        r = {(k, c["state"], c["caucus"]): c for k, v in src.read_results().items() for c in v}
        nh = r["2016D", "NH", False]
        self.assertEqual((nh["date"], round(nh["shares"]["Sanders"])), ("2016-02-09", 61))
        self.assertEqual(max(r["2020D", "SC", False]["shares"], key=r["2020D", "SC", False]["shares"].get), "Biden")
        self.assertTrue(r["2024R", "IA", True])
        # Washington, D.C. isn't Washington
        for race, winner in (("2008D", "Obama"), ("2008R", "McCain"), ("2012R", "Romney"), ("2016D", "Clinton"), ("2016R", "Rubio"),
                             ("2020D", "Biden"), ("2024R", "Haley")):
            dc = next(c for k, c in r.items() if k[:2] == (race, "DC"))
            self.assertEqual(max(dc["shares"], key=dc["shares"].get), winner, race)
        self.assertEqual([c["date"] for k, c in r.items() if k[:2] == ("2024R", "WA")], ["2024-03-12"])

    def test_the_committed_backtest_is_this_codes(self):
        import yaml
        doc, h = yaml.safe_load(B.OUT.read_text()), B.History()
        for race, look in (("2016R", "eve of Super Tuesday"), ("2008D", "after it")):
            p = {**B.fixed(), **{k: v for k, v in doc["fit"].items() if k not in "DR"}, **doc["fit_without"][race]}
            got = M.play(h.season(race, src.looks(h.results[race])[look]), h.states, p, sims=4000, seed=3)
            self.assertAlmostEqual(got["most"][src.OPEN[race][1]], doc["nomination"]["races"][race][look]["nominee"], delta=0.03)


class Test2028(unittest.TestCase):
    def test_the_definition(self):
        spec, g = src.definition(), validate.Gate()
        validate.check_primaries(g, spec)
        self.assertEqual(g.errors, [])
        self.assertEqual([c["state"] for c in spec["D"]["contests"][:3]], ["SC", "NV", "NH"])
        self.assertEqual([c["state"] for c in spec["R"]["contests"][:4]], ["IA", "NH", "NV", "SC"])
        wrong = copy.deepcopy(spec)
        wrong["D"]["contests"][0]["state"] = "NV"
        g = validate.Gate()
        validate.check_primaries(g, wrong)
        self.assertEqual(len(g.errors), 1, g.errors)

    def test_who_is_out_is_out(self):
        out = nomination.estimate(nomination.load(), Book(Path("no such folder")), "2026-12-21", 400)["parties"]
        for party, spec in src.definition().items():
            names = {c["name"] for c in out[party]["candidates"]}
            self.assertFalse(names & set(spec["out"]))
            self.assertAlmostEqual(sum(c["most"] for c in out[party]["candidates"]) + out[party]["newcomer"], 1.0, places=2)
            self.assertAlmostEqual(out[party]["newcomer"], P["newcomer"], delta=0.01)          # about 400 days out


if __name__ == "__main__":
    unittest.main()
