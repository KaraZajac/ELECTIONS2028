// The slider of ElectoralMap.astro: recolour the squares, the bar and the
// sentence for another national vote. Every number is already on the page.
import { pct, rating } from "../lib/format.js";
import { say } from "./say.js";

for (const fig of document.querySelectorAll("[data-map]")) {
  const { margins, odds, p } = JSON.parse(fig.dataset.map);
  const range = fig.querySelector("input[type=range]");
  const put = (key, text) => { fig.querySelector(`[data-em="${key}"]`).textContent = text; };
  const swap = (el, key) => { for (const k of ["d3", "d2", "d1", "tu", "r1", "r2", "r3"]) el.classList.toggle(k, k === key); };
  function paint() {
    const i = Number(range.value), m = margins[i];
    const name = m === 0 ? say("a tie") : `${m > 0 ? "D" : "R"}+${Math.abs(m)}`;
    fig.querySelector("output").textContent = name;
    range.setAttribute("aria-valuetext", name);
    const [d, tie, lo, mid, hi] = odds[i];
    put("d", pct(d)); put("r", pct(1 - d - tie)); put("tie", pct(tie)); put("lo", lo); put("mid", mid); put("hi", hi);
    const sum = {};
    for (const [votes, ps] of Object.values(p)) sum[rating(ps[i])] = (sum[rating(ps[i])] ?? 0) + votes;
    for (const el of fig.querySelectorAll("[data-id]")) {
      const x = p[el.dataset.id][1][i];
      swap(el, rating(x));
      el.dataset.tipValue = x >= 0.5 ? say("Democrat {chance}", { chance: pct(x) }) : say("Republican {chance}", { chance: pct(1 - x) });
    }
    for (const el of fig.querySelectorAll("[data-key]")) {
      const n = sum[el.dataset.key] ?? 0;
      el.hidden = !n;
      el.style.flexGrow = n;
      el.textContent = n >= 14 ? n : ""; // narrower than its number
      el.dataset.tipValue = say("{n} electoral votes", { n });
    }
  }
  range.addEventListener("input", paint);
  if (range.value !== String(margins.indexOf(0))) paint(); // a browser that kept the slider where it was
}
