// What every page does: the theme button, the phone menu, ages and countdowns,
// and a note when there is newer data than the page was built from.
import { say } from "./say.js";

const d = document.documentElement;
const $ = (id) => document.getElementById(id);

$("theme-toggle").addEventListener("click", () => {
  const theme = d.dataset.theme === "mocha" ? "latte" : "mocha";
  d.dataset.theme = theme;
  try { localStorage.setItem("elections-theme", theme); } catch { /* private window */ }
  paintBar();
});
const paintBar = () => document.querySelector('meta[name="theme-color"]').setAttribute("content", d.dataset.theme === "mocha" ? "#1e1e2e" : "#eff1f5");
paintBar();

$("menu-toggle").addEventListener("click", (e) => {
  e.currentTarget.setAttribute("aria-expanded", $("site-nav").classList.toggle("open"));
});

// Pages are static, so the age of a time and the days to a date are worked out
// here, by the server's clock once /build.json has answered.
let skew = 0;
function ago(ms) {
  const m = Math.floor(ms / 60000), h = Math.floor(m / 60);
  const days = Math.floor(h / 24);
  return m < 1 ? say("just now") : m < 60 ? say("{n} min ago", { n: m })
    : h < 24 ? say(h === 1 ? "{n} hour ago" : "{n} hours ago", { n: h }) : say(days === 1 ? "{n} day ago" : "{n} days ago", { n: days });
}
function paintTimes() {
  const now = Date.now() + skew;
  for (const t of document.querySelectorAll("time[data-ago]")) {
    t.dataset.abs ??= t.textContent;
    const ms = now - Date.parse(t.dateTime);
    if (ms > -300000) t.textContent = `${ago(Math.max(0, ms))} (${t.dataset.abs})`; // else: a clock far behind
  }
  const today = new Date(now).toLocaleDateString("en-CA", { timeZone: "America/New_York" });
  for (const el of document.querySelectorAll("[data-days-to]")) {
    const n = Math.round((Date.parse(el.dataset.daysTo) - Date.parse(today)) / 86400000);
    el.textContent = n > 1 ? say("{n} days to go", { n }) : n === 1 ? say("tomorrow") : n === 0 ? say("today") : "";
  }
  for (const el of document.querySelectorAll("[data-until]")) el.hidden = el.dataset.until < today;
}
paintTimes();
setInterval(paintTimes, 30000);

const note = $("update-note");
let shown = note.dataset.generated;
async function checkBuild() {
  if (document.hidden) return;
  try {
    const r = await fetch(note.dataset.src, { cache: "no-cache" });
    const date = Date.parse(r.headers.get("Date") ?? "");
    if (date) { skew = date - Date.now(); paintTimes(); }
    const b = r.ok ? await r.json() : null;
    if (b?.generated > shown) { shown = b.generated; note.hidden = false; }
  } catch { /* offline: ask again later */ }
}
$("update-note-go").addEventListener("click", () => location.reload());
$("update-note-x").addEventListener("click", () => { note.hidden = true; });
document.addEventListener("visibilitychange", checkBuild);
setInterval(checkBuild, 300000);
checkBuild();
