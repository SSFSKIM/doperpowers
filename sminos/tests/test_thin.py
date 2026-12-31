#!/usr/bin/env python3
"""The thin CLI (M6 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md:
E7, acceptance item 7 and item 4's `say` leg): the common verbs served by
`daemon run`'s executor (sminos_executor) through sminos_thin, compared with
today's path (TODAY: sminos imported and run as sminos_cli.py runs it once
the executor declines, with no thin call) in the same home, on a real
`daemon run`.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test
(test_threads.Machine); sessions are `sleep` processes with engine records
and inbox stand-ins. Each CLI call is a real process through sminos_cli.py.
Run: python3 -B sminos/tests/test_thin.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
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
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
# A home under /tmp: macOS's own temporary directory is deep enough that a poke's socket path (daemon/poke/run.sock)
# passes AF_UNIX's 104 bytes, and these tests time what pokes make fast.
if sys.platform == "darwin" and os.path.isdir("/tmp"):
    os.environ["TMPDIR"] = "/tmp"
    tempfile.tempdir = None

from test_threads import SCRIPTS, sminos  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402
from test_loop import BIG, Daemon  # noqa: E402
import sminos_executor as X  # noqa: E402
import test_tasks  # noqa: E402
import test_threads  # noqa: E402

CLI_MAIN = os.path.join(SCRIPTS, "sminos_cli.py")
# Today's path whole: what sminos_cli.py runs past the thin client (sminos imported from the scripts directory
# given first, then its main), never asking the executor. Only sminos_cli.py dispatches to sminos_thin.
TODAY = "import sys; sys.path[0] = sys.argv.pop(1); sys.argv[0] = 'sminos'; import sminos; sminos.main()"
IS_MAC = sys.platform == "darwin"


def norm(text):
    """Output with what differs between two runs of one verb made the same: event refs, ages and times, and
    which deliverer took a say's event (today's own push, or daemon run's pass its poke woke, whose lines are
    sminos.DELIVERED_ELSEWHERE and SETTLED_UNSEEN: a race today's path runs on every call)."""
    text = re.sub(r": (sent(?: \(%s\))?|%s)$" % (re.escape(sminos.DELIVERED_ELSEWHERE),
                                                 re.escape(sminos.SETTLED_UNSEEN).replace("%s", r"\S+")),
                  ": DELIVERED", text, flags=re.M)
    text = re.sub(r"\b[0-9a-f]{8}:\d+\b|\b[\w.-]+/human:\d+\b", "REF", text)
    # An age: list's (12s), its `active 12s`, or --json's seconds.
    text = re.sub(r"\(\d+[smhd]\)|\bactive \d+[smhd]\b|\b\d+\.\d+\b", "AGE", text)
    return re.sub(r"\d\d:\d\d:\d\d", "TIME", text)


class Thin(Daemon):
    """A real `daemon run` and its executor over the test's home."""

    def setUp(self):
        super().setUp()
        self.trace = os.path.join(self.home, "thin-trace.jsonl")

    def daemon_log(self):
        try:
            with open(os.path.join(self.home, "daemon.out")) as f:
                out = f.read()[-3000:]
        except OSError:
            out = ""
        return super().daemon_log() + "\n--- daemon.out:\n" + out

    def start_daemon(self, **env):
        env.setdefault("SMINOS_WAITER_INJECT", "1")   # thin_figures forces a status write (a pass)
        proc = super().start_daemon(**env)
        sock = os.path.join(os.environ["SMINOS_HOME"], "daemon", "cli.sock")
        self.assertTrue(wait_for(lambda: _connectable(sock), 30), "the executor serves: %s" % self.daemon_log())
        qsock = os.path.join(os.environ["SMINOS_HOME"], "daemon", "query.sock")
        self.assertTrue(wait_for(lambda: _connectable(qsock), 30), "the queries are served")
        return proc

    def run_cli(self, *argv, sid=None, thin=True, cwd=None, env=None, stdin=None, timeout=60, argv0=CLI_MAIN):
        """The CLI at `argv0` (a sminos_cli.py) as a process; `thin=False`: today's path of the same scripts
        (TODAY)."""
        e = dict(os.environ)
        e.pop("CLAUDE_CODE_SESSION_ID", None)
        if sid:
            e["CLAUDE_CODE_SESSION_ID"] = sid
        e["SMINOS_THIN_TRACE"] = self.trace
        e.update(env or {})
        cmd = [sys.executable, "-B", argv0] if thin else [sys.executable, "-B", "-c", TODAY, os.path.dirname(argv0)]
        r = subprocess.run(cmd + list(argv), cwd=cwd or self.root, env=e,
                           capture_output=True, text=True, input=stdin, timeout=timeout)
        return r.returncode, r.stdout, r.stderr

    def thin_figures(self):
        """The loop's thin figures (sminos_executor.Queries.stats) as of now: a pass asked, which writes them."""
        before = os.stat(self.status_path()).st_mtime_ns if os.path.exists(self.status_path()) else 0
        sminos.sibling_module("sminos_projection").send_inject("sweep")
        wait_for(lambda: os.path.exists(self.status_path()) and os.stat(self.status_path()).st_mtime_ns != before, 5)
        return self.loop_figures().get("thin", {})

    def status_path(self):
        return os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")

    def executor_figures(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "executor.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def layer_read(self):
        """The executor's member layer has read every log once."""
        self.assertTrue(wait_for(lambda: self.executor_figures().get("layer", {}).get("ready"), 60),
                        (self.executor_figures(), self.daemon_log()))

    def elsewhere(self, pid, alias):
        """Another machine's member of a project registered here, by its own writer's events."""
        p = sminos.make_project(pid, pid.rpartition("-")[2], "", "")
        sminos.register_if_absent(p)
        sid = str(uuid.uuid4())
        w = "farhost/" + sid
        sminos.log_append(p, w, "joined", session=sid, alias=alias, name_source="user", machine="farhost", cwd="/x")
        sminos.log_append(p, w, "state", session=sid, state="idle")
        sminos.forget_caches()
        return sid

    def in_channel(self, *sids):
        """The channel `desk`, registered here, with the threads of these sessions in it."""
        import sminos_channels as channels
        cid = "5c2a9e10-7b3d-8f41-9a6c-2d4e6f8a0b1c"
        sminos.register_if_absent(sminos.make_project(cid, "desk", "", "", {"url": "http://127.0.0.1:9",
                                                                            "org": "org-1"}))
        sminos.forget_caches()
        for sid in sids:
            self.assertEqual(channels.change(sminos.threads_module().stamp(sid), cid, "add", sid).state, "applied")
            sminos.forget_caches()

    def traced(self):
        try:
            with open(self.trace) as f:
                return [json.loads(line) for line in f if line.strip()]
        except OSError:
            return []

    def last_trace(self):
        rows = self.traced()
        return rows[-1] if rows else {}

    def events(self, p=None, kinds=("say", "human")):
        sminos.forget_caches()
        return [e for e in sminos.log_read(p or self.p) if e["kind"] in kinds]


def _connectable(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(1)
    try:
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


class SayTest(Thin):

    def test_a_session_say_is_today_s(self):
        """A session's tagged say, served and today's, in one home: the same lines, the same event, delivered."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta hello there", sid=a, env={"SMINOS_THIN_DEBUG": "1"})
        self.assertTrue(self.last_trace().get("served"), self.traced())
        code0, out0, err0 = self.run_cli("say", "@beta hello there", sid=a, thin=False)
        self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)))
        said = [e for e in self.events() if e.get("text") == "@beta hello there"]
        self.assertEqual(len(said), 2)
        for e in said:
            e.pop("seq"), e.pop("ts")
        self.assertEqual(said[0], said[1])
        self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if "hello there" in c]) == 2, 10))
        thin = self.thin_figures()
        self.assertEqual((thin.get("one"), thin.get("deliver")), (1, 1), thin)

    def test_explicit_say_modes_are_served_like_direct_calls(self):
        """Each mode keeps its body opaque and its own audience across consecutive executor calls."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        c, _ = self.opened("gamma", inbox=True)
        self.start_daemon()
        for args, body, targets in ((("--to", "@beta"), "@all literal target", {b}),
                                    (("--broadcast",), "@beta literal broadcast", {b, c}),
                                    (("--log",), "@all literal note", set())):
            with self.subTest(mode=args[0]):
                before = len(self.traced())
                code, out, err = self.run_cli("say", *args, body, sid=a)
                rows = self.traced()[before:]
                self.assertEqual([(r["verb"], r["served"]) for r in rows], [("say", True)], rows)
                self.assertEqual(code, 0, out + err)
                code0, out0, err0 = self.run_cli("say", *args, body, sid=a, thin=False)
                self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)))
                said = [e for e in self.events() if e.get("text") == body]
                self.assertEqual(len(said), 2, said)
                for e in said:
                    e.pop("seq"), e.pop("ts")
                self.assertEqual(said[0], said[1])
                if targets:
                    self.assertEqual({r["session"] for r in said[0]["to"]}, targets)
                else:
                    self.assertEqual(said[0]["to"], "*")
                self.assertEqual(bool(said[0].get("wake")), args[0] == "--broadcast")
                for sid in (a, b, c):
                    if sid in targets:
                        self.assertTrue(wait_for(lambda: sum(body in f for f in self.inbox(sid)) == 2, 10))
                    else:
                        self.assertFalse(any(body in f for f in self.inbox(sid)))
        # --json is served too: its one object, the session its tag reached (MessageAgent's read).
        before = len(self.traced())
        code, out, err = self.run_cli("say", "--json", "--to", "@beta", "@all literal json", sid=a)
        rows = self.traced()[before:]
        self.assertEqual([(r["verb"], r["served"]) for r in rows], [("say", True)], rows)
        self.assertEqual(code, 0, out + err)
        self.assertEqual([(r["to"], r["session"], r["failed"]) for r in json.loads(out)["recipients"]],
                         [("@beta", b, False)])

    def test_a_persons_say_is_today_s(self):
        """No session in the caller's environment: a person's words, served as today's."""
        self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta from a person")
        self.assertTrue(self.last_trace().get("served"), self.traced())
        code0, out0, err0 = self.run_cli("say", "@beta from a person", thin=False)
        self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)))
        said = [e for e in self.events() if e.get("text") == "@beta from a person"]
        self.assertEqual(len(said), 2, said)
        for e in said:
            e.pop("seq"), e.pop("ts")
        self.assertEqual(said[0], said[1])
        self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if "from a person" in c]) == 2, 10))

    def test_a_say_from_a_directory_that_is_not_utf8_is_served(self):
        """A caller whose directory's name is bytes that are not UTF-8 (Linux allows it; APFS refuses the name, so
        the test skips there): served, the same say as today's, delivered (the events spec's M8: the executor's
        lines carry such a path losslessly)."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        odd = os.path.join(self.root, os.fsdecode(b"sub\xff\xfe"))
        try:
            os.mkdir(odd)
        except OSError as e:
            self.skipTest("this filesystem refuses a name that is not UTF-8 (%s)" % e)
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta from an odd place", sid=a, cwd=odd)
        self.assertTrue(self.last_trace().get("served"), self.traced())
        code0, out0, err0 = self.run_cli("say", "@beta from an odd place", sid=a, cwd=odd, thin=False)
        self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)))
        self.assertEqual(code, 0, err)
        said = [e for e in self.events() if e.get("text") == "@beta from an odd place"]
        self.assertEqual(len(said), 2, said)
        self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if "odd place" in c]) == 2, 10))
        thin = self.thin_figures()
        self.assertEqual(thin.get("deliver"), 1, thin)

    def test_concurrent_callers_each_append_once_and_are_delivered_once(self):
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        self.start_daemon()
        results = {}

        def one(i):
            results[i] = self.run_cli("say", "@beta burst %d" % i, sid=a)
        ts = [threading.Thread(target=one, args=(i,)) for i in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertTrue(all(r[0] == 0 for r in results.values()), results)
        self.assertTrue(all(r["served"] for r in self.traced()), self.traced())
        texts = [e["text"] for e in self.events()]
        for i in range(8):
            self.assertEqual(texts.count("@beta burst %d" % i), 1, texts)
        self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if "burst" in c]) >= 8, 15), self.inbox(b))
        got = self.inbox(b)
        for i in range(8):
            self.assertEqual(len([c for c in got if ("burst %d" % i) in c]), 1, got)

    def test_a_stalled_inbox_answers_within_today_s_bound(self):
        """The recipient's inbox accepts and never reads: the say returns as today's inline push does, with
        its pending line, within DELIVER_WAIT, and the event is appended once."""
        a, _ = self.opened("alpha", inbox=True)
        b, bproc = self.opened("beta")
        path = os.path.join(self.home, "st.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        srv.listen(8)
        held = []
        stop = threading.Event()

        def accept():
            srv.settimeout(0.2)
            while not stop.is_set():
                try:
                    held.append(srv.accept()[0])
                except OSError:
                    pass
        th = threading.Thread(target=accept, daemon=True)
        th.start()
        self.addCleanup(lambda: (stop.set(), th.join(), srv.close(), [c.close() for c in held]))
        self.peer_set(bproc, messagingSocketPath=path)
        self.start_daemon()
        text = "x" * 400000
        began = time.monotonic()
        code, out, err = self.run_cli("say", "-", sid=a, stdin="@beta " + text)
        took = time.monotonic() - began
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertEqual(code, 0, err)
        self.assertLess(took, X.DELIVER_WAIT + 3, (out, err))
        self.assertEqual(len([e for e in self.events() if e.get("text", "").endswith(text)]), 1)
        self.assertIn("beta", out + err)


class FallbackTest(Thin):

    def test_a_retryable_inbox_failure_is_still_owed(self):
        a, _ = self.opened("alpha", inbox=True)
        b, proc = self.opened("beta", inbox=True)
        self.refusing(b, proc)
        code, out, err = self.run_cli("say", "--json", "--to", "@beta", "--", "-", sid=a, stdin="retry " + BIG)
        self.assertEqual(self.attempts_of(b, sminos.writer_id(a)), 1, (out, err))
        later = self.run_cli("say", "--json", "--to", "@beta", "afterwards", sid=a)
        self.answering(b, proc)
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.received(b, "afterwards"), 15), self.daemon_log())
        self.assertEqual(sum("retry " in frame for frame in self.inbox(b)), 1)
        for rc, said, errors in [(code, out, err), later]:
            with self.subTest(said=said):
                self.assertEqual(rc, 0, (said, errors))
                recipient, = json.loads(said)["recipients"]
                self.assertFalse(recipient["failed"])
                self.assertRegex(recipient["status"], r"^recorded: .*the daemon delivers it")

    def test_the_daemon_retries_before_a_persons_say_reads_the_settlement(self):
        b, proc = self.opened("beta", inbox=True)
        self.refusing(b, proc)
        load = sminos.delivered_load

        def after_retry(project, sid):
            record = load(project, sid)
            if sid == b and any(w.get("attempts") for w in record.values()):
                with mock.patch.object(sminos, "delivered_load", load):
                    self.answering(b, proc)
                    self.tick()
                return load(project, sid)
            return record

        with mock.patch.object(sminos, "delivered_load", after_retry), mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            code, out = self.cli("say", "--json", "--to", "@beta", "person " + BIG)
        self.assertTrue(wait_for(lambda: self.received(b, "person "), 5))
        self.assertEqual(code, 0, out)
        recipient, = json.loads(out)["recipients"]
        self.assertTrue(recipient["status"].startswith("sent"), out)

    def test_a_given_up_inbox_failure_is_final(self):
        a, _ = self.opened("alpha", inbox=True)
        b, proc = self.opened("beta", inbox=True)
        self.refusing(b, proc)
        with mock.patch.multiple(sminos, DELIVERY_ATTEMPTS=1, DELIVERY_WINDOW_S=0), \
                mock.patch.dict(os.environ, CLAUDE_CODE_SESSION_ID=a):
            code, out = self.cli("say", "--json", "--to", "@beta", "give up " + BIG)
        self.assertEqual(code, sminos.EXIT_PARTIAL, out)
        recipient, = json.loads(out)["recipients"]
        self.assertTrue(recipient["failed"])
        self.assertTrue(recipient["status"].startswith("failed:"))
        self.assertFalse(self.owed_to(b))

    def test_no_daemon_is_today_s_path_whole(self):
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        code, out, err = self.run_cli("say", "@beta no daemon", sid=a)
        self.assertEqual(self.last_trace().get("served"), False, self.traced())
        self.assertIn("no executor", self.last_trace()["why"])
        code0, out0, err0 = self.run_cli("say", "@beta no daemon", sid=a, thin=False)
        self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)))
        self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if "no daemon" in c]) == 2, 10))

    def test_an_interpreter_setting_the_executor_lacks_is_refused(self):
        a, _ = self.opened("alpha", inbox=True)
        self.opened("beta", inbox=True)
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta pythonpath", sid=a, env={"PYTHONPATH": self.home})
        self.assertEqual((code, self.last_trace().get("served")), (0, False), (out, err))
        self.assertIn("PYTHONPATH", self.last_trace()["why"])

    def test_a_copy_of_the_same_code_is_served_and_its_reply_line_names_the_copy(self):
        """A byte-identical copy of the scripts elsewhere is the same code: served, and what the verb names of
        its own CLI (a reply line in the recipient's frame) names the copy, as today's process would."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        copy = os.path.join(self.home, "copy")
        shutil.copytree(SCRIPTS, copy, ignore=shutil.ignore_patterns("__pycache__"))
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta via the copy", sid=a,
                                      env={}, cwd=None, argv0=os.path.join(copy, "sminos_cli.py"))
        self.assertEqual(code, 0, err)
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertTrue(wait_for(lambda: any("via the copy" in c for c in self.inbox(b)), 10))
        frame = next(c for c in self.inbox(b) if "via the copy" in c)
        # Today's frame names whichever install delivered it first: the caller's own push, or daemon run's pass
        # that its append's poke woke. Served, the same two: the pass the call's ask began names the caller's.
        self.assertIn('[To reply, use MessageAgent with to: "@', frame)
        code0, out0, err0 = self.run_cli("say", "@beta via the copy", sid=a, thin=False,
                                         argv0=os.path.join(copy, "sminos_cli.py"))
        self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)))
        self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if "via the copy" in c]) == 2, 10))

    def test_other_code_is_refused_and_runs_today_s_path(self):
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        copy = os.path.join(self.home, "other")
        shutil.copytree(SCRIPTS, copy, ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(copy, "sminos.py"), "a") as f:
            f.write("\n# another version\n")
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta other code", sid=a, argv0=os.path.join(copy, "sminos_cli.py"))
        self.assertEqual(code, 0, err)
        self.assertEqual(self.last_trace().get("served"), False, self.traced())
        self.assertIn("not the executor's code", self.last_trace()["why"])
        self.assertTrue(wait_for(lambda: any("other code" in c for c in self.inbox(b)), 10))
        # AgentRegistry's door is served all the same, as today's path of that copy answers: a session keeps its
        # version across the daemon's updates.
        for text in ("{}", '{"scope": "@beta"}', '{"nope": 1}'):
            with self.subTest(stdin=text):
                got = self.run_cli("registry", "-", sid=a, stdin=text, argv0=os.path.join(copy, "sminos_cli.py"))
                self.assertTrue(self.last_trace().get("served"), self.traced())
                today = self.run_cli("registry", "-", sid=a, stdin=text, thin=False,
                                     argv0=os.path.join(copy, "sminos_cli.py"))
                self.assertEqual((got[0], norm(got[1]), norm(got[2])), (today[0], norm(today[1]), norm(today[2])))
        # MessageAgent's send too, in the one shape whose arguments and report are a contract; a copy's own listings
        # stay its own code's.
        code, out, err = self.run_cli("say", "--require-session", "--json", "--to", "@beta", "--", "-", sid=a,
                                      stdin="across versions", argv0=os.path.join(copy, "sminos_cli.py"))
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertEqual((code, json.loads(out)["recipients"][0]["failed"]), (0, False), (out, err))
        self.assertEqual(len([e for e in self.events() if e.get("text") == "across versions"]), 1)
        self.assertEqual(self.run_cli("list", sid=a, argv0=os.path.join(copy, "sminos_cli.py"))[0], 0)
        self.assertEqual(self.last_trace().get("served"), False, self.traced())
        # But for a copy whose registry takes another form: its own code answers it.
        client = os.path.join(copy, "sminos_thin.py")
        with open(client) as f:
            code = f.read()
        self.assertIn('"registry": 1,', code)
        with open(client, "w") as f:
            f.write(code.replace('"registry": 1,', '"registry": 2,'))
        self.assertEqual(self.run_cli("registry", "-", sid=a, stdin="{}", argv0=os.path.join(copy, "sminos_cli.py"))[0], 0)
        self.assertEqual(self.last_trace().get("served"), False, self.traced())


    def test_a_send_out_of_time_says_what_it_did_and_exits_through_the_executor(self):
        """SAY_BY already past: nothing is recorded, the report says so of every tag, and the served call's code is
        the report's, not an unknown outcome's words."""
        a, _ = self.opened("alpha", inbox=True)
        self.opened("beta", inbox=True)
        self.start_daemon()
        code, out, err = self.run_cli("say", "--require-session", "--json", "--to", "@beta", "--to", "@nobody", "--",
                                      "-", sid=a, stdin="too late", env={"SMINOS_SAY_BY": "1"})
        self.assertTrue(self.last_trace().get("served"), self.traced())
        report = json.loads(out)
        self.assertEqual((code, report["nothing_sent"], [r["to"] for r in report["recipients"]]),
                         (4, True, ["@beta", "@nobody"]), (out, err))
        self.assertIn("send it again", report["recipients"][0]["reason"])
        self.assertEqual([e for e in self.events() if e.get("text") == "too late"], [])


class FreshnessTest(Thin):

    def test_an_older_copys_rename_on_a_cold_writer_is_seen_by_the_next_say(self):
        """E7's freshness against writes (acceptance item 7): gamma's own writer is cold (untouched past
        HOT_FOR, so on macOS no descriptor watches it), and an older copy, which pokes nothing, appends gamma's
        rename to `beta` there, making @beta ambiguous. The next served say to @beta refuses as today's does
        (exit 4, nothing appended), never a unique send on the projection as it stood before the write."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        g, gproc = self.live(name="gamma", inbox=True)
        self.peer_set(gproc, nameSource="derived")   # a name its human never gave: a rename in the log holds
        self.transcript(g)
        self.reconcile()
        self.age_writers(1200)
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta before", sid=a)
        self.assertEqual(code, 0, err)
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertTrue(wait_for(lambda: any("before" in c for c in self.inbox(b)), 10))
        self.age_writers(1200)
        time.sleep(0.3)
        self.write_own(g, [{"kind": "renamed", "alias": "beta", "name_source": "user"}])
        n = len(self.events())
        code, out, err = self.run_cli("say", "@beta after", sid=a)
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertEqual(self.events()[n:], [], "nothing appended")
        self.assertEqual(code, 4, (out, err))
        self.assertIn("ambiguous", err)
        code0, out0, err0 = self.run_cli("say", "@beta after", sid=a, thin=False)
        self.assertEqual((code, out, err), (code0, out0, err0))

    S1 = "beef0001-0000-4000-8000-000000000001"
    S2 = "beef0001-0000-4000-8000-000000000002"

    def test_an_org_wide_short_is_served_and_today_s(self):
        """`@alias#short` and a bare `@short`, the forms the hello tells every session to reach anyone in the
        org by (M8 of the events spec): served by the daemon's candidates (Logs.short_homes, Queries.org_ids),
        with today's output and event, where today's code reads every project known here."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", sid=self.S1, inbox=True)
        self.start_daemon()
        for tag, text in (("@beta#beef0001", "by its short"), ("@beef0001", "by a bare short"),
                          ("@" + self.S1, "by its id")):
            code, out, err = self.run_cli("say", "%s %s" % (tag, text), sid=a)
            self.assertTrue(self.last_trace().get("served"), self.traced())
            code0, out0, err0 = self.run_cli("say", "%s %s" % (tag, text), sid=a, thin=False)
            self.assertEqual((code, norm(out), norm(err)), (code0, norm(out0), norm(err0)), tag)
            self.assertEqual(code, 0, err)
            said = [e for e in self.events() if e.get("text") == "%s %s" % (tag, text)]
            self.assertEqual(len(said), 2, said)
            for e in said:
                e.pop("seq"), e.pop("ts")
            self.assertEqual(said[0], said[1])
            self.assertTrue(wait_for(lambda: len([c for c in self.inbox(b) if text in c]) == 2, 10), tag)
        thin = self.thin_figures()
        self.assertEqual((thin.get("one"), thin.get("org ids")), (3, 3), thin)

    def test_an_older_copys_rename_on_a_cold_writer_makes_a_short_ambiguous_at_once(self):
        """E7's freshness for the org-wide forms: gamma, whose session shares beta's short, appends a rename to
        `beta` in its own cold writer as an older copy does (no poke, no fact on macOS): the next served
        `@beta#beef0001` refuses as today's does, never a unique send on the rows from before the write."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", sid=self.S1, inbox=True)
        g, gproc = self.live(sid=self.S2, name="gamma", inbox=True)
        self.peer_set(gproc, nameSource="derived")
        self.transcript(g)
        self.reconcile()
        self.age_writers(1200)
        self.start_daemon()
        code, out, err = self.run_cli("say", "@beta#beef0001 before", sid=a)
        self.assertEqual(code, 0, err)
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.age_writers(1200)
        time.sleep(0.3)
        self.write_own(g, [{"kind": "renamed", "alias": "beta", "name_source": "user"}])
        n = len(self.events())
        code, out, err = self.run_cli("say", "@beta#beef0001 after", sid=a)
        self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertEqual(self.events()[n:], [], "nothing appended")
        self.assertEqual(code, 4, (out, err))
        self.assertIn("ambiguous", err)
        code0, out0, err0 = self.run_cli("say", "@beta#beef0001 after", sid=a, thin=False)
        self.assertEqual((code, out, err), (code0, out0, err0))
        code, out, err = self.run_cli("say", "@beef0001 two share it", sid=a)
        self.assertEqual(code, 4, (out, err))
        self.assertEqual((code, out, err), self.run_cli("say", "@beef0001 two share it", sid=a, thin=False))

    def test_a_listing_sees_every_write_completed_before_it(self):
        """E7's freshness over the executor's member layer, which no fact reaches: once it has read the logs, an
        older copy's rename on a cold writer, a writer file rewritten whole, one removed and a project that
        appears are each in the next served listing, and nothing is reconciled into the log by it."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        g, gproc = self.live(name="gamma", inbox=True)
        self.peer_set(gproc, nameSource="derived")
        self.transcript(g)
        self.reconcile()
        self.age_writers(1200)
        self.start_daemon()
        self.layer_read()

        def listed(*argv, stdin=None):
            code, out, err = self.run_cli(*argv, sid=a, stdin=stdin)
            self.assertTrue(self.last_trace().get("served"), self.traced())
            self.assertEqual(code, 0, err)
            return out
        self.assertNotIn("delta", listed("list"))
        self.write_own(g, [{"kind": "renamed", "alias": "delta", "name_source": "user"}])
        for argv, stdin in ((("list",), None), (("registry", "-"), "{}")):
            out = listed(*argv, stdin=stdin)
            self.assertIn("delta", out)
            self.assertNotIn("gamma", out)
        path = sminos.writer_path(self.p, sminos.writer_id(g))
        with open(path) as f:
            lines = f.read()
        with open(path + ".new", "w") as f:
            f.write(lines.replace('"delta"', '"omega"'))
        os.replace(path + ".new", path)
        out = listed("list")
        self.assertIn("omega", out)
        self.assertNotIn("delta", out)
        self.assertNotIn("newcomer", listed("list", "--org"))
        self.elsewhere("local-q", "newcomer")
        self.assertIn("newcomer", listed("registry", "-", stdin='{"scope": "org"}'))
        figures = self.executor_figures()
        self.assertEqual(figures["layer"]["warmups"], 1, "each of these the child read itself: %s" % figures)

    def test_a_say_in_a_channel_resolves_in_its_child(self):
        """A bare alias from a sender in a channel is looked up in its channels' rosters too, every project's
        rows: the daemon leaves it to the child, which reads it from the executor's layer with today's result."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        self.in_channel(a, b)
        self.start_daemon()
        self.layer_read()
        for text in ("@beta one", "@nobody two"):
            code, out, err = self.run_cli("say", text, sid=a)
            self.assertTrue(self.last_trace().get("served"), self.traced())
            today = self.run_cli("say", text, sid=a, thin=False)
            self.assertEqual((code, norm(out), norm(err)), (today[0], norm(today[1]), norm(today[2])), text)
        said = [e for e in self.events() if "one" in (e.get("text") or "")]
        self.assertEqual(len(said), 2, said)
        for e in said:
            e.pop("seq"), e.pop("ts")
        self.assertEqual(said[0], said[1])

    def test_a_name_held_before_yields_to_a_running_session_not_joined_yet(self):
        """@beta is gamma's earlier name, and a running session named beta is in no log yet: a served say from a
        sender in a channel, and from one in none, reaches the running beta as today's does, never gamma."""
        a, _ = self.opened("alpha", inbox=True)
        c, _ = self.opened("carol", inbox=True)
        g, gproc = self.live(name="beta", inbox=True)
        self.peer_set(gproc, nameSource="derived")
        self.transcript(g)
        self.reconcile()
        self.write_own(g, [{"kind": "renamed", "alias": "beta", "name_source": "user"}])
        self.write_own(g, [{"kind": "renamed", "alias": "gamma", "name_source": "user"}])
        self.in_channel(a)
        self.start_daemon()
        self.layer_read()
        served = X.Served(os.environ["SMINOS_HOME"])
        self.addCleanup(served._drop)
        layer = X.Layer(sminos)
        tag = {"raw": "@beta", "name": "beta", "short": "", "project": ""}
        self.addCleanup(sminos.VIEW_SERVED.clear)
        for sid in (a, c):
            sminos.forget_caches()
            sminos.VIEW_SERVED[:] = [layer.served]
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
                self.assertIsNone(served.resolve(sminos, self.p, tag, sid), "a former name is today's code")
                got = served.resolve(sminos, self.p, dict(tag, raw="@gamma", name="gamma"), sid)
            self.assertEqual(got[1].session, g)
        self.assertEqual((served.stats["here"], served.stats["one"]), (1, 1), served.stats)

    def test_only_the_daemons_word_lets_a_child_resolve_itself(self):
        """No query socket, or any reason but the sender's channels: today's code, which reconciles."""
        a, _ = self.opened("alpha")
        self.opened("beta")
        self.in_channel(a)
        layer = X.Layer(sminos)
        self.addCleanup(sminos.VIEW_SERVED.clear)
        tag = {"raw": "@beta", "name": "beta", "short": "", "project": ""}
        for answer, resolved in ((None, False), ({"t": "today", "why": "coverage degraded"}, False),
                                 ({"t": "today", "why": "unread"}, False), ({"t": "today", "why": "failed"}, False),
                                 ({"t": "today", "why": "in channels"}, True)):
            sminos.forget_caches()
            sminos.VIEW_SERVED[:] = [layer.served]
            served = X.Served(os.environ["SMINOS_HOME"])
            with mock.patch.object(served, "_ask", lambda *_: answer), \
                    mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": a}):
                self.assertEqual(served.resolve(sminos, self.p, tag, a) is not None, resolved, answer)

    def test_a_tag_after_one_today_s_code_took_sees_what_that_wrote(self):
        """A say's tags share one look, and a tag left to today's code ends it: that code reconciles, so the name of
        the next tag may have moved."""
        a, _ = self.opened("alpha")
        members = {}
        for name in ("beta", "gamma"):
            members[name], proc = self.live(name=name)
            self.peer_set(proc, nameSource="derived")   # a name its human never gave: a rename in the log holds
            self.transcript(members[name])
        self.reconcile()
        self.write_own(members["gamma"], [{"kind": "renamed", "alias": "old", "name_source": "user"}])
        self.write_own(members["gamma"], [{"kind": "renamed", "alias": "gamma", "name_source": "user"}])
        self.in_channel(a)
        layer = X.Layer(sminos)
        self.addCleanup(sminos.VIEW_SERVED.clear)
        served = X.Served(os.environ["SMINOS_HOME"])
        sminos.forget_caches()
        sminos.VIEW_SERVED[:] = [layer.served]

        def reached(name):
            found = served.resolve(sminos, self.p, {"raw": "@" + name, "name": name, "short": "", "project": ""}, a)
            return found and found[1].session
        with mock.patch.object(served, "_ask", lambda *_: {"t": "today", "why": X.IN_CHANNELS}), \
                mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": a}):
            self.assertEqual(reached("beta"), members["beta"])
            self.assertTrue(served.look, "kept for the next tag")
            self.assertIsNone(reached("old"), "a former name is today's code")
            self.write_own(members["beta"], [{"kind": "renamed", "alias": "delta", "name_source": "user"}])
            self.write_own(members["gamma"], [{"kind": "renamed", "alias": "beta", "name_source": "user"}])
            self.assertEqual(reached("beta"), members["gamma"])

    def age_writers(self, seconds):
        d = os.path.dirname(sminos.writer_path(self.p, sminos.writer_id("x")))
        t = time.time() - seconds
        for name in os.listdir(d):
            os.utime(os.path.join(d, name), (t, t))


class AcceptanceTest(Thin):

    def test_a_child_ended_after_go_is_an_unknown_outcome_never_run_again(self):
        a, _ = self.opened("alpha", inbox=True)
        self.opened("beta", inbox=True)
        self.start_daemon()
        e = dict(os.environ, CLAUDE_CODE_SESSION_ID=a, SMINOS_THIN_TRACE=self.trace)
        p = subprocess.Popen([sys.executable, "-B", CLI_MAIN, "say", "-"], cwd=self.root, env=e,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.wait()))
        child = self.served_child()
        os.kill(child, signal.SIGKILL)
        out, err = p.communicate("@beta never\n", timeout=20)
        self.assertEqual(p.returncode, 4, err)
        self.assertIn("not known", err)
        time.sleep(1)
        self.assertFalse(any("never" in (e.get("text") or "") for e in self.events()))
        self.assertEqual(len([r for r in self.traced() if r["verb"] == "say"]), 1, "never resubmitted")

    def test_a_caller_gone_after_go_ends_its_child_before_it_acts_further(self):
        a, _ = self.opened("alpha", inbox=True)
        self.opened("beta", inbox=True)
        self.start_daemon()
        e = dict(os.environ, CLAUDE_CODE_SESSION_ID=a, SMINOS_THIN_TRACE=self.trace)
        r, w = os.pipe()
        p = subprocess.Popen([sys.executable, "-B", CLI_MAIN, "say", "-"], cwd=self.root, env=e,
                             stdin=r, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r)
        child = self.served_child()
        p.kill()
        p.wait()
        self.assertTrue(wait_for(lambda: not _alive(child), 10), "the child ended with its caller")
        try:
            os.write(w, b"@beta orphaned\n")
        except BrokenPipeError:
            pass   # no reader left: the child is gone
        os.close(w)
        time.sleep(1)
        self.assertFalse(any("orphaned" in (e.get("text") or "") for e in self.events()))

    def served_child(self):
        """The executor's child serving the one call in flight (a `say -` reading its stdin)."""
        status = os.path.join(os.environ["SMINOS_HOME"], "daemon", "executor.json")
        with open(status) as f:
            ex = json.load(f)["pid"]
        found = []

        def one():
            out = subprocess.run(["pgrep", "-P", str(ex)], capture_output=True, text=True).stdout.split()
            found[:] = [int(x) for x in out]
            return len(found) == 1
        self.assertTrue(wait_for(one, 10), found)
        time.sleep(0.3)   # past `go`: the child is reading the caller's stdin
        return found[0]


class ContextTest(Thin):

    def test_who_and_list_are_byte_for_byte_today_s(self):
        a, _ = self.opened("alpha", inbox=True)
        self.opened("beta", inbox=True)
        self.start_daemon()
        for argv in (("who",), ("who", "--session"), ("who", "beta"), ("list",), ("list", "--json"),
                     ("list", "--here"), ("who", "no-such-one"), ("say", "--help"), ("who", "-h"), ("list", "--help")):
            for sid in (a, None):
                with self.subTest(argv=argv, session=bool(sid)):
                    got = self.run_cli(*argv, sid=sid)
                    self.assertTrue(self.last_trace().get("served"), self.traced())
                    today = self.run_cli(*argv, sid=sid, thin=False)
                    self.assertEqual((got[0], norm(got[1]), norm(got[2])), (today[0], norm(today[1]), norm(today[2])))
                    self.assertEqual(got[1].count("\n"), today[1].count("\n"))

    REGISTRY = ("{}", '{"scope": "org"}', '{"scope": "org", "include": "all"}', '{"scope": "self"}',
                '{"scope": "channels"}', '{"scope": "subagents"}', '{"scope": "@beta"}', '{"scope": "@nobody"}',
                '{"filter": "beta"}', '{"host": "local"}', '{"scope": "desk"}', '{"nope": 1}')

    def test_the_registry_and_the_wide_lists_are_byte_for_byte_today_s(self):
        """AgentRegistry's door and the lists that read every project, for a session in a channel, in a home of
        three projects: each address printed, each refusal, from the executor's member layer as from the files."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        for name in ("q", "r"):
            where = os.path.join(self.root, name)
            os.makedirs(where)
            sminos.write_json(os.path.join(where, ".smns"), {"id": "local-" + name, "name": name})
        self.elsewhere("local-q", "beta")
        self.in_channel(a, b)
        self.start_daemon()
        self.layer_read()
        calls = [(("registry", "-"), x) for x in self.REGISTRY] + \
            [(argv, None) for argv in (("list",), ("list", "--org"), ("list", "--org", "--all"), ("list", "beta"),
                                       ("list", "--org", "--json"), ("list", "desk"), ("who", "@beta"))]
        for argv, text in calls:
            with self.subTest(argv=argv, stdin=text):
                got = self.run_cli(*argv, sid=a, stdin=text)
                self.assertTrue(self.last_trace().get("served"), self.traced())
                today = self.run_cli(*argv, sid=a, stdin=text, thin=False)
                self.assertEqual((got[0], norm(got[1]), norm(got[2])), (today[0], norm(today[1]), norm(today[2])))
        self.assertNotIn("its log read whole", self.daemon_log())

    def test_a_closed_stdin_is_the_childs_closed_stdin(self):
        """The caller's descriptors as they were before its socket took the lowest free number."""
        a, _ = self.opened("alpha", inbox=True)
        self.opened("beta", inbox=True)
        self.start_daemon()
        got = []
        for thin in (True, False):
            e = dict(os.environ, CLAUDE_CODE_SESSION_ID=a, SMINOS_THIN_TRACE=self.trace)
            cmd = [sys.executable, "-B", CLI_MAIN] if thin else [sys.executable, "-B", "-c", TODAY, SCRIPTS]
            done = subprocess.run(cmd + ["say", "-"], cwd=self.root, env=e, timeout=30,
                                  capture_output=True, text=True, stdin=None, preexec_fn=lambda: os.close(0))
            got.append((done.returncode, done.stdout, done.stderr))
            if thin:
                self.assertTrue(self.last_trace().get("served"), self.traced())
        self.assertEqual(got[0], got[1])
        self.assertEqual(self.events(), [])

    def test_a_childs_pid_and_parent_are_its_callers(self):
        """_context makes the caller's pid (from the socket's peer) and its parent (its word) this process's."""
        code = (
            "import os, sys, socket; sys.path.insert(0, %r); fd = int(sys.argv[1])\n"
            "import sminos_executor as X\n"
            "import sminos\n"
            "a, b = socket.socketpair()\n"
            "req = {'fds': [0, 1, 2], 'env': dict(os.environ), 'argv': ['who'], 'scripts': %r, 'ppid': 777}\n"
            "X._context(sminos, req, [os.dup(0), os.dup(1), os.dup(2)], 4242)\n"
            "os.write(fd, ('%%d %%d' %% (os.getpid(), os.getppid())).encode())\n" % (SCRIPTS, SCRIPTS))
        r, w = os.pipe()
        done = subprocess.run([sys.executable, "-B", "-c", code, str(w)], pass_fds=(w,), timeout=60,
                              capture_output=True, text=True)
        os.close(w)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(os.read(r, 100), b"4242 777")
        os.close(r)

    def test_no_served_verb_reads_its_own_ancestry(self):
        """Static: os.getppid is read only by the processes that are never a served call (the bridge's child,
        its holder, the uplink, a move's stand-in) and by the thin path itself. A new reader is a context the executor does not
        carry: carry it in _context, or keep its verb off the served list."""
        readers = set()
        for name in os.listdir(SCRIPTS):
            if name.endswith(".py"):
                with open(os.path.join(SCRIPTS, name)) as f:
                    if re.search(r"\bgetppid\(", f.read()):
                        readers.add(name)
        self.assertLessEqual(readers, {"sminos_bridge.py", "sminos_holder.py", "sminos_holder_deliveries.py",
                                       "sminos_uplink.py", "sminos_move_follow.py",
                                       "sminos_thin.py", "sminos_executor.py"}, readers)

    # Where code uses its own pid as the process running rather than as a name for the CLI's process: a signal to
    # itself, a wait on itself, its own state read by pid or through /proc/self's view of the process (os.getpid
    # names the caller in a served child, _context). Each place that does, and why no served verb reaches it.
    SELF = re.compile(r"kill\(os\.getpid\(\)|waitpid\(os\.getpid\(\)|proc_start\(os\.getpid\(\)|"
                      r"\"-p\", str\(os\.getpid\(\)|/proc/%d\S*\" % os\.getpid\(\)|/proc/self/(environ|cmdline|cwd|exe|stat)|"
                      r"children_of\(os\.getpid\(\)")
    SELF_KNOWN = {
        ("sminos_daemon.py", "proc_start(os.getpid()"),     # census_published: the census child, never a served verb
        ("sminos_daemon.py", "children_of(os.getpid()"),    # daemon run's own reaping
        ("sminos_move_journal.py", "kill(os.getpid()"),     # a move's fault point, set by its tests alone
    }

    def test_no_served_verb_uses_its_pid_as_the_running_process(self):
        found = set()
        for name in os.listdir(SCRIPTS):
            if name.endswith(".py") and name not in ("sminos_bridge.py", "sminos_holder.py", "sminos_uplink.py"):
                with open(os.path.join(SCRIPTS, name)) as f:
                    for m in self.SELF.finditer(f.read()):
                        found.add((name, m.group(0)))
        self.assertLessEqual(found, self.SELF_KNOWN, found - self.SELF_KNOWN)


class ForkSafetyTest(Thin):

    def test_the_executor_loads_nothing_fork_unsafe_and_a_child_reaches_urllib(self):
        self.opened("alpha", inbox=True)
        self.start_daemon()
        with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "executor.json")) as f:
            self.assertEqual(json.load(f)["unsafe"], [])
        code = (
            "import os, sys; sys.path.insert(0, %r)\n"
            "import sminos_executor as X\n"
            "s = X._import_spied(); s._PARSER[:] = [s.build_parser()]; X._warm(s)\n"
            "assert not X.unsafe_loaded(), X.unsafe_loaded()\n"
            "pid = os.fork()\n"
            "if pid == 0:\n"
            "    import urllib.request; urllib.request.getproxies(); os._exit(0)\n"
            "print(os.waitpid(pid, 0)[1])\n" % SCRIPTS)
        out = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, "0"), out.stderr)


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


class AnswerRules(unittest.TestCase):
    """The loop's rules for which pass answers a served say's ask (sminos_executor.Queries)."""

    def test_a_line_carries_any_str_os_gives_and_gives_it_back_exactly(self):
        """The executor's lines (both ways: a child's asks, the loop's answers) are ASCII: a path that is not
        UTF-8 (surrogate escapes, as os gives one) and a lone surrogate go and come back as they were, and the
        path names the same bytes (the events spec's M8; it was an encoding error before)."""
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        msg = {"t": "deliver", "scripts": os.fsdecode(b"/tmp/s\xff/scripts"), "q": "caf\u00e9 \ud800", "n": 1}
        X._send(a, msg)
        line = b.recv(65536)
        self.assertTrue(line.endswith(b"\n"))
        line.decode("ascii")
        got = json.loads(line)
        self.assertEqual(got, msg)
        self.assertEqual(os.fsencode(got["scripts"]), b"/tmp/s\xff/scripts")

    def test_z_the_scripts_digest_takes_a_name_that_is_not_utf8_by_its_bytes(self):
        """A file name the filesystem holds as bytes that are not UTF-8 (a str with surrogate escapes here, as
        listdir gives it on Linux) digests by those bytes rather than failing the executor's start."""
        import io
        from unittest import mock
        names = ["a.py", "p\udcff.py"]
        with mock.patch.object(X.os, "listdir", lambda d: list(names)), \
                mock.patch("builtins.open", lambda path, mode="r": io.BytesIO(b"x")):
            got = X._digest("/nowhere")
        self.assertEqual(len(got), 64)

    def test_a_child_believes_no_transcript_listing_it_inherited(self):
        """The executor listed the engine's transcripts a moment ago; one written since is in a child's first ask."""
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        index = sminos.TranscriptIndex()
        index.refresh(base)
        os.makedirs(os.path.join(base, "p-x"))
        sid = "beef0001-0000-4000-8000-000000000009"
        with open(os.path.join(base, "p-x", sid + ".jsonl"), "w"):
            pass
        index.stale()
        self.assertEqual(index.paths(base, sid), [], "a long-lived process may believe it a while")
        layer = X.Layer(sminos)
        self.addCleanup(sminos.VIEW_SERVED.clear)
        with mock.patch.object(sminos, "_TINDEX", index), mock.patch.object(X.gc, "freeze"):
            layer.enter()
        self.assertEqual(index.paths(base, sid), [os.path.join(base, "p-x", sid + ".jsonl")])

    def test_a_hold_answers_only_from_a_senders_own_pass(self):
        ev = {"writer": "w", "seq": 3}
        held = {"outcomes": [[ev, "held:failed"]]}
        self.assertFalse(X._decides(held, "w", 3, False), "a hint's pass, held by a failed wake's schedule")
        self.assertTrue(X._decides(held, "w", 3, True), "the sender's own (due) pass")
        self.assertTrue(X._decides({"outcomes": [[ev, "sent"]]}, "w", 3, False))
        self.assertFalse(X._decides({"outcomes": [[ev, "sent"]]}, "w", 4, False))

    def test_a_failed_push_from_a_hints_pass_does_not_answer(self):
        ev = {"writer": "w", "seq": 3}
        self.assertFalse(X._decides({"outcomes": [[ev, "failed: refused"]]}, "w", 3, False))
        self.assertTrue(X._decides({"outcomes": [[ev, "failed: refused"]]}, "w", 3, True))

    def test_an_ask_an_earlier_pass_answers_leaves_no_senders_pass_behind(self):
        import types
        loop_mod = sminos.sibling_module("sminos_loop")
        loop = types.SimpleNamespace(deliveries=loop_mod.Deliveries(loop=None, workers=0),
                                     logs=types.SimpleNamespace(sync=lambda p: None), dirty=lambda *a: None)
        q = X.Queries(loop)
        sent = []
        link = types.SimpleNamespace(put=sent.append)
        p = sminos.make_project("p1", "p1", "", "")
        q.deliver(link, {"id": 1, "project": X.pack(p), "session": "s", "writer": "w", "seq": 3, "scripts": "/x"})
        self.assertIn(("p1", "s"), loop.deliveries.due_keys)
        job = loop_mod.Job(("p1", "s"), p, None, None, False, None, None)
        q.done(job, {"outcomes": [({"writer": "w", "seq": 3}, "sent")]}, None, 0, False)   # the poke's own pass
        self.assertEqual([m["t"] for m in sent], ["result"])
        self.assertEqual((loop.deliveries.due_keys, loop.deliveries.scripts), (set(), {}))

    def test_words_a_hints_pass_left_to_the_endpoint_answer_the_senders_ask(self):
        """The verdict may settle them before the sender looks: the pass that gated them says what they are."""
        gated = {"outcomes": [], "gated": [{"writer": "w", "seq": 3}]}
        self.assertTrue(X._mentions(gated, "w", 3) and X._decides(gated, "w", 3, False))
        self.assertFalse(X._mentions(gated, "w", 4))

    def test_a_result_crosses_without_bodies(self):
        got = X._slim({"delivered": 1, "pending": 0, "outcomes": [({"writer": "w", "seq": 3, "text": "x" * 9999},
                                                                    "sent")],
                       "gated": [{"writer": "v", "seq": 1, "text": "y"}]})
        self.assertEqual(got, {"delivered": 1, "pending": 0, "outcomes": [[{"writer": "w", "seq": 3}, "sent"]],
                               "gated": [{"writer": "v", "seq": 1}]})

    def test_a_pass_is_numbered_and_made_due_when_it_takes_its_snapshot(self):
        """A job queued before an ask (its log read before the ask's sync) neither answers the ask nor takes its
        `due`: the next job made does."""
        loop_mod = sminos.sibling_module("sminos_loop")
        d = loop_mod.Deliveries(loop=None, workers=0)   # nothing starts: each job stays queued
        job = loop_mod.Job(("p", "s"), None, None, None, False, None, None)
        d.submit(job)
        after = d.made                     # the ask, made while that job waits
        d.due_keys.add(("p", "s"))
        queued = d.queue[0]
        self.assertEqual((queued[1] > after, queued[2]), (False, False))
        d.queue.clear()
        d.submit(job)
        self.assertEqual((d.queue[0][1] > after, d.queue[0][2]), (True, True))
        self.assertNotIn(("p", "s"), d.due_keys)


class SeatNames(test_threads.Machine):
    """The loop's name index for a qualified say: what a fresh process's known_logs gives now, a seat checkout's
    .smns edit included (a T1 input no hint announces), and a move it finds is the loop's to take again."""

    def setUp(self):
        super().setUp()
        sminos.RESOLUTION_SIG[:] = [sminos.sibling_module("sminos_loop").resolution_sig]   # as daemon run's loop
        self.addCleanup(sminos.RESOLUTION_SIG.clear)

    def queries(self, seats):
        import types
        loop_mod = sminos.sibling_module("sminos_loop")
        loop = types.SimpleNamespace(inputs=types.SimpleNamespace(seats=seats), evidence_stale=False)
        loop.drop_resolutions = lambda cwds: loop_mod.Loop.drop_resolutions(loop, cwds)
        return loop, X.Queries(loop)

    def fresh_ids(self, seats):
        sminos.forget_caches()
        return sorted(p.id for p in sminos.known_logs(seats))

    def test_a_seat_checkouts_edit_is_seen_by_the_next_ask_and_owed_to_the_loop(self):
        root = self.repo("design-co")
        subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "project", "init", "--name",
                        "design"], cwd=root, check=True, capture_output=True)
        seat = {"cwd": root, "current": "", "group": "g", "alias": "a"}
        sminos.forget_caches()
        sminos.seat_project(seat)   # the loop's kept resolution, made before the edit
        loop, q = self.queries([seat])
        self.assertIn("design", [p.name for p in q._names()])
        self.assertEqual([p.name for p in q._names("DESIGN")], ["design"], "a name in any letter case")
        smns = os.path.join(root, ".smns")
        with open(smns) as f:
            d = json.load(f)
        d.update(project="0c8cbeea-b4a5-4fab-aad6-ea0a6ef8e6d0", name="renamed")   # another project, unregistered
        time.sleep(0.01)
        with open(smns, "w") as f:
            json.dump(d, f)
        names = q._names()
        self.assertIn("renamed", [p.name for p in names])
        self.assertTrue(loop.evidence_stale, "the move is the loop's to take again")
        self.assertEqual(sorted(p.id for p in names), self.fresh_ids([seat]))

    def test_a_call_checks_its_seats_once_and_sees_every_write_completed_before_it(self):
        """E7's freshness is against every write completed before the call: a call's first ask checks the seats'
        directories, its later asks take that check (a qualified say asks twice: names_channel, then resolve);
        an edit made before the call is in both answers, and another call checks again and sees an edit made
        after the first call's check."""
        from unittest import mock
        root = self.repo("design-co")
        subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "project", "init", "--name",
                        "design"], cwd=root, check=True, capture_output=True)
        seat = {"cwd": root, "current": "", "group": "g", "alias": "a"}
        sminos.forget_caches()
        sminos.seat_project(seat)   # the loop's kept resolution, made before the edit
        loop, q = self.queries([seat])
        q._names()
        smns = os.path.join(root, ".smns")

        def edit(name):
            with open(smns) as f:
                d = json.load(f)
            d.update(project="0c8cbeea-b4a5-4fab-aad6-ea0a6ef8e6d%d" % len(name), name=name)
            time.sleep(0.01)
            with open(smns, "w") as f:
                json.dump(d, f)

        edit("renamed")   # completed before the call
        loop_mod = sminos.sibling_module("sminos_loop")
        signed = []
        real = loop_mod.resolution_sig
        import types
        call, other = types.SimpleNamespace(), types.SimpleNamespace()   # two calls' connections (Link)
        with mock.patch.object(loop_mod, "resolution_sig", lambda d, memo=None: signed.append(d) or real(d, memo)):
            first = [p.name for p in q._names(link=call)]
            n = len(signed)
            self.assertGreater(n, 0, "the call's first ask checks the seats")
            second = [p.name for p in q._names(link=call)]
            self.assertEqual(len(signed), n, "its second ask takes that check")
            self.assertIn("renamed", first)
            self.assertIn("renamed", second, "a write completed before the call, in both answers")
            edit("again")   # after the first call's check
            self.assertIn("again", [p.name for p in q._names(link=other)], "another call checks again")
            self.assertGreater(len(signed), n)
            self.assertTrue(q.checked(call))
            self.assertFalse(q.checked(None))
            import gc
            import weakref

            class Seats(list):
                pass
            loop.inputs.seats = Seats(loop.inputs.seats)
            q._names(link=call)
            old = weakref.ref(loop.inputs.seats)
            loop.inputs.seats = list(loop.inputs.seats)   # the loop read its seats again: no call's check stands
            self.assertFalse(q.checked(call))
            self.assertFalse(q.checked(other))
            gc.collect()
            self.assertIsNone(old(), "no check pins a seat list the loop let go")
            # A first ask whose check fails part-way keeps nothing: the call's next ask checks whole again.
            failing = types.SimpleNamespace()
            q.seat_names = {}   # every seat unseen: compared with its kept project after the signatures
            sminos._SEAT_PROJECTS[("", root)] = sminos.Project("kept-before", "kept", "", root, "")
            loop.evidence_stale = False
            with mock.patch.object(sminos, "seat_project", side_effect=OSError("a .git file read mid-write")):
                with self.assertRaises(OSError):
                    q._names(link=failing)
            self.assertFalse(q.checked(failing), "a check that failed is not kept")
            self.assertTrue(loop.evidence_stale, "a comparison that failed after its kept project was taken: the "
                                                 "loop takes the seat again")
            looked = []
            real_cwd = sminos.seat_cwd
            with mock.patch.object(sminos, "seat_cwd", lambda s, *a, **k: looked.append(1) or real_cwd(s, *a, **k)):
                q._names(link=failing)
            self.assertTrue(looked, "checked whole again")
            self.assertTrue(q.checked(failing))

    def test_a_seat_relocated_before_the_first_ask_is_resolved_where_it_is(self):
        """The loop resolved the seat from its transcript's launch directory; then the engine appends a
        `relocated` row naming another (another project's checkout), which moves no .smns or git anywhere: the
        first ask already resolves the seat there, and owes the loop the move."""
        there = self.repo("elsewhere")
        subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "project", "init", "--name",
                        "elsewhere"], cwd=there, check=True, capture_output=True)
        sid = "51111111-2222-4333-8444-555555555555"
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, sid + ".jsonl")
        with open(path, "w") as f:
            f.write(json.dumps({"type": "user", "sessionId": sid, "cwd": self.root,
                                "message": {"role": "user", "content": "x"}}) + "\n")
        seat = {"cwd": self.root, "current": sid, "group": "g", "alias": "a"}
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        sminos.forget_caches()
        before = sminos.seat_project(seat)   # the loop's kept resolution, from the launch directory then
        with open(path, "a") as f:
            f.write(json.dumps({"type": "relocated", "sessionId": sid, "relocatedCwd": there}) + "\n")
        loop, q = self.queries([seat])
        got = sorted(p.id for p in q._names())
        self.assertTrue(loop.evidence_stale, "the move is the loop's to take again")
        self.assertNotEqual(sminos.seat_project(seat), before)
        self.assertEqual(got, self.fresh_ids([seat]))

    def test_each_directory_is_signed_once_an_ask_and_an_edit_there_still_seen(self):
        """M7: the per-ask cost is the seats' and their directories', each directory's resolution_sig taken once
        an ask however many seats were launched there; an edit there is seen as before."""
        from unittest import mock
        loop_mod = sminos.sibling_module("sminos_loop")
        roots = [self.repo("shared-%d" % i) for i in range(2)]
        for i, root in enumerate(roots):
            subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "project", "init", "--name",
                            "shared%d" % i], cwd=root, check=True, capture_output=True)
        seats = [{"cwd": roots[i % 2], "current": "", "group": "g", "alias": "a%d" % i} for i in range(6)]
        sminos.forget_caches()
        for seat in seats:
            sminos.seat_project(seat)   # the loop's kept resolutions
        loop, q = self.queries(seats)
        q._names()
        signed = []
        real = loop_mod.resolution_sig
        with mock.patch.object(loop_mod, "resolution_sig", lambda d, memo=None: signed.append(d) or real(d, memo)):
            names = q._names()
            self.assertEqual(sorted(signed), sorted(map(os.path.abspath, roots)), "each directory once")
            smns = os.path.join(roots[1], ".smns")
            with open(smns) as f:
                d = json.load(f)
            d.update(project="0c8cbeea-b4a5-4fab-aad6-ea0a6ef8e6d1", name="moved")
            time.sleep(0.01)
            with open(smns, "w") as f:
                json.dump(d, f)
            names = q._names()
        self.assertIn("moved", [p.name for p in names])
        self.assertTrue(loop.evidence_stale, "the move is the loop's to take again")
        self.assertEqual(sorted(p.id for p in names), self.fresh_ids(seats))

    def test_an_asks_names_give_the_whole_index_s_tiers(self):
        """M7: _names(q) is what _name_tiers reads of the whole index for q (its tiers and clash the same for
        every q), over random registrations, channels and seats' projects that share names, ids and prefixes."""
        import random
        from unittest import mock
        rnd = random.Random(3)

        def uid(channel=False):
            h = "%032x" % rnd.getrandbits(128)
            return "%s-%s-%s%s-%s%s-%s" % (h[:8], h[8:12], "8" if channel else "4", h[13:16],
                                           rnd.choice("89ab"), h[17:20], h[20:])
        for _trial in range(150):
            pool = ["a", "b", "a#x", ""]
            projects, channels, seats = {}, {}, []
            for _ in range(rnd.randrange(1, 10)):
                pid = rnd.choice((uid(), uid(), "local-" + rnd.choice("ab"), rnd.choice(pool) or "a"))
                p = sminos.make_project(pid, rnd.choice(pool) or pid, "", "", {"org": "o"} if rnd.random() < .5
                                        else None)
                projects.setdefault(p.id, p)
            for _ in range(rnd.randrange(3)):
                c = sminos.make_project(uid(True), rnd.choice(pool) or "a", "", "")
                channels[c.id] = c
            for _ in range(rnd.randrange(4)):
                pid = rnd.choice([uid()] + list(projects))
                seats.append({"cwd": "", "current": "", "group": "g", "alias": "s",
                              "p": sminos.make_project(pid, rnd.choice(pool) or "b", "", "", None)})
            logs = list(projects.values()) + list(channels.values()) + [x["p"] for x in seats]
            asked = {"zz"} | {x.id for x in logs} | {x.name for x in logs} \
                | {"%s#%s" % (x.name, x.id[:rnd.choice((8, 9, 36))]) for x in logs}
            with mock.patch.object(sminos, "_known", lambda _s: (projects, channels)), \
                    mock.patch.object(sminos, "seat_project", lambda seat, fresh=False: seat["p"]):
                _loop, q = self.queries(seats)
                whole = q._names()
                before = dict(projects)   # the index as it was drawn before M7
                for seat in seats:
                    before.setdefault(seat["p"].id, seat["p"])
                self.assertEqual(whole, list(before.values()) + list(channels.values()))
                for name in sorted(asked):
                    self.assertEqual(sminos._name_tiers(name, q._names(name)), sminos._name_tiers(name, whole),
                                     name)

    def test_seats_with_no_cwd_are_each_their_groups(self):
        seats = [{"cwd": "", "current": "", "group": "design", "alias": "a"},
                 {"cwd": "", "current": "", "group": "other", "alias": "b"}]
        _loop, q = self.queries(seats)
        self.assertEqual(sorted(p.id for p in q._names()), self.fresh_ids(seats))
        self.assertLessEqual({"design", "other"}, {p.name for p in q._names()})


class ExecutorOnly:
    """The executor alone over the test's home (a mixin: any machine rig), as daemon run keeps it, with no loop:
    a served call's asks of the loop find no query socket and run today's code in the child. For the verbs whose
    effects the rig's own tests already judge (record's launch claim and /clear pair), now through the CLI."""

    def setUp(self):
        super().setUp()
        os.environ["SMINOS_THIN_TRACE"] = os.path.join(self.home, "thin-trace.jsonl")
        self.addCleanup(os.environ.pop, "SMINOS_THIN_TRACE", None)
        r, w = os.pipe()
        proc = subprocess.Popen([sys.executable, "-B", os.path.join(SCRIPTS, "sminos_executor.py"), "serve", str(r)],
                                pass_fds=(r,), env=dict(os.environ), stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        os.close(r)

        def stop():
            os.close(w)
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        self.addCleanup(stop)
        sock = os.path.join(os.environ["SMINOS_HOME"], "daemon", "cli.sock")
        os.makedirs(os.path.dirname(sock), exist_ok=True)
        assert wait_for(lambda: _connectable(sock), 30), "the executor serves"

    def served_record(self):
        """The last `record` the CLI made was the executor's."""
        with open(os.environ["SMINOS_THIN_TRACE"]) as f:
            rows = [json.loads(line) for line in f if line.strip()]
        rows = [r for r in rows if r["verb"] == "record"]
        self.assertTrue(rows and rows[-1]["served"], rows)


class ThinClear(ExecutorOnly, test_tasks.ClearedPair):
    """test_tasks' /clear pair, its record hook run as the engine runs it (smns-record.sh, the launcher, the thin
    path), the hook under a non-default config directory: the pair written before the alias is released, bound
    to the new session's thread, and the new session's config directory recorded, served. (The rig's engine
    records stay in the default directory, where its in-process half reads them; the hook's own directory is
    what a served call has to carry.)"""

    def record(self):
        self.run_hook("smns-record.sh")

    def run_hook(self, name, env=None):
        conf = os.path.join(self.home, "conf")
        os.makedirs(conf, exist_ok=True)
        done = super().run_hook(name, env=dict(env or {}, CLAUDE_CONFIG_DIR=conf))
        if name == "smns-record.sh":
            self.served_record()
            sminos.forget_caches()
            self.assertEqual(sminos.json_at(sminos.config_dir_path(self.NEW)).get("configDir"), conf)
        return done


class ThinLaunch(ExecutorOnly, test_threads.SpawnsChild):
    """test_threads' spawned child, its SessionStart record made through the served CLI under a non-default
    config directory: the provenance its launch left claimed before anything else, one seat, one stamped join."""

    def child_hook(self, child, launch, claim=True):
        assert claim, "the CLI's record always claims"
        conf = os.path.join(self.home, "conf")
        os.makedirs(conf, exist_ok=True)
        env = dict(os.environ, SMINOS_LAUNCH=launch, CLAUDE_PID=str(child["proc"].pid), CLAUDE_CONFIG_DIR=conf)
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        payload = {"session_id": child["sid"], "cwd": self.root, "hook_event_name": "SessionStart",
                   "source": "startup", "transcript_path": os.path.join(self.home, "t-%s.jsonl" % child["sid"])}
        done = subprocess.run([sys.executable, "-B", CLI_MAIN, "record"], input=json.dumps(payload), text=True,
                              capture_output=True, env=env, cwd=self.root, timeout=60)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.served_record()
        sminos.forget_caches()
        self.assertEqual(sminos.json_at(sminos.config_dir_path(child["sid"])).get("configDir"), conf)


class MarkTest(ExecutorOnly, Thin):

    def test_a_member_by_its_engines_parent_records_and_says_as_today(self):
        """A headless session is a member only by its host's mark (SMNS_MEMBER, the pid that spawned its
        engine): its record hook's join under a non-default CLAUDE_CONFIG_DIR, then a say, on each path for
        a session of its own; the same effects, in the same order. On the executor alone: daemon run's
        reconciliation would restate a join meanwhile, a race either path meets."""
        self.opened("beta", inbox=True)
        conf = os.path.join(self.home, "conf")
        os.makedirs(conf)
        effects = []
        for thin in (True, False):
            sid, proc = self.session()
            self.peer_set(proc, entrypoint="sdk-cli")
            self.transcript(sid)
            env = {"SMNS_MEMBER": str(os.getpid()), "CLAUDE_CONFIG_DIR": conf, "CLAUDE_PID": str(proc.pid)}
            payload = {"session_id": sid, "cwd": self.root, "hook_event_name": "SessionStart", "source": "startup",
                       "transcript_path": sminos.transcript_path(sid)}
            n = len(self.traced())
            got = self.run_cli("record", thin=thin, env=env, stdin=json.dumps(payload))
            self.assertEqual(got, (0, "", ""))
            said = self.run_cli("say", "@beta marked %s" % thin, sid=sid, thin=thin, env=env)
            self.assertEqual([r["served"] for r in self.traced()[n:]], [True, True] if thin else [], self.traced())
            sminos.forget_caches()
            own = [{k: v for k, v in e.items() if k not in ("ts", "seq", "writer", "session", "alias", "text",
                                                            "from", "launch", "thread")}
                   for e in self.own(sid)]
            held = sminos.json_at(sminos.config_dir_path(sid)).get("configDir")
            effects.append((own, held, said[0], norm(said[1]).replace(sid[:8], "SID"), self.is_member(sid)))
        self.maxDiff = None
        self.assertEqual(effects[0], effects[1])
        self.assertTrue(effects[0][4], effects)
        self.assertEqual(effects[0][1], conf)


def _only(cls, keep):
    """Of the rig's tests, those `keep` names run here (the others judge an in-process seam a served call has no
    way to reach, or a hook the CLI always runs whole)."""
    for name in dir(cls):
        if name.startswith("test_") and name not in keep:
            setattr(cls, name, None)


_only(ThinClear, ("test_the_pair_is_written_once_whichever_hook_runs_first",
                  "test_the_task_hook_before_the_join_and_the_record_hook_binds_the_pair_after_it"))
_only(ThinLaunch, ("test_its_own_hook_and_another_processes_reconciliation_make_no_record_while_the_launcher_waits",
                   "test_a_launcher_paused_past_the_bound_absorbs_the_record_made_meanwhile"))

class LatencyTest(Thin):

    def test_say_invocation_to_inbox(self):
        """Item 4's `say` leg on the served path: invocation (the CLI's process started) to the recipient's inbox,
        through bin/sminos as a session runs it; today's path beside it for the record."""
        a, _ = self.opened("alpha", inbox=True)
        b, _ = self.opened("beta", inbox=True)
        self.start_daemon()
        launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(SCRIPTS))), "bin", "sminos")
        figures = {}
        for thin in (True, False):
            times = []
            for i in range(20 if thin else 5):
                text = "probe %s %d" % (thin, i)
                e = dict(os.environ, CLAUDE_CODE_SESSION_ID=a, SMINOS_THIN_TRACE=self.trace)
                cmd = [launcher] if thin else [sys.executable, "-c", TODAY, SCRIPTS]
                began = time.monotonic()
                p = subprocess.Popen(cmd + ["say", "@beta " + text], cwd=self.root, env=e,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                ok = wait_for(lambda: any(text in c for c in self.inbox(b)), 20, step=0.002)
                times.append((time.monotonic() - began) * 1000)
                p.wait()
                self.assertTrue(ok, text)
            times.sort()
            figures[thin] = (times[len(times) // 2], times[min(len(times) - 1, int(len(times) * 0.95))], times[-1])
        print("\nsay invocation -> inbox, ms (p50, p95, max): served %s; today's %s; load %s"
              % (tuple(round(x, 1) for x in figures[True]), tuple(round(x, 1) for x in figures[False]),
                 os.getloadavg()[0]), file=sys.stderr)
        says = [r for r in self.traced() if r["verb"] == "say"]
        self.assertEqual((len(says), all(r["served"] for r in says)), (20, True), says)
        # The suite's guard, robust to a loaded runner: served is faster than today's. Item 4's 100 ms is the bench's.
        self.assertLess(figures[True][0], figures[False][0], figures)


if __name__ == "__main__":
    unittest.main()
