// The filters on /polls/. #democrats and #republicans open one party's.
import { say } from "./say.js";

const form = document.getElementById("poll-filters");
const rows = [...document.querySelectorAll("tr[data-party]")];
const count = document.getElementById("poll-count");
let party = "";

function apply() {
  const place = form.elements.place.value, words = form.elements.text.value.toLowerCase().split(/\s+/).filter(Boolean);
  let n = 0;
  for (const r of rows) {
    const show = (!party || r.dataset.party === party) && (!place || r.dataset.place === place) && words.every((w) => r.dataset.text.includes(w));
    r.hidden = !show;
    n += show;
  }
  count.textContent = say(n === 1 ? "{n} poll" : "{n} polls", { n });
}
function pick(key) {
  party = key;
  for (const b of form.querySelectorAll("button[data-party]")) b.setAttribute("aria-pressed", b.dataset.party === key);
  apply();
}
form.addEventListener("click", (e) => { const b = e.target.closest("button[data-party]"); if (b) pick(b.dataset.party); });
form.addEventListener("input", apply);
form.addEventListener("submit", (e) => e.preventDefault());
const fromHash = () => pick({ "#democrats": "D", "#republicans": "R" }[location.hash] ?? party);
addEventListener("hashchange", fromHash);
fromHash();
