#!/usr/bin/env python3
"""The bridge child on events (M5 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, E4 and E8):
its idle wakeups gone (waits on its own socket, its parent's exit, a newer
child's word, and leases), the terminal's answer observed only while a dialog
is drawn and bound to that dialog, and its status line pushed to the
subscribers that ask for it.

The child is the real one (`sminos bridge --session <id>`), this process its
mod (its parent) unless a case gives it another; the session record it reads
is the one the engine would write for its parent. Hermetic: its own HOME and
SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_bridge_events.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import http.client
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
CLI = SCRIPTS / "sminos"
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smbe.", dir="/tmp"))
for var in ("SMINOS_RL10", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "CLAUDE_CONFIG_DIR", "MAWS_LANE",
            "SMNS_MEMBER", "SMINOS_BRIDGE_STATUS_LEASE"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"))
os.makedirs(os.path.join(BASE, "home", ".claude", "sessions"), exist_ok=True)
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import bench_fleet  # noqa: E402 — its per-process sampler (context switches, descriptors)
import sminos_bridge as B  # noqa: E402

NONCE = "X-Bridge-Nonce"
CAPS = {"sminos": "test", "protocol": 2, "engine": "test", "ops": [], "reads": [], "routes": {}, "controls": {}}
MODE = {"permissionMode": "default", "permissionModeAt": 1761000000000, "permissionModeFrom": "UserPromptSubmit"}


class _Unix(http.client.HTTPConnection):
    def __init__(self, path, timeout=10):
        super().__init__("bridge", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def call(path, method, url, body=None, headers=None, timeout=10):
    c = _Unix(path, timeout)
    try:
        c.request(method, url, body=None if body is None else json.dumps(body).encode(), headers=headers or {})
        r = c.getresponse()
        data = r.read()
        return r.status, (json.loads(data) if data else None)
    finally:
        c.close()


def until(fn, seconds=5.0, every=0.02):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return fn()


def record_path(pid):
    return os.path.join(os.environ["HOME"], ".claude", "sessions", "%d.json" % pid)


class Stream:
    """A GET /events subscription read on a thread of its own: its lines, parsed."""

    def __init__(self, path, query=""):
        self.lines = []
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.sock.sendall(("GET /events%s HTTP/1.1\r\nHost: bridge\r\n\r\n" % query).encode())
        self.f = self.sock.makefile("rb")
        self.status = int(self.f.readline().split()[1])
        while self.f.readline().strip():
            pass
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            for line in self.f:
                if line.strip():
                    self.lines.append(json.loads(line))
        except (OSError, ValueError):
            pass

    def of(self, kind):
        return [e for e in self.lines if e.get("type") == kind]

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


# The child run as the CLI runs it (sminos_cli: sminos imported, then its main), with no watch to be had on a file:
# every watch_own_file fails as a refused watch does (an inotify or kqueue error).
NO_WATCH = ("import sys; sys.path.insert(0, sys.argv[1]); import sminos_waiter as W\n"
            "def refused(self, path):\n    raise OSError(28, 'no watch to be had (the test)', path)\n"
            "W.Waiter.watch_own_file = refused\n"
            "sys.argv = ['sminos'] + sys.argv[2:]\n"
            "import sminos; sminos.main()")


# The child run so, its main thread sent a stop signal in the moment between taking the state's lock and the block it
# took it for (Python runs a handler there).
TOLD_IN_A_LOCK = ("import sys; sys.path.insert(0, sys.argv[1]); import os, signal, threading, sminos_bridge as b\n"
                  "class Lock:\n"
                  "    def __init__(self, lock):\n        self.lock, self.sent = lock, False\n"
                  "    def __enter__(self):\n"
                  "        self.lock.acquire()\n"
                  "        if threading.current_thread() is threading.main_thread() and not self.sent \\\n"
                  "                and callable(signal.getsignal(signal.SIGTERM)):\n"
                  "            self.sent = True\n            os.kill(os.getpid(), signal.SIGTERM)\n"
                  "    def __exit__(self, *_):\n        self.lock.release()\n"
                  "init = b.Bridge.__init__\n"
                  "def held(self, *a):\n    init(self, *a)\n    self.lock = Lock(self.lock)\n"
                  "b.Bridge.__init__ = held\n"
                  "sys.argv = ['sminos'] + sys.argv[2:]\n"
                  "import sminos; sminos.main()")


# The child run so, each command's answer slow to go out (a computer under load).
SLOW_ANSWER = ("import sys; sys.path.insert(0, sys.argv[1]); import time, sminos_bridge as b\n"
               "send = b._Handler._send\n"
               "def slow(self, *a):\n"
               "    if self.path.startswith('/command'):\n        time.sleep(0.4)\n"
               "    return send(self, *a)\n"
               "b._Handler._send = slow\n"
               "sys.argv = ['sminos'] + sys.argv[2:]\n"
               "import sminos; sminos.main()")


class Child:
    """The real child for a session, this process its mod: the hello read, the session's start and the first
    resync posted with the hello's nonce. Each command line it writes is kept (`lines`). `code`: run by this
    program (NO_WATCH: every watch on a file refused; SLOW_ANSWER) in the CLI's place."""

    def __init__(self, session=None, env=None, parent_cmd=None, code=None):
        self.session = session or str(uuid.uuid4())
        self.env = dict(os.environ, **(env or {}))
        self.lines = []
        cmd = [sys.executable, "-c", code, str(SCRIPTS)] if code else [str(CLI)]
        self.proc = subprocess.Popen(cmd + ["bridge", "--session", self.session], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, env=self.env)
        hello = json.loads(self.proc.stdout.readline())
        assert hello.get("op") == "hello", hello
        self.sock, self.nonce, self.record = hello["socket"], hello["nonce"], hello["presence"]
        threading.Thread(target=self.drain, daemon=True).start()
        self.post({"type": "session", "phase": "start", "session": self.session, "cwd": "/", "t": 0},
                  {"type": "resync", "turns": [], "streaming": [], "agents": [], "cut": {}, "capabilities": CAPS,
                   **MODE, "t": 0})

    def drain(self):
        for line in self.proc.stdout:
            self.lines.append(json.loads(line))

    def post(self, *events):
        status, _ = call(self.sock, "POST", "/events", list(events), {NONCE: self.nonce})
        assert status == 204, status

    def write_record(self, status, sid=None):
        """The engine's record of the session's process (its parent, this process), rewritten in place."""
        body = json.dumps({"pid": os.getpid(), "sessionId": sid or self.session, "status": status,
                           "kind": "interactive"})
        with open(self.record, "a+") as f:
            f.seek(0)
            f.truncate()
            f.write(body)

    def raise_(self, rid, **extra):
        self.post({"type": "raised", "request": rid, "tool": "Bash", "input": {"command": "ls"}, "agentId": None,
                   "t": int(time.time() * 1000), **extra})

    def wait(self, rid, ms=0):
        return call(self.sock, "GET", "/requests/%s/wait?ms=%d" % (rid, ms))

    def decide(self, rid, behavior="allow", by="m-1"):
        return call(self.sock, "POST", "/requests/%s/decision" % rid, {"behavior": behavior, "by": by})

    def csw(self):
        s = bench_fleet.sampler().sample(self.proc.pid)
        return None if s is None else s["csw"]

    def fds(self):
        return bench_fleet.sampler().sample(self.proc.pid)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class Base(unittest.TestCase):
    def setUp(self):
        self.children = []
        try:
            os.unlink(record_path(os.getpid()))
        except OSError:
            pass

    def tearDown(self):
        for c in self.children:
            c.stop()

    def child(self, **kw):
        c = Child(**kw)
        self.children.append(c)
        return c


class IdleTest(Base):
    def test_a_quiet_child_does_not_wake(self):
        """About 13 wakeups a second before (watchdog, server loop, export queue, the record's poll, each
        stream's timer); now a quiet child, a subscriber on it, sleeps in its waits."""
        c = self.child()
        s = Stream(c.sock)
        self.addCleanup(s.close)
        time.sleep(0.5)
        before = c.csw()
        time.sleep(3.0)
        after = c.csw()
        self.assertIsNotNone(before)
        self.assertLessEqual(after - before, 4, "a quiet child switched %d times in 3 s" % (after - before))
        if sys.platform.startswith("linux"):
            self.assertEqual(c.fds().get("inotify"), 0, "no inotify instance at idle")

    def test_the_child_ends_with_its_parent_at_once(self):
        """Its parent's exit is a kernel event, not a 0.5 s look."""
        sid = str(uuid.uuid4())
        mod = subprocess.Popen([sys.executable, "-c", (
            "import subprocess, sys, json; p = subprocess.Popen([sys.argv[1], 'bridge', '--session', sys.argv[2]], "
            "stdout=subprocess.PIPE, text=True); print(p.pid, json.loads(p.stdout.readline())['socket'], "
            "flush=True); sys.stdin.read()"), str(CLI), sid], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True)
        pid, sock = mod.stdout.readline().split()
        pid = int(pid)
        self.assertTrue(os.path.exists(sock))
        began = time.monotonic()
        mod.kill()
        mod.wait(5)
        gone = until(lambda: not os.path.exists(sock), 5.0, 0.005)
        took = time.monotonic() - began
        self.assertTrue(gone, "the child ended and removed its socket")
        self.assertLess(took, 2.0, "within %.3f s" % took)

    def test_a_stop_as_it_takes_its_lock_leaves_the_lock_free_and_ends_it(self):
        """A handler that raised there left the lock held for good, and the child's own end waiting for it."""
        proc = subprocess.Popen([sys.executable, "-B", "-c", TOLD_IN_A_LOCK, str(SCRIPTS), "bridge", "--session",
                                 str(uuid.uuid4())], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (proc.kill(), proc.communicate()))
        sock = json.loads(proc.stdout.readline())["socket"]
        self.assertEqual(proc.wait(5), 0)
        self.assertEqual(proc.stderr.read(), "")
        self.assertFalse(os.path.exists(sock), "its socket removed: it ended by itself")

    def test_an_answer_the_mod_gave_goes_out_before_the_child_ends(self):
        """A mod that answers and at once ends its child (a reload): the asker still gets the answer."""
        c = self.child(code=SLOW_ANSWER)
        got = []

        def ask():
            try:
                got.append(call(c.sock, "POST", "/command?wait=5000", {"op": "ask"}))
            except (OSError, http.client.HTTPException) as e:
                got.append(e)

        asker = threading.Thread(target=ask)
        asker.start()
        asked = until(lambda: [x for x in c.lines if x.get("op") == "ask"])
        c.post({"type": "result", "id": asked[0]["id"], "op": "ask", "ok": True, "result": {"started": True}})
        c.proc.terminate()
        asker.join(10)
        self.assertEqual(got, [(200, {"id": asked[0]["id"], "ok": True, "result": {"started": True}})])
        self.assertEqual(c.proc.wait(5), 0)

    def test_a_newer_child_ends_the_older_at_once(self):
        """A module reload's newer child moves its socket onto the path and says so to the older one, which
        looks at the path itself and ends, leaving the path to the newer."""
        old = self.child()
        began = time.monotonic()
        new = self.child(session=old.session)
        self.assertIsNotNone(until(lambda: old.proc.poll() is not None, 3.0, 0.005), "the older child ended")
        self.assertLess(time.monotonic() - began, 3.0)
        self.assertTrue(os.path.exists(new.sock), "the path is the newer child's, left in place")
        self.assertEqual(call(new.sock, "GET", "/status")[1]["pid"], new.proc.pid)

    def test_a_superseded_claim_the_path_denies_is_not_believed(self):
        c = self.child()
        status, body = call(c.sock, "POST", "/superseded", {})
        self.assertEqual((status, body), (200, {"ended": False}))
        time.sleep(0.2)
        self.assertIsNone(c.proc.poll(), "the child serves on: its path is still its own")


class StatusTest(Base):
    def test_the_status_line_is_pushed_to_those_who_ask(self):
        """E8: the snapshot of a subscription asking for `status` carries the line; a change of what the
        daemon's presence reads is pushed at once; the same reading again is said only at the lease; a
        subscription that did not ask never sees one."""
        c = self.child(env={"SMINOS_BRIDGE_STATUS_LEASE": "1"})
        plain = Stream(c.sock)
        st = Stream(c.sock, "?only=status")
        self.addCleanup(plain.close)
        self.addCleanup(st.close)
        snap = until(lambda: st.lines and st.lines[0])
        self.assertEqual(snap["type"], "snapshot")
        self.assertEqual(snap["status"]["session"], c.session)
        self.assertEqual(snap["status"]["permissionMode"], "default")
        self.assertEqual(snap["status"]["capabilities"], CAPS)
        self.assertNotIn("status", until(lambda: plain.lines and plain.lines[0]), "a plain snapshot is unchanged")

        began = time.monotonic()
        c.post({"type": "heartbeat", "state": {**MODE, "permissionMode": "plan", "permissionModeAt": 1761000001000},
                "t": 0})
        line = until(lambda: next((e for e in st.of("status") if e.get("permissionMode") == "plan"), None), 3.0, 0.002)
        self.assertIsNotNone(line, "a switch of mode is pushed")
        self.assertLess(time.monotonic() - began, 1.0)
        self.assertEqual(line["permissionModeAt"], 1761000001000)
        self.assertEqual([e["type"] for e in st.lines[1:]], ["status"], "the status subscription takes no other event")

        n = len(st.of("status"))
        c.post({"type": "heartbeat", "state": {**MODE, "permissionMode": "plan", "permissionModeAt": 1761000001000},
                "t": 0})
        time.sleep(0.2)
        self.assertEqual(len(st.of("status")), n, "the same reading at once says nothing")
        time.sleep(1.0)
        c.post({"type": "heartbeat", "state": {**MODE, "permissionMode": "plan", "permissionModeAt": 1761000001000},
                "t": 0})
        self.assertTrue(until(lambda: len(st.of("status")) == n + 1, 2.0), "said again at a beat past the lease")
        time.sleep(0.2)
        self.assertEqual(plain.of("status"), [], "a plain subscription never sees a status line")
        self.assertTrue(plain.of("heartbeat"), "and sees every event as before")

    def test_the_main_turn_as_its_events_and_beats_say_it(self):
        """`turn`: absent while the mod does not know, null when idle, its id
        while it runs; a subagent's turn is not it, and a turn's late end
        does not take the next one's name away."""
        c = self.child()
        st = Stream(c.sock, "?only=status")
        self.addCleanup(st.close)
        self.assertNotIn("turn", until(lambda: st.lines and st.lines[0])["status"])

        def said(*events):
            c.post(*events)
            return call(c.sock, "GET", "/status")[1].get("turn", "unsaid")

        def turn(phase, tid, agent=None):
            return {"type": "turn", "phase": phase, "turnId": tid, "agentId": agent, "t": 0}
        self.assertEqual(said(turn("complete", "t0")), None, "the end of a turn it saw no start of: idle")
        self.assertEqual(said(turn("start", "t1"), turn("start", "s1", "a1")), "t1")
        self.assertEqual(said(turn("start", "t2"), turn("complete", "t1")), "t2")
        self.assertEqual(said(turn("complete", "s1", "a1")), "t2")
        self.assertEqual(said({"type": "heartbeat", "state": {**MODE, "mainTurn": None, "isTurnUnknown": True}, "t": 0}),
                         "unsaid")
        self.assertEqual(said({"type": "resync", "turns": [], "streaming": [], "agents": [], "cut": {}, "t": 0,
                               "mainTurn": "t3"}), "t3")
        self.assertTrue(until(lambda: [e.get("turn", "unsaid") for e in st.of("status")][-1:] == ["t3"]),
                        "each move pushed to the status subscriber")

    def test_a_request_raised_again_starts_undecided_and_is_polled_apart(self):
        """The poll of the raise before never takes the decision on this one,
        nor does this one inherit what was decided of that one."""
        c = self.child()
        poll = lambda name, ms=0: call(c.sock, "GET", "/requests/toolu_1/wait?ms=%d&appearance=%s" % (ms, name))

        def decide(name):
            return call(c.sock, "POST", "/requests/toolu_1/decision",
                        {"behavior": "allow", "by": "m-1", "appearance": name})
        c.raise_("toolu_1", appearance="one")
        self.assertEqual(decide("one")[0], 200)
        c.raise_("toolu_1", appearance="two")
        self.assertEqual(poll("two")[0], 204, "undecided")
        status, body = decide("one")
        self.assertEqual((status, body["code"]), (409, "appearance"))
        self.assertEqual(decide("two")[0], 200)
        self.assertEqual(poll("one")[0], 204, "not the earlier poll's")
        # The same raise in a resync keeps what was decided of it.
        c.post({"type": "resync", "turns": [], "streaming": [], "agents": [], "cut": {}, "t": 0, "pending": [
            {"request": "toolu_1", "tool": "Bash", "input": {"command": "ls"}, "agentId": None, "appearance": "two"}]})
        self.assertEqual(poll("two", 1000)[1]["by"], "m-1")
        # Asked again once it settled: the settlement was the raise before's.
        two = {"request": "toolu_1", "winner": "terminal", "outcome": "allow", "by": "terminal", "appearance": "two"}
        c.post({"type": "settled", "t": 1, **two})
        self.assertEqual((poll("two")[0], poll("three")[0]), (410, 204))
        c.raise_("toolu_1", appearance="two")
        self.assertEqual(call(c.sock, "GET", "/requests/toolu_1")[0], 410, "a late copy of the settled raise")
        c.raise_("toolu_1", appearance="three")
        pending = {"request": "toolu_1", "tool": "Bash", "input": {"command": "ls"}, "agentId": None,
                   "appearance": "three"}
        for _ in ("by the raise", "by the mod's resync, which keeps its settlements"):
            self.assertEqual(call(c.sock, "GET", "/requests/toolu_1")[1].get("appearance"), "three")
            self.assertEqual(poll("three")[0], 204)
            self.assertEqual(call(c.sock, "GET", "/requests")[1]["settled"], [])
            c.post({"type": "resync", "turns": [], "streaming": [], "agents": [], "cut": {}, "t": 0,
                    "pending": [pending], "settled": [{"t": 1, **two}]})

    def test_a_filtered_subscription_takes_only_its_types(self):
        c = self.child()
        st = Stream(c.sock, "?only=raised,settled")
        self.addCleanup(st.close)
        until(lambda: st.lines)
        c.post({"type": "heartbeat", "state": MODE, "t": 0})
        c.raise_("toolu_f1")
        c.post({"type": "settled", "request": "toolu_f1", "winner": "terminal", "outcome": "allow", "by": "terminal"})
        self.assertTrue(until(lambda: len(st.lines) >= 3))
        time.sleep(0.2)
        self.assertEqual([e["type"] for e in st.lines], ["snapshot", "raised", "settled"])
        self.assertNotIn("status", st.lines[0])

    def test_the_requests_reader_takes_its_types_alone(self):
        """M8: the uplink's requests reader subscribes with `?only=` its types (sminos_requests.events_path), so
        the child writes it no heartbeat; it still reads its snapshot, a raise and a settlement."""
        import queue
        from unittest import mock
        import sminos_requests as R
        c = self.child()
        path = R.events_path()
        self.assertTrue(path.startswith("/events?only="), path)
        items = queue.Queue()
        with mock.patch.object(R.bridge, "endpoint", lambda sid: c.sock):
            reader = R.Reader("s", items, lambda: None)
            reader.start()
            self.addCleanup(reader.close)
            kind = items.get(timeout=10)[1]
            self.assertEqual(kind, "snapshot")
            subs = call(c.sock, "GET", "/status")[1].get("subscribers")
            plain = Stream(c.sock)
            self.addCleanup(plain.close)
            same = Stream(c.sock, path[len("/events"):])   # what the reader's subscription is written
            self.addCleanup(same.close)
            until(lambda: plain.lines and same.lines)
            c.post({"type": "heartbeat", "state": MODE, "t": 0})
            c.raise_("toolu_rx")
            c.post({"type": "settled", "request": "toolu_rx", "winner": "terminal", "outcome": "allow",
                    "by": "terminal"})
            got = [items.get(timeout=10)[1] for _ in range(2)]
            self.assertEqual(got, ["raised", "settled"])
            self.assertTrue(until(lambda: plain.of("heartbeat")), "a plain subscription sees the heartbeat")
            self.assertTrue(until(lambda: same.of("settled")))
            self.assertFalse(same.of("heartbeat"), "the reader's subscription is written no heartbeat")
            self.assertGreaterEqual(subs, 1)

    def test_the_requests_reader_on_a_bridge_that_ignores_its_query(self):
        """N5: a bridge older than M5 ignores `?only=` and writes the reader every line, the mod's heartbeats
        included. The child here is made one by taking the query off the reader's request on its way (the
        reader still asks with it); the reader still yields exactly its snapshot, the raise and the settlement,
        in order."""
        import queue
        from unittest import mock
        import sminos_requests as R
        c = self.child()
        asked = []
        real = R.bridge._UnixConnection.request

        def older(conn, method, url, *a, **k):
            asked.append(url)
            return real(conn, method, url.split("?", 1)[0], *a, **k)
        items = queue.Queue()
        with mock.patch.object(R.bridge, "endpoint", lambda sid: c.sock), \
                mock.patch.object(R.bridge._UnixConnection, "request", older):
            reader = R.Reader("s", items, lambda: None)
            reader.start()
            self.addCleanup(reader.close)
            self.assertEqual(items.get(timeout=10)[1], "snapshot")
            self.assertEqual(asked, [R.events_path()], "the reader asked with its query")
            for i in range(3):
                c.post({"type": "heartbeat", "state": {**MODE, "permissionModeAt": 1761000000000 + i}, "t": i})
            c.raise_("toolu_ro")
            c.post({"type": "heartbeat", "state": MODE, "t": 9})
            c.post({"type": "settled", "request": "toolu_ro", "winner": "terminal", "outcome": "allow",
                    "by": "terminal"})
            c.post({"type": "heartbeat", "state": MODE, "t": 10})
            got = [items.get(timeout=10) for _ in range(2)]
            self.assertEqual([k for _, k, _ in got], ["raised", "settled"])
            self.assertEqual(got[0][2].get("request"), "toolu_ro")
            time.sleep(0.3)
            self.assertTrue(items.empty(), "no other line is yielded: %r" % (
                [items.get_nowait()[1] for _ in range(items.qsize())],))

    def test_a_subscriber_gone_while_nothing_was_said_is_let_go_at_its_lease(self):
        """The daemon expires a stream that says nothing (a session whose mod stopped beating); its handler,
        with nothing to write, finds the closed peer at the subscriber lease and ends."""
        c = self.child(env={"SMINOS_BRIDGE_SUBSCRIBER_LEASE": "0.5"})
        st = Stream(c.sock, "?only=status")
        until(lambda: st.lines)
        subscribers = lambda: call(c.sock, "GET", "/status")[1].get("subscribers")
        self.assertEqual(subscribers(), 1)
        st.close()
        self.assertTrue(until(lambda: subscribers() == 0, 3.0), "the silent subscription let go")


class RestTest(Base):
    """The status line's `rest`, which a device's mark stands on (sminos_point)."""

    def test_rest_is_no_turn_and_nothing_given_that_has_not_entered(self):
        c = self.child()
        rest = lambda: call(c.sock, "GET", "/status")[1].get("rest")
        self.assertIsNone(rest(), "a mod that does not say what waits (an older one)")
        key = {"project": "p", "writer": "m/a", "seq": 7}
        beat = lambda turn=None, waits=(): c.post({"type": "heartbeat", "t": 0, "state": {
            **MODE, "mainTurn": turn, "waits": list(waits)}})
        beat()
        self.assertIs(rest(), True)
        s = Stream(c.sock, "?only=status")
        self.addCleanup(s.close)
        self.assertTrue(until(lambda: s.lines))
        c.post({"type": "delivered", "key": key, "outcome": "submitted"})
        self.assertIs(rest(), False, "given to the engine, not in the conversation yet")
        self.assertTrue(until(lambda: s.of("status")), "and pushed")
        c.post({"type": "delivered", "key": key, "outcome": "held", "hold": "panel"})
        self.assertIs(rest(), False)
        for outcome in ("entered", "refused"):
            c.post({"type": "delivered", "key": key, "outcome": "submitted"})
            c.post({"type": "delivered", "key": key, "outcome": outcome, "reason": "x"})
            self.assertIs(rest(), True, outcome)
        c.post({"type": "turn", "phase": "start", "turnId": "t1", "agentId": None, "t": 0})
        self.assertIs(rest(), False)
        c.post({"type": "turn", "phase": "complete", "turnId": "t1", "agentId": None, "t": 0})
        self.assertIs(rest(), True)
        beat(waits=[key])
        self.assertIs(rest(), False, "a beat says the whole of it")
        beat()
        self.assertIs(rest(), True)
        c.post({"type": "session", "phase": "moved"})
        self.assertIs(rest(), False, "the session left this process")


class DialogTest(Base):
    """E4: the terminal's answer, observed only while a dialog is drawn, bound to that dialog."""

    def closed_by_terminal(self, c, rid):
        return c.wait(rid, 0) == (410, {"reason": "terminal"})

    def test_waiting_then_another_state_is_the_terminals_answer(self):
        c = self.child()
        c.write_record("waiting")
        c.raise_("toolu_a")
        time.sleep(0.3)
        self.assertEqual(c.wait("toolu_a")[0], 204, "pending")
        c.write_record("busy")
        self.assertTrue(until(lambda: self.closed_by_terminal(c, "toolu_a"), 3.0), "the record left waiting")
        status, body = c.decide("toolu_a")
        self.assertEqual(status, 409)
        self.assertEqual(body["winner"], "terminal")
        self.assertFalse([l for l in c.lines if l.get("op") not in ("lane",)],
                         "nothing was sent to the mod for the dialog: it stays the terminal's")

    def test_waiting_is_kept_across_gaps(self):
        c = self.child()
        c.write_record("waiting")
        c.raise_("toolu_g")
        time.sleep(0.3)
        with open(c.record, "w") as f:
            f.write("{torn")                      # unreadable: no observation
        time.sleep(0.3)
        c.write_record("waiting", sid=str(uuid.uuid4()))   # another session's (a /clear): no observation
        time.sleep(0.3)
        self.assertEqual(c.wait("toolu_g")[0], 204, "neither closed it")
        c.write_record("busy")
        self.assertTrue(until(lambda: self.closed_by_terminal(c, "toolu_g"), 3.0),
                        "the waiting seen before the gap is kept, and a later state settles it")

    def test_a_dialog_never_seen_waiting_is_not_closed(self):
        c = self.child()
        c.write_record("busy")
        c.raise_("toolu_n")
        time.sleep(0.5)
        c.write_record("idle")
        time.sleep(0.5)
        self.assertEqual(c.wait("toolu_n")[0], 204)
        self.assertEqual(c.decide("toolu_n")[0], 200, "a client's decision is taken")
        self.assertEqual(c.wait("toolu_n")[0], 200, "and handed to the mod's poll")

    def test_a_read_begun_before_a_dialog_was_drawn_never_applies_to_it(self):
        """In-process: a read that began while only an earlier dialog was drawn (the record still `waiting`
        from it) returns after the later dialog is raised: it marks the earlier one only, and a later `busy`
        closes the earlier one only."""
        sid = str(uuid.uuid4())
        bridge = B.Bridge(sid, os.path.join(BASE, "none.sock"))
        bridge.presence = os.path.join(BASE, "rec.json")
        now = int(time.time() * 1000)
        bridge.ingest([{"type": "raised", "request": "A", "tool": "Bash", "input": {}, "t": now}])
        reading, release = threading.Event(), threading.Event()
        answers = ["waiting"]
        real = B.presence_status

        def slow(path, session):
            reading.set()
            release.wait(5)
            return answers[0]

        B.presence_status = slow
        try:
            t = threading.Thread(target=bridge.observe)
            t.start()
            self.assertTrue(reading.wait(5))
            bridge.ingest([{"type": "raised", "request": "B", "tool": "Bash", "input": {}, "t": now}])
            release.set()
            t.join(5)
            self.assertTrue(bridge.pending["A"]["saw_waiting"])
            self.assertFalse(bridge.pending["B"]["saw_waiting"], "the read began before B was drawn")
            answers[0] = "busy"
            release.set()
            bridge.observe()
        finally:
            B.presence_status = real
        self.assertTrue(bridge.pending["A"]["closed"])
        self.assertFalse(bridge.pending["B"]["closed"], "an earlier dialog's observation never closes a later one")

    def test_decide_reads_bound_the_same_way(self):
        """A client's decision reads the record too: a read begun before its dialog was drawn says nothing."""
        sid = str(uuid.uuid4())
        bridge = B.Bridge(sid, os.path.join(BASE, "none2.sock"))
        bridge.presence = os.path.join(BASE, "rec2.json")
        now = int(time.time() * 1000)
        real = B.presence_status
        B.presence_status = lambda path, session: "busy"
        try:
            bridge.ingest([{"type": "raised", "request": "A", "tool": "Bash", "input": {}, "t": now}])
            bridge.pending["A"]["saw_waiting"] = True
            bridge.pending["A"]["drawn"] = bridge.obs_gen + 5   # drawn after the read the decision takes
            status, _ = bridge.decide("A", {"behavior": "allow", "by": "m-1"})
        finally:
            B.presence_status = real
        self.assertEqual(status, 200, "the read did not close a dialog drawn after it began")

    def test_a_move_s_question_may_wait_longer_than_a_fetch(self):
        asked = []

        class Asked(B._Handler):
            def __init__(self, op):
                self.path, self.op = "/command?wait=90000", op
                command = staticmethod(lambda body, ms: (asked.append(ms), (200, {}))[1])
                bridge = type("Bridge", (), {"command": command, "sent": staticmethod(lambda cid: None)})
                self.server = type("Server", (), {"bridge": bridge})
                self.do_POST()

            def _body(self):
                return {"op": self.op}

            def _send(self, *a):
                pass
        for op in ("move-state", "ping"):
            Asked(op)
        self.assertEqual(asked, [B.MOVE_WAIT_MAX, B.COMMAND_WAIT_MAX])

    def test_a_background_window_is_read_when_it_starts(self):
        """A background subagent's dialog is drawn only at its window's deadline: a waiting-then-busy before
        it says nothing of it; at the deadline the record is read at once."""
        c = self.child()
        c.write_record("waiting")
        deadline = int(time.time() * 1000) + 800
        c.raise_("toolu_bg", agentId="a1", deadline=deadline)
        time.sleep(0.2)
        c.write_record("busy")
        time.sleep(0.2)
        c.write_record("waiting")
        self.assertTrue(until(lambda: time.time() * 1000 > deadline + 300, 3.0))
        self.assertEqual(c.wait("toolu_bg")[0], 204, "a change before its window says nothing")
        c.write_record("idle")
        self.assertTrue(until(lambda: self.closed_by_terminal(c, "toolu_bg"), 3.0),
                        "the waiting read at the window's start, then idle: the terminal's answer")

    def test_two_dialogs_a_flip_between_them_withdraws_only_the_offer(self):
        """The limit E4 leaves (the record tells no dialog from another): with two drawn, the terminal answers
        the first and the record goes waiting → busy → waiting; the second is closed here. Closing withdraws
        the remote offer only: the poll ends (410), a client's decision is refused, and nothing at all goes to
        the engine for it, whose dialog stays the terminal's."""
        c = self.child()
        c.write_record("waiting")
        c.raise_("toolu_1")
        c.raise_("toolu_2")
        time.sleep(0.3)
        c.post({"type": "settled", "request": "toolu_1", "winner": "terminal", "outcome": "allow", "by": "terminal"})
        c.write_record("busy")
        self.assertTrue(until(lambda: self.closed_by_terminal(c, "toolu_2"), 3.0))
        c.write_record("waiting")
        self.assertEqual(c.decide("toolu_2")[0], 409)
        time.sleep(0.2)
        self.assertEqual([l for l in c.lines if l.get("op") not in ("lane",)], [],
                         "no command, no decision, nothing reached the mod")
        status, body = call(c.sock, "GET", "/requests/toolu_2")
        self.assertEqual(status, 200, "still pending: only the terminal settles it")

    def test_a_racing_remote_decision_and_the_terminal_never_both_win(self):
        """A client's decision against the terminal's answer: the poll is handed the decision exactly when the
        client was told it was taken, and ends as the terminal's exactly when the client was refused. Each
        ordering once for certain (the decision first, the terminal first), then raced."""
        c = self.child()
        for i in range(12):
            rid = "toolu_r%d" % i
            c.write_record("waiting")
            c.raise_(rid)
            time.sleep(0.15)
            got = {}
            t = threading.Thread(target=lambda: got.setdefault("d", c.decide(rid)))
            if i == 0:
                t.start()
                t.join(5)
                c.write_record("busy")
            elif i == 1:
                c.write_record("busy")
                time.sleep(0.5)   # the watch sees it at once; the dialog is the terminal's before the decision
                t.start()
            elif i % 2:
                t.start()
                c.write_record("busy")
            else:
                c.write_record("busy")
                t.start()
            t.join(5)
            first = {}

            def answered():
                r = c.wait(rid, 0)   # a decision is handed once: the first answer that is not 204 is the one
                if r[0] != 204:
                    first["poll"] = r
                return "poll" in first
            self.assertTrue(until(answered, 3.0), "the poll ends (%s)" % rid)
            poll = first["poll"]
            if i == 0:
                self.assertEqual(got["d"][0], 200, "a decision before the terminal's answer is taken")
            if i == 1:
                self.assertEqual(got["d"][0], 409, "a decision after the terminal's answer is refused")
            if got["d"][0] == 200:
                self.assertEqual(poll[0], 200, "a decision taken is the one handed out (%s)" % rid)
            else:
                self.assertEqual(got["d"][0], 409)
                self.assertEqual(poll, (410, {"reason": "terminal"}), "a refused decision leaves the terminal's (%s)"
                                 % rid)
            c.post({"type": "settled", "request": rid, "winner": "terminal", "outcome": "allow", "by": "terminal"})

    def test_a_drawn_dialog_is_watched_not_polled(self):
        """While a dialog is drawn the child waits on a watch of its own record: a quiet record wakes it no
        more than an idle child; a write is seen at once. Linux: one inotify instance while drawn, none after."""
        c = self.child()
        c.write_record("waiting")
        c.raise_("toolu_w")
        time.sleep(0.5)
        if sys.platform.startswith("linux"):
            self.assertEqual(c.fds().get("inotify"), 1, "one instance while the dialog is drawn")
        before = c.csw()
        time.sleep(2.0)
        self.assertLessEqual(c.csw() - before, 4, "no 0.25 s read while a watch stands")
        began = time.monotonic()
        c.write_record("busy")
        self.assertTrue(until(lambda: self.closed_by_terminal(c, "toolu_w"), 3.0, 0.002))
        self.assertLess(time.monotonic() - began, 1.0)
        c.post({"type": "settled", "request": "toolu_w", "winner": "terminal", "outcome": "allow", "by": "terminal"})
        if sys.platform.startswith("linux"):
            self.assertTrue(until(lambda: c.fds().get("inotify") == 0, 2.0), "the instance let go with the dialog")

    def test_with_no_watch_the_record_is_read_only_while_a_dialog_is_drawn(self):
        """Where no watch on the record can be had (every one refused): the 0.25 s read, for the drawn dialog
        only."""
        c = self.child(code=NO_WATCH)
        c.write_record("waiting")
        c.raise_("toolu_p")
        time.sleep(0.6)
        before = c.csw()
        time.sleep(1.0)
        self.assertGreaterEqual(c.csw() - before, 3, "the record read on its timer while the dialog is drawn")
        c.write_record("busy")
        self.assertTrue(until(lambda: self.closed_by_terminal(c, "toolu_p"), 3.0), "read on the 0.25 s timer")
        c.post({"type": "settled", "request": "toolu_p", "winner": "terminal", "outcome": "allow", "by": "terminal"})
        time.sleep(0.5)
        before = c.csw()
        time.sleep(2.0)
        self.assertLessEqual(c.csw() - before, 4, "no read once no dialog is drawn")


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
