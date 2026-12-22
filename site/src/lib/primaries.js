// What the pages need to know about the two nominations, from primaries.json.
import { primaries } from "./data.js";

/** The model's odds are a test, not a forecast. Set this to false to take every
 *  one of them off the site: the polls, the calendar and the map stay. */
export const ODDS = true;

export const PARTIES = {
  D: { key: "D", slug: "democrats", name: "Democrats", adjective: "Democratic", side: "d" },
  R: { key: "R", slug: "republicans", name: "Republicans", adjective: "Republican", side: "r" },
};
export const party = (key) => ({ ...PARTIES[key], ...primaries().parties[key] });

// A candidate keeps their colour whatever their place in the polls, so nobody's
// line changes colour when the order does. Someone new gets grey until they are
// given a free number here (1 to 5, per party).
const COLOURS = {
  D: { "Kamala Harris": 1, "Gavin Newsom": 2, "Pete Buttigieg": 3, "Jon Ossoff": 4, "Mark Kelly": 5 },
  R: { "JD Vance": 1, "Marco Rubio": 2, "Ron DeSantis": 3, "Robert F. Kennedy Jr.": 4, "Ted Cruz": 5 },
};
export const colour = (key, name) => `var(--p${COLOURS[key]?.[name] ?? 0})`;

/** Candidates by their place in the national polls. */
export const byPolls = (p) => [...p.candidates].sort((a, b) => b.polls - a.polls || b.most - a.most);

/** The day before a race's first contest: the leader's share, and what it has meant. */
export const CLEAR_LEAD = 40;

/** Contests by date: [{date, contests}], with the share of delegates decided by the end of each. */
export function byDate(p) {
  const out = [];
  let sum = 0;
  for (const c of p.contests) {
    if (out.at(-1)?.date !== c.date) out.push({ date: c.date, contests: [], decided: 0 });
    sum += c.delegates;
    out.at(-1).contests.push(c);
    out.at(-1).decided = sum / p.delegates;
  }
  return out;
}

/** The names in a contest by a value, highest first: top({A: .4, B: .2}) */
export const top = (values, n = 3) => Object.entries(values ?? {}).sort((a, b) => b[1] - a[1]).slice(0, n);
