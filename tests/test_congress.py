"""What the House, Senate and governor models learn from past races: the tables,
the fit, and what the forecast does with it. On 2028's data, so in its own
process. The whole test of the model is `elections backtest --only congress`."""

import csv
import math
import os
import random
import unittest
from collections import Counter
from unittest import mock

os.environ["ELECTION"] = "2028"
import elections.one_thread  # noqa: E402,F401

from elections import paths  # noqa: E402

if paths.ELECTION != "2028":
    raise unittest.SkipTest("run this file by itself (as `make test` does)")

import yaml  # noqa: E402

from elections.model import backtest_congress as B  # noqa: E402
from elections.model import forecast as F  # noqa: E402
from elections.pipeline import congress as src  # noqa: E402
from elections.pipeline import lean  # noqa: E402

PARAMS = F.load_params(paths.ROOT / "data" / "2026")
RATINGS = """<h2><span id="x">Election ratings</span></h2><h3>Latest published ratings for competitive seats</h3>
<table class="wikitable"><tr><th>District</th><th>CPVI</th><th>Incumbent</th><th>Last result</th><th>Cook<br>Nov 7, 2022</th>
<th>IE<br>Nov 3, 2022</th><th>Sabato<br>Nov 7, 2022</th><th>RCP<br>Nov 6, 2022</th><th>Winner</th></tr>
<tr><td>Alaska at-large</td><td>R+8</td><td>Mary Peltola</td><td>51.5% D</td><td>Lean D</td><td>Lean D</td><td>Tossup</td><td>Safe R</td><td>x</td></tr>
<tr><td>New York 3</td><td>D+2</td><td>x</td><td>x</td><td>Lean R (flip)</td><td>Tilt R (flip)</td><td></td><td>Tossup</td><td>x</td></tr></table>"""


def table(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


class TestTables(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.house, cls.state, cls.polls = (table(p) for p in (src.HOUSE, src.STATEWIDE, src.POLLS))
        cls.at = {(r["year"], r["district"]): r for r in cls.house}
        cls.by = {r["id"]: r for r in cls.state}

    def test_results_that_are_known(self):
        for year, district, margin in (("2016", "CA-49", -0.5), ("2018", "GA-06", 1.0), ("2020", "FL-26", -3.4), ("2022", "CO-03", -0.2),
                                       ("2024", "IA-01", -0.2)):
            self.assertAlmostEqual(float(self.at[year, district]["margin"]), margin, delta=0.3, msg=f"{year} {district}")
        for race, margin in (("senate:PA:2022", 5.0), ("senate:TX:2018", -2.6), ("governor:GA:2022", -7.6), ("senate:NE:2024", -6.7),
                             ("governor:VA:2025", 15.0)):
            self.assertAlmostEqual(float(self.by[race]["margin"]), margin, delta=0.8, msg=race)

    def test_none_is_missing_or_wrong(self):
        """Found on December 23, 2026, by reading the tables line by line."""
        # California elects a full term and the rest of one on the same page; the full one counts
        self.assertEqual([self.by[r]["margin"] for r in ("senate:CA:2022", "senate:CA:2024", "governor:NC:2016")], ["22.13", "17.75", "0.22"])
        # of two that the scorecard lacks, and one where it had Wikipedia's typo until December 23
        self.assertEqual([self.at["2026", d]["margin"] for d in ("CA-24", "CA-41", "AL-05")], ["33.2", "35.2", "-6.38"])
        # whoever won the office last time, within its term, is in it now if they run again
        won = {}
        for r in sorted(self.state, key=lambda r: r["year"]):
            side, term = "d" if float(r["margin"]) > 0 else "r", 6 if r["chamber"] == "senate" else 4
            for y, name in won.get((r["chamber"], r["state"]), []):
                if int(r["year"]) - y <= term:
                    for s, flag in (("d", "1"), ("r", "-1")):
                        self.assertTrue(src._surname(r[s]) != name or r["incumbent"] == flag, f"{r['id']}: {r[s]}")
            won.setdefault((r["chamber"], r["state"]), []).append((int(r["year"]), src._surname(r[side])))
        polled = {p["race"] for p in self.polls}
        close = [r["id"] for r in self.state if r["id"] not in polled and abs(float(r["rating"] or 0)) < 2.9]
        self.assertEqual(close, [])                                                 # every race that was in doubt had polls
        self.assertFalse([r["id"] for r in self.state if r["rating"] == ""])

    def test_every_year_is_there(self):
        self.assertEqual({y: 300 < n < 436 for y, n in Counter(r["year"] for r in self.house).items()},
                         {str(y): True for y in src.HOUSE_YEARS})
        self.assertEqual(sorted({r["year"] for r in self.state}), [str(y) for y in src.DAY])
        self.assertEqual(len(self.at), len(self.house))
        self.assertEqual(len(self.by), len(self.state))
        self.assertFalse([r for r in self.house if r["district"].startswith("LA")])

    def test_last_time(self):
        self.assertEqual(self.at["2024", "NY-19"]["last"], "")                      # new lines
        self.assertEqual(self.at["2024", "CO-08"]["last"], "same")                  # Caraveo again
        self.assertEqual(self.at["2026", "CO-08"]["last"], "same")                  # Evans, who beat her
        self.assertEqual(self.at["2024", "MI-08"]["last"], "other")                 # Kildee retired
        self.assertEqual(self.by["senate:WI:2024"]["last"], "senate:WI:2018")
        self.assertEqual(self.by["governor:VT:2024"]["last"], "governor:VT:2022")
        self.assertEqual(self.by["senate:PA:2022"]["last"], "")                     # an open seat

    def test_polls_are_from_the_campaign(self):
        self.assertTrue(all(src.in_time(p) for p in self.polls))
        races = set(self.by) | {f"house:{r['district']}:2026" for r in self.house} | {f"generic:{y}" for y in src.DAY}
        strays = {p["race"] for p in self.polls} - races
        self.assertLess(len(strays), 12, strays)                                    # 2026's races that weren't a D against an R

    def test_names_of_districts(self):
        self.assertEqual([src._district(x) for x in ("New York 19", "Alaska at-large", "Guam at-large", "North Dakota at-large*")],
                         ["NY-19", "AK-AL", None, "ND-AL"])
        self.assertEqual([src.label("FL", d) for d in ("1", "01", "00", "at-large")], ["FL-01", "FL-01", "FL-AL", "FL-AL"])

    def test_house_ratings(self):
        with mock.patch.object(src.wiki, "fetch_page", lambda *a, **k: {"html": RATINGS}):
            got = src.house_ratings(2022)
        self.assertEqual({k: round(v, 3) for k, v in got.items()}, {"AK-AL": 0.667, "NY-03": -0.75})      # RCP isn't one of the three

    def test_the_sheets_dont_start_in_the_same_column(self):
        for blank in (0, 1):
            pad = "," * blank
            text = f",,,{pad}2024,,,,,,,2020\n,,,{pad}Harris,Trump,Total,H %,T %,Margin,,Biden,Trump,Total\n" \
                   f"AK-AL,Nick Begich,(R),{pad}\"140,026\",\"184,458\",\"338,177\",41%,55%,-13%,,\"153,778\",\"189,951\",\"357,569\"\n"
            with mock.patch("builtins.open", mock.mock_open(read_data=text)):
                d = lean.read_downballot("x")["AK-AL"]
            self.assertEqual([d[k] for k in ("d24", "r24", "t24", "d20", "r20", "t20")], [140026, 184458, 338177, 153778, 189951, 357569])


def made_up(years=(2018, 2020, 2022, 2024), n=250, seed=5):
    """House races that follow the formula exactly as it is meant."""
    rng, rows, before = random.Random(seed), [], {}
    level = dict(zip(years, (7.0, 1.0, -1.0, 4.0)))
    for y in years:
        now = {}
        for i in range(n):
            lean_, inc, money = rng.uniform(-40, 40), rng.choice((-1, 0, 1)), rng.uniform(-6, 6)
            if i in before:
                lean_ = before[i]["lean"]
            usual = lambda lv, a, b: lv + 0.9 * lean_ + 2.5 * a + 1.0 * max(-4, min(4, b))
            was = before.get(i)
            gone = was["margin"] - usual(level[was["year"]], was["incumbent"], was["money"]) if was else 0.0
            who = rng.choice(("same", "other"))
            m = usual(level[y], inc, money) + {"same": 0.5, "other": 0.2}[who] * gone + rng.gauss(0, 4)
            now[i] = {"id": f"house:{i}:{y}", "chamber": "house", "year": y, "margin": m, "lean": lean_, "incumbent": inc, "money": money,
                      "rating": None, "was": was, "who": who}
        rows += now.values()
        before = now
    return rows, level


class TestFit(unittest.TestCase):
    def test_the_formula_is_found_again(self):
        rows, level = made_up()
        f = B.formula(rows, 2028, None)
        self.assertAlmostEqual(f["lean_coef"], 0.9, delta=0.02)
        self.assertAlmostEqual(f["incumbency"], 2.5, delta=0.5)
        self.assertAlmostEqual(f["money_coef"], 1.0, delta=0.15)
        self.assertAlmostEqual(f["comes_back"]["same"], 0.5, delta=0.12)
        self.assertAlmostEqual(f["comes_back"]["other"], 0.2, delta=0.12)
        for y, v in level.items():
            self.assertAlmostEqual(f["level"][y], v, delta=0.9)

    def test_the_sizes_of_the_errors_are_found_again(self):
        rng, rows, at = random.Random(2), [], {}
        for i in range(1600):
            c = "senate" if i % 2 else "house"
            truth, y = rng.uniform(-15, 15), 2018 + 2 * (i % 5)
            say = truth + rng.gauss(0, 5)                                # ratings, 5 points off
            x = {"id": f"{c}:{i}:{y}", "chamber": c, "year": y, "margin": truth, "miss": rng.gauss(0, 7), "knew": False,
                 "rating": max(-2.7, min(2.7, say / 5.5))}
            at[x["id"]] = {"margin": truth + rng.gauss(0, math.sqrt(8 ** 2 / 4 + 1)), "n_eff": 4.0, "var": 1.0}
            rows.append(x)
        e = B.errors(rows, at, 2028, 0.0)
        self.assertAlmostEqual(e["per_poll"], 8, delta=1.6)
        self.assertAlmostEqual(e["own"]["house", False], 7, delta=1.4)
        self.assertAlmostEqual(e["own"]["senate", False], 7, delta=1.4)
        self.assertTrue(3.5 < e["rating"] < 7, e["rating"])

    def test_the_year_left_out_has_no_say(self):
        """Its results can be anything: the fit that will forecast it stays the same."""
        campaigns = {y: {"polled": {}, "nat": {"environment": {"mu": m}}} for y, m in
                     zip(B.YEARS, (-2.7, 0.7, 7.9, 7.8, -0.2, 0.4, 9.4))}
        past = B.Past()
        for x in past.races.values():
            if x["chamber"] != "house":                                  # stand-ins for the averages, which take a while
                campaigns.setdefault(x["year"], {"polled": {}, "nat": None})["polled"][x["id"]] = {"margin": x["lean"] / 2, "n_eff": 3.0, "var": 2.0}
        at = B.eves(campaigns)
        before = B.fit(past, at, PARAMS, 2020)
        rng = random.Random(1)
        for i, x in past.races.items():
            if x["year"] == 2020:
                x["margin"] = rng.uniform(-90, 90)
                at.pop(i, None)
        self.assertEqual(B.fit(past, at, PARAMS, 2020), before)
        self.assertNotEqual(B.fit(past, B.eves(campaigns), PARAMS, 2022)["fit"]["house"], before["fit"]["house"])


class TestForecast(unittest.TestCase):
    """What the forecast does with it."""

    def setUp(self):
        self.params = F.overlay(PARAMS, {
            "house": {"lean_coef": 0.9, "incumbency": 3.0, "money_coef": 1.0, "money_cap": 4.0, "freshman_bonus": 0.0, "levels": {2026: 10.0},
                      "comes_back": {"same": 0.5, "other": 0.2}, "sd_fundamentals": 8.0, "sd_fundamentals_last_time": 5.0},
            "ratings": {"own_level": True, "sd": 5.0, "k": {"house": 0.8, "statewide": 1.0}}})
        self.race = {"id": "house:OH-09", "chamber": "house", "state": "OH", "lean": -10, "inc_party": "D", "inc_running": "yes", "d_side": "D"}

    def test_what_comes_back(self):
        plain = F.fundamentals(self.race, 2.0, self.params, {})
        self.assertAlmostEqual(plain["mu"], 2.0 - 9.0 + 3.0)
        self.assertEqual(plain["sd"], 8.0)
        # expected in 2026: 10 - 9 + 3 + 4 (money, capped) = 8; it was 14, so 6 better
        last = {**self.race, "last_margin": "14", "last_year": "2026", "last_inc": "1", "last_money": "7.5", "last_who": "same"}
        got = F.fundamentals(last, 2.0, self.params, {})
        self.assertAlmostEqual(got["mu"], plain["mu"] + 3.0)
        self.assertEqual((got["sd"], got["parts"]["last_time"]), (5.0, 3.0))
        self.assertAlmostEqual(F.fundamentals({**last, "last_who": "other"}, 2.0, self.params, {})["mu"], plain["mu"] + 1.2)
        for blank in ({"last_margin": ""}, {"last_year": "2012"}):                  # not contested; a year nobody measured
            self.assertEqual(F.fundamentals({**last, **blank}, 2.0, self.params, {}), plain)

    def test_ratings_rank_races_and_leave_the_mood_to_the_polls(self):
        """Raters five points too kind to one party everywhere change nothing."""
        def estimate(mood):
            races = [{**self.race, "id": f"house:OH-{i:02d}", "lean": lean_, "inc_running": "no"} for i, lean_ in enumerate((-6, -2, 2, 6), 1)]
            rated = {r["id"]: [{"rater": "Cook", "scale": s + mood, "label": "", "asof": ""}] for r, s in zip(races, (-1.0, 1.0, 0.0, 1.0))}
            inp = {"races": races, "polls": {}, "generic": [], "ratings": rated, "finance": {}, "quality": {}}
            nat = {"environment": {"mu": 0.0}, "series": {}}
            return F.estimate_races(inp, "2028-11-01", self.params, F.P.Adjustments(), nat)
        fair, kind = estimate(0.0), estimate(0.5)
        for r in fair["detail"]:
            a, b = (x["detail"][r]["versions"]["deluxe"]["mu"] for x in (fair, kind))
            self.assertAlmostEqual(a, b, delta=0.25, msg=r)
        self.assertLess(kind["levels"]["house"], fair["levels"]["house"] - 1.5)
        mu = {r: x["versions"] for r, x in fair["detail"].items()}
        self.assertGreater(mu["house:OH-02"]["deluxe"]["mu"], mu["house:OH-02"]["classic"]["mu"])      # better rated than it leans

    def test_safe_says_nothing_past_its_own_mark(self):
        safe, tilt = {"mu": 18.0, "scale": 3.0}, {"mu": 2.0, "scale": 0.5}
        self.assertFalse(F.says_more(safe, {"mu": 35.0}))
        self.assertTrue(F.says_more(safe, {"mu": 9.0}))
        self.assertTrue(F.says_more(safe, {"mu": -25.0}))
        self.assertTrue(F.says_more(tilt, {"mu": 35.0}))

    def test_2026s_recipe_has_none_of_it(self):
        self.assertFalse(F.own_level(PARAMS))
        self.assertNotIn("levels", PARAMS["house"])
        last = {**self.race, "last_margin": "14", "last_year": "2026", "last_who": "same"}
        self.assertEqual(F.fundamentals(last, 2.0, PARAMS, {}), F.fundamentals(self.race, 2.0, PARAMS, {}))

    def test_the_fit_is_what_the_forecast_uses(self):
        fitted = yaml.safe_load(B.OUT.read_text())["fit"]
        params = F.load_params()
        for part, values in fitted.items():
            for name, v in values.items():
                self.assertEqual(params[part][name], {"value": v, "basis": "fit"}, f"{part} {name}")
        for part, name in (("house", "translation_sd"), ("polls", "sd_per_poll"), ("national", "sd"), ("governor", "sd_fundamentals_last_time")):
            self.assertIn(name, fitted[part])


class TestReplay(unittest.TestCase):
    def test_only_what_was_known_three_days_before(self):
        inp = B.Past().inputs(2022)
        ends = [p.end for ps in [*inp["polls"].values(), inp["generic"]] for p in ps]
        self.assertEqual(B.eve(2022), "2022-11-05")
        self.assertLessEqual(max(ends), "2022-11-05")
        self.assertGreater(min(ends), "2022-03-01")
        pa = next(r for r in inp["races"] if r["id"] == "senate:PA:2022")
        self.assertNotIn("margin", pa)
        self.assertFalse([r for r in inp["races"] if int(r.get("last_year") or 0) >= 2022])


if __name__ == "__main__":
    unittest.main()
