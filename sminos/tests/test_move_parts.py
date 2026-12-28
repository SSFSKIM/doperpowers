#!/usr/bin/env python3
"""A session's move where the worker (test_move_worker's model) meets the rest of sminos: the engine part of
sminos_move_parts against the test engine (wake_engine.py), the telling of whoever asked, `sminos move` and `moves`,
and the daemon's part.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine).
Run: python3 -B sminos/tests/test_move_parts.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import uuid as uuidlib
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads import Machine, sminos, threads  # noqa: E402
from test_wake_seat import Wakers  # noqa: E402
import wake_engine  # noqa: E402
import sminos_agent_threads as agent_threads  # noqa: E402
import sminos_daemon  # noqa: E402
import sminos_move as verbs  # noqa: E402
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402
import sminos_move_parts as parts  # noqa: E402
import sminos_move_process as P  # noqa: E402
import sminos_move_rest as R  # noqa: E402
import sminos_move_worker as W  # noqa: E402
import sminos_wake as wake  # noqa: E402

OP = "0123456789abcdef"
PEER = {"machine": "far", "ref": "ref-far", "ssh": "far", "back": "near"}
engine = parts.engine


def load_tests(loader, _tests, _pattern):
    """This file's classes alone: Wakers is a base here."""
    return unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in (Engine, Flags, Unread, Changed, Tell, Verbs, Daemon))


class Engine(Wakers):
    """What the move does to the session's process, on the engine's stand-in."""

    def stopped(self):
        """A thread whose process was stopped, its row there."""
        tid, sid = self.human_thread()
        code, _, err = self.wake_flags(sid, "--permission-mode", "auto", "--model", "haiku")
        self.assertEqual(code, 0, err)
        engine.end(sid, engine.running(sid))
        return tid, sid

    def test_it_starts_again_under_its_own_id(self):
        tid, sid = self.stopped()
        self.assertIsNone(engine.running(sid))
        got = engine.launch(sid)
        self.assertEqual(got, {"cwd": self.root, "settings": "", "wakeup": None})
        self.assertEqual(engine.start(sid, got["cwd"], got["settings"])["session"], sid)
        runs = engine.running(sid)
        self.assertEqual(runs["pid"], self.record(sid)["pid"])
        self.assertTrue(runs["start"])

    def test_a_start_beside_a_process_of_it_makes_a_copy_that_is_stopped_and_kept(self):
        tid, sid = self.stopped()
        engine.start(sid, self.root, "")
        was = engine.running(sid)
        got = engine.start(sid, self.root, "")
        self.assertEqual(got["session"], "")
        self.assertNotEqual(got["short"], sid[:8])
        copy = self.job(got["short"])
        self.assertIsNotNone(copy, "stopped, not removed: removing a job removes its worktree")
        self.assertIsNone(engine.running(copy["sessionId"]))
        self.assertEqual(engine.running(sid), was)

    def test_the_options_of_the_stop_are_what_it_starts_with(self):
        tid, sid = self.stopped()
        before = wake.row_of(sid)
        with open(engine._job(sid, ".pending-wakeup"), "w") as f:
            f.write("{\"at\": 1}")
        launch = engine.launch(sid)
        os.unlink(engine._job(sid, ".pending-wakeup"))
        self.assertEqual(engine.flags(sid), {"model": "haiku", "effort": "", "permission_mode": "auto"})
        engine.prepare(sid, {"model": "opus", "effort": "high", "permission_mode": "plan"}, launch["wakeup"])
        self.assertEqual(engine.flags(sid), {"model": "opus", "effort": "high", "permission_mode": "plan"})
        after = wake.row_of(sid)
        self.assertEqual(sorted(after["respawnFlags"]), sorted(["--permission-mode", "plan", "--model", "opus", "--effort", "high"]))
        self.assertEqual({k: v for k, v in after.items() if k != "respawnFlags"},
                         {k: v for k, v in before.items() if k != "respawnFlags"})
        with open(engine._job(sid, ".pending-wakeup")) as f:
            self.assertEqual(f.read(), "{\"at\": 1}")
        engine.start(sid, self.root, "")
        self.assertEqual(parts.options_of({}, wake.row_of(sid)["respawnFlags"]), {"effort": "high"})

    def test_a_start_that_fails_says_what_the_engine_said(self):
        tid, sid = self.stopped()
        with self.assertRaisesRegex(J.Refused, "its folder /not/there is not there"):
            engine.start(sid, "/not/there", "")
        self.switch("fail-before-start")
        with self.assertRaises(J.Refused):
            engine.start(sid, self.root, "")
        self.assertIsNone(engine.running(sid))

    def test_nothing_else_starts_it_while_the_move_holds_its_wake(self):
        tid, sid = self.stopped()
        hold = engine.hold_wake(tid, sid)
        got = []
        t = threading.Thread(target=lambda: got.append(self.wake(sid)))
        with mock.patch.dict(os.environ, {"SMINOS_WAKE_LOCK_POLL": "2"}):
            t.start()
            t.join(60)
        self.assertFalse(got[0].live, got)
        self.assertIsNone(engine.running(sid))
        engine.start(sid, self.root, "")   # the move's own does
        hold.release()
        self.assertTrue(self.wake(sid).live)

    def test_a_session_held_for_its_move_is_started_by_the_move_alone(self):
        tid, sid = self.stopped()
        parts.home.hold(sid, OP, to={"machine": "far", "ref": "r"})
        self.assertFalse(self.wake(sid).live)
        hold = engine.hold_wake(tid, sid)
        engine.start(sid, self.root, "")
        engine.end(sid, engine.running(sid))
        hold.release()
        self.assertFalse(self.wake(sid).live)
        for op, other in ((OP, False), (OP[::-1], True)):   # asked again at its cut, its own mark is no other move
            said = " ".join(r["text"] for r in parts.home.check(sid, "far", op)["refusals"])
            self.assertEqual("Another move of it is under way." in said, other, said)
        parts.home.release(sid, OP)
        self.assertTrue(self.wake(sid).live)

    def test_a_process_that_does_not_stop_is_ended(self):
        tid, sid = self.stopped()
        engine.start(sid, self.root, "")
        was = engine.running(sid)
        with mock.patch.object(R, "tell_to_stop", lambda s, p, short: False), mock.patch.object(parts, "END_WAIT", 0.3):
            engine.end(sid, was)
        self.assertIsNone(engine.running(sid))
        engine.end(sid, was)   # and again, with none

    def test_a_process_that_has_another_session_by_now_is_left_alone(self):
        """In one process another conversation may follow: before the order, and while its end is waited for."""
        for when in ("before", "meanwhile"):
            with self.subTest(when):
                tid, sid = self.stopped()
                engine.start(sid, self.root, "")
                was, told = engine.running(sid), []
                path = os.path.join(sminos.session_config_dir(sid), "sessions", "%d.json" % was["pid"])

                def other(*_, path=path):
                    rec = sminos.json_at(path)
                    with open(path, "w") as f:
                        json.dump({**rec, "sessionId": str(uuidlib.uuid4())}, f)
                    return True
                if when == "before":
                    other()
                run = subprocess.run
                with mock.patch.object(parts, "END_WAIT", 0.3), mock.patch.object(R.subprocess, "run", lambda argv, **kw: (
                        told.append(argv), other(), types.SimpleNamespace(returncode=0, stdout="", stderr=""))[2] if argv[:2] == ["claude", "stop"] else run(argv, **kw)):
                    engine.end(sid, was)
                self.assertEqual((len(told), P.runs(was)), (when == "meanwhile", True))
                P.send(was, 9)

    def test_a_process_that_cannot_be_looked_at_is_not_ended(self):
        """Its pid may be another's by now, and its job: what is not surely the session's gets no signal, and the supervisor no order."""
        tid, sid = self.stopped()
        engine.start(sid, self.root, "")
        was, real = engine.running(sid), P._seen

        def seen(pid):
            if pid == was["pid"]:
                raise P.Unknown("process %d could not be looked at" % pid)
            return real(pid)
        kill, sent = os.kill, []
        with mock.patch.object(P, "_seen", seen), mock.patch.object(P, "asked", lambda what, wait=0: what()), \
                mock.patch.object(R, "tell_to_stop", side_effect=AssertionError("told")), \
                mock.patch.object(os, "kill", lambda pid, sig: sent.append(sig) if sig else kill(pid, 0)):
            for ask in (lambda: engine.running(sid), lambda: engine.end(sid, was)):
                with self.assertRaisesRegex(parts.Refused, "could not be looked at"):
                    ask()
        self.assertEqual((sent, engine.running(sid)), ([], was))
        with self.assertRaisesRegex(parts.Refused, "cannot be told"), mock.patch.object(P, "asked", lambda what, wait=0: what()):
            engine.end(sid, {**was, "start": ""})   # as an earlier release may have noted it

    def test_another_process_of_the_session_is_left_alone(self):
        tid, sid = self.stopped()
        engine.start(sid, self.root, "")
        mine = engine.running(sid)
        self.assertEqual(mine["short"], sid[:8])
        self.assertLess(abs(mine["at"] - time.time()), 60)
        engine.end(sid, mine)
        _, theirs = self.session(sid=sid)   # somebody opens it in a terminal
        self.peer_set(theirs, procStart=wake_engine.began(theirs.pid), startedAt=time.time() * 1000)
        self.assertEqual((engine.running(sid)["pid"], engine.running(sid)["short"]), (theirs.pid, ""))
        engine.end(sid, mine)
        self.assertIsNone(theirs.poll())
        self.assertEqual(engine.running(sid)["pid"], theirs.pid)

    def roster(self, sid, nonce):
        """The supervisor's record of the job's launch."""
        p = os.path.join(sminos.session_config_dir(sid), "daemon", "roster.json")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump({"workers": {sid[:8]: {"sessionId": sid, "dispatch": {"nonce": nonce}}}}, f)

    def test_what_cannot_be_told_is_no_absence(self):
        tid, sid = self.stopped()
        with mock.patch.object(parts.subprocess, "run", return_value=types.SimpleNamespace(returncode=1, stdout="")), \
                self.assertRaisesRegex(J.Refused, "could not be listed"):
            engine.starting(sid)
        os.mkdir(engine._job(sid, ".pending-wakeup"))
        with self.assertRaisesRegex(J.Refused, "the wakeup the session waits for could not be read"):
            engine.launch(sid)
        os.rmdir(engine._job(sid, ".pending-wakeup"))
        J.create(OP, J.SOURCE, session=sid)
        j = J.Journal.take(OP)
        self.addCleanup(j.close)
        w, looks = W.Source(j, parts), iter([False, False, True])
        torn = mock.patch.object(P, "asked", lambda what, wait=0: what())
        with mock.patch.object(sminos, "absent_now", lambda s: next(looks)):
            w.nobody()   # a record that was being written reads at the next look
        with torn, mock.patch.object(sminos, "absent_now", lambda s: False), \
                mock.patch.object(engine, "start", side_effect=AssertionError("started beside what may be a process")), \
                self.assertRaisesRegex(J.Refused, "cannot be told yet"):
            w.bring_up({}, {})
        j.save("launched", launched={"pid": 1, "start": "x", "short": sid[:8], "at": 0.0, "run": ""}, process={"pid": 1, "start": "x"})
        with torn, mock.patch.dict(W.TIMES, {"poll": 0.01, "settle": 0}), mock.patch.object(sminos, "absent_now", lambda s: False):
            with mock.patch.object(w, "here", lambda: (j.rec["launched"], True)), mock.patch.object(engine, "end"):
                with self.assertRaisesRegex(J.Refused, "cannot be told yet"):
                    w.end()
                with mock.patch.object(engine, "running", lambda s: j.rec["launched"]), self.assertRaisesRegex(J.Refused, "does not end"):
                    w.end()   # its record did not read as it was to be ended, and the supervisor's next one is ours as well
            self.assertIsNotNone(j.rec["launched"], "it is given up only once it is gone")
            with mock.patch.object(parts.rest, "thaw", lambda s, op: "running", create=True), mock.patch.object(w, "unhold"), \
                    self.assertRaisesRegex(J.Refused, "cannot be told yet"):
                w.still_here()

    def test_a_move_that_the_release_before_began_knows_its_processes(self):
        """Its journal has the engine's own word for a start in place of the name."""
        tid, sid = self.stopped()
        engine.start(sid, self.root, "")
        now = engine.running(sid)
        self.assertNotEqual(now["start"], now["said"])
        old = {k: v for k, v in {**now, "start": now["said"]}.items() if k != "said"}
        J.create(OP, J.SOURCE, session=sid)
        j = J.Journal.take(OP)
        self.addCleanup(j.close)
        j.save("launched", launched=old, process=old)
        w = W.Source(j, parts)
        self.assertEqual(w.here(), (now, True))
        with mock.patch.dict(W.TIMES, {"settle": 0}), mock.patch.object(parts.rest, "thaw", lambda s, op: "running", create=True), mock.patch.object(w, "unhold"):
            self.assertTrue(w.still_here())
        w.end()
        self.assertIsNone(engine.running(sid))

    def test_a_launcher_left_behind_is_waited_for(self):
        tid, sid = self.stopped()
        self.assertIsNone(engine.running(sid))
        self.assertFalse(engine.starting(sid))
        J.create(OP, J.SOURCE, session=sid)
        j = J.Journal.take(OP)
        self.addCleanup(j.close)
        w = W.Source(j, parts)
        left = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "--bg", "--resume", sid])
        self.addCleanup(left.wait)
        self.addCleanup(left.kill)
        with mock.patch.dict(W.TIMES, {"launch_wait": 0.1, "launch_limit": 0.6, "poll": 0.05}):
            self.assertTrue(engine.starting(sid))
            j.save("launching", launching={"at": time.time()}, launched=None)
            with self.assertRaisesRegex(J.Refused, "still under way"):
                w.nobody()
            left.kill()
            left.wait()
            w.nobody()
        self.assertIsNone(j.rec["launching"])

    def test_whose_the_process_is(self):
        tid, sid = self.stopped()
        unlisted = mock.patch.object(R, "is_listed", lambda s, short: False)   # the roster is this test's
        unlisted.start()
        self.addCleanup(unlisted.stop)
        J.create(OP, J.SOURCE, session=sid)
        j = J.Journal.take(OP)
        self.addCleanup(j.close)
        w = W.Source(j, parts)
        j.save("launching", launching={"at": time.time()}, launched=None)
        engine.start(sid, self.root, "")   # and its worker ends before it notes that
        now, ours = w.here()
        self.assertTrue(ours)
        self.assertEqual((j.rec["launched"], j.rec["launching"]), (now, None))
        self.assertEqual(now["run"], "")
        self.roster(sid, "first")
        w.here()
        self.assertEqual(j.rec["launched"]["run"], "first", "it is noted as soon as the supervisor's record names it")
        engine.end(sid, now)
        self.assertEqual(w.here(), (None, False))
        engine.start(sid, self.root, "")   # the engine's supervisor brings the job up again, under the mark of the launch
        self.roster(sid, "first")
        again, ours = w.here()
        self.assertTrue(ours)
        self.assertNotEqual(again["pid"], now["pid"])
        w.end()
        self.assertEqual((j.rec["launched"], w.here()), (None, (None, False)))
        for held in (None, {**again, "run": "first"}):   # ended by this move, or gone by itself: somebody resumes the job
            j.save("launched", launched=held)
            engine.start(sid, self.root, "")
            self.roster(sid, "second")
            theirs = engine.running(sid)
            self.assertEqual((theirs["short"], w.here()), (again["short"], (theirs, False)))
            w.end()
            self.assertEqual(engine.running(sid), theirs, "it is not this move's to end")
            engine.end(sid, theirs)
        _, theirs = self.session(sid=sid)
        self.peer_set(theirs, procStart=wake_engine.began(theirs.pid), startedAt=time.time() * 1000)
        self.assertEqual(w.here(), (engine.running(sid), False))
        w.end()
        self.assertIsNone(theirs.poll())
        with self.assertRaisesRegex(J.Refused, "did not start has the session open .pid %d, in a terminal" % theirs.pid):
            w.bring_up({}, {})


class Flags(unittest.TestCase):
    def test_a_flag_is_there_once_whatever_form_it_had(self):
        for before in ([], ["--model", "a"], ["--model=a"], ["--model", "a", "--model=b"]):
            with self.subTest(before):
                self.assertEqual(parts.with_flag(["--x", *before, "--effort", "low"], "--model", "c"),
                                 ["--x", "--effort", "low", "--model", "c"])

    def test_the_options_in_effect(self):
        who = {"model": "opus", "permissionMode": "auto"}
        self.assertEqual(parts.options_of(who, ["--effort", "low"]), {"model": "opus", "permission_mode": "auto", "effort": "low"})
        self.assertEqual(parts.options_of({**who, "override": {"effort": "max"}}, ["--effort", "low"])["effort"], "max")

    def test_what_a_part_answers_reads_the_same_for_the_check(self):
        fake = types.SimpleNamespace(check=lambda s, to, op=None: {"refuse": ["it is %s" % op], "warn": [], "facts": {"to": to}},
                                     check_there=lambda facts: {"refuse": [], "warn": ["not told."]})
        with mock.patch.dict(sys.modules, {"sminos_home": fake}):
            self.assertEqual(parts.home.check("s", "far", OP), {"refusals": [{"code": "home", "text": "It is %s." % OP}],
                                                               "warnings": [], "facts": {"to": {"machine": "far"}}})
            self.assertEqual(parts.home.check_there({})["warnings"], [{"code": "home", "text": "Not told."}])

    def test_a_session_that_cannot_be_brought_to_rest_is_refused_by_the_check(self):
        said = {"can_rest": False, "why": "the session has no bridge", "who": None, "job": None}
        with mock.patch.dict(sys.modules, {"sminos_move_rest": types.SimpleNamespace(facts=lambda s: dict(said))}):
            self.assertEqual(parts.rest.facts("s")["refusals"], [{"code": "rest", "text": "The session has no bridge."}])
            said.update(can_rest=True, why="", who={"permissionMode": "auto"})
            self.assertNotIn("refusals", parts.rest.facts("s"))

    def test_the_mode_is_known_or_the_session_does_not_move(self):
        for who, flags, mode in (("default", ["--permission-mode", "auto"], "default"), (None, ["--permission-mode=plan"], "plan"),
                                 (None, ["--model", "opus"], None)):
            said = {"can_rest": True, "why": "", "who": {"model": "opus", "permissionMode": who}, "job": {"flags": flags}}
            with self.subTest(who=who, flags=flags), \
                    mock.patch.dict(sys.modules, {"sminos_move_rest": types.SimpleNamespace(facts=lambda s: dict(said))}):
                if mode:
                    self.assertEqual(parts.rest.options("s"), {"model": "opus", "permission_mode": mode})
                    continue
                self.assertEqual([r["code"] for r in parts.rest.facts("s")["refusals"]], ["mode"])
                with self.assertRaisesRegex(J.Refused, "^which permission mode the session is in could not be told.*try again$"):
                    parts.rest.options("s")

    def test_the_gate_s_word_is_that_of_the_process_that_runs(self):
        answer = {}

        def ask(s, verb, body):
            if not answer:
                raise J.Refused("the session's bridge gave no answer")
            return {"session": "s", "gate": dict(answer), "permissionMode": "auto"}

        def proof(s, op, who):
            if answer.get("phase") != "closed":
                raise J.Refused("the session does not hold")
            return {"who": ask(s, "", {}), "process": None}
        fakes = {"sminos_move_rest": types.SimpleNamespace(ask=ask),
                 "sminos_move_gate": types.SimpleNamespace(proof=proof, folder=lambda s: "/nowhere",   # nothing says closed any more
                                                           revival=lambda s, op: {"open": True, "running": True})}
        with mock.patch.dict(sys.modules, fakes):
            for view, holds, opened, silent in (
                    ({}, False, False, True), ({"kind": "unread"}, False, False, True), ({"kind": "none"}, False, False, False),
                    ({"kind": "gated", "op": "other", "phase": "live"}, False, False, False),
                    ({"kind": "gated", "op": OP, "phase": "closed"}, True, False, False),
                    ({"kind": "gated", "op": OP, "phase": "reviving"}, False, True, False), ({"kind": "gated", "op": OP, "phase": "live"}, False, True, False)):
                with self.subTest(view):
                    answer.clear()
                    answer.update(view)
                    got = parts.gate.proof("s", OP)
                    self.assertEqual((bool(got.get("holds")), bool(got.get("open")), bool(got.get("silent"))), (holds, opened, silent), got)

    def test_a_checkout_that_did_not_come_is_told_by_both_machines_names(self):
        """Read at either end, by the session and by who asked: neither is `here` to both."""
        got = {"refused": [], "left": [], "items": [], "checkouts": [
            {"path": "/w/app", "here": {"commit": "a" * 40}, "there": {"commit": "b" * 40}}]}
        with mock.patch.dict(sys.modules, {"sminos_move_cargo": types.SimpleNamespace(plan=lambda *a, **k: got)}), \
                mock.patch.object(parts._S(), "host_name", lambda: "alpha"):
            self.assertEqual(parts.cargo.plan("s", types.SimpleNamespace(machine="beta"))["differs"], [
                "The checkout /w/app, which other sessions use too, did not come: on beta it is at bbbbbbbbb, on alpha it was at aaaaaaaaa."])

    def test_the_second_comparison_leaves_out_what_the_engine_writes(self):
        said = {"equal": False, "differences": [["/job/x", "is missing"], ["/w/a", "is missing"]], "outside": [["/w/a", "is missing"]]}
        with mock.patch.dict(sys.modules, {"sminos_move_cargo": types.SimpleNamespace(verify=lambda op: said)}):
            self.assertEqual(parts.cargo.verify(OP)["differs"], ["/job/x is missing", "/w/a is missing"])
            self.assertEqual(parts.cargo.verify(OP, True), {"equal": False, "differs": ["/w/a is missing"], "kept": []})
            said["outside"] = []
            self.assertTrue(parts.cargo.verify(OP, True)["equal"])

    def test_every_part_the_worker_calls_is_there(self):
        """By the names it calls them by, in the modules they are bound to, not in a stand-in's."""
        for name in (*W.SOURCE_CALLS, *W.BRING_UP_CALLS, *W.DESTINATION_CALLS, "rest.noted", "rest._note", "rest.running", "rest.release",
                     "gate.proof", "gate.revival", "home.marked", "home.owed_again", "home.moved_seen", "check.may_run"):
            part, _, fn = name.partition(".")
            if part != "link":
                with self.subTest(name):
                    self.assertTrue(callable(getattr(getattr(parts, part), fn) if fn else getattr(parts, part)))
        self.assertTrue(callable(parts._module("sminos_landing").frame_name))

    def test_a_part_that_is_not_there_is_a_refusal(self):
        class odd(metaclass=parts._Part):
            module = "sminos_move_nosuch"
        with self.assertRaises(parts.Missing) as e:
            odd.anything("s")
        self.assertIsInstance(e.exception, J.Refused)


class Unread(unittest.TestCase):
    def test_what_sminos_owes_is_not_given_by_the_gate_as_well(self):
        frame = "[sminos chat app ad2839fd:91 from writer \u2192 @you]\nnumber 13"
        peer = "<cross-session-message from-name=\"writer\">\n%s\n</cross-session-message>" % frame
        typed, quoted = "The person's own words", "It said:\n%s" % frame
        given = [{"text": t, "to": "main"} for t in (peer, typed, frame, quoted)]
        held = {"caught": given, "unread": [{"loop": "a", "text": frame}],
                "loops": [{"id": "a", "unread": [{"text": frame}, {"text": "a report"}]}, {"id": "main"}]}
        again = []
        with mock.patch.object(parts.home, "owed_again", lambda s, op: again, create=True):
            again[:] = [{"name": "ad2839fd:91", "agent": "a"}]   # main holds what the agent could not be given
            rest = parts.gate._not_sminos("s", OP, held)
            self.assertEqual([c["text"] for c in rest["caught"]], [typed, quoted])
            self.assertEqual((rest["unread"], [x["unread"] for x in rest["loops"]]), ([], [[{"text": "a report"}], []]))
            again[:] = [{"name": "ad2839fd:91", "agent": ""}]    # and what is main's is not the agent's: its own is a report that quotes it
            rest = parts.gate._not_sminos("s", OP, held)
            self.assertEqual([c["text"] for c in rest["caught"]], [typed, quoted])
            self.assertEqual((len(rest["unread"]), len(rest["loops"][0]["unread"])), (1, 2))
            again[:] = []
            self.assertEqual(parts.gate._not_sminos("s", OP, held)["caught"], given, "no record hands it over: it is given")


    def test_a_message_the_move_caught_unanswered_is_named(self):
        def user(text, **more):
            return {"type": "user", "uuid": "u", "message": {"role": "user", "content": text}, **more}

        def model(name="haiku"):
            return {"type": "assistant", "uuid": "a", "message": {"role": "assistant", "model": name, "content": []}}
        result = user([{"type": "tool_result", "tool_use_id": "t", "content": "done"}])
        with tempfile.NamedTemporaryFile("w+", suffix=".jsonl") as f, \
                mock.patch.object(sminos, "transcript_now", lambda sid: f.name):
            for rows, told in (([model(), user("Paint it\nred")], "Paint it red"), ([model(), user("Paint it red"), model()], None),
                               ([user("Paint it red"), model(), result], None),
                               ([user([{"type": "text", "text": "Paint it red"}]), user("a note", isMeta=True), model("<synthetic>")], "Paint it red")):
                f.seek(0)
                f.truncate()
                f.write("".join(json.dumps(r) + "\n" for r in rows))
                f.flush()
                said = " ".join(parts.gate._unanswered("s"))
                self.assertEqual("\u201c%s\u201d" % told in said if told else said == "", True, (rows, said))


class Changed(Machine):
    def test_what_a_command_left_behind_wrote_in_the_shared_checkout_is_named(self):
        top = os.path.realpath(os.path.join(self.root, "app"))
        for args in (["init", "-q", top], ["-C", top, "commit", "-q", "--allow-empty", "-m", "x"]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True)
        for name in ("before.txt", "after.txt"):
            with open(os.path.join(top, name), "w") as f:
                f.write(name)
        os.utime(os.path.join(top, "before.txt"), (1, 1))
        fake = types.SimpleNamespace(changed_since=lambda op: [{"path": "/w/log"}],
                                     departed=lambda op: (types.SimpleNamespace(kept={"units": {"a": {"path": "/w"}}}), {"when": 1000}))
        with mock.patch.dict(sys.modules, {"sminos_move_cargo": fake}), \
                mock.patch.object(J, "read", lambda op: {"launch": {"cwd": top}}):
            self.assertEqual(parts.cargo.changed_since(OP), ["/w/log", os.path.join(top, "after.txt")])
            fake.departed = lambda op: (types.SimpleNamespace(kept={"units": {"a": {"path": os.path.dirname(top)}}}), {"when": 1000})
            self.assertEqual(parts.cargo.changed_since(OP), ["/w/log"])   # it came along


class Moves(Machine):
    """A machine with a session that moves (`sid`) and one that asked for it (`asked`)."""

    def setUp(self):
        super().setUp()
        self.sid, self.proc = self.session(kind="bg", name="mover")
        self.asked, asking = self.session(name="asker")
        for proc in (self.proc, asking):
            self.peer_set(proc, nameSource="user")
        self.reconcile()
        self.tid = threads.thread_of(self.sid)["thread"]

    def rec(self, **fields):
        return J.create(OP, J.SOURCE, **{
            "session": self.sid, "thread": self.tid, "alias": "mover", "project": self.p.id,
            "peer": PEER, "self": {"machine": "near", "ref": "r"}, "asker": {"session": self.asked, "project": self.p.id},
            "limit": 600, "folders": {}, **fields})


class Tell(Moves):
    def said(self):
        return [e for e in sminos.log_read(self.p) if e["kind"] == "say" and "[sminos: move %s]" % OP in e.get("text", "")]

    def board(self):
        state = sminos.sibling_module("sminos_tasks").read_state()
        return [(t["title"], t["askers"][0]["session"]) for t in (state or {"tasks": {}})["tasks"].values()]

    def test_the_asker_is_told_once_whatever_broke_in_between(self):
        rec = self.rec()
        real = agent_threads.deliver_outcome

        def cut(*a, **k):
            real(*a, **k)
            raise KeyboardInterrupt
        with mock.patch.object(agent_threads, "deliver_outcome", cut), self.assertRaises(KeyboardInterrupt):
            verbs.tell(rec, "done", "mover goes on on far.")
        self.assertFalse(J.get(J.files(OP, "told-done.json")).get("done"))
        self.assertTrue(verbs.tell(rec, "done", "mover goes on on far."))
        self.assertTrue(verbs.tell(rec, "done", "mover goes on on far."))
        [e] = self.said()
        self.assertTrue(e["text"].startswith("sminos: mover goes on on far."))
        self.assertEqual([t["session"] for t in e["to"]], [self.asked])

    def test_the_board_where_no_session_asked_or_none_can_be_told(self):
        rec = self.rec(asker=None)
        self.assertTrue(verbs.tell(rec, "done", "mover goes on on far."))
        self.assertEqual(self.board(), [], "nobody waits for good news there")
        for _ in range(2):
            self.assertTrue(verbs.tell(rec, "undone", "mover was not moved to far: the link."))
        self.assertEqual(self.board(), [("mover was not moved", self.sid)])
        gone = {**rec, "asker": {"session": str(uuidlib.uuid4()), "project": self.p.id}}
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(verbs.tell(gone, "stuck", "it does not run"))
        self.assertEqual(len(self.board()), 2)
        self.assertEqual(self.said(), [])

    def test_a_missing_agent_and_a_silent_hub_are_two_things_to_say(self):
        rec = self.rec()
        for _ in range(2):
            for kind, text in (("attention", "an agent did not go on"), ("hub", "the hub has not answered")):
                self.assertTrue(verbs.tell(rec, kind, text))
        self.assertEqual(len(self.said()), 2)
        rec["asker"] = None
        for kind in ("attention", "hub"):
            os.unlink(J.files(OP, "told-%s.json" % kind))
            for _ in range(2):   # the second after a worker that died before it noted the first
                self.assertTrue(verbs.tell(rec, kind, "said on the board"))
                os.unlink(J.files(OP, "told-%s.json" % kind))
        self.assertEqual(sorted(t for t, _ in self.board()), [
            "mover moved, and other machines do not show it yet", "mover moved, with something to know"])

    def test_a_session_that_moved_itself_reads_it_in_its_notice(self):
        rec = self.rec(asker={"session": self.sid, "project": self.p.id})
        self.assertTrue(verbs.tell(rec, "done", "x"))
        self.assertTrue(verbs.tell({**rec, "did": ["opened"]}, "undone", "x"))
        self.assertEqual((self.said(), self.board()), ([], []))
        self.assertTrue(verbs.tell(rec, "undone", "nothing was changed"))   # it never stopped: no notice was read
        self.assertEqual(len(self.said()), 1)


class Verbs(Moves):
    def setUp(self):
        super().setUp()
        self.refusals = []
        self.parts = types.SimpleNamespace(
            check=types.SimpleNamespace(run=self.check, words=lambda r: "the check's words"),
            cargo=types.SimpleNamespace(clean=self.clean), home=types.SimpleNamespace(marked=lambda s: self.mark))
        self.mark = {"state": "away", "op": OP}
        for obj, name, fn in ((W, "load_parts", lambda: self.parts), (L, "back", lambda link, ref, machine, given="": given or "near"),
                              (L, "reach", self.reach), (verbs, "BEGIN_WAIT", 0.3),
                              (verbs, "machines", lambda: ({"machine": "near", "ref": "r"}, {"far": "ref-far", "off": "ref-off"}))):
            p = mock.patch.object(obj, name, fn)
            p.start()
            self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.asked})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)   # the asker has no transcript to say where it was launched

    def reach(self, ref, names):
        if ref != "ref-far":
            raise L.NoRoute("no answer")
        return L.Link("far"), {}

    def check(self, session, to, link, parts, say, folders, back, began):
        self.looked = (session, to, folders, back)
        return {"refusals": self.refusals, "warnings": [], "differs": ["d"], "cargo": {}, "facts": {}}

    def clean(self, op, kept):
        self.assertTrue(kept)
        shutil.rmtree(os.path.join(J.folder(), "kept", op), ignore_errors=True)
        return {"stays": [["/x", "changed since"]]}

    def run_verb(self, *argv):
        """(exit code, what it printed, what it said on stderr) through sminos's own parser."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"SMINOS_MOVE_PREVIEW": "1"}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            try:
                sminos.main(list(argv))
                code = 0
            except SystemExit as e:
                code = e.code or 0
        return code, out.getvalue(), err.getvalue()

    def taken_up(self):
        """A daemon that takes a move up as soon as its journal lies there."""
        def go():
            until = time.monotonic() + 20
            while time.monotonic() < until:
                for r in J.records():
                    j = J.Journal.take(r["op"])
                    if j is not None:
                        j.begin()
                        return j.close()
                time.sleep(0.01)
        t = threading.Thread(target=go)
        t.start()
        self.addCleanup(t.join)

    def test_a_move_begins_once_the_daemon_has_it(self):
        self.taken_up()
        code, out, err = self.run_verb("move", "mover", "--to", "FAR", "--limit", "90s", "--with", "/a", "--json")
        self.assertEqual(code, 0, err)
        rec = J.read(json.loads(out)["op"])
        self.assertEqual((rec["session"], rec["limit"], rec["asker"], rec["peer"], rec["differs"], rec["thread"]), (
            self.sid, 90, {"session": self.asked, "project": self.p.id}, PEER, ["d"], self.tid))
        self.assertEqual(self.looked, (self.sid, "far", {"with": ["/a"], "without": []}, "near"))
        code, _, err = self.run_verb("move", "mover", "--to", "far")
        self.assertEqual(code, 1)
        self.assertIn("is being moved already", err)
        code, out, _ = self.run_verb("moves", "--json")
        [row] = json.loads(out)
        self.assertEqual((row["op"], row["from"], row["to"], row["state"]), (rec["op"], "near", "far", "checking"))
        self.assertIn("about to start", self.run_verb("moves")[1])
        self.assertIn("goes on here", self.run_verb("moves", "cancel", rec["op"])[1])
        self.assertIsNotNone(J.word(rec["op"], "cancel"))

    def test_a_journal_that_does_not_read_is_said(self):
        self.rec()
        with open(J.path(OP[::-1]), "w") as f:
            f.write("{")
        code, out, err = self.run_verb("moves")
        self.assertIn(OP, out)
        self.assertIn("move %s: " % OP[::-1], err)

    def test_what_a_session_held_stands_still_for_is_said(self):
        self.taken_up()
        op = json.loads(self.run_verb("move", "mover", "--to", "far", "--json")[1])["op"]
        J.put(J.files(op, "waits.json"), {"limit_at": time.time() * 1000 + 60000, "for": [
            {"loop": "a1", "description": "D", "tool": "Bash", "what": "make\nall", "since": time.time() * 1000 - 70000}]})
        self.assertNotIn("waits for", self.run_verb("moves")[1])     # it works on still
        p = J.path(op, "json")
        J.put(p, {**J.get(p), "state": "resting"})
        self.assertIn("it waits for `make all` of its agent \u201cD\u201d, which began 70 s ago, and is ended at ", self.run_verb("moves")[1])
        for state, said in (("request", "the model's answer to its main agent"), ("turn", "its main agent to end its step")):
            J.put(J.files(op, "waits.json"), {"limit_at": 1, "for": [{"loop": "main", "description": None, "state": state}]})
            self.assertIn("it waits for %s\n" % said, self.run_verb("moves")[1])
        J.put(J.files(op, "asked.json"), {"since": time.time() - 40})
        self.assertIn("it waits for far to answer, asked 40 s ago: a busy machine can take over a minute, and the session stands still meanwhile",
                      self.run_verb("moves")[1])
        J.put(p, {**J.get(p), "state": "copying"})
        self.assertRegex(self.run_verb("moves")[1], "it waits for far to answer, .* a minute\n")
        os.unlink(J.files(op, "asked.json"))
        J.put(J.files(op, "carried.json"), {"sent": 5, "read": 812e6, "seconds": 700, "at": time.time() + 9})
        J.put(J.files(op, "check.json"), {"cargo": {"bytes": 2.3e9}})
        self.assertIn("it is on its way, 812 MB in 12 min: the check counted 2.3 GB in all", self.run_verb("moves")[1])
        J.put(J.files(op, "lost.json"), {"since": time.time() - 240})
        self.assertIn("it waits for far, which was lost 4 min ago: it is tried again and again, and what was copied stays. The session works on",
                      self.run_verb("moves")[1])

    def test_a_look_that_takes_long_is_said_to_be_going_on(self):
        with mock.patch.object(verbs, "SILENCE", 0.05), mock.patch.object(L, "back", lambda *a: time.sleep(0.2) or ""):
            err = self.run_verb("move", "mover", "--to", "far", "--check")[2]
            self.assertIn("far looks for its own way to this machine by ssh: 0 s so far.", err)
            self.assertIn("nothing has been moved yet", err)
            self.assertNotIn("so far", self.run_verb("move", "mover", "--to", "far", "--check", "--json")[2])

    def test_with_no_daemon_nothing_was_begun(self):
        code, _, err = self.run_verb("move", "mover", "--to", "far")
        self.assertEqual(code, 1)
        self.assertIn("did not take the move up, so nothing was moved", err)
        self.assertEqual(J.records(), [])

    def test_a_worker_that_came_and_went_at_the_last_moment_finds_the_lock_free(self):
        self.rec()
        took = J.lock

        def late(op):
            j = J.Journal.take(op, took(op))
            j.begin()
            j.close()
            return took(op)
        with mock.patch.object(J, "lock", late):
            verbs.begin(OP)
        self.assertIsNotNone(J.Journal.take(OP), "nothing here holds the move")

    def test_a_check_changes_nothing(self):
        self.assertEqual(self.run_verb("move", "mover", "--to", "far", "--check")[:2], (0, "the check's words\n"))
        self.refusals = [{"code": "x", "text": "No."}]
        self.assertEqual(self.run_verb("move", "mover", "--to", "far")[0], 1)
        self.assertEqual(J.records(), [])

    def test_an_alias_is_found_from_a_folder_of_another_project(self):
        other = tempfile.mkdtemp(dir=self.root)
        subprocess.run(["git", "init", "-q", other], check=True)
        os.chdir(other)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": ""}), \
                mock.patch.object(sminos, "caller_scope", lambda: sminos.resolve_project(other)):
            self.assertEqual(self.run_verb("move", "mover", "--to", "far", "--check")[0], 0)
            self.assertEqual(self.looked[0], self.sid)
        two = [types.SimpleNamespace(local=True, session=x, short=x, alias="mover", seat=None) for x in "ab"]
        s = types.SimpleNamespace(known_projects=lambda: [types.SimpleNamespace(name=n) for n in "pq"],
                                  members=lambda p: [two["pq".index(p.name)]])
        with self.assertRaisesRegex(J.Refused, r"2 sessions of this machine are named mover: @p/mover \(a\), @q/mover \(b\)"):
            verbs.by_alias(s, "mover")

    def test_what_is_refused_before_a_look(self):
        for argv, why in ((("mover", "--to", "near"), "near is this machine"), (("mover", "--to", "moon"), "no machine of the org"),
                          (("nobody", "--to", "far"), "no session of this machine is named 'nobody'"), (("mover", "--to", "off"), "is not reached by ssh"),
                          (("mover", "--to", "far", "--limit", "soon"), "--limit is a time")):
            with self.subTest(argv):
                code, _, err = self.run_verb("move", *argv)
                self.assertEqual(code, 1)
                self.assertIn(why, err)

    def test_the_kept_copy_goes_after_its_week_and_no_sooner(self):
        self.rec()
        j = J.Journal.take(OP)
        while j.state != "done":
            j.to(J.NEXT[J.SOURCE][j.state])
        self.assertIn("is kept here for 7 days", self.run_verb("moves", "clean", OP)[2])
        j.rec["at"]["committed"] -= 8 * 86400
        j.save("t")
        self.assertIn("a worker is at that move", self.run_verb("moves", "clean", OP)[2])
        j.close()
        with mock.patch.object(self.parts.cargo, "clean", side_effect=AssertionError("its files are in use")):
            for self.mark in ({"state": "here", "op": OP}, {"state": "gated", "op": OP[::-1]}, {"state": "away", "op": OP[::-1]}, {}):
                self.assertIn("is here again, or has moved since", self.run_verb("moves", "clean", OP)[2])
            self.mark = {"state": "away", "op": OP}
            J.create(OP[::-1], J.DESTINATION, session=self.sid, peer={"machine": "far"})   # it is on its way back
            self.assertIn("in another move here", self.run_verb("moves", "clean", OP)[2])
            J.forget(OP[::-1])

        def cleans(op, kept):   # and none begins while its files go
            begun = threading.Thread(target=lambda: J.create(OP[::-1], J.DESTINATION, session=self.sid, peer={"machine": "far"}))
            begun.start()
            begun.join(0.3)
            self.assertTrue(begun.is_alive())
            self.addCleanup(begun.join)
            return self.clean(op, kept)
        self.parts.cargo.clean = cleans
        code, out, err = self.run_verb("moves", "clean", OP)
        self.assertEqual((code, out), (0, "the copy of mover is gone; left where it is: /x changed since\n"), err)
        self.assertIsNone(J.read(OP))

    def test_what_a_move_put_aside_goes_by_a_person_s_word(self):
        self.assertIn("nothing is kept here", self.run_verb("moves", "clean", OP)[2])
        kept = os.path.join(J.folder(), "kept", OP)
        os.makedirs(kept)
        self.rec()
        self.assertIn("is not over", self.run_verb("moves", "clean", OP)[2])
        J.forget(OP)
        self.assertTrue(os.path.isdir(kept))
        self.assertEqual(self.run_verb("moves", "clean", OP)[0], 0)
        self.assertFalse(os.path.exists(kept))

    def test_elsewhere_sminos_has_no_such_verb(self):
        for verb in ("move", "moves"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
                sminos.main([verb])
            self.assertEqual(e.exception.code, 2)
            self.assertIn("unknown verb %r" % verb, err.getvalue())


class Daemon(Moves):
    def test_a_move_with_something_to_do_gets_its_worker(self):
        sminos_daemon.move_starts()   # no moves yet
        self.rec()
        standin = os.path.join(os.path.dirname(os.path.realpath(__file__)), "move_parts_standin.py")
        env = {"SMINOS_MOVE_PARTS": standin, "MODEL_WORLD": self.home, "SMINOS_MOVE_TIMES": "{}"}
        with mock.patch.dict(os.environ, env):   # its world is not there: every call of a part fails, and the move is undone
            sminos_daemon.move_starts()
            until = time.monotonic() + 20
            while not (J.read(OP)["undo"] or time.monotonic() > until):
                time.sleep(0.05)
        self.assertIsNotNone(J.read(OP)["undo"])
        for pid in list(W._STARTED):
            os.kill(pid, 9)
            os.waitpid(pid, 0)
            W._STARTED.discard(pid)

    def test_a_tick_starts_none(self):
        self.rec()
        with mock.patch.object(W, "duty", side_effect=AssertionError("a one-shot command carries no move")), \
                mock.patch.object(sminos, "nudge_daemon") as nudged:
            sminos_daemon.tick_all(quiet=True)
        self.assertTrue(nudged.called)

    def test_what_a_move_that_is_no_more_held_back_is_let_go(self):
        let = []
        home = types.SimpleNamespace(release=lambda s, op: let.append(("release", s, op)),
                                     uninstall=lambda s, op: let.append(("uninstall", s, op)))
        d = os.path.join(sminos.root(), "moved")
        os.makedirs(d)
        gated, away = str(uuidlib.uuid4()), str(uuidlib.uuid4())
        for session, state in ((self.sid, "moving"), (gated, "gated"), (away, "away")):
            with open(os.path.join(d, session + ".json"), "w") as f:
                json.dump({"v": 1, "session": session, "state": state, "op": OP}, f)
        with mock.patch.object(W, "load_parts", lambda: types.SimpleNamespace(home=home)):
            sminos_daemon.move_duty()
            self.assertEqual(sorted(let), sorted([("release", self.sid, OP), ("uninstall", gated, OP)]))
            del let[:]
            self.rec()   # the move is there after all, and has its worker
            W.strays()
            self.assertEqual(let, [])


if __name__ == "__main__":
    unittest.main()
