#!/usr/bin/env python3
"""The election chat: one small server behind the website.

    python3 chat/server.py                     try it at http://127.0.0.1:8028/chat/
    python3 chat/server.py --db chat.sqlite3   the same, and messages survive a restart

Anyone who can open the site can talk: pick a name and type, no accounts.
The page sends messages with plain requests and receives them over one open
connection (server-sent events). A browser that loses the connection comes
back by itself and says what it last saw, so nobody misses a line.

    GET  /chat/stream   everything since Last-Event-ID (or ?after=), then live
    POST /chat/send     {name, text, me}
    POST /chat/delete   {id, me}; the host may add person: true

`me` is a random string each browser makes up and keeps. It lets people delete
their own messages and tells two Sams apart; everyone else sees only a short
hash of it. The host key (CHAT_HOST_KEY, sent as X-Host-Key) can delete
anything and post race calls: {kind: "call", text, party: "D", url: "/democrats/#sc"}.
With person: true it deletes everything from whoever wrote a message, and that
browser and address can't write for a day, or until the server restarts:
addresses are only ever in memory. Pages hear of deletions as {type: "delete",
ref: id}, or refs: [ids] for a person's.

Python's standard library only. Listens on this machine alone: in production
the web server passes /chat/ to it, and must set X-Forwarded-For to the
visitor's address, which is what the limits go by. For visitors it can't tell
apart, as over Tor, it should send a word instead, such as `onion`.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

NAME_MAX, TEXT_MAX, BODY_MAX = 24, 500, 8192
KEEP = 1000                 # events held for latecomers and reconnecting pages
BEAT = 20                   # seconds between keep-alives: proxies drop silent connections
BURST, PER_SECOND = 6, 0.5  # each address: six messages at once, then one every two seconds
PAGES = 300                 # open pages at once (--pages)
PER_VISITOR = 20            # ... and from one address, so nobody can take them all
BAN = 24 * 3600             # seconds that someone the host removes stays out
PANEL = Path(__file__).with_name("panel.html")
BIDI = set("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")   # can reorder the text around them


def clean(value, limit: int, lines: bool = False) -> str | None:
    """The text without control characters and outer space; None if that leaves
    nothing, or more than `limit` characters."""
    if not isinstance(value, str):
        return None
    value = "".join(c for c in value if (lines and c == "\n")
                    or (unicodedata.category(c) not in ("Cc", "Cs") and c not in BIDI))
    value = re.sub(r"\n{3,}", "\n\n", value).strip() if lines else " ".join(value.split())
    return value if 0 < len(value) <= limit else None


def place(address: str) -> tuple[str, bool]:
    """What the limits go by for an address, and whether that's one visitor. An
    IPv6 visitor can pick any address in a /64, so all of it counts as one. This
    machine, or a word in place of an address, can be anybody."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address, False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback:
        return str(ip), False
    return (str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)), True


class Room:
    """The conversation: a numbered list of events, on disk if `db` is a file.

    `epoch` names this list. A page that remembers another one (the server
    started over without a file) is sent everything again."""

    def __init__(self, db: str = ":memory:"):
        self.changed = threading.Condition()
        self.db = sqlite3.connect(db, check_same_thread=False)
        self.db.execute("PRAGMA secure_delete = ON")        # a deleted message is overwritten
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, event TEXT)")
            self.db.execute("INSERT OR IGNORE INTO meta VALUES ('epoch', ?), ('salt', ?)",
                            (secrets.token_hex(4), secrets.token_hex(16)))
        meta = dict(self.db.execute("SELECT key, value FROM meta"))
        self.epoch, self.salt = meta["epoch"], meta["salt"].encode()
        rows = self.db.execute("SELECT event FROM events ORDER BY id DESC LIMIT ?", (KEEP,)).fetchall()
        self.events = [json.loads(e) for (e,) in reversed(rows)]
        self.last = self.events[-1]["id"] if self.events else 0
        with self.db:
            self.trim()
        # none of this is ever written down
        self.open: Counter[str] = Counter()                 # address -> its open pages
        self.speed: dict[str, tuple[float, float]] = {}     # address -> (messages left, when)
        self.wrote: dict[int, str] = {}                     # message -> its address, if that's one visitor's
        self.out: dict[str, float] = {}                     # browser or address shut out -> until when

    @property
    def here(self) -> int:
        return sum(self.open.values())

    def trim(self) -> None:
        """What is too old to be shown leaves the disk too."""
        self.db.execute("DELETE FROM events WHERE id < ?", (self.events[0]["id"] if self.events else 0,))

    def who(self, me: str) -> str:
        """What others see of a browser's private `me`."""
        return hmac.new(self.salt, me.encode(errors="replace"), hashlib.sha256).hexdigest()[:10]

    def add(self, address: str | None = None, **event) -> dict:
        with self.changed:
            self.last += 1
            event = {"id": self.last, "t": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
            self.events.append(event)
            if address:
                self.wrote[self.last] = address
            for old in self.events[:-KEEP]:
                self.wrote.pop(old["id"], None)
            del self.events[:-KEEP]
            with self.db:
                self.db.execute("INSERT INTO events VALUES (?, ?)", (self.last, json.dumps(event)))
                self.trim()
            self.changed.notify_all()
            return event

    def drop(self, ids: list[int], **said) -> None:
        """Take messages out, off the disk too, and tell every page."""
        gone = set(ids)
        self.events = [e for e in self.events if e["id"] not in gone]
        with self.db:
            self.db.executemany("DELETE FROM events WHERE id = ?", [(i,) for i in ids])
        for i in ids:
            self.wrote.pop(i, None)
        self.add(type="delete", **said)

    def delete(self, ref, who: str, host: bool) -> bool:
        """Delete a message. People can delete their own; the host, anyone's."""
        with self.changed:
            event = next((e for e in self.events if e["id"] == ref and "text" in e), None)
            if event is None or not (host or event.get("who") == who):
                return False
            self.drop([ref], ref=ref)
            return True

    def remove(self, ref) -> int:
        """Delete everything from whoever wrote a message, by browser and by
        address, and shut both out for a while. How many messages it was; the
        host's own are never among them."""
        with self.changed:
            written = [e for e in self.events if e["type"] == "message" and not e.get("host")]
            by = next((e["who"] for e in written if e["id"] == ref), None)
            if by is None:
                return 0
            addresses = {self.wrote[e["id"]] for e in written if e["who"] == by and e["id"] in self.wrote}
            theirs = [e for e in written if e["who"] == by or self.wrote.get(e["id"]) in addresses]
            self.out.update(dict.fromkeys(addresses | {e["who"] for e in theirs}, time.monotonic() + BAN))
            ids = [e["id"] for e in theirs]
            self.drop(ids, refs=ids)
            return len(ids)

    def shut(self, *whom) -> bool:
        """Is this browser or address one the host has shut out?"""
        with self.changed:
            now = time.monotonic()
            self.out = {k: until for k, until in self.out.items() if until > now}
            return any(k in self.out for k in whom)

    def enter(self, address: str, one: bool, pages: int) -> bool:
        """Count a page in, if there's room for it."""
        with self.changed:
            if self.here >= pages or one and self.open[address] >= PER_VISITOR:
                return False
            self.open[address] += 1
            self.changed.notify_all()
            return True

    def leave(self, address: str) -> None:
        with self.changed:
            self.open[address] -= 1
            if not self.open[address]:
                del self.open[address]
            self.changed.notify_all()

    def news(self, epoch: str, last: int) -> list[dict]:
        """What a page that last saw event `last` still needs."""
        first = self.events[0]["id"] if self.events else 1
        if epoch == self.epoch and first - 1 <= last <= self.last:
            return [e for e in self.events if e["id"] > last]
        return [{"type": "reset"}] + [e for e in self.events if "text" in e]

    def allow(self, address: str) -> bool:
        with self.changed:
            now = time.monotonic()
            left, when = self.speed.get(address, (BURST, now))
            left = min(BURST, left + (now - when) * PER_SECOND)
            if len(self.speed) > 5000:
                self.speed.clear()
            self.speed[address] = (left - 1 if left >= 1 else left, now)
            return left >= 1


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60                # a connection silent for this long is dropped
    room: Room
    host_key: str
    pages: int

    def log_message(self, *args):
        """No log: who said what, from where, is nobody's business."""

    def answer(self, status: int, body: bytes | dict = b"", kind: str = "application/json"):
        body = json.dumps(body).encode() if isinstance(body, dict) else body
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if status >= 400:                       # the request's body may be unread
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/chat/stream":
            self.stream()
        elif path == "/chat/":
            self.answer(200, PANEL.read_bytes(), "text/html")
        else:
            self.answer(404, {"error": "Not found."})

    def stream(self):
        room, seen = self.room, self.headers.get("Last-Event-ID")
        if seen is None:
            seen = parse_qs(urlsplit(self.path).query).get("after", [""])[0]
        epoch, _, last = seen.partition("-")
        last = int(last) if last.isdecimal() else -1
        address, one = self.visitor()
        if not room.enter(address, one, self.pages):
            return self.answer(503, {"error": "The chat is full."})
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-transform")
            self.send_header("Connection", "close")
            self.end_headers()
            here = None
            while True:
                with room.changed:
                    if epoch == room.epoch and last == room.last and here == room.here:
                        room.changed.wait(BEAT)
                    news = room.news(epoch, last)
                    epoch, last, now_here = room.epoch, room.last, room.here
                out = []
                for e in news:
                    mark = f"id: {epoch}-{e['id']}\n" if "id" in e else ""
                    out.append(f"{mark}data: {json.dumps(e, ensure_ascii=False)}\n\n")
                if now_here != here:
                    here = now_here
                    out.append(f'data: {{"type": "here", "n": {here}}}\n\n')
                self.wfile.write("".join(out or [": still here\n\n"]).encode())
                self.wfile.flush()
        except OSError:
            pass                                # the page was closed
        finally:
            room.leave(address)

    def visitor(self) -> tuple[str, bool]:
        """place() of the visitor's address. Only the web server, on this
        machine, is believed about whom it is passing on."""
        peer, passed = self.client_address[0], self.headers.get("X-Forwarded-For")
        return place(passed.split(",")[-1].strip() if passed and peer == "127.0.0.1" else peer)

    def do_POST(self):
        room, path = self.room, urlsplit(self.path).path
        if path not in ("/chat/send", "/chat/delete"):
            return self.answer(404, {"error": "Not found."})
        # another website's page can't send JSON here without asking first,
        # and nothing here ever says yes
        origin = self.headers.get("Origin")
        if (self.headers.get_content_type() != "application/json"
                or origin and urlsplit(origin).netloc != self.headers.get("Host")):
            return self.answer(403, {"error": "Messages can only be sent from the site."})
        length = self.headers.get("Content-Length") or ""
        if not length.isdecimal() or int(length) > BODY_MAX:
            return self.answer(413, {"error": "That message is too long."})
        try:
            data = json.loads(self.rfile.read(int(length)))
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return self.answer(400, {"error": "That didn't arrive in one piece. Try again."})
        host = hmac.compare_digest((self.headers.get("X-Host-Key") or "").encode(), self.host_key.encode())
        address, one = self.visitor()
        if not host and not room.allow(address):
            return self.answer(429, {"error": "Too fast. Wait a few seconds."})
        me = data.get("me")
        who = room.who(me) if isinstance(me, str) and len(me) >= 16 else None

        if path == "/chat/delete":
            if data.get("person"):
                n = room.remove(data.get("id")) if host else 0
                return (self.answer(200, {"ok": True, "removed": n}) if n
                        else self.answer(403, {"error": "Only the host can remove a person, by a message that's still here."}))
            ok = room.delete(data.get("id"), who or "", host)
            return self.answer(200, {"ok": True}) if ok else self.answer(403, {"error": "That isn't yours to delete."})

        text = clean(data.get("text"), TEXT_MAX, lines=True)
        if text is None:
            return self.answer(400, {"error": f"Write something, up to {TEXT_MAX} characters."})
        if host and data.get("kind") == "call":
            call = {"type": "call", "text": text}
            if data.get("party") in ("D", "R"):
                call["party"] = data["party"]
            # a page of this site, or a place on one
            if re.fullmatch(r"/[\w/-]*(#[\w-]+)?", str(data.get("url") or "")) and not data["url"].startswith("//"):
                call["url"] = data["url"]
            return self.answer(200, {"ok": True, "id": room.add(**call)["id"]})
        name = clean(data.get("name"), NAME_MAX)
        if name is None or who is None:
            return self.answer(400, {"error": f"Pick a name, up to {NAME_MAX} characters."})
        if not host and room.shut(who, address):
            return self.answer(403, {"error": "You can't write here at the moment."})
        event = room.add(address if one and not host else None, type="message", name=name, who=who, text=text,
                         **({"host": True} if host else {}))
        self.answer(200, {"ok": True, "id": event["id"], "who": who})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128    # after a restart every page comes back at once

    def handle_error(self, request, client_address):
        """Someone closing a tab mid-request is ordinary; report anything else."""
        if not isinstance(sys.exception(), OSError):
            super().handle_error(request, client_address)


def serve(port: int = 8028, db: str = ":memory:", host_key: str | None = None, pages: int = PAGES) -> Server:
    """A server ready to run: serve(...).serve_forever()."""
    bound = type("BoundHandler", (Handler,), {"room": Room(db), "host_key": host_key or secrets.token_urlsafe(12),
                                              "pages": pages})
    return Server(("127.0.0.1", port), bound)


def main() -> None:
    ap = argparse.ArgumentParser(description="The election chat, on this machine.")
    ap.add_argument("--port", type=int, default=8028)
    ap.add_argument("--db", default=":memory:", help="keep messages in this file (default: forget them on exit)")
    ap.add_argument("--pages", type=int, default=PAGES, help="open pages at once (default %(default)s)")
    args = ap.parse_args()
    server = serve(args.port, args.db, os.environ.get("CHAT_HOST_KEY"), args.pages)
    link = f"http://127.0.0.1:{server.server_port}/chat/"
    print(f"Chat:          {link}\nHost (yours):  {link}#host={server.RequestHandlerClass.host_key}\nCtrl+C stops it.",
          flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
