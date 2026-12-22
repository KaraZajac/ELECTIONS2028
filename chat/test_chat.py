"""python3 -m unittest chat/test_chat.py   (starts its own servers; a few seconds)"""

import contextlib
import http.client
import io
import json
import queue
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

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
    def start(self, db=":memory:"):
        s = chat.serve(0, db, "host-key")
        threading.Thread(target=s.serve_forever, daemon=True).start()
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
