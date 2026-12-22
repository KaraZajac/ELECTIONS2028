// The one script that runs inside the page, before first paint, and the policy
// that lets nothing else do so. Anyone can write in the chat, so even if some of
// it ever got into a page as HTML, the browser wouldn't run it.
import { createHash } from "node:crypto";

// The reader's theme (Latte unless they chose Mocha, like karazajac.io), and
// whether the chat stands beside the page. It only opens by itself where there
// is room for both; 1180px is also the breakpoint in chat.css and chat.js.
export const PREPAINT = `(function () {
  var d = document.documentElement, chat = null, start = d.dataset.chatStart;
  d.classList.add("js");
  try {
    if (localStorage.getItem("elections-theme") === "mocha") d.dataset.theme = "mocha";
    chat = localStorage.getItem("chat-beside");
  } catch (e) {}
  if (start !== "page" && matchMedia("(min-width: 1180px)").matches && (chat === "open" || (!chat && start === "open")))
    d.dataset.chat = "open";
})();`;

export const CSP = [
  "default-src 'self'",
  `script-src 'self' 'sha256-${createHash("sha256").update(PREPAINT).digest("base64")}'`,
  "style-src 'self' 'unsafe-inline'", // bars and maps set their sizes in style=""
  "img-src 'self' data:",
  "object-src 'none'",
  "base-uri 'none'",
  "form-action 'self'",
].join("; ");
