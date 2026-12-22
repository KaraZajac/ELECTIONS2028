// Display helpers shared by every page. Pure functions, no data access.

export const STATES = {
  AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California",
  CO: "Colorado", CT: "Connecticut", DE: "Delaware", DC: "Washington, D.C.", FL: "Florida",
  GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois", IN: "Indiana", IA: "Iowa",
  KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland",
  MA: "Massachusetts", MI: "Michigan", MN: "Minnesota", MS: "Mississippi",
  MO: "Missouri", MT: "Montana", NE: "Nebraska", NV: "Nevada", NH: "New Hampshire",
  NJ: "New Jersey", NM: "New Mexico", NY: "New York", NC: "North Carolina",
  ND: "North Dakota", OH: "Ohio", OK: "Oklahoma", OR: "Oregon", PA: "Pennsylvania",
  RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee",
  TX: "Texas", UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington",
  WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming",
};

/** Base-aware internal URL. */
export const url = (p) => import.meta.env.BASE_URL.replace(/\/$/, "") + p;

export const num = (n) => (n == null ? "—" : Math.round(n).toLocaleString("en-US"));

/** A probability for display: whole percent, with the tails kept honest. */
export function pct(p, digits = 0) {
  if (p == null || Number.isNaN(p)) return "—";
  const lo = digits ? 0.0005 : 0.005;
  if (p < lo) return digits ? "<0.1%" : "<1%";
  if (p > 1 - lo) return digits ? ">99.9%" : ">99%";
  return (p * 100).toFixed(digits) + "%";
}

/** A poll share, already in percent: "18%", or "18.5%" with one digit. */
export const share = (v, digits = 0) => (v == null ? "—" : `${v.toFixed(digits)}%`);

/** Signed margin from the Democrat's point of view: "D+3.4". */
export function margin(m, digits = 1) {
  if (m == null || Number.isNaN(m)) return "—";
  const a = Math.abs(m);
  if (a < (digits ? 0.05 : 0.5)) return "Even";
  return `${m > 0 ? "D" : "R"}+${a.toFixed(digits)}`;
}

/** The colour class of a contest from the Democrat's chance: d3 (solid) to r3. */
export function rating(pD) {
  if (pD == null) return "na";
  const fav = Math.max(pD, 1 - pD);
  if (fav < 0.6) return "tu";
  return (pD >= 0.5 ? "d" : "r") + (fav >= 0.95 ? 3 : fav >= 0.75 ? 2 : 1);
}

const ET = "America/New_York";
export function fmtDate(iso, opts = {}) {
  if (!iso) return "—";
  const d = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(iso + "T12:00:00Z") : new Date(iso);
  return d.toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric", timeZone: /T/.test(iso) ? ET : "UTC", ...opts });
}
/** "Jan 22" */
export const fmtDay = (iso) => fmtDate(iso, { month: "short", year: undefined });
/** "Jan 22, 2028" */
export const fmtDayYear = (iso) => fmtDate(iso, { month: "short" });
/** "Dec 21, 2026, 9:34 p.m. ET" */
export function fmtStamp(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  const date = d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: ET });
  const time = d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: ET }).replace("AM", "a.m.").replace("PM", "p.m.");
  return `${date}, ${time} ET`;
}
/** The days a poll was in the field: "Dec 10–14, 2026", "Nov 30–Dec 2, 2026". */
export function fmtSpan(a, b) {
  if (!a || a === b) return fmtDayYear(b);
  const same = a.slice(0, 7) === b.slice(0, 7);
  return `${a.slice(0, 4) === b.slice(0, 4) ? fmtDay(a) : fmtDayYear(a)}–${same ? fmtDate(b, { month: undefined, year: undefined }) : fmtDay(b)}, ${b.slice(0, 4)}`;
}

/** Surname for compact labels: "Robert F. Kennedy Jr." -> "Kennedy". */
const SHORT = { "Donald Trump Jr.": "Trump Jr.", "Sarah Huckabee Sanders": "Huckabee Sanders" }; // not Donald, not Bernie
export function surname(name) {
  if (SHORT[name]) return SHORT[name];
  const parts = String(name ?? "").trim().split(/\s+/);
  if (/^(jr\.?|sr\.?|ii|iii|iv)$/i.test(parts.at(-1)) && parts.length > 1) parts.pop();
  return parts.at(-1) ?? "";
}

/** "a", "a and b", "a, b and c" */
export const listed = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs.at(-1)}`);
