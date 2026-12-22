"""python3 -m unittest chat/test_chat.py   (starts its own servers; a few seconds)"""

import contextlib
import http.client
import io
import json
import queue
import socket
import sqlite3
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import server as chat  # noqa: E402

ANA, BEN = "ana-browser-0123456789", "ben-browser-0123456789"


class Page:
    """An open chat page: reads the event stream like a browser does."""

    def __init__(self, port, seen=None, after=""):
        self.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        self.conn.request("GET", "/chat/stream" + after, headers={"Last-Event-ID": seen} if seen else {})
        self.sock = self.conn.sock
        self.reply = self.conn.getresponse()
        self.events, self.all, self.seen = queue.Queue(), [], seen
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        try:
            for raw in self.reply:
                line = raw.decode().rstrip("\n")
                if line.startswith("id: "):
                    self.seen = line[4:]
                elif line.startswith("data: "):
                    self.events.put(json.loads(line[6:]))
        except OSError:
            pass

    def until(self, kind, **want):
        while True:
            e = self.events.get(timeout=5)
            self.all.append(e)
            if e["type"] == kind and all(e.get(k) == v for k, v in want.items()):
                return e

    def close(self):
        """Hang up first: closing under a reader would wait for it forever."""
        if self.reader.is_alive():
            self.sock.shutdown(socket.SHUT_RDWR)
            self.reader.join(5)
        self.reply.close()
        self.conn.close()


class ChatTest(unittest.TestCase):
    def start(self, db=":memory:", **kw):
        s = chat.serve(0, db, "host-key", **kw)
        threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()       # looks for a stop 50 times a second
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.port = s.server_port
        return s

    def setUp(self):
        self.server = self.start()

    def post(self, what, body, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(conn.close)
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        conn.request("POST", "/chat/" + what, raw,
                     {"Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = conn.getresponse()
        return r.status, json.loads(r.read())

    def say(self, text, me=ANA, name="Ana", **headers):
        return self.post("send", {"name": name, "text": text, "me": me}, **headers)

    def page(self, *args, **kw):
        p = Page(self.port, *args, **kw)
        self.addCleanup(p.close)
        return p

    def test_a_message_reaches_everyone_and_latecomers(self):
        early = self.page()
        early.until("here")
        self.assertEqual(self.say("Pennsylvania!")[0], 200)
        self.assertEqual(early.until("message")["name"], "Ana")
        late = self.page()
        self.assertEqual(late.until("message")["text"], "Pennsylvania!")

    def test_a_page_that_comes_back_gets_only_what_it_missed(self):
        first = self.page()
        _, one = self.say("one")
        first.until("message", text="one")
        first.close()
        self.say("two")
        self.post("delete", {"id": one["id"], "me": ANA})
        for back in (self.page(first.seen), self.page(after="?after=" + first.seen)):
            back.until("delete", ref=one["id"])
            self.assertEqual([e.get("text") for e in back.all if e["type"] in ("message", "reset")], ["two"])

    def test_a_page_from_before_a_restart_starts_over(self):
        back = self.page("0ldlist-7")
        self.say("fresh")
        back.until("message", text="fresh")
        self.assertEqual(back.all[0]["type"], "reset")

    def test_who_may_delete(self):
        _, mine = self.say("mine")
        self.assertEqual(self.post("delete", {"id": mine["id"], "me": BEN})[0], 403)
        self.assertEqual(self.post("delete", {"id": mine["id"], "me": mine["who"]})[0], 403)   # the public hash is no key
        self.assertEqual(self.post("delete", {"id": mine["id"], "me": ANA})[0], 200)
        _, other = self.say("other")
        self.assertEqual(self.post("delete", {"id": other["id"]}, X_Host_Key="host-key")[0], 200)
        late = self.page()
        late.until("here")
        self.assertFalse([e for e in late.all if e["type"] == "message"])

    def test_only_the_host_posts_calls(self):
        call = {"kind": "call", "text": "Maine called for the Democrat", "party": "D", "url": "/senate/me/"}
        self.assertEqual(self.post("send", call)[0], 400)
        self.assertEqual(self.post("send", call, X_Host_Key="host-key")[0], 200)
        self.assertEqual(self.post("send", {**call, "url": "//evil.example/"}, X_Host_Key="host-key")[0], 200)
        self.assertEqual(self.post("send", {**call, "url": "javascript:x"}, X_Host_Key="host-key")[0], 200)
        page = self.page()
        got = [page.until("call") for _ in range(3)]
        self.assertEqual([c.get("url") for c in got], ["/senate/me/", None, None])
        for url, kept in (("/democrats/#sc", True), ("/#top", True), ("/democrats/#", False), ("/a#b#c", False), ("//evil.example/#sc", False),
                          ("#sc", False), ("/x#a:b", False), ("/x#<b>", False)):
            self.post("send", {**call, "url": url}, X_Host_Key="host-key")
            self.assertEqual(page.until("call").get("url"), url if kept else None, url)

    def test_what_is_refused(self):
        self.assertEqual(self.say("   ")[0], 400)
        self.assertEqual(self.say("x" * (chat.TEXT_MAX + 1), X_Forwarded_For="203.0.113.1")[0], 400)
        self.assertEqual(self.say("hi", name="")[0], 400)
        self.assertEqual(self.say("hi", me="short")[0], 400)
        self.assertEqual(self.post("send", b"not json")[0], 400)
        self.assertEqual(self.post("send", b"x" * (chat.BODY_MAX + 1))[0], 413)
        self.assertEqual(self.say("hi", Content_Type="text/plain")[0], 403)
        self.assertEqual(self.say("hi", Origin="https://elsewhere.example")[0], 403)
        self.assertEqual(self.say("hi", Origin=f"http://127.0.0.1:{self.port}", X_Forwarded_For="203.0.113.2")[0], 200)

    def test_the_speed_limit_is_per_visitor(self):
        got = [self.say(f"{i}", X_Forwarded_For="198.51.100.7")[0] for i in range(chat.BURST + 2)]
        self.assertEqual(got, [200] * chat.BURST + [429, 429])
        self.assertEqual(self.say("someone else", X_Forwarded_For="198.51.100.8")[0], 200)

    def test_an_address_and_whose_it_is(self):
        self.assertEqual(chat.place("2001:db8:1:2:3::4"), chat.place("2001:db8:1:2:ffff::1"))      # one home's /64
        self.assertNotEqual(chat.place("2001:db8:1:2::1"), chat.place("2001:db8:1:3::1"))
        self.assertEqual(chat.place("::ffff:203.0.113.9"), ("203.0.113.9", True))
        for anybody in ("onion", "127.0.0.1", "::1", ""):
            self.assertFalse(chat.place(anybody)[1], anybody)

    def test_the_host_removes_a_person(self):
        """By browser and by address, whatever names they took."""
        bad, good = {"X_Forwarded_For": "203.0.113.5"}, {"X_Forwarded_For": "203.0.113.6"}
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "chat.sqlite3")
            self.server = self.start(db)
            page = self.page()
            page.until("here")
            _, first = self.say("spam one", **bad)
            self.say("spam two", name="Somebody else", **bad)
            self.say("spam three", me="a-new-browser-every-time", **bad)
            self.say("spam from elsewhere", X_Forwarded_For="203.0.113.7")
            self.say("a friend", me=BEN, name="Ben", **good)
            self.say("from the host", me=ANA, X_Host_Key="host-key", **bad)
            ask = {"id": first["id"], "me": BEN, "person": True}
            self.assertEqual(self.post("delete", ask, **good)[0], 403)
            self.assertEqual(self.post("delete", ask, X_Host_Key="host-key"), (200, {"ok": True, "removed": 4}))
            self.assertEqual(len(page.until("delete")["refs"]), 4)
            late = self.page()
            late.until("message", text="from the host")
            self.assertEqual([e["text"] for e in late.all if e["type"] == "message"], ["a friend", "from the host"])
            self.assertNotIn(b"spam", Path(db).read_bytes())
            self.assertEqual(self.say("again", X_Forwarded_For="203.0.113.8")[0], 403)                  # that browser
            self.assertEqual(self.say("again", me="yet-another-browser-01", **bad)[0], 403)             # that address
            self.assertEqual(self.say("still here", me=BEN, name="Ben", **good)[0], 200)
            self.assertEqual(self.post("delete", ask, X_Host_Key="host-key")[0], 403)                   # nothing left of them
            room = self.server.RequestHandlerClass.room
            room.out = {k: until - chat.BAN for k, until in room.out.items()}                           # a day later
            self.assertEqual(self.say("I'll behave", X_Forwarded_For="203.0.113.9")[0], 200)

    def test_removing_someone_on_tor_leaves_the_others_there(self):
        tor = {"X_Forwarded_For": "onion"}
        _, spam = self.say("spam", **tor)
        self.say("hello", me=BEN, name="Ben", **tor)
        self.assertEqual(self.post("delete", {"id": spam["id"], "person": True}, X_Host_Key="host-key")[1]["removed"], 1)
        self.assertEqual(self.say("more", **tor)[0], 403)
        self.assertEqual(self.say("still here", me=BEN, name="Ben", **tor)[0], 200)

    def test_what_is_too_old_to_show_leaves_the_disk(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(chat, "KEEP", 5):
            db = str(Path(d) / "chat.sqlite3")
            self.start(db)
            for i in range(9):
                self.say(f"line {i}", X_Host_Key="host-key")
            kept = lambda: [json.loads(e)["text"] for (e,) in sqlite3.connect(db).execute("SELECT event FROM events ORDER BY id")]
            self.assertEqual(kept(), [f"line {i}" for i in range(4, 9)])
            self.assertNotIn(b"line 3", Path(db).read_bytes())
            with mock.patch.object(chat, "KEEP", 3):                   # rows an older version left behind
                self.start(db)
                self.assertEqual(len(kept()), 3)
            self.say("goes on", X_Host_Key="host-key")
            self.assertEqual(kept()[-1], "goes on")

    @mock.patch.object(chat, "BEAT", 0.1)          # a closed page is noticed at the next keep-alive
    def test_no_more_pages_than_there_is_room_for(self):
        self.start(pages=2)
        a, b = self.page(), self.page()
        a.until("here", n=2)
        b.until("here", n=2)
        self.assertEqual(self.page().reply.status, 503)
        b.close()
        a.until("here", n=1)
        self.page().until("here", n=2)

    def test_one_visitor_cannot_take_every_page(self):
        room = self.server.RequestHandlerClass.room
        with mock.patch.object(chat, "PER_VISITOR", 2):
            self.assertEqual([room.enter("203.0.113.5", True, 300) for _ in range(3)], [True, True, False])
            self.assertTrue(room.enter("203.0.113.6", True, 300))
            self.assertTrue(all(room.enter("onion", False, 300) for _ in range(5)))
            room.leave("203.0.113.5")
            self.assertTrue(room.enter("203.0.113.5", True, 300))
            self.assertEqual(room.here, 8)

    def test_a_closed_tab_is_not_an_error_but_a_bug_is(self):
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            for _ in range(5):
                s = socket.create_connection(("127.0.0.1", self.port))
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))   # hang up rudely
                s.close()
            time.sleep(0.3)
            self.assertEqual(said.getvalue(), "")
            self.server.RequestHandlerClass.room = None
            with self.assertRaises((http.client.HTTPException, OSError)):
                self.say("hi")
            time.sleep(0.1)
        self.assertIn("AttributeError", said.getvalue())

    def test_odd_text(self):
        page = self.page()
        self.say("<b>hi</b> \u202egnp.exe\x07 👩‍💻\n\n\n\nlast \ud800", name="  A\nna\u2066  ")
        got = page.until("message")
        self.assertEqual(got["text"], "<b>hi</b> gnp.exe 👩‍💻\n\nlast")   # kept as typed: the page shows it as text
        self.assertEqual(got["name"], "Ana")
        self.assertNotIn(ANA, json.dumps(got))

    def test_messages_survive_a_restart_and_deleted_ones_leave_the_disk(self):
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "chat.sqlite3")
            self.start(db)
            _, secret = self.say("wrong window, secret")
            self.say("stays")
            page = self.page()
            page.until("message", text="stays")
            self.post("delete", {"id": secret["id"], "me": ANA})
            page.until("delete")
            self.start(db)
            again = self.page()
            again.until("message", text="stays")
            self.assertNotIn("wrong window, secret", [e.get("text") for e in again.all])
            self.say("and goes on")
            self.assertGreater(again.until("message", text="and goes on")["id"], secret["id"])
            self.assertNotIn(b"wrong window", Path(db).read_bytes())


if __name__ == "__main__":
    unittest.main()
