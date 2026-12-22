"""The code still makes the forecast sealed on Election Day 2026: every input,
estimate and probability, digit for digit. About half a minute."""

import json
import unittest

import numpy as np

from elections.election import election
from elections.model import forecast as F
from tests import sealed

# numpy keeps its raw random bits the same from version to version, but not
# its samplers. These are numpy 2.5's draws: if a later version's differ, so
# will the simulations, and only by simulation noise.
STREAM = [-0.7867876108799, 1.2244438332753511, -0.31194932819017573, 0.30383536777881237]


def same_stream() -> bool:
    rng = np.random.default_rng(2026)
    return np.allclose([*rng.standard_t(5, 2), *rng.standard_normal(2)], STREAM, rtol=1e-12, atol=0)


class TestSealed(unittest.TestCase):
    maxDiff = 2000

    def test_the_forecast_of_record(self):
        want = sealed.forecast()
        inp, params = F.load_inputs(), F.load_params()
        got = F.run(inp, want["asof"], params, sims=want["n_sims"], seed=election.seed)
        got = json.loads(json.dumps({k: got[k] for k in ("national", "adjustments", "detail", "versions")}))
        self.assertEqual((election.seed, election.model), (want["seed"], want["model"]))
        for part in ("national", "adjustments"):
            self.assertEqual(got[part], want[part], part)
        self.assertEqual(got["detail"].keys(), want["detail"].keys())
        for rid, d in want["detail"].items():
            self.assertEqual(got["detail"][rid], d, rid)
        for v, theirs in want["versions"].items():
            ours = got["versions"][v]
            if same_stream():
                for c, ch in theirs["chambers"].items():
                    self.assertEqual(ours["chambers"][c], ch, f"{v} {c}")
                for rid, r in theirs["races"].items():
                    self.assertEqual(ours["races"][rid], r, f"{v} {rid}")
                self.assertEqual(ours, theirs, v)
            else:
                for c, ch in theirs["chambers"].items():
                    self.assertAlmostEqual(ours["chambers"][c]["p_control"]["D"], ch["p_control"]["D"],
                                           delta=0.01, msg=f"{v} {c}")
                for rid, r in theirs["races"].items():
                    self.assertAlmostEqual(ours["races"][rid]["p_d_side"], r["p_d_side"], delta=0.015,
                                           msg=f"{v} {rid}")


if __name__ == "__main__":
    unittest.main()
