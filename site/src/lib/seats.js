// The seats in Congress and the governors' offices that are up in 2028, from
// seats.json: put in order and into words. Nothing here is a forecast.
import { seats as file } from "./data.js";
import { STATES, surname, margin, listed } from "./format.js";

/** In the order of the tables: the long one last. */
export const CHAMBERS = {
  senate: { name: "The Senate", one: "Senate" },
  governor: { name: "Governors", one: "Governor" },
  house: { name: "The House", one: "House" },
};
/** A party's letter, the class of its colour, and that of a chip in it. Wikipedia can leave a party blank. */
const PARTY = { D: { letter: "D", side: "d", chip: "d3" }, R: { letter: "R", side: "r", chip: "r3" }, IND: { letter: "I", side: "i", chip: "i3" } };
export const mark = (party) => PARTY[party] ?? { letter: "?", side: "none", chip: "na" };

const KEYS = Object.keys(CHAMBERS);
const byPlace = (a, b) => STATES[a.state].localeCompare(STATES[b.state], "en") || a.label.localeCompare(b.label, "en", { numeric: true });
export const seats = [...file().seats].sort((a, b) => KEYS.indexOf(a.chamber) - KEYS.indexOf(b.chamber) || byPlace(a, b));
export const inChamber = (key) => seats.filter((s) => s.chamber === key);

/** Its row's id: "oh-09", "senate-tn-special". */
export const anchor = (s) => s.id.replace("house:", "").replace(":", "-").toLowerCase();

/** Whose it is: usually one party, two where new lines put two members in one district, or none. */
export const parties = (s) => [...new Set(s.holders.length ? s.holders.map((h) => h.party) : [s.party])].filter(Boolean);

/** Held by the party the place votes against, by the figure the page shows. */
export const against = (s) => margin(s.lean) !== "Even" && ((s.party === "D" && s.lean < 0) || (s.party === "R" && s.lean > 0));

/** Newest first; whoever had said so before the table began has no day, and comes last. */
export const leaving = seats.filter((s) => s.running === false).sort((a, b) => (b.changed ?? "").localeCompare(a.changed ?? ""));

export const capital = (t) => t.slice(0, 1).toUpperCase() + t.slice(1);

/** Are they running again? Most haven't said, which isn't a no. */
export function answer(s) {
  if (!s.holders.length) return "—";
  if (s.running == null) return s.holders.length > 1 ? "Haven't said" : "Hasn't said";
  return s.running ? "Yes" : s.leaving ? `No: ${s.leaving}` : "No";
}

// Wikipedia and the last election's files don't always spell a name alike:
// "Abe Hamadeh", "Abraham Hamadeh"; "Patty García", "Patty Garcia".
const plain = (name) => surname(name.replace(/ \([^)]*\)$/, "")).normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** How it went last time: { year, margin, line }. No margin if it wasn't one
    Democrat against one Republican; nothing at all if the lines are new. */
export function lastTime(s) {
  if (!s.last) return null;
  const { year, margin: m, d, r, why } = s.last;
  if (m == null) return { year, line: why };
  const [won, lost] = m > 0 ? [d, r] : [r, d], points = margin(m);
  if (points === "Even") return { year, margin: points, line: `${d} and ${r}` };
  return {
    year,
    margin: / \(IND\)$/.test(won) ? points.replace(/^[DR]/, "I") : points, // stood in the Democrat's place
    line: `${s.holders.some((h) => plain(h.name) === plain(won)) ? "" : `${won} `}beat ${lost}`,
  };
}

/** Each chamber's seats by party, for the cards: what is up and what isn't. */
export function chambers() {
  const c = file().chambers;
  return ["house", "senate", "governor"].map((key) => {
    const x = c[key], up = (p) => x.held[p] ?? 0, rest = (p) => x.not_up[p] ?? 0;
    const ind = up("IND") + up("I") + rest("IND") + rest("I"), sit = key === "senate" ? ind : 0; // they sit with the Democrats
    return {
      key, ...CHAMBERS[key], ...x, ind, sit,
      d: up("D") + rest("D") + sit, r: up("R") + rest("R"),
      parts: [
        { k: "d1", n: rest("D"), who: "Democrats", up: false },
        { k: "i1", n: rest("IND") + rest("I"), who: "Independents", up: false },
        { k: "i3", n: up("IND") + up("I"), who: "Independents", up: true },
        { k: "d3", n: up("D"), who: "Democrats", up: true },
        { k: "tu", n: x.empty, who: "Empty", up: true },
        { k: "r3", n: up("R"), who: "Republicans", up: true },
        { k: "r1", n: rest("R"), who: "Republicans", up: false },
      ].filter((p) => p.n > 0),
    };
  });
}

/** States on another House map than last time, with what it did to their members. */
export const maps = file().maps.map(({ state, what }) => {
  const all = inChamber("house").filter((s) => s.state === state), moved = all.filter((s) => s.new_lines);
  const shared = moved.filter((s) => s.holders.length > 1), bare = moved.filter((s) => !s.holders.length);
  const put = [
    ...shared.map((s) => `${listed(s.holders.map((h) => h.name))} are both in ${s.label}`),
    ...(bare.length ? [`nobody is in ${listed(bare.map((s) => s.label))}`] : []),
  ];
  return { state, what, all: all.length, moved: moved.length, put: put.length ? `${capital(put.join(", and "))}.` : "" };
});
