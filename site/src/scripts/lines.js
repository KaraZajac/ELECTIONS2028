// The readout of TrendLines.astro: the date under the pointer, and everyone's
// average on it, highest first. The arrow keys move it too.
import { locale, say } from "./say.js";
import { showNodes, hideTip } from "./tooltip.js";

const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls, textContent: text ?? "" });
const day = (iso) => new Date(iso + "T12:00:00Z").toLocaleDateString(locale, { month: "long", day: "numeric", year: "numeric", timeZone: "UTC" });

for (const plot of document.querySelectorAll("[data-lines]")) {
  const { d, s } = JSON.parse(plot.dataset.lines);
  const hair = plot.querySelector(".xhair");
  const at = d.map((x) => Date.parse(x)), span = at.at(-1) - at[0];
  let i = d.length - 1;
  const show = (x, y) => {
    hair.style.left = ((at[i] - at[0]) / span) * 100 + "%";
    hair.classList.add("on");
    const rows = s.filter((c) => c.v[i] != null).sort((a, b) => b.v[i] - a.v[i]).map((c) => {
      const row = el("div", "tip-row"), key = el("span", "key-line");
      key.style.background = c.c;
      row.append(key, el("span", "", c.o ? say("{name} (not running)", { name: c.n }) : c.n), el("b", "", say("{n}%", { n: c.v[i].toLocaleString(locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 }) })));
      return row;
    });
    showNodes([el("div", "viz-tip-label", day(d[i])), ...rows], x, y);
  };
  const hide = () => { hair.classList.remove("on"); hideTip(); };
  plot.addEventListener("pointermove", (e) => {
    const r = plot.getBoundingClientRect();
    const t = at[0] + Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1) * span;
    i = at.reduce((best, x, k) => (Math.abs(x - t) < Math.abs(at[best] - t) ? k : best), 0);
    show(e.clientX, e.clientY);
  });
  plot.addEventListener("pointerleave", hide);
  plot.addEventListener("blur", hide);
  plot.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    i = Math.min(Math.max(i + step, 0), d.length - 1);
    const r = plot.getBoundingClientRect();
    show(r.left + ((at[i] - at[0]) / span) * r.width, r.top + 20);
  });
}
