// The finder on /seats/. Without it the table is whole and in order; with it, a
// dozen of each chamber show (six on a phone) until someone asks for more.
import { say } from "./say.js";
import { hideTip } from "./tooltip.js";

const form = document.getElementById("seat-filters"), f = form.elements;
const table = document.getElementById("seats"), count = document.getElementById("seat-count"), clear = document.getElementById("seat-clear");
const picks = [...document.querySelectorAll("#states a")];
const FIRST = table.clientWidth > 680 ? 12 : 6; // as in SeatTable.astro, which hides the rest until this has run
const groups = [...table.tBodies].map((body) => ({
  body, key: body.dataset.chamber, all: false,
  rows: [...body.rows].filter((r) => r.dataset.s), n: body.querySelector(".gn"), more: body.querySelector(".more"),
}));
const plain = (t) => t.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
for (const g of groups) g.rows.forEach((r, i) => { r.at = i; r.words = plain(r.dataset.t); });
let chamber = "";

// what each view keeps, and what it puts first
const VIEW = {
  closest: { keep: (d) => d.m, by: (a, b) => a.m - b.m },
  against: { keep: (d) => d.a, by: (a, b) => b.a - a.a },
  out: { keep: (d) => d.r === "out", by: (a, b) => (b.c ?? "").localeCompare(a.c ?? "") },
  in: { keep: (d) => d.r === "in", by: (a, b) => (b.c ?? "").localeCompare(a.c ?? "") },
};
/** "oh-9", "OH 09" and "ohio 9" are all Ohio's ninth; other words are parts of names. */
function asks(text) {
  return plain(text).replace(/\b([a-z]{2})[- ]?0*(\d{1,2})\b/g, (all, st, n) => `${st}-${n.padStart(2, "0")}`).split(/\s+/).filter(Boolean)
    .map((w) => (/^\d+$/.test(w) ? (r) => Number(r.id.split("-")[1]) === Number(w) : (r) => r.words.includes(w)));
}
const seats = (n) => say(n === 1 ? "{n} seat" : "{n} seats", { n });

function apply() {
  const state = f.state.value, party = f.party.value, view = VIEW[f.show.value], words = asks(f.text.value);
  let sum = 0;
  for (const g of groups) {
    const on = g.rows.filter((r) => (!chamber || g.key === chamber) && (!state || r.dataset.s === state) && (!party || r.dataset.p.split(" ").includes(party))
      && (!view || view.keep(r.dataset)) && words.every((w) => w(r)));
    if (view) on.sort((a, b) => view.by(a.dataset, b.dataset) || a.at - b.at);
    const shown = new Set(g.all || state ? on : on.slice(0, FIRST));
    const rest = new Set(on);
    g.body.append(...on, ...g.rows.filter((r) => !rest.has(r)), g.more);
    for (const r of g.rows) r.hidden = !shown.has(r);
    g.body.hidden = !on.length;
    g.n.textContent = on.length < g.rows.length ? say("{on} of {n} seats", { on: on.length, n: g.rows.length }) : seats(on.length);
    g.more.hidden = shown.size === on.length;
    g.more.querySelector("button").textContent = say("Show all {n}", { n: on.length });
    sum += on.length;
  }
  count.textContent = sum ? seats(sum) : say("No seat like that");
  for (const b of form.querySelectorAll("button[data-chamber]")) b.setAttribute("aria-pressed", b.dataset.chamber === chamber);
  for (const a of picks) a.toggleAttribute("aria-current", a.dataset.state === state);
  const said = { chamber, state: state.toLowerCase(), party: party.toLowerCase(), show: f.show.value, find: f.text.value.trim() };
  const q = new URLSearchParams(Object.entries(said).filter(([, v]) => v)).toString();
  clear.hidden = !q;
  return q ? `?${q}` : location.pathname;
}
/** The address says what is shown, so a view can be shared and survives a reload. */
const change = () => history.replaceState(null, "", apply());

function reset() {
  chamber = f.state.value = f.party.value = f.show.value = f.text.value = "";
}
function pickState(id) {
  reset();
  f.state.value = id;
  change();
  form.scrollIntoView({ block: "start" });
  f.state.focus({ preventScroll: true });
}
/** A link to one seat, or without the script to a state: shows it whatever is picked. */
function fromHash() {
  const id = location.hash.slice(1), state = picks.find((a) => a.hash === location.hash);
  if (state) return pickState(state.dataset.state);
  const row = id && groups.flatMap((g) => g.rows).find((r) => r.id === id);
  if (!row) return;
  if (row.hidden) {
    reset();
    groups.find((g) => g.rows.includes(row)).all = true;
    apply();
  }
  row.scrollIntoView({ block: "center", behavior: "instant" }); // it can be a long way
}

form.addEventListener("click", (e) => { const b = e.target.closest("button[data-chamber]"); if (b) { chamber = b.dataset.chamber; change(); } });
form.addEventListener("input", change);
form.addEventListener("submit", (e) => e.preventDefault());
clear.addEventListener("click", () => { reset(); change(); f.text.focus(); });
table.addEventListener("click", (e) => {
  const g = e.target.closest(".more button") && groups.find((x) => x.body.contains(e.target));
  if (!g) return;
  const next = g.rows.filter((r) => !r.hidden).length;
  g.all = true;
  apply();
  const row = [...g.body.rows].filter((r) => r.dataset.s && !r.hidden)[next];
  row.tabIndex = -1; // the button is gone: go on from the first new row
  row.focus({ preventScroll: true });
});
document.getElementById("states").addEventListener("click", (e) => {
  const a = e.target.closest("a[data-state]");
  if (a && !e.metaKey && !e.ctrlKey && !e.shiftKey) { e.preventDefault(); hideTip(); pickState(a.dataset.state); }
});
addEventListener("hashchange", fromHash);

const asked = new URLSearchParams(location.search), pick = (el, v) => { if ([...el.options].some((o) => o.value === v)) el.value = v; };
pick(f.state, (asked.get("state") ?? "").toUpperCase());
pick(f.party, (asked.get("party") ?? "").toUpperCase());
pick(f.show, asked.get("show") ?? "");
f.text.value = asked.get("find") ?? "";
if (groups.some((g) => g.key === asked.get("chamber"))) chamber = asked.get("chamber");
apply();
table.classList.add("ready");
fromHash();
