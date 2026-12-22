"""The presidential race: the estimate of every state at once, the electoral
votes, and what hangs on them. On 2028's contests, so in its own process."""

import csv
import os
import unittest
from unittest import mock

os.environ["ELECTION"] = "2028"
import elections.one_thread  # noqa: E402,F401

import numpy as np  # noqa: E402

from elections import paths  # noqa: E402

if paths.ELECTION != "2028":
    raise unittest.SkipTest("run this file by itself (as `make test` does)")

from elections.election import election  # noqa: E402
from elections.model import backtest_president as B  # noqa: E402
from elections.model import electoral_map  # noqa: E402
from elections.model import forecast as F  # noqa: E402
from elections.model import president as Q  # noqa: E402
from elections.model.simulate import Chamber, Race, Shared, simulate  # noqa: E402
from elections.pipeline import fetch  # noqa: E402
from elections.pipeline import president as src  # noqa: E402

with open(src.CONTESTS, newline="") as _f:
    ROWS = list(csv.DictReader(_f))
PARAMS = {k: F._v(F.load_params(), "president", k) for k in ("prior_sd", "swing", "polls")}


def poll(margin, n_eff=6.0, var=2.0):
    return {"margin": margin, "var": var, "n_eff": n_eff}


class TestEstimate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Q.Contests(ROWS)

    def at(self, joint, contest):
        return float(joint.mu[self.c.index[contest]])

    def test_the_contests(self):
        c = self.c
        self.assertEqual((len(c.ids), int(c.votes.sum()), len(c.units)), (56, 538, 54))     # ME and NE are their districts
        self.assertAlmostEqual(float(c.share.sum()), 1.0)
        self.assertTrue(np.allclose(c.whole.sum(axis=1), 1.0))
        self.assertAlmostEqual(float(c.share @ c.lean), 0.0)
        me = c.whole[c.index["ME"], [c.units.index(c.index[d]) for d in ("ME-01", "ME-02")]]
        self.assertAlmostEqual(float(me @ [c.lean[c.index[d]] for d in ("ME-01", "ME-02")]), float(c.lean[c.index["ME"]]))

    def test_swings_cancel_out_across_the_nation(self):
        cov = self.c.around_the_nation(**PARAMS["swing"])
        self.assertTrue(np.allclose(cov, cov.T))
        self.assertLess(float(self.c.share @ cov @ self.c.share), 1e-9)
        self.assertGreater(np.linalg.eigvalsh(cov).min(), -1e-8)

    def test_without_polls_the_past_stands(self):
        j = Q.estimate(self.c, None, {}, PARAMS, 100)
        self.assertTrue(np.allclose(j.mu, self.c.lean))
        self.assertAlmostEqual(j.nation[0], 0.0)
        self.assertAlmostEqual(j.nation[1], PARAMS["prior_sd"])

    def test_a_poll_speaks_for_states_with_similar_voters(self):
        even = Q.estimate(self.c, poll(0, 40, 0), {"WI": poll(self.at(Q.estimate(self.c, None, {}, PARAMS, 0), "WI"))}, PARAMS, 1)
        up = Q.estimate(self.c, poll(0, 40, 0), {"WI": poll(self.at(even, "WI") + 8)}, PARAMS, 1)
        moved = {s: self.at(up, s) - self.at(even, s) for s in ("WI", "MN", "IA", "GA", "CA")}
        self.assertGreater(moved["WI"], 3)
        self.assertGreater(min(moved["MN"], moved["IA"]), 0.5)           # like Wisconsin
        self.assertGreater(min(moved["MN"], moved["IA"]), max(moved["GA"], moved["CA"]) + 0.5)

    def test_a_national_lead_is_worth_less_than_it_looks(self):
        eve, early = (Q.estimate(self.c, poll(8, 40, 0), {}, PARAMS, d) for d in (1, 150))
        self.assertTrue(8 * 0.6 < eve.nation[0] < 8 * 0.85, eve.nation)
        self.assertLess(early.nation[0], eve.nation[0])                  # and still less early on
        self.assertGreater(early.nation[1], eve.nation[1])
        other = Q.estimate(self.c, poll(-8, 40, 0), {}, PARAMS, 1)
        self.assertAlmostEqual(other.nation[0], -eve.nation[0], places=6)     # for either side

    def test_lite_takes_the_polls_word(self):
        polls = {"FL": poll(6, 10, 1)}
        lite, classic = (Q.estimate(self.c, poll(0, 40, 0), polls, PARAMS, 1, ignore_past_where_polled=x) for x in (True, False))
        self.assertGreater(self.at(lite, "FL"), self.at(classic, "FL"))
        self.assertLess(self.at(lite, "FL"), 6.5)

    def test_a_split_state_is_its_districts_in_every_draw(self):
        rng = np.random.default_rng(1)
        m, _ = Q.estimate(self.c, poll(2, 40, 0), {"ME-02": poll(-9), "NE": poll(-18)}, PARAMS, 20).draw(rng.standard_normal(500), rng)
        for st, parts in (("ME", ("ME-01", "ME-02")), ("NE", ("NE-01", "NE-02", "NE-03"))):
            i, ds = self.c.index[st], [self.c.index[d] for d in parts]
            w = self.c.whole[i, [self.c.units.index(d) for d in ds]]
            self.assertTrue(np.allclose(m[:, i], m[:, ds] @ w, atol=1e-5), st)


def certain(margins: dict, votes: dict) -> tuple[list[Race], Q.Joint]:
    """Contests with no uncertainty, for the counting rules."""
    ids, n = list(margins), len(margins)
    j = Q.Joint(ids=ids, mu=np.array([margins[k] for k in ids], float), sd=np.zeros(n), loading=np.zeros(n),
                root=np.zeros((n, n)) + 1e-12, share=np.full(n, 1 / n), nation=(0.0, 1.0))
    return [Race(f"president:{k}", "president", k[:2], votes=votes[k]) for k in ids], j


class TestSimulate(unittest.TestCase):
    PRESIDENT = {"president": Chamber("president", majority=270)}

    def test_votes_not_states_win(self):
        races, j = certain({"CA": 20, "TX": -3, "FL": -9, "OH": -12}, {"CA": 280, "TX": 100, "FL": 90, "OH": 68})
        out = simulate(races, Shared(), self.PRESIDENT, n_sims=50, seed=1, president=j)
        c = out["chambers"]["president"]
        self.assertEqual((c["d_seats_p50"], c["p_control"]["D"]), (280, 1.0))
        self.assertEqual(out["races"]["president:CA"]["tipping"]["president"], 1.0)
        self.assertEqual((out["president"]["p_popular"]["R"], out["president"]["p_popular_only"]["R"]), (1.0, 1.0))
        self.assertAlmostEqual(out["president"]["popular_vote"]["mean"], -1.0)      # the average of the four

    def test_the_tipping_point_carries_the_270th_vote(self):
        races, j = certain({"CA": 30, "NY": 12, "PA": 1, "TX": -2}, {"CA": 200, "NY": 60, "PA": 20, "TX": 258})
        out = simulate(races, Shared(), self.PRESIDENT, n_sims=20, seed=1, president=j)
        self.assertEqual(out["races"]["president:PA"]["tipping"]["president"], 1.0)
        self.assertAlmostEqual(out["president"]["d_lead_needed"]["p50"], (30 + 12 + 1 - 2) / 4 - 1)

    def test_a_tie_goes_to_the_new_house_by_state(self):
        races, j = certain({"CA": 5, "TX": -5}, {"CA": 269, "TX": 269})
        states = sorted(set(election.president["votes"]) - {"DC"})
        for d_states, want in ((26, "D"), (24, "R"), (25, "unclear")):
            seats = [Race(f"house:{s}-{k}", "house", s, fixed="D" if i < d_states else "R")
                     for i, s in enumerate(states) for k in range(1 if s != "CA" else 40)]
            out = simulate(seats + races, Shared(), {"house": Chamber("house", majority=60), **self.PRESIDENT},
                           n_sims=20, seed=1, president=j)
            self.assertEqual(out["chambers"]["president"]["p_control"][want], 1.0, d_states)
            self.assertEqual(out["president"]["p_no_majority"], 1.0)

    def test_the_winner_breaks_a_senate_tie(self):
        ch = {**self.PRESIDENT, "senate": Chamber("senate", {"D": 49, "R": 49}, majority=51, tie_breaker="president")}
        seats = [Race("senate:NV", "senate", "NV", fixed="D"), Race("senate:WI", "senate", "WI", fixed="R")]
        for ca, want in ((5, "D"), (-5, "R")):
            races, j = certain({"CA": ca, "TX": -ca}, {"CA": 300, "TX": 238})
            out = simulate(seats + races, Shared(), ch, n_sims=20, seed=1, president=j)
            self.assertEqual(out["chambers"]["senate"]["p_control"][want], 1.0)
        out = simulate(seats, Shared(), {"senate": ch["senate"]}, n_sims=20, seed=1)      # no such race: nobody breaks it
        self.assertEqual(out["chambers"]["senate"]["p_control"]["unclear"], 1.0)

    def test_senate_races_go_with_their_state_and_governors_dont(self):
        c = Q.Contests(ROWS)
        j = Q.estimate(c, poll(0, 40, 0), {}, PARAMS, 1)
        races = [Race(f"president:{r['id']}", "president", r["state"], votes=int(r["votes"])) for r in ROWS]
        extra = [Race(f"{ch}:{s}", ch, s, mu=0.0, sd=0.5) for s in ("OH", "IA", "NC") for ch in ("senate", "governor")]
        shared = Shared(sd_national=0.01, sd_region=1.5, sd_state=1.8, with_state={"senate": 0.6, "governor": 0.0})
        # the state's own presidential error, pushed up: do the others follow?
        k = [i for i, i_ in enumerate(c.ids) if i_ in ("OH", "IA", "NC")]
        calm = simulate(extra + races, shared, {"senate": Chamber("senate", majority=2), "governor": Chamber("governor", majority=2),
                                                **self.PRESIDENT}, n_sims=20000, seed=4, president=j)
        for s in ("OH", "IA", "NC"):                                      # same spread either way
            a, b = (calm["races"][f"{ch}:{s}"]["margin_sd"] for ch in ("senate", "governor"))
            self.assertAlmostEqual(a, b, delta=0.12)

        class Pushed:                                                     # every draw 10 points up in those states
            ids, root, share = j.ids, j.root, j.share

            @staticmethod
            def draw(z, rng):
                m, away = j.draw(z, rng)
                away[:, k] += 10
                return m, away
        up = simulate(extra + races, shared, {"senate": Chamber("senate", majority=2), "governor": Chamber("governor", majority=2),
                                              **self.PRESIDENT}, n_sims=4000, seed=4, president=Pushed)
        for s in ("OH", "IA", "NC"):
            self.assertGreater(up["races"][f"senate:{s}"]["margin_mean"], 3)
            self.assertAlmostEqual(up["races"][f"governor:{s}"]["margin_mean"], 0, delta=0.3)

    def test_the_estimate_must_be_of_these_contests(self):
        races, j = certain({"CA": 5, "TX": -5}, {"CA": 300, "TX": 238})
        with self.assertRaises(ValueError):
            simulate(races[::-1], Shared(), self.PRESIDENT, n_sims=5, seed=1, president=j)


class TestBacktest(unittest.TestCase):
    def test_the_committed_scores_are_this_codes(self):
        """The forecasts of 2016 and 2024 by a model that never saw them."""
        import yaml
        doc = yaml.safe_load(B.OUT.read_text())
        h = B.History()
        for y, days in ((2016, 1), (2024, 30)):
            rng = np.random.default_rng(10 * y + days)
            j = B.forecast(h, y, days, doc["fit_without"][y])
            g = B.grade(h, y, j.draw(B.fat_tailed(rng, B.SIMS, 5), rng)[0])
            self.assertAlmostEqual(g["p_d"], doc["elections"][y][days]["p_d"], delta=0.01)

    def test_our_averages_match_the_known_misses(self):
        """The final national average against the result: 2016, 2020 and 2024
        overstated the Democrat, 2012 understated him."""
        h = B.History()
        miss = {y: h.nation[y] - h.polls[y, 1]["US"]["margin"] for y in src.DATES}
        self.assertGreater(miss[2012], 1)
        self.assertLess(max(miss[2016], miss[2020], miss[2024]), -2)


class TestMap(unittest.TestCase):
    def test_before_any_polls(self):
        with mock.patch.object(electoral_map, "SIMS", 20_000):
            out = electoral_map.build(ROWS, F.load_params(), seed=1)
        wins = [v["D"] for v in out["d_wins_at_national_margin"].values()]
        self.assertEqual(wins, sorted(wins))
        self.assertEqual([int(k) for k in out["d_wins_at_national_margin"]], out["margins"])
        by = {c["id"]: c for c in out["contests"]}
        self.assertEqual((len(by), by["NE-02"]["state"], sum(c["votes"] for c in by.values())), (56, "NE", 538))
        for c in by.values():                                             # a better night never costs anyone a state
            self.assertEqual(c["p"], sorted(c["p"]), c["id"])
            self.assertEqual(len(c["p"]), 17)
        self.assertTrue(by["DC"]["p"][0] > 0.99 > 0.6 > by["PA"]["p"][8] > 0.3 > 0.01 > by["WY"]["p"][-1])
        self.assertTrue(0 < out["d_lead_needed"]["p50"] < 3)              # it leaned Republican in 2020 and a little in 2024
        self.assertIn("PA", list(out["tipping"])[:4])


class TestPipeline(unittest.TestCase):
    def test_contest_names(self):
        for text, want in {"": "US", "U.S.": "US", "--": "US", "PA": "PA", "Pennsylvania": "PA", "Maine CD-2": "ME-02",
                           "Nebraska 2": "NE-02", "District of Columbia": "DC", "Puerto Rico": ""}.items():
            self.assertEqual(src._contest(text), want, text)

    def test_a_key_is_never_shown(self):
        self.assertEqual(fetch.public("https://api.census.gov/data?get=A&for=state:*&key=abc123"),
                         "https://api.census.gov/data?get=A&for=state:*&key=…")
        self.assertEqual(fetch.public("https://x.org/?key=abc&b=1"), "https://x.org/?key=…&b=1")
        self.assertEqual(fetch.public("https://x.org/?monkey=abc"), "https://x.org/?monkey=abc")


if __name__ == "__main__":
    unittest.main()
