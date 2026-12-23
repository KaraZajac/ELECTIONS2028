"""The seats that are up in 2028: reading who holds them, how each went last time,
and what new district lines change. On 2028's data, so in its own process."""

import contextlib
import csv
import datetime as dt
import io
import os
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest import mock

os.environ["ELECTION"] = "2028"
from elections import paths  # noqa: E402

if paths.ELECTION != "2028":
    raise unittest.SkipTest("run this file by itself (as `make test` does)")

from elections.election import election  # noqa: E402
from elections.model import forecast as F  # noqa: E402
from elections.pipeline import congress, lean, seats, validate  # noqa: E402

UNKNOWN = "<td>Incumbent&#8217;s intent unknown</td><td>TBD</td>"
HOUSE = f"""<h2><span id="x">Georgia</span></h2><table class="wikitable">
<tr><th colspan=2>District</th><th colspan=4>Incumbent</th><th rowspan=2>Candidates</th></tr>
<tr><th>Location</th><th>2026 PVI</th><th>Member</th><th>Party</th><th>First elected</th><th>Status</th></tr>
<tr><td>Georgia 2</td><td>D+4</td><td>Sanford Bishop</td><td>Democratic</td><td>1992</td>{UNKNOWN}</tr>
<tr><td rowspan=2>Georgia 6</td><td rowspan=2>TBD</td><td>Lucy McBath</td><td>Democratic</td><td>2018</td>{UNKNOWN}</tr>
<tr><td>Rich McCormick<br><small>Redistricted from the 7th district</small></td><td>Republican</td><td>2022</td>{UNKNOWN}</tr>
<tr><td>Georgia 13</td><td>TBD</td><td colspan=3>None (new seat)</td><td>New member to be elected</td><td>TBD</td></tr></table>
<h2><span id="y">Minnesota</span></h2><table class="wikitable">
<tr><th colspan=2>District</th><th colspan=4>Incumbent</th><th rowspan=2>Candidates</th></tr>
<tr><th>Location</th><th>2026 PVI</th><th>Member</th><th>Party</th><th>First elected</th><th>Status</th></tr>
<tr><td>Minnesota 3</td><td>D+11</td><td>TBD</td><td>TBD</td><td>2027 (special)</td>{UNKNOWN}</tr>
<tr><td>Minnesota 4</td><td>D+18</td><td>Betty McCollum</td><td>DFL</td><td>2000</td><td>Incumbent retiring</td><td>TBD</td></tr>
<tr><td>Minnesota 5</td><td>D+9</td><td>Vac&#173;ant</td><td>Democratic</td><td>2018</td><td>Incumbent resigned</td><td>TBD</td></tr></table>
<h2><span id="z">Non-voting delegates</span></h2><table class="wikitable">
<tr><th>Location</th><th>Member</th><th>Party</th><th>First elected</th><th>Status</th><th>Candidates</th></tr>
<tr><td>Guam at-large</td><td>James Moylan</td><td>Republican</td><td>2022</td>{UNKNOWN}</tr></table>"""
SENATE = f"""<h2><span id="r">Race summary</span></h2><h3>Special elections during the preceding Congress</h3><table class="wikitable">
<tr><th rowspan=2>State</th><th colspan=3>Incumbent</th><th rowspan=2>Status</th><th rowspan=2>Candidates</th></tr>
<tr><th>Senator</th><th>Party</th><th>Electoral history</th></tr>
<tr><td>Tennessee<br>(Class 1)</td><td>To be appointed</td><td>Republican</td><td>TBD (appointed)</td><td>Interim appointee's intent unknown</td><td>x</td></tr></table>
<h3>Elections leading to the next Congress</h3><table class="wikitable">
<tr><th rowspan=2>State</th><th colspan=4>Incumbent</th><th rowspan=2>Results</th><th rowspan=2>Candidates</th></tr>
<tr><th>Senator</th><th></th><th>Electoral history</th><th>Last race</th></tr>
<tr><td>Florida</td><td>Ashley Moody</td><td>Republican</td><td>2025 (appointed)<br>2026 (special)</td><td>50.9% R</td>{UNKNOWN}</tr>
<tr><td>Ohio</td><td>Sherrod Brown</td><td>Democratic</td><td>2006<br>2024 (lost)<br>2026 (special)</td><td>50.01% D</td><td>Incumbent running</td><td>x</td></tr></table>"""


def seat(race, incumbent="", party="", running="yes"):
    chamber, place = race.split(":")
    return {"id": race, "chamber": chamber, "state": place[:2], "label": place, "incumbent": incumbent, "inc_party": party, "inc_running": running}


def last(race, *who, moved=()):
    x = seat(race, *who)
    seats.last_time([x], set(moved))
    return {k: x.get(f"last_{k}") for k in ("year", "margin", "inc", "who", "d", "r")}


class TestWhoHoldsIt(unittest.TestCase):
    def test_house(self):
        got = seats.holders("house", {"html": HOUSE})
        self.assertEqual(sorted(got), ["house:GA-02", "house:GA-06", "house:GA-13", "house:MN-03", "house:MN-04", "house:MN-05"])      # no delegates
        rows = {race: seats.row(race, who) for race, who in got.items()}
        self.assertEqual({r.split(":")[1]: (x["incumbent"], x["inc_party"], x["inc_running"], x["first_elected"]) for r, x in rows.items()}, {
            "GA-02": ("Sanford Bishop", "D", "yes", "1992"), "GA-06": ("Lucy McBath & Rich McCormick", "D & R", "both", "2018 & 2022"),
            "GA-13": ("", "", "no", ""), "MN-03": ("", "", "no", ""), "MN-04": ("Betty McCollum", "D", "no", "2000"), "MN-05": ("", "D", "no", "")})
        self.assertEqual(rows["house:MN-03"]["notes"], "special election in 2027")
        self.assertEqual(rows["house:GA-06"]["notes"], "Rich McCormick: Redistricted from the 7th district")
        self.assertEqual(rows["house:GA-02"]["status"], "Incumbent's intent unknown")

    def test_senate(self):
        rows = {race: seats.row(race, who) for race, who in seats.holders("senate", {"html": SENATE}).items()}
        self.assertEqual({r: (x["incumbent"], x["inc_party"], x["inc_running"], x["first_elected"], x["notes"]) for r, x in rows.items()}, {
            "senate:TN-special": ("", "R", "no", "", "to be appointed"),
            "senate:FL": ("Ashley Moody", "R", "yes", "2026", ""), "senate:OH": ("Sherrod Brown", "D", "yes", "2006", "")})

    def test_of_two_members_the_one_who_runs(self):
        two = [{"name": "Shomari Figures", "party": "D", "since": "2024", "status": "Incumbent running", "note": ""},
               {"name": "Barry Moore", "party": "R", "since": "2020", "status": "Incumbent retiring to run for U.S. Senate", "note": ""}]
        x = seats.row("house:AL-02", two)
        self.assertEqual((x["incumbent"], x["inc_party"], x["inc_running"], x["first_elected"]), ("Shomari Figures", "D", "yes", "2024"))

    def test_what_they_have_said(self):
        """Every wording Wikipedia used in 2025 and 2026."""
        said = {"yes": ("Incumbent running", "Incumbent renominated", "Incumbent advanced to general", "Incumbent's intent unknown", "Interim appointee running",
                        "Incumbent advanced to runoff", "Interim appointee nominated"),
                "no": ("Incumbent retiring", "Incumbent retiring to run for governor", "Term-limited", "Incumbent term-limited", "Incumbent lost renomination",
                       "Incumbent lost renomination in runoff", "New representative to be elected", "New member to be elected", "Interim appointee retiring")}
        for running, texts in said.items():
            for t in texts:
                x = seats.row("house:OH-09", [{"name": "x", "party": "D", "since": "", "status": t, "note": ""}])
                self.assertEqual(x["inc_running"], running, t)
                self.assertTrue(seats.IN.search(t) or seats.OUT.search(t) or seats.UNSAID.search(t), t)
                self.assertIs(seats.answer(x), {"no": False}.get(running, None if "unknown" in t else True), t)

    def test_two_members_and_one_has_said(self):
        two = [{"name": "A B", "party": "D", "since": "2018", "status": "Incumbent's intent unknown", "note": ""},
               {"name": "C D", "party": "D", "since": "2020", "status": "Incumbent running", "note": ""}]
        x = seats.row("house:NJ-07", two)
        self.assertEqual((x["incumbent"], x["inc_party"], x["inc_running"], x["first_elected"], seats.answer(x)), ("A B & C D", "D", "yes", "2018 & 2020", True))
        self.assertIsNone(seats.answer(seats.row("house:MN-03", [{"name": "", "party": "", "since": "", "status": "Incumbent's intent unknown", "note": ""}])))

    def test_no_footnotes_in_it(self):
        page = HOUSE.replace("Incumbent retiring", "Incumbent retiring[citation needed]")
        self.assertEqual(seats.holders("house", {"html": page})["house:MN-04"][0]["status"], "Incumbent retiring")


class TestEveryDay(unittest.TestCase):
    """The daily job reads Wikipedia with nobody looking: what gets into the tables, and what doesn't."""

    WANT = {f"house:{d}" for d in ("GA-02", "GA-06", "GA-13", "MN-03", "MN-04", "MN-05")}

    def read(self, now, earlier=None, table=None, most=10, last=None):
        """{district: row} from the article now and a day ago, over the table as it is."""
        page = lambda html, rev: {"title": "T", "revid": rev, "html": html, "fetched": "2027-03-02T10:17:00Z"}
        with mock.patch.object(seats.wiki, "fetch_page", return_value=page(now, 2)), mock.patch.object(seats, "table", return_value=table or []), \
                mock.patch.object(seats.wiki, "earlier", return_value=page(now if earlier is None else earlier, 1)), \
                mock.patch.object(seats, "last_read", return_value=last or {}), contextlib.redirect_stdout(io.StringIO()) as self.out:
            rows, when = seats.read("house", "T", self.WANT, most)
        self.assertEqual(when, "2027-03-02T10:17:00Z")
        return {x["label"]: x for x in rows}

    def setUp(self):
        self.table = [{**x, "source": "wikipedia:T@0"} for x in self.read(HOUSE).values()]
        self.retires = HOUSE.replace(f"<td>1992</td>{UNKNOWN}", "<td>1992</td><td>Incumbent retiring</td><td>TBD</td>")
        self.assertNotEqual(self.retires, HOUSE)

    def test_nothing_new(self):
        self.assertEqual({(x["changed"], x["source"]) for x in self.read(HOUSE, table=self.table).values()}, {("", "wikipedia:T@0")})
        self.assertEqual(self.out.getvalue(), "")

    def test_a_change_counts_once_it_has_stood_for_a_day(self):
        x = self.read(self.retires, HOUSE, self.table)["GA-02"]                      # said today
        self.assertEqual((x["status"], x["inc_running"], x["changed"], x["source"]), ("Incumbent's intent unknown", "yes", "", "wikipedia:T@0"))
        self.assertIn("hasn't stood", self.out.getvalue())
        got = self.read(self.retires, self.retires, self.table)                      # and still there tomorrow
        x = got["GA-02"]
        self.assertEqual((x["status"], x["inc_running"], x["changed"], x["source"]), ("Incumbent retiring", "no", "2027-03-02", "wikipedia:T@2"))
        self.assertEqual({y["source"] for d, y in got.items() if d != "GA-02"}, {"wikipedia:T@0"})
        for junk in ("Poopy Head", "", "<b>x</b>"):                                  # put in today, or gone by today
            bad = HOUSE.replace("Sanford Bishop", junk)
            for now, earlier in ((bad, HOUSE), (HOUSE, bad)):
                self.assertEqual(self.read(now, earlier, self.table)["GA-02"]["incumbent"], "Sanford Bishop")

    def test_the_day_is_of_the_news_not_of_the_wording(self):
        table = [{**x, "changed": "2027-01-05"} if x["label"] == "GA-02" else x for x in self.read(self.retires, table=self.table).values()]
        reworded = self.retires.replace("1992</td><td>Incumbent retiring", "1992</td><td>Incumbent retiring to run for governor")
        x = self.read(reworded, table=table)["GA-02"]
        self.assertEqual((x["status"], x["changed"]), ("Incumbent retiring to run for governor", "2027-01-05"))
        x = self.read(HOUSE, table=table)["GA-02"]                                   # a change of mind is news
        self.assertEqual((x["inc_running"], x["changed"]), ("yes", "2027-03-02"))
        x = self.read(HOUSE.replace("Sanford Bishop</td><td>Democratic", "Sanford Bishop</td><td>Republican"), table=self.table)["GA-02"]
        self.assertEqual((x["inc_party"], x["changed"]), ("R", "2027-03-02"))        # and so is a change of party

    def test_what_stops_it(self):
        for why, page, kw in (("5 races, not the 6", HOUSE.replace("Georgia 2<", "Georgia<"), {}),
                              ("isn't a name", HOUSE.replace("Sanford Bishop", "See https://x.example"), {}),
                              ("seats in new hands at once", HOUSE.replace("Sanford Bishop", "Another Person").replace("Betty McCollum", "Some Body"), {"most": 1}),
                              ("older than the table", HOUSE, {"last": {"house": "2027-03-03T00:00:00Z"}})):
            with self.assertRaisesRegex(SystemExit, why):
                self.read(page, table=self.table, **kw)
        self.assertEqual(self.read(HOUSE.replace("Betty McCollum", "Some Body"), table=self.table, most=1)["MN-04"]["incumbent"], "Some Body")

    def test_one_bad_article_leaves_the_others(self):
        was = {c: seats.table(c) for c in election.chambers}
        with tempfile.TemporaryDirectory() as tmp:
            def read(chamber, title, want, most):
                if chamber == "house":
                    raise IndexError("a table somebody broke")
                return [dict(x) for x in was[chamber]], "2027-03-02T10:17:00Z"
            with mock.patch.object(seats, "RACES", Path(tmp)), mock.patch.object(seats, "READ", Path(tmp) / "read.yaml"), \
                    mock.patch.object(seats, "read", read), mock.patch.object(lean, "_stale", return_value=False), \
                    contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaisesRegex(SystemExit, "left as they were: house"):
                    seats.build()
                self.assertEqual(seats.last_read(), {"senate": "2027-03-02T10:17:00Z", "governor": "2027-03-02T10:17:00Z"})
                self.assertEqual((seats.table("senate"), seats.table("governor"), seats.table("house")), (was["senate"], was["governor"], []))

    def test_three_bad_days_are_news(self):
        ago = lambda days: (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with mock.patch.object(seats, "last_read", return_value={"house": ago(2.9), "senate": ago(0)}):
            seats.overdue()
        with mock.patch.object(seats, "last_read", return_value={"house": ago(3.1), "senate": ago(0)}):
            with self.assertRaisesRegex(SystemExit, "house"):
                seats.overdue()

    def test_the_page_as_it_was(self):
        """wiki.fetch_earlier: the revision that stood then, fetched only if it isn't here."""
        asked = []

        def answer(url, params):
            asked.append(params)
            return {"query": {"pages": [{"revisions": [{"revid": 7}]}]}} if params["action"] == "query" else \
                {"parse": {"title": "T", "revid": int(params.get("oldid", 9)), "text": "x"}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(seats.wiki, "WIKI_DIR", Path(tmp)), mock.patch.object(seats.wiki, "_polite"), \
                mock.patch.object(seats.wiki.fetch, "get_json", answer), mock.patch.object(seats.wiki.fetch, "record"), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "pull it first"):
                seats.wiki.earlier("T")
            self.assertEqual(seats.wiki.fetch_page("T")["revid"], 9)
            for _ in range(2):
                seats.wiki.fetch_earlier("T", 24)
            self.assertEqual((seats.wiki.earlier("T")["revid"], seats.wiki.fetch_page("T")["revid"]), (7, 9))
        self.assertEqual([p["action"] for p in asked], ["parse", "query", "parse", "query"])
        then = dt.datetime.fromisoformat(asked[1]["rvstart"].replace("Z", "+00:00"))
        self.assertAlmostEqual((dt.datetime.now(dt.timezone.utc) - then).total_seconds(), 24 * 3600, delta=60)


class TestLastTime(unittest.TestCase):
    def test_house(self):
        self.assertEqual(last("house:NC-09", "Richard Ojeda", "D"),
                         {"year": "2026", "margin": "2.3", "inc": "-1", "who": "same", "d": "Richard Ojeda", "r": "Richard Hudson"})
        self.assertEqual(last("house:TN-02", "Tim Burchett", "R", "no")["who"], "other")                     # he isn't running
        self.assertEqual(last("house:KY-02", "Brett Guthrie", "R")["who"], "same")                           # 'S. Brett Guthrie' then
        self.assertEqual(last("house:IL-04", "Patty García", "D")["who"], "same")                            # 'Patty Garcia' then
        self.assertEqual(last("house:MN-03", "", "", "no")["who"], "other")
        self.assertEqual({v for v in last("house:GA-06", "Lucy McBath", "D", moved=["GA-06"]).values()}, {None})      # not this district
        self.assertIsNone(last("house:LA-01", "Steve Scalise", "R")["year"])                                 # everyone was on one ballot

    def test_the_race_the_incumbent_last_ran(self):
        for race, name, party, year, who in (
                ("senate:FL", "Ashley Moody", "R", "2026", "same"), ("senate:OH", "Sherrod Brown", "D", "2026", "same"),
                ("senate:NC", "Ted Budd", "R", "2022", "same"), ("governor:NH", "Kelly Ayotte", "R", "2026", "same"),
                ("governor:NC", "Josh Stein", "D", "2024", "same"), ("senate:CA", "Alex Padilla", "D", "2022", "same")):
            x = last(race, name, party)
            self.assertEqual((x["year"], x["who"]), (year, who), race)
        self.assertEqual(last("senate:NY", "Chuck Schumer", "D", "no")["who"], "other")
        self.assertEqual((last("senate:NY", "Chuck Schumer", "D")["inc"], last("senate:CT", "Richard Blumenthal", "D")["inc"]), ("1", "1"))
        self.assertEqual({v for v in last("senate:AK", "Lisa Murkowski", "R").values()}, {None})             # two Republicans

    def test_a_seat_nobody_ran_for(self):
        x = last("senate:TN-special", "", "R", "no")
        self.assertEqual((x["year"], x["r"], x["who"]), ("2024", "Marsha Blackburn", "other"))               # her seat, not Hagerty's
        self.assertEqual(last("senate:IN", "Somebody Appointed", "R")["r"], "Todd Young")                    # not Banks's of 2024

    def test_against_an_independent_is_another_matter(self):
        x = last("senate:UT", "Mike Lee", "R")
        self.assertEqual((x["d"], x["who"]), ("Evan McMullin (IND)", "other"))

    def test_where_there_is_no_margin(self):
        """What the website says instead."""
        why = lambda race, lines="": (seats.otherwise({**seat(race), "lines": lines}) or {}).get("why")
        self.assertEqual({r: why(f"house:{r}") for r in ("CA-04", "CA-06", "CA-40", "FL-10", "AK-AL", "LA-01")}, {
            "CA-04": "no Republican was on the ballot", "CA-06": "no Republican was on the ballot", "CA-40": "no Democrat was on the ballot",
            "FL-10": "no Republican was on the ballot", "AK-AL": "an independent came second", "LA-01": "every candidate was on one ballot"})
        self.assertIsNone(seats.otherwise({**seat("house:GA-06"), "lines": "new"}))
        self.assertEqual(seats.otherwise({**seat("house:LA-05"), "lines": ""})["margin"], -15.8)                 # its runoff
        self.assertEqual(why("senate:AK"), "the last two left were both Republicans")
        self.assertIsNone(seats.otherwise({**seat("senate:OH"), "lines": ""}))                                   # nothing known is no crash

    def test_what_the_forecast_makes_of_it(self):
        params = F.load_params()
        self.assertEqual(set(params["senate"]["comes_back"]["value"]), {"same"})
        race = {**seat("senate:NC", "Ted Budd", "R"), "lean": "-2.8", "d_side": "D"}
        plain = F.fundamentals(race, 0.0, params, {})
        for who, sd in (("same", "sd_fundamentals_last_time"), ("other", "sd_fundamentals")):
            got = F.fundamentals({**race, "last_margin": "-3.3", "last_year": "2022", "last_inc": "0", "last_who": who}, 0.0, params, {})
            self.assertEqual((got["sd"], "last_time" in got["parts"]), (params["senate"][sd]["value"], who == "same"))
        self.assertEqual(got, plain)                       # somebody else's race makes the model no surer


class TestLines(unittest.TestCase):
    """Votes added up on other lines, from files laid out as the Census Bureau's and DRA's are."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        blocks = Path(tmp.name) / "blocks"
        blocks.mkdir()

        def put(name, member, text):
            with zipfile.ZipFile(blocks / name, "w") as z:
                z.writestr(member, text)
        put("cd120.zip", "National_CD120.txt", "GEOID,STATEFP,COUNTYFP,TRACTCE,BLOCKCE,CDFP\n12001,12,1,1,1,01\n"
            "13001,13,1,1,1,01\n13002,13,1,1,2,02\n13003,13,1,1,3,03\n13004,13,1,1,4,03\n")
        put("cd118.zip", "13_GA_CD118.txt", "GEOID, CDFP\r\n13001,01\r\n13002,03\r\n13003,02\r\n13004,03\r\n")
        put("dra-GA.zip", "x.csv", "GEOID,E_20_PRES_Total,E_20_PRES_Dem,E_20_PRES_Rep,E_24_PRES_Dem,E_24_PRES_Rep\n"
            "13001,9,5,4,6,3\n13002,9,1,8,2,7\n13003,9,8,1,7,2\n13004,9,2,6,,5\n")
        patch = mock.patch.object(lean, "SOURCES", Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_adding_up(self):
        self.assertEqual(lean.districts_of("GA"), {"13001": "GA-01", "13002": "GA-02", "13003": "GA-03", "13004": "GA-03"})
        self.assertEqual(lean.add_up("GA", "cd118"), {"GA-01": {"d20": 5, "r20": 4, "d24": 6, "r24": 3}, "GA-02": {"d20": 8, "r20": 1, "d24": 7, "r24": 2},
                                                      "GA-03": {"d20": 3, "r20": 14, "d24": 2, "r24": 12}})
        self.assertEqual(lean.add_up("GA")["GA-03"], {"d20": 10, "r20": 7, "d24": 7, "r24": 7})
        self.assertEqual(lean.moved("GA"), {"GA-02", "GA-03"})

    def test_nothing_without_the_files(self):
        self.assertEqual(lean.by_blocks([("FL", "cd120")]), {})
        self.assertEqual(lean.by_blocks([]), {})


class TestTables(unittest.TestCase):
    """The tables in the repository, whatever has changed hands since."""

    @classmethod
    def setUpClass(cls):
        cls.rows = {c: congress._csv(paths.RACES / f"{c}.csv") for c in election.chambers}
        cls.lean = {r["id"]: r for r in congress._csv(lean.DIR / "districts.csv")}

    def test_every_seat(self):
        self.assertEqual({c: len(r) for c, r in self.rows.items()}, {"house": 435, "senate": 35, "governor": 11})
        g = validate.Gate()
        validate.check_races(g)
        self.assertEqual(g.errors, [])

    def test_leans(self):
        contests = {r["id"]: r["lean"] for r in congress._csv(paths.RACES / "president.csv")}
        for r in self.rows["senate"] + self.rows["governor"]:
            self.assertEqual(r["lean"], contests[r["state"]], r["id"])                    # the map's, to the last digit
        for r in self.rows["house"]:
            self.assertEqual(r["lean"], self.lean[r["label"]]["lean"], r["id"])
            self.assertEqual((r["pres24_margin"], r["pres20_margin"]), ("", ""))          # The Downballot asks for that

    def test_georgia_votes_on_its_2021_map(self):
        moved = {d for d, r in self.lean.items() if r["moved"]}
        self.assertEqual({d[:2] for d in moved}, set(election.lean["new_lines"]))
        self.assertEqual({d for d in self.lean if d.startswith("GA")} - moved, {"GA-01", "GA-02", "GA-03", "GA-08", "GA-12"})
        self.assertLess(float(self.lean["GA-06"]["lean"]), -10)                           # it was 50 the other way in 2026
        self.assertGreater(float(self.lean["GA-07"]["lean"]), 20)
        self.assertFalse([r["label"] for r in self.rows["house"] if r["label"] in moved and r["last_year"]])

    def test_last_time_is_known_where_it_can_be(self):
        ran = {r["district"] for r in congress._csv(congress.HOUSE) if r["year"] == "2026"}
        for r in self.rows["house"]:
            self.assertEqual(bool(r["last_year"]), r["label"] in ran and not self.lean[r["label"]]["moved"], r["label"])
        self.assertEqual({r["state"] for r in self.rows["senate"] if not r["last_year"]}, {"AK", "LA"})      # two Republicans; one ballot for all
        self.assertEqual(Counter(bool(r["last_year"]) for r in self.rows["governor"]), {True: 11})

    def test_a_forecast_waits_for_polls(self):
        if not F.load_inputs()["generic"]:
            with self.assertRaisesRegex(SystemExit, "generic-ballot"):
                F.main(sims=10)

    def test_the_file_is_as_written(self):
        """Every column, in order, for whoever reads them next."""
        for c in election.chambers:
            with open(paths.RACES / f"{c}.csv", newline="") as f:
                self.assertEqual(next(csv.reader(io.StringIO(f.readline()))), seats.COLS, c)


if __name__ == "__main__":
    unittest.main()
