#!/usr/bin/env python3
"""A session stopped at rest (sminos_move_rest, contract X3): what ends and what runs on, a stop refused, taken up again
or thawed, on real processes standing in for the engine, its command and its helper. The bridge's answers and the supervisor
are stand-ins; the module that gives those answers is tested in mods/move.test.ts."""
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
import sminos_move_process as P  # noqa: E402
import sminos_move_rest as R  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import wake_engine  # noqa: E402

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
        self.began = {"procStart": wake_engine.began(self.engine.pid), "startedAt": time.time() * 1000}
        looks = [None, None]   # the shells it started may not have started their own commands yet
        while looks[-1] is None or looks[-1] != looks[-2] or "sleep 60" not in looks[-1].values():
            table = R._table()
            looks.append({p: table[p][1] for p in R._under(table, self.engine.pid)})
            time.sleep(0.05)
        self.tree = list(looks[-1])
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

    def at_once(self):
        """What cannot be told is not asked again."""
        return mock.patch.object(P, "asked", lambda what, wait=0: what())

    def unseen(self, *pids):
        def seen(pid, real=P._seen):
            if pid in pids:
                raise P.Unknown("process %d could not be looked at" % pid)
            return real(pid)
        return mock.patch.multiple(P, _seen=seen, asked=lambda what, wait=0: what())

    def write(self, path, value):
        with open(path, "a" if path.endswith("l") else "w") as f:
            f.write(json.dumps(value, separators=(",", ":")) + "\n")

    def record(self):
        return {"pid": self.engine.pid, "jobId": self.session[:8], **self.began} if self.engine.poll() is None else None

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
            self.assertIn((P._seen(self.engine.pid) or ("", "Z"))[1], "TZ", "the supervisor is told of a frozen process only, or of none")
            code = self.during_stop()
            return subprocess.CompletedProcess(argv, code, "", "No session matching 'x'." if code else "")
        return REAL_RUN(argv, **kw)

    def alive(self):
        return {R._table().get(p, (0, ""))[1].split()[-1] for p in self.tree if P.name(p)}


class Stop(Rig):
    def test_the_command_runs_on_and_the_helper_ends(self):
        got = R.stop(self.session, self.op)
        self.assertTrue(got["stopped"])
        self.assertIsNotNone(self.engine.wait(5))
        self.assertEqual([c["task"] for c in got["commands"]], ["b1"])
        self.assertEqual([e["command"] for e in got["ended"]], ["sleep 61"])
        self.assertEqual(got["left"], [])
        self.assertTrue(P.runs(got["commands"][0]))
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
        self.assertNotEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")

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
                self.assertNotEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")
                self.assertFalse(os.path.exists(R._note_path(self.op)))
                R._SEEN.clear()
                self.assertTrue(R.state(self.session, self.op)["at_rest"])    # seen now, though the module does not name it
            late[:] = [{"type": "attachment", "uuid": "u3", "attachment": {"type": "output_style"}}]
            self.assertTrue(R.stop(self.session, self.op)["stopped"])

    def test_a_supervisor_that_does_not_stop_the_job_leaves_the_session_running(self):
        self.during_stop = lambda: 1
        with self.assertRaisesRegex(R.Refused, "could not be told"):
            R.stop(self.session, self.op)
        self.assertNotEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")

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
        self.assertTrue(UNTIL(lambda: (P._seen(self.engine.pid) or ("", "Z"))[1] == "T", 5))

    def test_a_mover_that_died_after_the_freeze(self):
        self.frozen()
        self.assertEqual(R.thaw(self.session, self.op), {"process": "running"})
        self.assertNotEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")
        self.assertTrue(R.stop(self.session, self.op)["stopped"], "and it can be stopped again")

    def test_a_mover_that_died_after_the_supervisor_was_told(self):
        self.frozen("tell_to_stop")
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})
        self.assertIsNotNone(self.engine.wait(5))
        self.assertIn("60", self.alive())

    def test_one_that_may_have_been_told_is_not_let_run_by_a_row_either(self):
        self.frozen("tell_to_stop")
        self.write(self.transcript, row("user"))
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})

    def test_one_that_cannot_be_seen_to_run_again_keeps_the_word_that_it_was_frozen(self):
        self.frozen()
        with self.unseen(self.engine.pid):
            with self.assertRaisesRegex(R.Refused, "may stand frozen"):
                R.thaw(self.session, self.op)
        self.assertTrue(os.path.exists(R._note_path(self.op)))
        self.assertEqual(R.thaw(self.session, self.op), {"process": "running"})
        self.assertNotEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")

    def test_a_stop_that_did_not_end_it_is_not_taken_for_one_that_let_it_run(self):
        self.frozen("tell_to_stop")
        with mock.patch.object(P, "send", lambda p, sig, wait=0: P.runs(p)), mock.patch.object(R, "_until", lambda is_so, s, step=0: is_so()):
            with self.assertRaises(R.Refused):
                R.thaw(self.session, self.op)
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"})

    def test_a_pid_that_changed_hands_while_it_was_looked_at_is_nobodys(self):
        me = P.name(os.getpid())
        tables = iter([{7: (me["pid"], "helper"), 8: (me["pid"], "other"), 9: (8, "a"), 10: (8, "d")},
                       {7: (me["pid"], "helper"), 8: (me["pid"], "other"), 9: (8, "someone else"), 10: (8, "d")}])
        with mock.patch.object(R, "_table", lambda: next(tables)), \
                mock.patch.object(P, "_seen", lambda pid, real=P._seen: real(pid) if pid == me["pid"] else ("now", "S", 1)):
            self.assertEqual(R._tree(me)[1], {7: "now", 8: "now", 10: "now"})

    def test_a_record_that_names_another_process_or_none_for_sure_stops_nothing(self):
        for began in ({"procStart": "Mon Jan  1 00:00:00 2001"}, {"procStart": "7"}, {}):
            with self.subTest(began), mock.patch.object(self, "began", began), self.at_once(), self.assertRaisesRegex(R.Refused, "cannot be told"):
                R.stop(self.session, self.op)
        with self.unseen(self.engine.pid), self.assertRaisesRegex(R.Refused, "could not be looked at"):
            R.stop(self.session, self.op)
        self.assertNotIn(P._seen(self.engine.pid)[1], ("T", "Z"))
        self.assertEqual(self.asked, [], "settled before the session is asked")

    def test_a_record_that_does_not_read_for_a_moment_is_no_absence(self):
        """The engine writes it anew all the time: what runs beside the session is not nothing meanwhile."""
        looks, real = [], self.record

        def torn():
            looks.append(1)
            return real() if len(looks) % 3 == 0 else None
        with mock.patch.object(self, "record", torn), mock.patch.object(S, "absent_now", lambda s: False):
            self.assertEqual([c["task"] for c in R.stop(self.session, self.op)["commands"]], ["b1"])
        with self.at_once(), mock.patch.object(S, "absent_now", lambda s: False), self.assertRaisesRegex(R.Refused, "cannot be told yet"):
            R.facts(self.session)

    def test_what_cannot_be_looked_at_is_not_taken_for_frozen(self):
        """No order to the supervisor and no signal but to the process itself, seen to stand still."""
        real, sent = P._seen, []

        def seen(pid):
            if pid == self.engine.pid and os.path.exists(R._note_path(self.op)):
                raise P.Unknown("process %d could not be looked at" % pid)
            return real(pid)
        with mock.patch.object(P, "_seen", seen), self.at_once(), mock.patch.object(os, "kill", lambda pid, sig: sent.append(sig)), \
                mock.patch.object(R, "tell_to_stop", side_effect=AssertionError("told")), self.assertRaisesRegex(R.Refused, "could not be looked at"):
            R.stop(self.session, self.op)
        self.assertEqual(sent, [])
        self.assertEqual(R.thaw(self.session, self.op), {"process": "running"})
        with mock.patch.object(P, "send", lambda p, sig, wait=0: P.runs(p)), mock.patch.object(R, "_until", lambda is_so, s, step=0: is_so()), \
                mock.patch.object(R, "tell_to_stop", side_effect=AssertionError("told")), self.assertRaisesRegex(R.Refused, "could not be frozen"):
            R.stop(self.session, self.op)   # a signal that did not take

    def test_a_process_that_has_another_conversation_by_now_is_let_run_on(self):
        """The mover died after it had noted the process and before it froze it; meanwhile the person opened another in the same one."""
        send = P.send

        def dies(p, sig, wait=0):
            if sig == signal.SIGSTOP:
                raise KeyboardInterrupt
            return send(p, sig)
        with mock.patch.object(P, "send", dies), self.assertRaises(KeyboardInterrupt):
            R.stop(self.session, self.op)
        with mock.patch.object(S, "running_now", lambda s: None), mock.patch.object(S, "absent_now", lambda s: True), \
                mock.patch.object(self, "during_stop", side_effect=AssertionError("told")), self.assertRaisesRegex(R.Refused, "have the session still"):
            R.stop(self.session, self.op)
        self.assertNotIn(P._seen(self.engine.pid)[1], ("T", "Z"))

    def test_the_supervisor_is_told_nothing_of_a_job_that_another_has(self):
        engine, told = R.who(self.session)[1], []
        with mock.patch.object(self, "during_stop", lambda: told.append(1) or 0):
            self.assertIs(R.tell_to_stop(self.session, {**engine, "start": "another"}, self.session[:8]), False)
            with self.at_once(), self.unseen(self.engine.pid), self.assertRaises(P.Unknown):
                R.tell_to_stop(self.session, engine, self.session[:8])
        self.assertEqual(told, [])

    def test_a_child_that_cannot_be_looked_at_refuses_the_stop(self):
        """It would run on with nobody told: the list without it looks whole."""
        shell = next(p for p in self.tree if R._table()[p][0] == self.engine.pid)
        table = R._table

        def nameless():
            return {p: (up, None if p == shell else said) for p, (up, said) in table().items()}
        for how in (mock.patch.object(R, "_table", nameless), self.unseen(shell)):
            with mock.patch.object(R, "TREE_S", 0.05), how, self.assertRaisesRegex(R.Refused, r"\(%d\) could not be looked at" % shell):
                R.stop(self.session, self.op)
        self.assertNotIn(P._seen(self.engine.pid)[1], ("T", "Z"))
        looks = []

        def once():   # between its fork and its program: another at the next look
            looks.append(1)
            return {p: (up, "sh" if p == shell and len(looks) == 1 else said) for p, (up, said) in table().items()}
        with mock.patch.object(R, "_table", once):
            self.assertEqual([c["task"] for c in R.stop(self.session, self.op)["commands"]], ["b1"])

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
        with mock.patch.object(R.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "")), \
                mock.patch.object(P, "PROC", os.path.join(self.dir, "none")), self.assertRaisesRegex(R.Refused, "could not be listed"):
            R._table()

    def test_what_was_caught_after_the_last_answer_is_kept(self):
        path = os.path.join(os.path.dirname(R._note_path(self.op)), "caught.json")
        os.makedirs(os.path.dirname(path))
        self.write(path, [{"text": "given before", "at": 500}, {"text": "late", "at": 1500}])
        self.assertEqual(R.stop(self.session, self.op)["rest"]["caught"], [{"text": "late", "at": 1500}])

    def test_a_transcript_that_cannot_be_read_any_more_refuses_the_stop(self):
        real = R._talk
        with mock.patch.object(R, "_talk", lambda path, kinds: iter(()) if (P._seen(self.engine.pid) or ("", "Z"))[1] == "T" else real(path, kinds)):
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
            self.assertFalse(P.send({"pid": self.engine.pid, "start": "Mon Jan  1 00:00:00 2001"}, signal.SIGKILL))
            with self.assertRaises(P.Unknown):
                P.send({"pid": self.engine.pid, "start": ""}, signal.SIGKILL, 0)
        self.assertEqual(kill.call_args_list, [])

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
        self.assertEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")
        self.assertEqual(R.thaw(self.session, self.op), {"process": "gone"}, "it has its order to shut down: it never runs again")

    def test_a_stop_that_comes_after_the_seal(self):
        self.seal_ms = -1000
        with self.assertRaisesRegex(R.Refused, "while its hold was sealed"):
            R.stop(self.session, self.op)
        self.assertNotEqual((P._seen(self.engine.pid) or ("", "Z"))[1], "T")
        self.assertFalse(os.path.exists(R._note_path(self.op)))

    def test_a_process_that_cannot_be_looked_at_is_not_a_stopped_one(self):
        with self.unseen(self.engine.pid), self.assertRaisesRegex(R.Refused, "could not be looked at"):
            R.stop(self.session, self.op)
        self.assertTrue(os.path.exists(self.record_path))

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
        self.frozen("tell_to_stop")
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
        for text, shown in (("make", "make"), ("a\nb 'c'", "a\\012b '\"'\"'c'\"'\"'"), ("cat < /dev/null", "cat < /dev/null")):
            self.assertEqual(R._ran(shell % shown), text)
        self.assertEqual(R._ran("sleep 5"), "sleep 5", "no shell of the engine's")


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


class Within(Rig):
    """A command started from inside another tool's call (a script's `exec_command`): no row is a Bash call of it, and only that call's
    result names its task."""

    def tells(self, path, at, content, kind="user"):
        self.write(path, {"type": kind, "uuid": str(uuid.uuid4()), "timestamp": at, "message": {"role": kind, "content": content}})

    def test_it_is_the_loops_whose_result_named_it_first(self):
        result = lambda text: [{"type": "tool_result", "tool_use_id": "t1", "content": text}]   # noqa: E731
        self.tells(self.agent, "2026-12-29T17:27:25Z", result("Script completed [shell 1 task_id=b1 output_id=04d4 unknown:background]"))
        # Later, and none of them a start: main listed it; and words that quote it, earlier.
        self.tells(self.transcript, "2026-12-29T17:28:00Z", [{"type": "tool_result", "tool_use_id": "t2", "content": [{"type": "text", "text": "b1 runs"}]}])
        self.tells(self.transcript, "2026-12-29T17:20:00Z", [{"type": "text", "text": "what of b1?"}])
        self.tells(self.transcript, "2026-12-29T17:21:00Z", result("sub1, b12 and a-b1"))
        for path in (self.transcript, self.agent):
            self.rows[path] = row("user")
            self.write(path, self.rows[path])
        self.assertEqual([(c["task"], c["loop"], c["output"]) for c in R.state(self.session, self.op)["commands"]], [("b1", "a1", self.output)])

    def test_the_module_that_saw_it_start_knows_better(self):
        self.tells(self.transcript, "2026-12-29T17:27:25Z", [{"type": "tool_result", "tool_use_id": "t1", "content": "running: b1"}])
        self.rows[self.transcript] = row("user")
        self.write(self.transcript, self.rows[self.transcript])
        ask = self.ask
        for owners, loop in (({"b1": "a1"}, "a1"), ({"b1": "gone"}, "main"), (None, "main")):
            with mock.patch.object(R, "ask", lambda *a, **k: {**ask(*a, **k), "owners": owners}):   # noqa: B023
                self.assertEqual([(c["task"], c["loop"]) for c in R.state(self.session, self.op)["commands"]], [("b1", loop)])

    def test_one_no_loop_names_is_mains(self):
        self.assertEqual([(c["task"], c["loop"]) for c in R.state(self.session, self.op)["commands"]], [("b1", "main")])


class Quiet(Rig):
    """Commands that sent their output elsewhere: known by the shell the engine starts them in, and never ended."""
    extra = ("true shell-snapshots/snapshot-x && eval 'exec >/dev/null 2>&1\nsleep 62\necho \"done\"' && pwd -P >| /dev/null",
             "true shell-snapshots/snapshot-x && eval 'exec >/dev/null 2>&1; sleep 63; true' && pwd -P >| /dev/null",
             "true shell-snapshots/snapshot-x && eval 'exec >/dev/null 2>&1; sleep 64; true' && pwd -P >| /dev/null")

    def test_they_run_on(self):
        jobs = [{"taskId": "b2", "kind": "shell", "status": "running", "description": "quiet", "command": 'exec >/dev/null 2>&1\nsleep 62\necho "done"'},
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


class Look(unittest.TestCase):
    def test_a_busy_session_is_asked_again_how_it_stands(self):
        """A look changes nothing there, so an answer that is late is waited for. What else it is asked is not said twice."""
        late, word = (504, {"error": "the session did not answer within 60000 ms"}), (200, {"ok": True, "result": {"loops": []}})
        for said, asked in (([late, late, word], 3), ([late] * 4, 3)):
            waits, answers = [], iter(said)
            with self.subTest(asked), mock.patch.object(R.C, "post_command", lambda path, body, wait_ms: waits.append(wait_ms) or next(answers)):
                if word in said:
                    self.assertEqual(R.look("5e551011-0000-4000-8000-000000000000"), {"loops": []})
                else:
                    with self.assertRaisesRegex(R.Refused, "too busy to answer"):
                        R.look("5e551011-0000-4000-8000-000000000000")
                self.assertEqual(waits, [60000] * asked)
        with mock.patch.object(R.C, "post_command", lambda path, body, wait_ms: (400, {"error": "unknown op move-who"})), \
                self.assertRaisesRegex(R.Refused, "started before the update"):
            R.look("5e551011-0000-4000-8000-000000000000")


class Unseen(unittest.TestCase):
    """A module loaded again while main waits for its agents has seen nothing of it, and there is nothing to see."""
    TOLD = [{"type": "assistant", "message": {"content": [{"type": "text", "text": "waiting"}], "stop_reason": "end_turn"}},
            {"type": "system", "subtype": "stop_hook_summary"}, {"type": "system", "subtype": "turn_duration"}]
    RELOAD = [{"type": "user", "isMeta": True, "message": {"content": "(no content)"}}, {"type": "user", "message": {"content": "(no content)"}},
              {"type": "system", "subtype": "local_command", "content": ""}, {"type": "queue-operation"}]
    TYPED = [{"type": "user", "isMeta": True, "message": {"content": "<local-command-caveat>The command below</local-command-caveat>"}},
             {"type": "user", "message": {"content": "<command-name>/model</command-name>\n  <command-message>model</command-message>\n  <command-args></command-args>"}},
             {"type": "user", "message": {"content": "<local-command-stdout>ok</local-command-stdout>"}}]
    PROMPT = [{"type": "user", "message": {"content": "go on"}}]

    def path(self, rows):
        f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
        self.addCleanup(os.unlink, f.name)
        with f:
            f.writelines(json.dumps({"uuid": str(uuid.uuid4()), **r}) + "\n" for r in rows)
        return f.name

    def test_whether_mains_turn_is_over_by_its_record(self):
        result = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t"}]}}
        for over, rows in ((True, self.TOLD), (True, self.TOLD + self.RELOAD * 2), (True, self.TOLD + self.TYPED), (False, self.TOLD + self.PROMPT),
                           (False, self.TOLD + self.PROMPT + self.RELOAD), (False, self.TOLD + self.RELOAD[:2]), (False, self.TOLD[:2]),
                           (False, self.TOLD + self.TYPED[:2]), (False, self.TOLD + [{"type": "user", "message": {"content": "<command-name> how do I parse this?"}}] + self.RELOAD),
                           (False, [*self.TOLD, {"type": "attachment", "attachment": {"type": "queued_command", "prompt": "done"}}]),
                           (False, [*self.TOLD, {"type": "system", "subtype": "compact_boundary"}]), (False, [*self.TOLD, result]), (False, [])):
            with self.subTest(rows=[r["type"] for r in rows]):
                self.assertIs(R._is_over(self.path(rows)), over)
        path = self.path(self.TOLD)
        with open(path, "a") as f:
            f.write('{"type":"user","mess')
        self.assertFalse(R._is_over(path), "a row that is just being written")

    def test_what_a_slash_command_left_is_no_message_that_main_has_not_acted_on(self):
        import sminos_move_parts as parts
        for rows, told in ((self.TOLD + self.RELOAD, False), (self.TOLD + self.TYPED, False), (self.TOLD + self.PROMPT + self.RELOAD, True)):
            path = self.path(rows)
            with self.subTest(told), mock.patch.object(S, "transcript_now", lambda s: path):
                self.assertEqual(["go on" in t for t in parts.gate._unanswered("s")], [True] * told)

    def test_the_module_is_told_so_each_time_and_only_then(self):
        line = {"type": "system", "subtype": "informational", "content": "sminos: this session is being moved to bee, and is held until then."}

        def said(session, op, body, wait_ms):
            asked.append({k: v for k, v in body.items() if k != "move"})
            if body.get("unwritten") and draws:   # what the engine kept back reaches the disk, and the line after it
                self.add(path, [*kept, line])
                kept.clear()
            return {"since": hold[0], "loops": [{"id": "a1", "state": "unknown"}, {"id": "main", "state": "idle" if body.get("mainOver") else "unknown"}]}

        def main(op="move-state", **body):
            asked.clear()
            got = R._asked("s", op, {"move": "op", **body})
            return next(v["state"] for v in got["loops"] if v["id"] == "main"), list(asked)
        drawn, over = {"unwritten": True}, {"mainOver": True}
        asked, kept, draws, hold, path = [], [], True, [5], self.path(self.TOLD + self.RELOAD)
        with mock.patch.object(R, "ask", said), mock.patch.object(R, "_transcript", lambda s: path), mock.patch.object(R, "DRAWN_S", 0.1), \
                mock.patch.dict(R._DRAWN, clear=True):
            self.assertEqual(main("move-who"), ("idle", [{}, over]), "nothing is held yet, and nothing written for it")
            draws = False
            self.assertEqual(main(), ("unknown", [{}, drawn]), "the engine wrote nothing")
            self.add(path, [{"type": "queue-operation"}])
            self.assertEqual(main(), ("unknown", [{}, drawn]), "or something else")
            draws = True
            self.assertEqual(main(), ("idle", [{}, drawn, over]))
            self.assertEqual(main(sealMs=9), ("idle", [{"sealMs": 9}, {"sealMs": 9, **over}]))
            hold[0], kept = 6, list(self.PROMPT)
            self.assertEqual(main(), ("unknown", [{}, drawn]), "let go and held again: a prompt came, which the engine kept back")
            self.assertEqual(main(), ("unknown", [{}]))

    def add(self, path, rows):
        with open(path, "a") as f:
            f.writelines(json.dumps({"uuid": str(uuid.uuid4()), **r}) + "\n" for r in rows)


class AnothersPid(unittest.TestCase):
    def test_a_pid_given_to_another_is_no_helper(self):
        """A helper that ended between the two looks, its pid now a process of a command that runs on."""
        note = {"session": "s", "record": "/nowhere/1.json", "rest": {"helpers": [{"pid": 5, "start": "then"}, {"pid": 7, "start": "then"}]},
                "tree": [{"pid": 5, "parent": 4, "start": "later", "command": "make"}, {"pid": 6, "parent": 5, "start": "later", "command": "cc"},
                         {"pid": 7, "parent": 1, "start": "then", "command": "server"}, {"pid": 8, "parent": 7, "start": "then", "command": "child"}]}
        sent = set()
        with mock.patch.object(P, "runs", lambda p, wait=0: p["pid"] not in sent), mock.patch.object(P, "send", lambda p, sig, wait=0: sent.add(p["pid"])), \
                mock.patch.object(R, "HELPERS_S", 0):
            R._after(note)
        self.assertEqual(sent, {7, 8})

    def test_a_helper_that_cannot_be_looked_at_is_not_told_as_ended(self):
        note = {"session": "s", "record": "/nowhere/1.json", "rest": {"helpers": [{"pid": 7, "start": "then"}]},
                "tree": [{"pid": 7, "parent": 1, "start": "then", "command": "server"}]}
        for blind, ended, left in ((True, [], ["server"]), (False, ["server"], [])):   # for good, and until after SIGTERM, which it does not mind
            sent = []

            def runs(p, wait=0, blind=blind, sent=sent):
                if blind or not sent:
                    raise P.Unknown("process 7 could not be looked at")
                return signal.SIGKILL not in sent
            with self.subTest(blind), mock.patch.object(P, "runs", runs), mock.patch.object(R, "HELPERS_S", 0), \
                    mock.patch.object(R, "_until", lambda is_so, s, step=0: any(is_so() for _ in range(3))), \
                    mock.patch.object(P, "send", lambda p, sig, wait=0, sent=sent: sent.append(sig)):
                got = R._after(note)
                self.assertEqual(([p["command"] for p in got["ended"]], [p["command"] for p in got["left"]]), (ended, left))
                self.assertEqual(sent, [signal.SIGTERM, signal.SIGKILL])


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

BOOT = "0f0e0d0c-0b0a-4908-8706-050403020100"


class OnLinux(unittest.TestCase):
    """What Linux says of processes, read from a stand-in of its /proc, on either system."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.proc, self.me = tmp.name, os.getpid()
        self.write("sys/kernel/random/boot_id", BOOT + "\n")
        self.write("net/unix", "Num RefCount Protocol Flags Type St Inode Path\n0: 2 0 10000 1 1 77 /run/x\n")
        self.process(self.me, 1, ["python3", "the tests"])
        for at, name, value in ((P.sys, "platform", "linux"), (P, "PROC", self.proc)):
            p = mock.patch.object(at, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write(self, rel, text):
        path = os.path.join(self.proc, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def process(self, pid, parent, argv, ticks=500, **fds):
        self.write("%d/stat" % pid, "%d (a (name) x) S %d %s %d 0 0\n" % (pid, parent, " ".join("0" * 17), ticks))
        self.write("%d/cmdline" % pid, "".join(a + "\0" for a in argv))
        os.makedirs(os.path.join(self.proc, str(pid), "fd"), exist_ok=True)
        for fd, to in fds.items():
            os.symlink(to, os.path.join(self.proc, str(pid), "fd", fd.removeprefix("fd")))

    def test_a_command_is_told_by_its_own_text(self):
        command = "make all\n\techo \"끝\"  # é"
        self.process(7, self.me, ["/bin/bash", "-c", "source /x/shell-snapshots/snapshot-1.sh && eval '%s' && pwd -P >| /x/cwd" % command])
        self.process(8, 2, [])
        table = R._table()
        self.assertEqual((table[7][0], table[8][1]), (self.me, "[a (name) x]"))
        self.assertTrue(R._runs_text(table[7][1], command))
        self.assertEqual(R._under(table, self.me), [7])
        real, refused = open, lambda name: lambda path, *a, **k: denied(path) if path == os.path.join(self.proc, "7", name) else real(path, *a, **k)

        def denied(path):
            raise PermissionError(13, "Permission denied", path)
        with mock.patch.object(R, "open", refused("cmdline"), create=True):
            self.assertEqual(R._table()[7], (self.me, None), "a child of its own still, without a name")
        with mock.patch.object(R, "open", refused("stat"), create=True), self.assertRaisesRegex(R.Refused, "process 7 could not be looked at"):
            R._table()
        os.unlink(os.path.join(self.proc, "7", "cmdline"))
        self.assertNotIn(7, R._table(), "gone meanwhile")
        os.unlink(os.path.join(self.proc, str(self.me), "stat"))
        with self.assertRaisesRegex(R.Refused, "could not be listed"):
            R._table()

    def test_what_could_not_be_looked_at_is_not_nothing(self):
        self.process(self.me, 1, ["x"], fd1="socket:[77]", fd2="/t/tasks/b1.output (deleted)")
        seen = R._stdio([self.me, 999999])
        self.assertTrue(R._engine_reads(seen[self.me]))
        self.assertEqual(R._outputs(seen), {"b1": (self.me, "/t/tasks/b1.output")}, "a log that was removed is a command's still")
        os.rename(os.path.join(self.proc, "net", "unix"), os.path.join(self.proc, "net", "gone"))
        with self.assertRaisesRegex(R.Refused, "could not be looked at"):
            R._stdio([self.me])
        os.rename(os.path.join(self.proc, "net", "gone"), os.path.join(self.proc, "net", "unix"))
        for fd in "12":
            os.unlink(os.path.join(self.proc, str(self.me), "fd", fd))
        with self.assertRaisesRegex(R.Refused, "could not be looked at"):
            R._stdio([self.me])
        self.assertEqual(R._stdio([999999]), {}, "of a process that ended there is nothing to see")


if __name__ == "__main__":
    unittest.main()
