#!/usr/bin/env python3
"""The bridge child without sminos.py (sminos_light, sminos_http, sminos_bridge.work_done): what it loads, the work
it has `daemon run`'s executor do in its place, and that nothing of a session's is lost, done twice or changed when
the executor does not take the work, ends in the middle of it, or is another version than the child.

The child is the real one (sminos_cli.py bridge), this process its mod; the daemon is a real `daemon run`, or a
stand-in on its socket that breaks in one way. Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test
(test_threads.Machine). Run: python3 -B sminos/tests/test_light_bridge.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import http.client
import http.server
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_thin import SCRIPTS, Thin, X  # noqa: E402 — a home short enough for a socket's path, a daemon that serves
from test_threads import records, sminos  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402
import sminos_bridge as B  # noqa: E402
import sminos_http  # noqa: E402
import sminos_light as light  # noqa: E402

CLI = os.path.join(SCRIPTS, "sminos_cli.py")
# Modules an ordinary child never loads, each megabytes of every session's: sminos.py, and what it was replaced for.
HEAVY = {"sminos", "http.client", "http.server", "email", "email.message", "argparse", "tempfile", "sminos_holder"}


class Child:
    """A bridge child, this process its mod; what it imports is on its stderr (`-X importtime`)."""

    def __init__(self, case, sid, *more, cli=CLI, env=None):
        self.err = os.path.join(case.home, "child-%d.err" % time.monotonic_ns())
        e = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        e.update(SMINOS_THIN_TRACE=case.trace, **(env or {}))
        with open(self.err, "w") as err:
            self.proc = subprocess.Popen([sys.executable, "-B", "-X", "importtime", cli, "bridge", "--session", sid,
                                          *more], stdout=subprocess.PIPE, stderr=err, text=True, env=e)
        case.addCleanup(self.stop)
        hello = json.loads(self.proc.stdout.readline())
        assert hello["op"] == "hello", hello
        self.sock, self.nonce = hello["socket"], hello["nonce"]
        threading.Thread(target=self.proc.stdout.read, daemon=True).start()

    def post(self, *events):
        c = B._UnixConnection(self.sock, 10)
        try:
            c.request("POST", "/events", body=json.dumps(list(events)).encode(),
                      headers={"Content-Type": "application/json", "X-Bridge-Nonce": self.nonce})
            status = c.getresponse().status
        finally:
            c.close()
        assert status == 204, status

    def said(self):
        with open(self.err) as f:
            return "".join(line for line in f if not line.startswith("import time:"))

    def loaded(self):
        with open(self.err) as f:
            return {line.rpartition("|")[2].strip() for line in f if line.startswith("import time:")}

    def stop(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            self.proc.wait(20)
        self.proc.stdout.close()


def span(uuid, text):
    return {"type": "assistant", "uuid": uuid, "message": {"content": [
        {"type": "text", "text": "<message>%s</message>" % text}]}}


class StandIn:
    """A thing on the executor's socket that answers a call with `lines`, then ends the connection once `go`, or
    the caller's end, is read; with `run`, carries the work out first (its outcome is then what is lost)."""

    def __init__(self, case, *lines, run=None):
        self.path = os.path.join(os.environ["SMINOS_HOME"], "daemon", "cli.sock")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.bind(self.path)
        self.s.listen(8)
        self.lines, self.run, self.calls, self.went = lines, run, [], 0
        case.addCleanup(self.close)
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            with c:
                req, fds = X._recv_call(c)
                self.calls.append(req["argv"])
                for line in self.lines:
                    c.sendall(json.dumps(line).encode() + b"\n")
                try:
                    if self.lines and c.recv(64):
                        self.went += 1
                        if self.run:
                            with os.fdopen(os.dup(fds[0]), "rb") as f:
                                self.run(json.loads(f.read()))
                except OSError:
                    pass
                for fd in fds:
                    if fd is not None:
                        os.close(fd)

    def close(self):
        self.s.close()
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self.path)


READY = {"t": "ready", "v": 1, "pid": 1}


class Work(Thin):

    def exported(self):
        """The texts of the project's messages to its human, in the log's order."""
        return [e.get("text") for e in self.events(kinds=("message",))]

    def settled(self, texts):
        self.assertTrue(wait_for(lambda: self.exported() == texts, 30), (self.exported(), self.traced(), self.daemon_log()))

    def lane_said(self, sid):
        """The session's lane on its record already, so its child has nothing of its own to write there."""
        self.assertTrue(records.set_controller(sid, "A"))

    def child(self, sid, *more, **kw):
        c = Child(self, sid, *more, **kw)
        c.post({"type": "session", "phase": "start", "session": sid, "cwd": self.root, "t": 0},
               {"type": "resync", "turns": [], "streaming": [], "agents": [], "t": 0})
        return c

    def test_an_ordinary_child_loads_none_of_it_and_its_work_is_the_executor_s(self):
        sid, _ = self.opened("alpha", inbox=True)
        self.start_daemon()
        c = self.child(sid)
        c.post({"type": "export", "records": [span("e1", "one \ud83d\ude00"), span("e2", "two")], "t": 1})
        self.settled(["one \U0001f600", "two"])
        # The Stop hook's rows are the same ones: nothing twice.
        c.post({"type": "export", "records": [span("e2", "two"), span("e3", "three")], "t": 2})
        self.settled(["one \U0001f600", "two", "three"])
        c.post({"type": "inbox", "text": "wake now", "t": 3})
        self.assertTrue(wait_for(lambda: self.inbox(sid), 30), c.said())
        self.assertEqual(len(self.inbox(sid)), 1)
        self.assertIn("wake now", self.inbox(sid)[0])
        self.assertEqual([(t["verb"], t["served"]) for t in self.traced()], [("bridge-work", True)] * 4,
                         self.traced())   # the two exports, the wake, and the lane on the session's record
        self.assertEqual(c.loaded() & HEAVY, set())
        self.assertEqual(c.said(), "")

    def test_exports_larger_than_a_pipe_arrive_whole_and_in_order(self):
        sid, _ = self.opened("alpha")
        self.start_daemon()
        c = self.child(sid)
        want = []
        for n in range(4):
            texts = ["%d-%d %s" % (n, k, "x" * 60000) for k in range(5)]
            want += texts
            c.post({"type": "export", "records": [span("b%d-%d" % (n, k), t) for k, t in enumerate(texts)], "t": n})
        self.settled(want)
        self.assertTrue(all(t["served"] for t in self.traced()), self.traced())

    def test_the_lane_goes_on_the_record_once(self):
        sid, _ = self.opened("alpha")
        self.start_daemon()
        with mock.patch.object(B, "S", light), without_sminos():
            self.assertTrue(B.relay_controller(sid, "B"))
            held = light.json_at(records.record_path(sid))["controller"]
            self.assertEqual(held["lane"], "B")
            self.assertTrue(B.relay_controller(sid, "B"))   # said already: nothing asked, `since` kept
            self.assertEqual(light.json_at(records.record_path(sid))["controller"], held)
            self.assertFalse(B.relay_controller("5f0c2a1e-6b7d-4c3e-9a8f-0123456789ab", "B"))   # no record yet

    def test_without_the_executor_the_child_does_the_work_itself(self):
        """No daemon; one that refuses (an executor of before the verb); one that answers nothing: today's path."""
        for name, lines in (("none", None), ("older", [{"t": "refuse", "v": 1, "why": "not a served verb"}]),
                            ("mute", [])):
            with self.subTest(name):
                self.fresh()
                self.trace = os.path.join(self.home, "thin-trace.jsonl")
                sid, _ = self.opened("alpha", inbox=True)
                self.lane_said(sid)
                gone = StandIn(self, *lines) if lines is not None else None
                c = self.child(sid)
                c.post({"type": "export", "records": [span("e1", "one")], "t": 1},
                       {"type": "inbox", "text": "wake now", "t": 1},
                       {"type": "export", "records": [span("e2", "two")], "t": 1})
                self.settled(["one", "two"])
                self.assertTrue(wait_for(lambda: self.inbox(sid), 30), c.said())
                self.assertEqual(len(self.inbox(sid)), 1)
                self.assertIn("sminos", c.loaded())
                if gone:
                    self.assertEqual((len(gone.calls), gone.went), (1, 0))   # asked once, not again
                    gone.close()
                c.stop()

    def test_an_outcome_lost_is_an_export_done_once_and_a_wake_never_twice(self):
        sid, _ = self.opened("alpha", inbox=True)
        self.lane_said(sid)
        did = []

        def run(order):
            did.append(order["op"])
            self.assertEqual(B.work(sid, order), 0)
        gone = StandIn(self, READY, run=run)
        c = self.child(sid)
        c.post({"type": "inbox", "text": "wake now", "t": 1})
        self.assertTrue(wait_for(lambda: "may not have arrived" in c.said(), 30), c.said())
        c.post({"type": "export", "records": [span("e1", "one")], "t": 1})
        self.assertTrue(wait_for(lambda: "sminos" in c.loaded() and self.exported(), 30), c.said())
        c.post({"type": "export", "records": [span("e1", "one"), span("e2", "two")], "t": 2})   # its own by now
        self.settled(["one", "two"])
        self.assertEqual((did, gone.went), (["inbox", "export"], 2))
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_an_executor_that_ends_before_the_work_loses_no_export(self):
        sid, _ = self.opened("alpha")
        StandIn(self, READY)   # takes it, and is gone with nothing done
        c = self.child(sid)
        c.post({"type": "export", "records": [span("e1", "one")], "t": 1})
        self.settled(["one"])

    def test_a_form_the_executor_does_not_know_is_done_here(self):
        sid, _ = self.opened("alpha")
        self.start_daemon()
        order = json.dumps({"v": 99, "op": "export", "cwd": self.root, "records": [span("e1", "one")]})
        code, out, err = self.run_cli("bridge-work", "--session", sid, stdin=order, thin=False)
        self.assertEqual((code, out), (B.WORK_UNKNOWN, ""), err)
        self.assertEqual(self.exported(), [])
        for stdin in (order[:40], "", "[]", json.dumps({"v": 1, "op": "later"})):   # cut off; an op of a later child
            self.assertEqual(self.run_cli("bridge-work", "--session", sid, stdin=stdin, thin=False)[0], B.WORK_UNKNOWN)
        with mock.patch("sminos_thin.work", return_value=(True, B.WORK_UNKNOWN)), \
                mock.patch.object(B, "S", light), without_sminos():
            self.assertEqual(B.work_done(sid, {"op": "export", "cwd": self.root, "records": [span("e1", "one")]}), 0)
        self.assertEqual(self.exported(), ["one"])

    def test_a_frame_names_its_sender_and_else_the_bridge(self):
        import sminos
        for order, sender in (({}, B.WAKE_SENDER), ({"sender": "subagent"}, "subagent")):
            with mock.patch.object(sminos, "peer_for_session", return_value={"pid": 1}), \
                    mock.patch.object(sminos, "socket_path_of", return_value="/s"), \
                    mock.patch.object(sminos, "send_frame") as sent:
                self.assertEqual(B.work("a" * 8, {"v": B.WORK_V, "op": "inbox", "text": "t", **order}), 0)
            sent.assert_called_once_with("/s", "t", sender)

    def test_a_child_of_another_version_is_served(self):
        """A session keeps its child across the daemon's updates: the executor takes its work whatever its scripts,
        and refuses the same copy's CLI verbs, as ever."""
        other = os.path.join(self.home, "other")
        shutil.copytree(SCRIPTS, other, ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(other, "sminos_words.py"), "a") as f:
            f.write("\n# another version\n")
        sid, _ = self.opened("alpha")
        self.start_daemon()
        c = self.child(sid, cli=os.path.join(other, "sminos_cli.py"))
        c.post({"type": "export", "records": [span("e1", "one")], "t": 1})
        self.settled(["one"])
        self.run_cli("who", "HEAD", argv0=os.path.join(other, "sminos_cli.py"))
        self.assertEqual([(t["verb"], t["served"]) for t in self.traced()], [("bridge-work", True)] * 2 + [("who", False)])

    def test_a_daemon_restart_between_exports_loses_and_doubles_nothing(self):
        sid, _ = self.opened("alpha")
        proc = self.start_daemon()
        c = self.child(sid)
        want = ["n%d" % n for n in range(12)]
        for n, text in enumerate(want):
            if n == 4:
                proc.send_signal(signal.SIGKILL)   # at once, whatever it was doing
            if n == 8:
                proc.wait(20)
                self.start_daemon()
            c.post({"type": "export", "records": [span("r%d" % n, text)], "t": n})
        self.settled(want)

    def test_arguments_that_are_not_the_mod_s_are_the_parser_s(self):
        for argv in (["--session", "nope"], ["--session"], [], ["--what", "x"]):
            code, _, err = self.run_cli("bridge", *argv)
            self.assertEqual(code, sminos.EXIT_USAGE, (argv, err))
            self.assertTrue(err)
        with mock.patch.dict(os.environ, {"SMINOS_HOME": os.path.join(self.home, "new", "root")}):
            old = os.umask(0o022)
            try:
                Child(self, "5f0c2a1e-6b7d-4c3e-9a8f-0123456789ab")
            finally:
                os.umask(old)
            self.assertEqual(os.stat(os.environ["SMINOS_HOME"]).st_mode & 0o777, 0o700)
        sid, _ = self.opened("alpha")
        self.lane_said(sid)
        c = self.child(sid, "--lane", "match", "--launch=5f0c2a1e")
        self.assertEqual(c.loaded() & HEAVY, set())


@contextlib.contextmanager
def without_sminos():
    """sminos.py as not loaded, as a child has it, though this process holds it."""
    real = B.work

    def work(session, order):
        sys.modules["sminos"] = sminos
        return real(session, order)
    with mock.patch.object(B, "work", work), mock.patch.dict(sys.modules):
        del sys.modules["sminos"]
        yield


class Light(unittest.TestCase):

    def test_each_function_says_what_sminos_s_says(self):
        me, gone = os.getpid(), subprocess.Popen(["true"])
        gone.wait()
        for name in ("EXIT_USAGE", "EXIT_UNKNOWN", "UUID_RE", "MEMBER_MARK"):
            self.assertEqual(getattr(light, name), getattr(sminos, name), name)
        cases = [("pid_alive", (v,)) for v in (me, str(me), 1, gone.pid, "x", None)] \
            + [("parent_pid", (v,)) for v in (me, str(me), gone.pid, "x", None)] \
            + [("engine_spare", (v,)) for v in ({}, {"spare": True}, {"spare": 1}, {"spare": False})] \
            + [("_mtime", (v,)) for v in (__file__, "/no/such")] + [("root", ()), ("config_dir", ())]
        for env in ({}, {"SMINOS_HOME": ""}, {"SMINOS_HOME": "/a", "DAEMON_HOME": "/b"}, {"DAEMON_HOME": "/b"},
                    {"CLAUDE_CONFIG_DIR": "~/c"}, {"CLAUDE_CONFIG_DIR": "rel"}):
            with mock.patch.dict(os.environ, env):
                for name, args in cases:
                    self.assertEqual(getattr(light, name)(*args), getattr(sminos, name)(*args), (name, args, env))
        self.assertIs(light.__getattr__("log_read"), sminos.log_read)

    def test_what_it_says_and_writes_is_the_same(self):
        said = []
        for m in (light, sminos):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                m.warn("one")
                with self.assertRaises(SystemExit) as e:
                    m.die("two", 7)
                with self.assertRaises(SystemExit) as agora, mock.patch.dict(os.environ, {"AGORA_HOME": "x"}):
                    m.root()
            said.append((err.getvalue(), e.exception.code, agora.exception.code))
        self.assertEqual(*said)
        d = sminos.tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        got = []
        for m in (light, sminos):
            path = os.path.join(d, m.__name__)
            for data in ({"a": "é😀", "n": [1, None]}, {"b": 2}):
                m.write_json(path, data)
                self.assertEqual(m.json_at(path), data)
            with open(path, "rb") as f:
                got.append((f.read(), os.stat(path).st_mode))
        self.assertEqual(*got)
        self.assertEqual(sorted(os.listdir(d)), ["sminos", "sminos_light"])   # nothing beside them


REQUESTS = {
    "get": b"GET /a?b=1 HTTP/1.1\r\nHost: x\r\nX-One:  two \r\n\r\n",
    "bare lf": b"GET /a HTTP/1.1\nX-One: two\n\n",
    "1.0": b"GET /a HTTP/1.0\r\n\r\n",
    "post": b"POST /p HTTP/1.1\r\ncontent-LENGTH: 5\r\n\r\nhello",
    "expect": b"POST /p HTTP/1.1\r\nExpect: 100-continue\r\nContent-Length: 5\r\n\r\nhello",
    "double slash": b"GET //a//b HTTP/1.1\r\n\r\n",
    "repeated field": b"GET /a HTTP/1.1\r\nX-One: 1\r\nx-one: 2\r\n\r\n",
    "latin field": b"GET /a HTTP/1.1\r\nX-One: caf\xe9\r\n\r\n",
    "no method": b"BREW /a HTTP/1.1\r\n\r\n",
    "syntax": b"GET /a b HTTP/1.1\r\n\r\n",
    "version": b"GET /a HTTP/9x\r\n\r\n",
    "http 2": b"GET /a HTTP/2.0\r\n\r\n",
    "long line": b"GET /" + b"a" * 65536 + b" HTTP/1.1\r\n\r\n",
    "long field": b"GET /a HTTP/1.1\r\nX-One: " + b"a" * 65536 + b"\r\n\r\n",
    "many fields": b"GET /a HTTP/1.1\r\n" + b"".join(b"X-%d: 1\r\n" % n for n in range(102)) + b"\r\n",
    "nothing": b"",
    "empty line": b"\r\n\r\n",
}


class Http(unittest.TestCase):

    def answers(self, base):
        """Each request's answer from a server of the handlers' own kind of methods on `base`."""
        class H(base):
            server_version = "sminos-test"

            def log_message(self, *_a):
                pass

            def answer(self, body=b""):
                data = json.dumps([self.command, self.path, self.headers.get("x-ONE"), body.decode(),
                                   self.headers.get("X-None", "none")]).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)
                self.close_connection = True

            def do_GET(self):
                self.answer()

            def do_POST(self):
                self.answer(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        if base is http.server.BaseHTTPRequestHandler:
            H.protocol_version = "HTTP/1.1"
        out = {}
        for name, raw in REQUESTS.items():
            a, b = socket.socketpair()
            with a, b:
                t = threading.Thread(target=self.one, args=(H, b), daemon=True)
                t.start()
                with contextlib.suppress(OSError):
                    a.sendall(raw)
                with contextlib.suppress(OSError):
                    a.shutdown(socket.SHUT_WR)
                got = b""
                with contextlib.suppress(OSError):
                    while chunk := a.recv(65536):
                        got += chunk
                t.join(10)
            out[name] = got
        return out

    @staticmethod
    def one(handler, sock):
        try:
            handler(sock, "", None)
        except OSError:
            pass
        finally:
            sock.close()   # both ways: a send of more than it read ends too

    def test_it_answers_as_http_server_does(self):
        theirs, ours = self.answers(http.server.BaseHTTPRequestHandler), self.answers(sminos_http.Handler)
        for name in REQUESTS:
            a, b = (re.sub(rb"Date: [^\r]*", b"Date", x[name]) for x in (theirs, ours))
            if b" 200 OK" in a or name == "nothing":
                self.assertEqual(a.replace(b"BaseHTTP/0.6 ", b""), b, name)
            else:   # an error: the same status (its page alone where it read no version), JSON for its page
                if name == "empty line":
                    a = b"HTTP/1.1 400"   # http.server ends the connection without a word
                code = re.search(rb"^HTTP/1.1 (\d+)|Error code: (\d+)", a)
                self.assertEqual(b.split(b" ")[1], code and (code[1] or code[2]), (name, a[:80], b[:80]))
                self.assertIn(b"\r\n\r\n{\"error\": ", b, name)
        for line in (b" 2", b"none", b"X-Two : 2"):
            with mock.patch.dict(REQUESTS, {"get": b"GET /a HTTP/1.1\r\nX-One: 1\r\n" + line + b"\r\n\r\n"}, clear=True):
                self.assertTrue(self.answers(sminos_http.Handler)["get"].startswith(b"HTTP/1.1 400 "), line)
        self.assertGreater(sum(b" 200 OK" in v for v in ours.values()), 7)


if __name__ == "__main__":
    unittest.main()
