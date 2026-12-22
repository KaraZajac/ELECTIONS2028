"""The conditioned forecast's engine (model/live.py)."""

import unittest

import numpy as np

from elections.model import live as L
from elections.pipeline import livefeed
from tests import sealed

SIM = livefeed._sim(sealed.forecast(), livefeed.race_rows())


class TestT(unittest.TestCase):
    def test_cdf(self):
        # textbook quantiles: t(6) 0.975 = 2.447, t(5) 0.95 = 2.015, t(3) 0.9 = 1.638
        for nu, z, p in ((6, 2.447, 0.975), (5, 2.015, 0.95), (3, 1.638, 0.9), (4, 0.0, 0.5)):
            self.assertAlmostEqual(float(L.t_cdf(np.array(z), nu)), p, places=3)
            self.assertAlmostEqual(float(L.t_cdf(np.array(-z), nu)), 1 - p, places=3)

    def test_stream_is_ours(self):
        # the same seed gives the same draws (raw PCG64 bits, no numpy sampler)
        a, b = L._t_unit(5, 1, 6, (3, 4)), L._t_unit(5, 1, 6, (3, 4))
        self.assertTrue(np.array_equal(a, b))
        z = L._normals(1, 0, (200_000,))
        self.assertAlmostEqual(float(z.mean()), 0, delta=0.01)
        self.assertAlmostEqual(float(z.std()), 1, delta=0.01)
        t = L._t_unit(2, 0, 6, (200_000,))
        self.assertAlmostEqual(float(t.std()), 1, delta=0.03)       # unit variance


class TestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eng = L.Engine(SIM)

    def test_no_calls_is_the_forecast(self):
        out = self.eng.run({}, n=8000, seed=1)
        self.assertGreater(out["ess"], 6000)
        for c in ("house", "senate", "governor"):
            self.assertAlmostEqual(out["chambers"][c]["p_control"]["D"], SIM["reference"]["deluxe"][c]["D"],
                                   delta=0.03, msg=c)

    def test_everything_called(self):
        # every race called for the D-side: control is certain, and seats add up
        calls = {r["id"]: "D" for r in SIM["races"] if not r["fixed"]}
        out = self.eng.run(calls, n=500, seed=2)
        self.assertAlmostEqual(out["chambers"]["house"]["p_control"]["D"], 1.0, places=9)
        # D-bloc seats: every D-side that is a Democrat (Alaska's D-side is an independent)
        dems = sum(1 for r in SIM["races"] if r["chamber"] == "house"
                   and ((not r["fixed"] and r["d_side"] == "D") or r["fixed"] == "D"))
        self.assertEqual(out["chambers"]["house"]["seats"]["p50"], dems)
        self.assertTrue(all(out["races"][rid] == 1.0 for rid in calls))

    def test_calls_move_the_rest(self):
        # Republicans sweeping the close House seats makes every chamber harder for Democrats
        close = [r["id"] for r in SIM["races"] if r["chamber"] == "house" and not r["fixed"]
                 and abs(r["mu"]["deluxe"]) < 4]
        base = self.eng.run({}, n=6000, seed=3)
        swept = self.eng.run({rid: "R" for rid in close}, n=6000, seed=3)
        for c in ("house", "senate", "governor"):
            self.assertLess(swept["chambers"][c]["p_control"]["D"], base["chambers"][c]["p_control"]["D"] - 0.05, c)
        self.assertGreater(swept["ess"], 300)
        # and the races still out follow: the uncalled Senate races lean further right
        out = [r["id"] for r in SIM["races"] if r["chamber"] == "senate" and not r["fixed"]]
        before = sum(base["races"][rid] for rid in out)
        after = sum(swept["races"][rid] for rid in out)
        self.assertLess(after, before - 0.5)

    def test_deterministic(self):
        calls = {"senate:ME": "R", "house:PA-07": "D"}
        a, b = self.eng.run(calls, n=3000, seed=4), self.eng.run(calls, n=3000, seed=4)
        self.assertEqual(a["chambers"], b["chambers"])


if __name__ == "__main__":
    unittest.main()
