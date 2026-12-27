#!/usr/bin/env python3
"""A session stopped at rest (sminos_move_rest, contract X3): what ends and what runs on, a stop refused, taken up again
or thawed, on real processes standing in for the engine, its command and its helper. The bridge's answers and the supervisor
are stand-ins; the module that gives those answers is tested in mods/move.test.ts."""
import contextlib
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "skills", "sminos", "scripts"))
import sminos as S  # noqa: E402
import sminos_move_gate as G  # noqa: E402
import sminos_move_rest as R  # noqa: E402

# The engine: a command in a shell of its own session with a process beneath it, and a helper that ignores a closed socket. An extra that
# starts with "read:" is one whose output the engine reads (a monitor).
ENGINE = """
import socket, subprocess, sys, time
subprocess.Popen(["/bin/bash", "-c", "sleep 60 & wait"], stdout=open(sys.argv[1], "w"), start_new_session=True)
mine, its = socket.socketpair()
subprocess.Popen(["sleep", "61"], stdin=its, stdout=its)
for extra in sys.argv[2:]:
    subprocess.Popen(["/bin/bash", "-c", extra.removeprefix("read:")], start_new_session=True, stdout=its if extra.startswith("read:") else subprocess.DEVNULL, stderr=subprocess.DEVNULL)
print("up", flush=True)
time.sleep(60)
"""


def row(kind, text="x"):
    return {"type": kind, "uuid": str(uuid.uuid4()), "message": {"role": kind, "content": [{"type": "text", "text": text}]}}


class Rig(unittest.TestCase):
    extra = ()
    scheduled = ()
    seal_ms = 90_000

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.session, self.op = str(uuid.uuid4()), "op1"
        for p in (mock.patch.dict(os.environ, {"SMINOS_HOME": os.path.join(self.dir, "s")}),
                  mock.patch.object(S, "session_config_dir", lambda s: self.dir),
                  mock.patch.object(R, "HELPERS_S", 0.3),
                  mock.patch.object(R, "_transcript", lambda s: self.transcript),
                  mock.patch.object(S, "running_now", lambda s: self.record()),
                  mock.patch.object(S, "absent_now", lambda s: self.engine.poll() is not None),
                  mock.patch.object(R, "ask", self.ask),
                  mock.patch.object(R.subprocess, "run", self.run_)):
            p.start()
            self.addCleanup(p.stop)
        self.transcript = os.path.join(self.dir, "projects", "p", self.session + ".jsonl")
        os.makedirs(os.path.join(self.transcript[:-6], "subagents"))
        self.agent = os.path.join(self.transcript[:-6], "subagents", "agent-a1.jsonl")
        self.rows = {self.transcript: row("user"), self.agent: row("assistant")}
        for path, r in self.rows.items():
            self.write(path, r)
        self.output = os.path.join(self.dir, "tasks", "b1.output")
        os.makedirs(os.path.dirname(self.output))
        self.engine = subprocess.Popen([sys.executable, "-c", ENGINE, self.output, *self.extra], stdout=subprocess.PIPE, text=True)
        self.engine.stdout.readline()
        self.addCleanup(self.end)
        self.tree = [p for p in R._under(R._table(), self.engine.pid)]
        self.job = os.path.join(self.dir, "jobs", self.session[:8], "state.json")
        self.record_path = os.path.join(self.dir, "sessions", "%d.json" % self.engine.pid)
        for path, value in ((self.job, {"sessionId": self.session, "state": "working"}), (self.record_path, {"sessionId": self.session})):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            self.write(path, value)
        self.during_stop = self.supervisor
        self.asked, self.rest_is = [], True

    def end(self):
        for pid in [self.engine.pid, *self.tree]:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.engine.wait()
        self.engine.stdout.close()

    def write(self, path, value):
        with open(path, "a" if path.endswith("l") else "w") as f:
            f.write(json.dumps(value, separators=(",", ":")) + "\n")

    def record(self):
        return {"pid": self.engine.pid, "jobId": self.session[:8]} if self.engine.poll() is None else None

    def ask(self, session, op, body, wait_ms=0):
        self.asked.append((op, body))
        loops = [{"id": "main", "state": "idle", "lastRow": self.rows[self.transcript]["uuid"]},
                 {"id": "a1", "parent": None, "state": "held", "lastRow": self.rows[self.agent]["uuid"]}]
        return {"isAtRest": self.rest_is, "loops": loops, "waitsFor": [] if self.rest_is else [{"id": "a1", "state": "calls", "calls": []}],
                "caught": [], "unread": [], "scheduled": self.scheduled, "now": 1000, "sealedUntil": 1000 + self.seal_ms}

    def supervisor(self):
        self.write(self.job, {"sessionId": self.session, "state": "stopped"})
        return 0

    def roster(self, *shorts):
        path = os.path.join(self.dir, "daemon", "roster.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.write(path, {"workers": {s: {} for s in shorts}})

    def run_(self, argv, **kw):
        if argv[0] == "claude":
            self.assertEqual(argv, ["claude", "stop", self.session[:8]])
            self.assertIn(R._stat(self.engine.pid)[:1], "TZ", "the supervisor is told of a frozen process only, or of none")
            code = self.during_stop()
            return subprocess.CompletedProcess(argv, code, "", "No session matching 'x'." if code else "")
        return REAL_RUN(argv, **kw)

    def alive(self):
        return {R._table().get(p, (0, ""))[1].split()[-1] for p in self.tree if R.runs({"pid": p, "start": R.started(p)})}


class Stop(Rig):
    def test_the_command_runs_on_and_the_helper_ends(self):
        got = R.stop(self.session, self.op)
        self.assertTrue(got["stopped"])
        self.assertIsNotNone(self.engine.wait(5))
        self.assertEqual([c["task"] for c in got["commands"]], ["b1"])
        self.assertEqual([e["command"] for e in got["ended"]], ["sleep 61"])
        self.assertEqual(got["left"], [])
        self.assertTrue(R.runs(got["commands"][0]))
        self.assertIn("60", self.alive())
        self.assertNotIn("61", self.alive())
        self.assertFalse(os.path.exists(self.record_path))
        self.assertEqual({x["id"]: x["disk_row"] for x in got["rest"]["loops"]},
                         {"main": self.rows[self.transcript]["uuid"], "a1": self.rows[self.agent]["uuid"]})
        self.assertIn(("move-state", {"move": self.op, "sealMs": R.SEAL_S * 1000}), self.asked)
        before = len(self.asked)
        self.assertEqual(R.stop(self.session, self.op), got, "asked again: the same answer, and nothing done")
        self.assertEqual(len(self.asked), before)
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})

    def test_what_is_scheduled_goes_along_but_a_loops_wakeup_the_engine_speaks_of(self):
        self.scheduled = [{"id": "a", "prompt": "remind", "at": 5}, {"id": "w", "prompt": "look", "at": 7}]
        self.write(os.path.join(os.path.dirname(self.job), ".pending-wakeup"), {"toolUseId": "t", "scheduledFor": 7})
        rest = R.stop(self.session, self.op)["rest"]
        self.assertEqual(rest["scheduled"], self.scheduled[:1])
        gate, _ = G.compose(self.session, self.op, {"rest": rest, "from": "ay", "to": "bee"}, "/g")
        self.assertEqual(gate["scheduled"], self.scheduled[:1])

    def test_not_at_rest(self):
        self.rest_is = False
        with self.assertRaisesRegex(R.Refused, r"not at rest: a1 \(calls\)"):
            R.stop(self.session, self.op)
        self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")

    def test_a_loop_whose_last_row_is_not_on_disk_is_not_at_rest(self):
        self.rows[self.agent] = row("assistant")
        got = R.state(self.session, self.op)
        self.assertFalse(got["at_rest"])
        self.assertEqual([(w["id"], w["state"]) for w in got["waits_for"]], [("a1", "writing")])

    def test_a_row_written_after_the_answer_refuses_the_stop(self):
        """The answer is true of what lies on disk, or it is asked for again; what the engine only adds on the way changes nothing."""
        ask, late = self.ask, []

        def asked(session, op, body, wait_ms=0):
            got = ask(session, op, body)
            if "sealMs" in body:
                for r in late:
                    self.write(self.agent, r)
            return got
        with mock.patch.object(R, "ask", asked):
            for r in (row("user"), {"type": "attachment", "uuid": "u1", "attachment": {"type": "queued_command", "prompt": "yes"}},
                      {"type": "system", "uuid": "u2", "subtype": "compact_boundary"}):
                late[:] = [r]
                with self.assertRaisesRegex(R.Refused, "loop a1 wrote after"):
                    R.stop(self.session, self.op)
                self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")
                self.assertFalse(os.path.exists(R._note_path(self.op)))
                R._SEEN.clear()
                self.assertTrue(R.state(self.session, self.op)["at_rest"])    # seen now, though the module does not name it
            late[:] = [{"type": "attachment", "uuid": "u3", "attachment": {"type": "output_style"}}]
            self.assertTrue(R.stop(self.session, self.op)["stopped"])

    def test_a_supervisor_that_does_not_stop_the_job_leaves_the_session_running(self):
        self.during_stop = lambda: 1
        with self.assertRaisesRegex(R.Refused, "could not be told"):
            R.stop(self.session, self.op)
        self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")

    def test_a_session_whose_job_reads_done_is_told_all_the_same_and_let_go_of(self):
        self.write(self.job, {"sessionId": self.session, "state": "done"})
        told = []
        self.during_stop = lambda: told.append(1) or 0
        self.roster(self.session[:8], "other")
        threading.Timer(1.5, self.roster, ("other",)).start()
        began = time.monotonic()
        self.assertTrue(R.stop(self.session, self.op)["stopped"])
        self.assertEqual(told, [1])
        self.assertGreater(time.monotonic() - began, 1.4, "a start before the supervisor has let go is a start of a copy")

    def frozen(self, at="_moved_since"):
        """A mover that died after the freeze, or while it told the supervisor."""
        with mock.patch.object(R, at, side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                R.stop(self.session, self.op)
        self.assertTrue(UNTIL(lambda: R._stat(self.engine.pid)[:1] == "T", 5))

    def test_a_mover_that_died_after_the_freeze(self):
        self.frozen()
        self.assertEqual(R.thaw(self.session, self.op), {"process": "running"})
        self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")
        self.assertTrue(R.stop(self.session, self.op)["stopped"], "and it can be stopped again")

    def test_a_mover_that_died_after_the_supervisor_was_told(self):
        self.frozen("_claude_stop")
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})
        self.assertIsNotNone(self.engine.wait(5))
        self.assertIn("60", self.alive())

    def test_one_that_may_have_been_told_is_not_let_run_by_a_row_either(self):
        self.frozen("_claude_stop")
        self.write(self.transcript, row("user"))
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})

    def test_one_that_cannot_be_seen_to_run_again_keeps_the_word_that_it_was_frozen(self):
        self.frozen()
        with mock.patch.object(R, "started", lambda pid: ""), mock.patch.object(R, "_until", lambda is_so, s, step=0: is_so()):
            with self.assertRaisesRegex(R.Refused, "may stand frozen"):
                R.thaw(self.session, self.op)
        self.assertTrue(os.path.exists(R._note_path(self.op)))
        self.assertEqual(R.thaw(self.session, self.op), {"process": "running"})
        self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")

    def test_a_stop_that_did_not_end_it_is_not_taken_for_one_that_let_it_run(self):
        self.frozen("_claude_stop")
        with mock.patch.object(R, "_gone", lambda p: False), mock.patch.object(R, "_until", lambda is_so, s, step=0: is_so()):
            with self.assertRaises(R.Refused):
                R.thaw(self.session, self.op)
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})

    def test_a_pid_that_changed_hands_while_it_was_looked_at_is_nobodys(self):
        tables = iter([{7: (1, "helper"), 8: (1, "other")}, {7: (1, "someone else"), 8: (1, "other")}])
        table = next(tables)
        with mock.patch.object(R, "_table", lambda: next(tables)), mock.patch.object(R, "started", lambda pid: "now"):
            self.assertEqual(R._pinned(table, [7, 8]), {8: "now"})

    def test_a_command_that_ended_after_the_answer_is_said_to_have(self):
        ended = {"taskId": "b9", "kind": "shell", "status": "completed", "description": "x", "command": "y", "endedAt": "1970-01-01T00:00:02.000Z"}
        ledger = mock.Mock(jobs_body=lambda _: [ended, {**ended, "taskId": "b8", "endedAt": "1970-01-01T00:00:00.500Z"}])
        said = "<task-notification>\n<task-id>b9</task-id>\n<status>completed</status>\n</task-notification>"
        self.write(self.transcript, {"type": "queue-operation", "operation": "enqueue", "content": said})
        self.write(self.transcript, {"type": "queue-operation", "operation": "enqueue", "content": said.replace("b9", "b8")})
        ask = self.ask
        with mock.patch.object(R.A, "LoopLedger", lambda path: mock.Mock(read=lambda: ledger if path == self.agent else None)), \
                mock.patch.object(R, "ask", lambda *a, **k: {**ask(*a, **k), "since": 1000}):
            self.assertEqual([(u["loop"], u["from"], u["text"]) for u in R.state(self.session, self.op)["unread"]], [("a1", "b9", said)])
            self.write(self.agent, {"type": "user", "message": {"role": "user", "content": said}})
            self.write(self.agent, self.rows[self.agent])
            self.assertEqual(R.state(self.session, self.op)["unread"], [], "its loop has read it")

    def test_what_is_there_and_cannot_be_read_is_not_taken_for_nothing(self):
        self.frozen()
        with open(R._note_path(self.op)) as f:
            whole = f.read()
        with open(R._note_path(self.op), "w") as f:
            f.write("{")
        with mock.patch.object(R.time, "sleep"), self.assertRaisesRegex(R.Refused, "cannot be read"):
            R.thaw(self.session, self.op)
        os.unlink(R._note_path(self.op))
        with self.assertRaisesRegex(R.Refused, "stands frozen"):
            R.thaw(self.session, self.op)
        with open(R._note_path(self.op), "w") as f:
            f.write(whole)
        self.assertEqual(R.thaw(self.session, self.op), {"process": "running"})
        path = os.path.join(os.path.dirname(R._note_path(self.op)), "caught.json")
        with open(path, "w") as f:
            f.write("[{")
        with mock.patch.object(R.time, "sleep"), self.assertRaisesRegex(R.Refused, "caught.json cannot be read"):
            R.stop(self.session, self.op)
        with open(path, "w") as f:
            json.dump([{"text": "late", "at": 1500}], f)
        self.assertEqual(R.stop(self.session, self.op)["rest"]["caught"], [{"text": "late", "at": 1500}])
        with mock.patch.object(R.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "")), self.assertRaisesRegex(R.Refused, "could not be listed"):
            R._table()

    def test_what_was_caught_after_the_last_answer_is_kept(self):
        path = os.path.join(os.path.dirname(R._note_path(self.op)), "caught.json")
        os.makedirs(os.path.dirname(path))
        self.write(path, [{"text": "given before", "at": 500}, {"text": "late", "at": 1500}])
        self.assertEqual(R.stop(self.session, self.op)["rest"]["caught"], [{"text": "late", "at": 1500}])

    def test_a_transcript_that_cannot_be_read_any_more_refuses_the_stop(self):
        real = R._talk
        with mock.patch.object(R, "_talk", lambda path, kinds: iter(()) if R._stat(self.engine.pid)[:1] == "T" else real(path, kinds)):
            with self.assertRaisesRegex(R.Refused, "wrote after"):
                R.stop(self.session, self.op)

    def test_a_row_written_as_the_answer_came_is_none_it_names(self):
        """The module names no row of a loop it has not seen write: what was there before the question counts, not what came with the answer."""
        ask = self.ask

        def asked(session, op, body, wait_ms=0):
            got = ask(session, op, body)
            for x in got["loops"]:
                x.pop("lastRow")
            if "sealMs" in body:
                self.write(self.agent, row("user"))
            return got
        with mock.patch.object(R, "ask", asked), self.assertRaisesRegex(R.Refused, "loop a1 wrote after"):
            R.stop(self.session, self.op)

    def test_a_pid_taken_by_another_process_gets_no_signal(self):
        with mock.patch.object(os, "kill") as kill:
            self.assertFalse(R._signal({"pid": self.engine.pid, "start": "Mon Jan  1 00:00:00 2001"}, signal.SIGKILL))
            self.assertFalse(R._signal({"pid": self.engine.pid, "start": ""}, signal.SIGKILL))
        self.assertEqual({c.args[1] for c in kill.call_args_list} - {0}, set())

    def test_the_note_of_another_session(self):
        R.stop(self.session, self.op)
        with self.assertRaisesRegex(R.Refused, "another session's"):
            R.stop(str(uuid.uuid4()), self.op)

    def test_a_mover_that_died_after_the_supervisor_had_answered(self):
        keep = R._keep

        def cut(op, note):
            keep(op, note)
            if note.get("told"):
                raise KeyboardInterrupt
        with mock.patch.object(R, "_keep", cut), self.assertRaises(KeyboardInterrupt):
            R.stop(self.session, self.op)
        self.assertEqual(R._stat(self.engine.pid)[:1], "T")
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"}, "it has its order to shut down: it never runs again")

    def test_a_stop_that_comes_after_the_seal(self):
        self.seal_ms = -1000
        with self.assertRaisesRegex(R.Refused, "while its hold was sealed"):
            R.stop(self.session, self.op)
        self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")
        self.assertFalse(os.path.exists(R._note_path(self.op)))

    def test_a_process_that_cannot_be_looked_at_is_not_a_stopped_one(self):
        with mock.patch.object(R, "started", lambda pid: ""), self.assertRaisesRegex(R.Refused, "could not be looked at"):
            R.stop(self.session, self.op)
        self.assertTrue(os.path.exists(self.record_path))

    def test_a_record_that_cannot_be_read_for_a_moment_is_no_word_that_nothing_runs(self):
        torn, record = [], self.record
        self.record = lambda: record() if not torn or torn.pop() else None
        with mock.patch.object(R.time, "sleep"):
            torn[:] = [False]   # the next look finds none, the one after it does
            self.assertEqual([c["task"] for c in R.state(self.session, self.op)["commands"]], ["b1"])
            torn[:] = [False] * 9
            with self.assertRaisesRegex(R.Refused, "cannot be read"):
                R.state(self.session, self.op)
            torn[:] = [False] * 9
            with mock.patch.object(R, "ask", side_effect=R.Refused("no answer")), self.assertRaisesRegex(R.Refused, "cannot be read"):
                R.release(self.session, self.op)
        self.assertNotEqual(R._stat(self.engine.pid)[:1], "T")

    def test_one_that_could_not_be_looked_at_is_not_frozen(self):
        """Its start unread for a while, so that it gets no signal: the supervisor is told nothing before it stands."""
        real, keep, blind = R.started, R._keep, []

        def kept(op, note):
            keep(op, note)
            blind[:] = [] if note.get("telling") else [True] * 3 + [False]   # seen once, and then not for three looks
        with mock.patch.object(R, "started", lambda pid: "" if pid == self.engine.pid and blind and blind.pop() else real(pid)), \
                mock.patch.object(R, "_keep", kept):
            self.assertTrue(R.stop(self.session, self.op)["stopped"])   # run_ asserts that who is told of is frozen

    def test_a_queued_end_the_session_named_itself_is_named_once(self):
        ledger = mock.Mock(jobs_body=lambda _: [{"taskId": "b9", "kind": "shell", "status": "running", "description": "x", "command": "y"}])
        said = {"loop": "a1", "kind": "notice", "from": "b9", "text": "ended"}
        ask = self.ask
        with mock.patch.object(R.A, "LoopLedger", lambda path: mock.Mock(read=lambda: ledger if path == self.agent else None)), \
                mock.patch.object(R, "_ended_unread", lambda t, task, own: "ended"):
            self.assertEqual([(u["loop"], u["from"]) for u in R.state(self.session, self.op)["unread"]], [("a1", "b9")])
            with mock.patch.object(R, "ask", lambda *a, **k: {**ask(*a, **k), "unread": [said]}):
                self.assertEqual(R.state(self.session, self.op)["unread"], [said])

    def test_one_that_may_have_been_told_never_runs_again(self):
        self.frozen("_claude_stop")
        self.during_stop = lambda: 1
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})

    def test_a_supervisor_that_gives_no_answer_may_have_been_told(self):
        def mute():
            raise subprocess.TimeoutExpired("claude", 30)
        self.during_stop = mute
        self.assertTrue(R.stop(self.session, self.op)["stopped"])
        self.assertIn("60", self.alive())

    def test_last_rows_the_engine_keeps_to_itself_are_asked_for(self):
        late, ask = row("user"), self.ask
        self.rows[self.transcript] = late

        def drawn(session, op, body, **kw):
            if body.get("unwritten"):
                threading.Timer(0.3, self.write, (self.transcript, late)).start()
            return ask(session, op, body)
        with mock.patch.object(R, "ask", drawn):
            self.assertTrue(R.state(self.session, self.op)["at_rest"])
        self.assertEqual([b.get("unwritten") for _, b in self.asked], [None, True])

    def test_a_shell_is_known_by_the_whole_of_its_command(self):
        shell = "/bin/zsh -c source /h/shell-snapshots/snapshot-zsh-x.sh 2>/dev/null || true && eval '%s' < /dev/null && pwd -P >| /tmp/claude-1-cwd"
        for text, shown in (("make", "make"), ("a\nb 'c'", "a\\012b '\"'\"'c'\"'\"'"), ("cat < /dev/null", "cat < /dev/null"), ("x && eval 'y'", "x && eval 'y'")):
            self.assertTrue(R._runs_text(shell % shown, text), text)
        for text in ("mak", "ake", "make x", "eval", "", "true"):
            self.assertFalse(R._runs_text(shell % "make", text), text)


class Again(Rig):
    def test_what_an_earlier_move_started_is_its_loops_and_goes_by_what_it_stands_for(self):
        gate, order = os.path.join(S.root(), "gate", self.session), {"kind": "command", "task": "b0", "description": "the build", "command": "make", "machine": "ay"}
        os.makedirs(os.path.join(gate, "commands"))
        for kind in ("command", "report"):
            self.write(os.path.join(gate, "revival.json"), {"commands": {"b0": {"loop": "a1", "id": "b1"}}})
            self.write(os.path.join(gate, "commands", "b0.json"), {**order, "kind": kind})
            got = R.state(self.session, self.op)["commands"]
            self.assertEqual([(c["task"], c["loop"], c["description"], c["output"]) for c in got],
                             [("b0", "a1", "the build", self.output)] if kind == "command" else [])


class Quiet(Rig):
    """Commands that sent their output elsewhere: known by the shell the engine starts them in, and never ended."""
    extra = ("true shell-snapshots/snapshot-x && eval 'exec >/dev/null 2>&1; sleep 62; echo \"done\"' && pwd -P >| /dev/null",
             "true shell-snapshots/snapshot-x && eval 'exec >/dev/null 2>&1; sleep 63; true' && pwd -P >| /dev/null",
             "true shell-snapshots/snapshot-x && eval 'exec >/dev/null 2>&1; sleep 64; true' && pwd -P >| /dev/null")

    def test_they_run_on(self):
        jobs = [{"taskId": "b2", "kind": "shell", "status": "running", "description": "quiet", "command": 'exec >/dev/null 2>&1; sleep 62; echo "done"'},
                {"taskId": "m1", "kind": "monitor", "status": "running", "description": "watch", "command": "exec >/dev/null 2>&1; sleep 63; true"}]
        ledger = mock.Mock(jobs_body=lambda _: jobs)
        with mock.patch.object(R.A, "LoopLedger", lambda path: mock.Mock(read=lambda: ledger if path == self.agent else None)):
            got = R.stop(self.session, self.op)
        named = {c["task"]: (c["loop"], c["output"]) for c in got["commands"]}
        self.assertEqual({k: named.pop(k) for k in ("b1", "b2")}, {"b1": ("main", self.output), "b2": ("a1", "")})
        self.assertEqual([v for k, v in named.items() if k.startswith("pid-")], [("main", "")])
        self.assertTrue({"60", "62", "64"} <= self.alive(), self.alive())
        self.assertFalse({"61", "63"} & self.alive(), self.alive())


class Alike(Rig):
    """A command and a monitor of one text, and an earlier move's wait for a report."""
    TEXT = "exec >/dev/null 2>&1; sleep 65; true"
    WAIT = "exec >/dev/null 2>&1; sleep 66; true sminos_move_follow.py /g/commands/report-a2.json"
    extra = tuple("true shell-snapshots/snapshot-x && eval '%s' && pwd -P >| /dev/null" % t for t in (TEXT, TEXT, WAIT))

    def test_neither_is_ended_and_the_wait_is_nobodys_command(self):
        jobs = [{"taskId": "b2", "kind": "shell", "status": "running", "description": "", "command": self.TEXT},
                {"taskId": "m1", "kind": "monitor", "status": "running", "description": "", "command": self.TEXT},
                {"taskId": "b3", "kind": "shell", "status": "running", "description": "", "command": self.WAIT}]
        ledger = mock.Mock(jobs_body=lambda _: jobs)
        with mock.patch.object(R.A, "LoopLedger", lambda path: mock.Mock(read=lambda: ledger if path == self.agent else None)):
            got = R.stop(self.session, self.op)
        self.assertEqual(sum("sleep 65" in c["command"] for c in got["commands"]), 2)
        self.assertFalse([c for c in got["commands"] if "report-" in c["command"]])
        self.assertIn("65", self.alive())
        self.assertNotIn("66", self.alive())


class Bare(Rig):
    """A background shell that became its command, its output and its errors sent to a file of its own."""
    extra = ("exec sleep 67", "read:exec sleep 68")

    def test_what_nothing_tells_stays_and_is_named(self):
        jobs = [{"taskId": "b7", "kind": "shell", "status": "running", "description": "the server", "command": "exec sleep 67 >x 2>&1"}]
        ledger = mock.Mock(jobs_body=lambda _: jobs)
        with mock.patch.object(R.A, "LoopLedger", lambda path: mock.Mock(read=lambda: ledger if path == self.agent else None)):
            got = R.stop(self.session, self.op)
        self.assertEqual([c["task"] for c in got["rest"]["lost"]], ["b7"])
        self.assertEqual([p["command"] for p in got["rest"]["unknown"]], ["sleep 67"])
        self.assertIn("sleep 67", [p["command"] for p in got["left"]])
        self.assertIn("67", self.alive())
        self.assertFalse({"61", "68"} & self.alive(), "what the engine reads is its own")


class Runs(Rig):
    """Asked while the session works: a background command, and one a call is waiting for."""
    extra = ("true shell-snapshots/snapshot-x && eval 'sleep 71; echo done' && pwd -P >| /dev/null",)

    def test_what_a_stop_now_would_leave_running(self):
        ask = self.ask
        call = {"id": "t", "tool": "Bash", "what": "sleep 71; echo", "begun": True}
        with mock.patch.object(R, "ask", lambda *a, **k: {"loops": [{**x, "calls": [call]} for x in ask(*a, **k)["loops"]]}):
            got = R.running(self.session)
        self.assertEqual([(c["task"], c["loop"]) for c in got["commands"]], [("b1", "main")])
        self.assertLess(abs(got["commands"][0]["since"] - time.time()), 60)
        self.assertEqual((got["unknown"], got["monitors"]), ([], []))
        self.assertIn("60", self.alive())
        self.engine.kill()
        self.engine.wait()
        with self.assertRaisesRegex(R.Refused, "does not run"):
            R.running(self.session)


class Again(unittest.TestCase):
    def test_a_pid_given_to_another_is_no_helper(self):
        """A helper that ended between the two looks, its pid now a process of a command that runs on."""
        note = {"session": "s", "record": "/nowhere/1.json", "rest": {"helpers": [{"pid": 5, "start": "then"}, {"pid": 7, "start": "then"}]},
                "tree": [{"pid": 5, "parent": 4, "start": "later", "command": "make"}, {"pid": 6, "parent": 5, "start": "later", "command": "cc"},
                         {"pid": 7, "parent": 1, "start": "then", "command": "server"}, {"pid": 8, "parent": 7, "start": "then", "command": "child"}]}
        sent = set()
        with mock.patch.object(R, "runs", lambda p: p["pid"] not in sent), mock.patch.object(R, "_signal", lambda p, sig: sent.add(p["pid"])), \
                mock.patch.object(R, "HELPERS_S", 0):
            R._after(note)
        self.assertEqual(sent, {7, 8})


class Told(Rig):
    """A monitor and a command of one text: whose output the engine reads tells them apart."""
    TEXT = "sleep 69; true"
    extra = tuple(how + "true shell-snapshots/snapshot-x && eval 'sleep 69; true' && pwd -P >| /dev/null" for how in ("read:", ""))

    def test_the_command_stays_and_the_monitor_ends(self):
        jobs = [{"taskId": "m1", "kind": "monitor", "status": "running", "description": "", "command": self.TEXT},
                {"taskId": "b2", "kind": "shell", "status": "running", "description": "", "command": self.TEXT}]
        ledger = mock.Mock(jobs_body=lambda _: jobs)
        with mock.patch.object(R.A, "LoopLedger", lambda path: mock.Mock(read=lambda: ledger if path == self.agent else None)):
            got = R.stop(self.session, self.op)
        self.assertEqual([c["task"] for c in got["commands"]], ["b1", "b2"])
        self.assertEqual(sum("sleep 69" in c for _, c in R._table().values() if c.startswith("sleep")), 1)


REAL_RUN, UNTIL = subprocess.run, R._until

if __name__ == "__main__":
    unittest.main()
