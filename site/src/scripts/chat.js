// The chat panel (components/Chat.astro). It talks to ../chat/server.py:
//   GET  /chat/stream   what was said, then what is said, as server-sent events
//   POST /chat/send     {name, text, me}
//   POST /chat/delete   {id, me}, and from the host {id, me, person: true}
// Everything anyone types enters the page as text, never as HTML.

import { here, locale, say } from "./say.js";

const $ = (id) => document.getElementById("chat-" + id);
const panel = document.getElementById("chat");
const root = document.documentElement;
const isPage = panel.classList.contains("is-page");
const wide = matchMedia("(min-width: 1180px)"); // room beside the page (chat.css)
const log = $("log"), list = $("list"), form = $("form"), nameBox = $("name"), textBox = $("text");
const TITLE = document.title;

const keep = {
  get(k) { try { return localStorage.getItem("chat-" + k) || ""; } catch { return ""; } },
  set(k, v) { try { v ? localStorage.setItem("chat-" + k, v) : localStorage.removeItem("chat-" + k); } catch { /* private window */ } },
};
const el = (tag, cls, ...kids) => {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  n.append(...kids);
  return n;
};
const button = (cls, label, title, onclick) => {
  const b = el("button", cls, label);
  Object.assign(b, { type: "button", title, onclick });
  b.setAttribute("aria-label", title);
  return b;
};

// The host's private link, /chat/#host=KEY, once per browser.
const link = location.hash.match(/^#host=([\w-]+)$/);
if (link) {
  keep.set("host", link[1]);
  history.replaceState(null, "", location.pathname);
}
let host = keep.get("host");

// `me` is this browser's secret; others only ever see a short hash of it, `who`.
let me = keep.get("me");
if (me.length < 16) {
  me = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  keep.set("me", me);
}
let who = keep.get("who"), name = keep.get("name");

// ---------------------------------------------------------------- messages

// Days and times as this browser writes them on the English pages, elsewhere in the page's language.
const clock = locale === "en-US" ? [] : locale;
const dayOf = (t) => t.toLocaleDateString(clock, { weekday: "long", month: "long", day: "numeric", ...(t.getFullYear() !== new Date().getFullYear() && { year: "numeric" }) });
const atBottom = () => log.scrollHeight - log.scrollTop - log.clientHeight < 80;
const toBottom = () => { log.scrollTop = log.scrollHeight; };

function withLinks(text) {
  return text.split(/(https?:\/\/[^\s<>"]+[^\s<>".,;:!?)\]'])/).map((part, i) => {
    if (i % 2 === 0) return part;
    const a = el("a", "", part);
    Object.assign(a, { href: part, target: "_blank", rel: "noopener noreferrer nofollow" });
    return a;
  });
}

/** Name and time only once while the same person goes on. */
function group(li) {
  const p = li?.previousElementSibling;
  li?.classList.toggle("more", !!(p && li.dataset.who && p.dataset.who === li.dataset.who && p.dataset.name === li.dataset.name && li.dataset.t - p.dataset.t < 300000));
}

function add(e) {
  if ($("m" + e.id)) return;
  const at = new Date(e.t), li = el("li"), day = at.toDateString();
  if (list.lastElementChild?.dataset.day !== day) {
    const line = el("li", "day", dayOf(at));
    line.dataset.day = day;
    list.append(line);
  }
  Object.assign(li, { id: "chat-m" + e.id });
  Object.assign(li.dataset, { t: +at, day });
  const time = el("time", "", at.toLocaleTimeString(clock, { hour: "numeric", minute: "2-digit" }));
  Object.assign(time, { dateTime: e.t, title: at.toLocaleString(clock) });
  if (e.type === "call") {
    li.className = "call " + (e.party === "D" || e.party === "R" ? e.party.toLowerCase() : "");
    if (e.url) { const a = el("a", "", e.text); a.href = here + e.url; li.append(a); } else li.append(e.text);
    li.append(time);
  } else {
    Object.assign(li.dataset, { who: e.who, name: e.name });
    li.style.setProperty("--who", `var(--n${parseInt(e.who.slice(0, 6), 16) % 6})`);
    const by = el("strong", "by", e.name);
    if (e.host) by.append(el("span", "tag", say("host##a tag beside the name of the chat's host")));
    by.append(time);
    li.append(by, ...withLinks(e.text));
  }
  list.append(li);
  group(li);
  tools(li, e.id);
}

/** The buttons on a message: your own can go, the host can remove anything and anyone. */
function tools(li, id) {
  if (!li || li.querySelector(".tools")) return;
  const mine = li.dataset.who && li.dataset.who === who;
  if (!mine && !host) return;
  const box = el("span", "tools");
  if (host && !mine && li.dataset.who)
    box.append(button("", say("Ban"), say("Remove {who} and everything they wrote", { who: li.dataset.name }), () => {
      if (confirm(say("Remove everything {who} wrote, and keep them out for a day?", { who: li.dataset.name }))) post("delete", { id, person: true });
    }));
  box.append(button("", "×", say("Delete this message"), () => post("delete", { id })));
  li.append(box);
}

function drop(id) {
  const li = $("m" + id), before = li?.previousElementSibling, after = li?.nextElementSibling;
  li?.remove();
  if (before?.classList.contains("day") && (!after || after.classList.contains("day"))) before.remove();
  group(after);
}

// Events are shown in batches, so a thousand old messages take one scroll, not a thousand.
let queue = [], unread = 0, caughtUp = false;
function flush() {
  const events = queue, low = atBottom();
  queue = [];
  let news = 0, mine = false;
  for (const e of events) {
    if (e.type === "reset") list.replaceChildren();
    else if (e.type === "here") { state(e.n === 1 ? say("Just you") : say("{n} here", { n: e.n })); caughtUp = true; }
    else if (e.type === "delete") (e.refs ?? [e.ref]).forEach(drop);
    else {
      add(e);
      mine ||= !!e.who && e.who === who;
      if (caughtUp && e.who !== who) news++;
    }
  }
  if (low || mine) toBottom();
  else if (news) $("down").hidden = false;
  if (news && document.hidden) document.title = `(${(unread += news)}) ${TITLE}`;
  $("empty").hidden = !caughtUp || !!list.children.length;
  if (caughtUp) log.setAttribute("aria-live", "polite");
}
function onEvent(e) {
  if (!queue.length) setTimeout(flush, 30); // not a frame: those stop while the tab is hidden
  queue.push(e);
}

// ---------------------------------------------------------------- the line

let source, retry, last = "", refused = 0;
const state = (text) => { $("state").textContent = text; };

function connect() {
  clearTimeout(retry);
  source?.close();
  source = new EventSource("/chat/stream" + (last ? "?after=" + encodeURIComponent(last) : ""));
  source.onopen = () => { refused = 0; };
  source.onmessage = (m) => { if (m.lastEventId) last = m.lastEventId; onEvent(JSON.parse(m.data)); };
  source.onerror = () => { // it comes back by itself, except after a refusal: the chat is off or full
    if (source.readyState !== EventSource.CLOSED) return state(say("Reconnecting…"));
    state(++refused < 3 ? say("Reconnecting…") : say("The chat isn't answering"));
    retry = setTimeout(connect, Math.min(60000, 1500 * 2 ** refused));
  };
}
function hangUp() {
  clearTimeout(retry);
  source?.close();
  source = null;
}

/** What the server answers when it says no, in the page's language. */
function refusal(text = "") {
  const n = text.match(/\d+/)?.[0];
  return /^Too fast/.test(text) ? say("Too fast. Wait a few seconds.")
    : /^Write some/.test(text) ? say("Write something, up to {max} characters.", { max: n })
    : /^Pick a name/.test(text) ? say("Pick a name, up to {max} characters.", { max: n })
    : /^That message is/.test(text) ? say("That message is too long.")
    : /^You can.t write/.test(text) ? say("You can't write here at the moment.")
    : /^The chat is f/.test(text) ? say("The chat is full.")
    : /^That isn.t yours/.test(text) ? say("That isn't yours to delete.")
    : text || say("Not sent. Try again.");
}
async function post(what, body) {
  $("oops").textContent = "";
  const headers = { "Content-Type": "application/json", ...(host && { "X-Host-Key": host }) };
  try {
    const r = await fetch("/chat/" + what, { method: "POST", headers, body: JSON.stringify({ ...body, me }) });
    const answer = await r.json();
    if (!r.ok) throw new Error(answer.error);
    return answer;
  } catch (err) {
    $("oops").textContent = err instanceof TypeError || err instanceof SyntaxError ? say("Not sent. Try again.") : refusal(err.message);
    return null;
  }
}

// ---------------------------------------------------------------- writing

function showName() {
  $("pick").hidden = !!name;
  $("as").replaceChildren();
  if (name) {
    const change = el("button", "", say("change##a button: change the name you write under"));
    change.type = "button";
    change.onclick = () => { nameBox.value = name; $("pick").hidden = false; nameBox.focus(); };
    $("as").append(say("Writing as {name}", { name }), " · ", change);
  }
  if (host) {
    const leave = el("button", "", say("stop hosting here"));
    leave.type = "button";
    leave.onclick = () => { host = ""; keep.set("host", ""); location.reload(); };
    $("as").append(name ? " · " : "", leave);
  }
}
const size = () => { textBox.style.height = "auto"; textBox.style.height = textBox.scrollHeight + 2 + "px"; };

form.onsubmit = async (ev) => {
  ev.preventDefault();
  if (!$("pick").hidden) {
    if (!nameBox.value.trim()) { $("oops").textContent = say("Pick a name first."); return nameBox.focus(); }
    keep.set("name", (name = nameBox.value.trim()));
    showName();
  }
  const text = textBox.value;
  if (!text.trim()) return textBox.focus();
  textBox.value = "";
  size();
  const sent = await post("send", { name, text });
  if (sent) {
    keep.set("who", (who = sent.who));
    if (!isPage && wide.matches) keep.set("beside", "open"); // someone who talks wants it on the next page too
    tools($("m" + sent.id), sent.id);
    toBottom();
  } else if (!textBox.value) { textBox.value = text; size(); }
  textBox.focus();
};
textBox.oninput = size;
textBox.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); } };
$("down").onclick = toBottom;
log.addEventListener("scroll", () => { if (atBottom()) $("down").hidden = true; }, { passive: true });

// ---------------------------------------------------------------- open and shut

const isOpen = () => isPage || root.dataset.chat === "open";
function open() {
  root.dataset.chat = "open";
  if (wide.matches) { keep.set("beside", "open"); textBox.focus({ preventScroll: true }); }
  else $("close").focus({ preventScroll: true }); // a phone's keyboard would cover the messages
  fit();
  toBottom();
  if (!source) connect();
}
function shut() {
  delete root.dataset.chat;
  if (wide.matches) keep.set("beside", "shut");
  hangUp();
  $("open").focus({ preventScroll: true });
}
if (!isPage) {
  $("open").onclick = open;
  $("close").onclick = shut;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && isOpen() && !wide.matches) shut(); });
}

// Over the page on a phone, stay above the keyboard: iOS shrinks only the visual viewport.
const view = window.visualViewport;
function fit() {
  const over = view && !isPage && isOpen() && !wide.matches;
  panel.style.top = over ? view.offsetTop + "px" : "";
  panel.style.height = over ? view.height + "px" : "";
}
view?.addEventListener("resize", () => { const low = atBottom(); fit(); if (low) toBottom(); });
view?.addEventListener("scroll", fit);
wide.addEventListener("change", fit);

document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  unread = 0;
  document.title = TITLE;
  if (isOpen() && source?.readyState === EventSource.CLOSED) connect();
});
// Let go of the line when leaving, so that going back can bring the page back whole.
addEventListener("pagehide", hangUp);
addEventListener("pageshow", (e) => { if (e.persisted && isOpen()) connect(); });

showName();
if (isOpen()) { fit(); connect(); }
