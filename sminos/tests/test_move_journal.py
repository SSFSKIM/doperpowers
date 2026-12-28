#!/usr/bin/env python3
"""The journal of a session's move (sminos_move_journal: D1's tables, the two decisions, the words, what is due) and
the way between the two ends (sminos_move_link, sminos_move_far) with a shell in ssh's place.
Run: python3 -B sminos/tests/test_move_journal.py"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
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
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "sminos", "scripts"))
import sminos_move_process as process  # noqa: E402
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402
import sminos_move_worker as W  # noqa: E402

OP, S = "0123456789abcdef", "11111111-2222-4333-8444-555555555555"


class Home(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="mj.", dir="/tmp")
        self.addCleanup(shutil.rmtree, self.home, True)
        p = mock.patch.dict(os.environ, {"SMINOS_HOME": self.home, "SMINOS_MOVE_NO_SYNC": "", "SMINOS_MOVE_FAULT": "",
                                         "SMINOS_MOVE_FAULT_TRACE": "", "SMINOS_MOVE_PARTS": ""})
        p.start()
        self.addCleanup(p.stop)

    def new(self, op=OP, side=J.SOURCE, session=S, **more):
        return J.create(op, side, session=session, **more)

    def held(self, op=OP):
        j = J.Journal.take(op)
        self.addCleanup(j.close)
        return j

    def at(self, state, side=J.SOURCE):
        """A journal brought to a state the way a worker brings it there."""
        self.new(side=side)
        j = self.held()
        while j.state != state:
            j.to(J.NEXT[side][j.state])
        return j


class Journal(Home):
    def test_only_the_next_state_follows(self):
        for side, nexts in J.NEXT.items():
            states = [*J.FINAL[side], *nexts]
            j = None
            for state in nexts:
                if j:
                    j.close()
                J.forget(OP)
                j = self.at(state, side)
                for other in states:
                    if other != nexts[state]:
                        with self.assertRaises(RuntimeError, msg="%s → %s" % (state, other)):
                            j.to(other)
                self.assertEqual(J.read(OP)["state"], state)
            j.close()
            J.forget(OP)

    def test_a_move_is_committed_or_undone_never_both(self):
        j = self.at("offered")
        j.undo("no", "failure")
        with self.assertRaises(RuntimeError):
            j.to("committed")
        j.to("undone")
        j.close()
        J.forget(OP)
        j = self.at("committed")
        with self.assertRaises(RuntimeError):
            j.undo("no", "failure")
        self.assertIsNone(J.read(OP)["undo"])

    def test_a_refused_commit_leaves_the_state_on_the_disk(self):
        j = self.at("offered")

        def old():
            raise J.Refused("grown old")
        with self.assertRaises(J.Refused):
            j.to("committed", check=old)
        self.assertEqual((j.state, J.read(OP)["state"]), ("offered", "offered"))

    def test_what_b_does_waits_for_a_s_word(self):
        self.new(side=J.DESTINATION)
        j = self.held()
        j.to("ready")
        with self.assertRaises(RuntimeError):
            j.to("live")
        with self.assertRaises(RuntimeError):
            j.undo("B does not decide", "b")
        j.hear("committed")
        j.hear("undone")
        self.assertEqual(j.rec["heard"]["word"], "committed")
        j.to("live")

    def test_one_worker_one_move_a_session(self):
        self.new()
        j = self.held()
        self.assertIsNone(J.Journal.take(OP))
        with self.assertRaises(J.Refused):
            self.new("f" * 16)
        self.assertIsNotNone(J.active_for(S))
        j.undo("no", "failure")
        j.to("undone")
        self.assertIsNone(J.active_for(S))
        self.new("f" * 16)
        with self.assertRaises(J.Refused):
            self.new("f" * 16, session="another")
        j.close()
        with self.assertRaises(RuntimeError):
            j.did("anything")

    def test_two_moves_of_a_session_begun_at_one_moment(self):
        """At A by two verbs, at B by two `open`s: one is admitted, however long the first takes to write itself down."""
        real, both = J.Journal.save, threading.Barrier(2)

        def slow(j, *a, **k):
            time.sleep(0.2)
            real(j, *a, **k)
        for side in J.NEXT:
            got = []

            def one(op):
                both.wait()
                try:
                    got.append(self.new(op, side)["op"])
                except J.Refused as e:
                    got.append(str(e))
            with mock.patch.object(J.Journal, "save", slow):
                ts = [threading.Thread(target=one, args=(c * 16,)) for c in "ab"]
                for t in ts:
                    t.start()
                for t in ts:
                    t.join()
            self.assertEqual(sum("in another move" in g for g in got), 1, got)
            self.assertEqual(len(J.records()), 1)
            J.forget(J.ops()[0])

    def test_a_word_that_lands_while_the_worker_parks_is_not_missed(self):
        self.new(side=J.DESTINATION, peer={"machine": "a", "ref": "r", "ssh": ""})
        j = self.held()
        home = types.SimpleNamespace(moved_seen=lambda s, op: {})
        b = W.Destination(j, types.SimpleNamespace(home=home))

        def ask():   # A is asked, and `place` arrives meanwhile
            J.say_word(OP, "place", {})
            return False
        with mock.patch.object(b, "ask", ask):
            b.run()
        self.assertTrue(J.due(J.read(OP)), "the word waits for a worker, not for the pace of the asking")
        b = W.Destination(j, types.SimpleNamespace(home=home))
        with mock.patch.object(b, "receive", lambda: j.save("failure", failure="x")), mock.patch.object(b, "ask", lambda: False):
            b.run()
        self.assertFalse(J.due(J.read(OP)))

    def test_what_expires(self):
        """An undone move's journal once a week is over and B has heard of it; not what the move keeps of somebody's."""
        week = W.TIMES["keep"] + 60
        kept = os.path.join(J.folder(), "kept", OP)
        for side, owed, stays in ((J.DESTINATION, {}, False), (J.SOURCE, {}, False), (J.SOURCE, {"peer": True}, True)):
            with self.subTest(side=side, owed=owed):
                self.new(side=side)
                os.makedirs(kept, exist_ok=True)
                j = self.held()
                if side == J.DESTINATION:
                    j.hear("undone")
                j.undo("no", "failure")
                j.to(J.UNDONE[side])
                then = {k: t - 3 * week for k, t in j.rec["at"].items()}
                j.save("park", at=then, owed=owed, wait_until=time.time() + 100)
                j.close()
                W._OVER.clear()
                self.assertEqual(W.duty(), [])
                self.assertIsNotNone(J.read(OP), "a nudge removes nothing")
                W.tidy()
                self.assertEqual(J.read(OP) is not None, stays)
                self.assertTrue(os.path.isdir(kept))
        with mock.patch.object(J, "sync_dir", lambda d: None):   # and it answers a B that asks, however late
            import sminos_move_far
            self.assertEqual(sminos_move_far.ask({"op": OP}), {"decision": "undone", "known": True})

    def test_what_was_copied_stays_a_day_for_the_next_try(self):
        self.new(side=J.DESTINATION)
        j = self.held()
        j.hear("undone")
        j.undo("no", "failure")
        j.to("dropped")
        j.close()
        cargo = os.path.join(J.path(OP)[:-len(".json")], "cargo")
        os.makedirs(cargo)
        import sminos_move_landing as landing
        fails = mock.patch.object(landing, "clear_stage", side_effect=OSError("not now"))
        for days, stays, how in ((0.9, True, contextlib.nullcontext()), (8, True, fails), (1.1, False, contextlib.nullcontext())):
            with open(os.path.join(cargo, "meta.json"), "w") as f:
                json.dump({"state": "back", "units": {"u": {"stage": os.path.join(cargo, "stage", "0")}}}, f)
            j = self.held()
            j.save("park", at={k: time.time() - days * 86400 for k in j.rec["at"]}, wait_until=None)
            j.close()
            W._OVER.clear()
            W.duty()
            with how:
                W.tidy()
            self.assertEqual(os.path.isdir(cargo), stays)
            self.assertIsNotNone(J.read(OP), "it is forgotten when its copy is gone")

    def test_a_move_that_is_over_costs_a_nudge_nothing(self):
        W._OVER.clear()
        self.new()
        j = self.held()
        while j.state != "done":
            j.to(J.NEXT[J.SOURCE][j.state])
        j.close()
        self.new(op=OP[::-1], session="other", wait_until=time.time() + 100)
        with open(J.path("e" * 16), "w") as f:
            f.write("{")
        said, read, real = [], [], J.get

        def get(p):
            read.append(os.path.basename(p)[:16])
            return real(p)
        with mock.patch.object(J, "get", get):
            for _ in range(3):
                self.assertEqual(W.duty(said.append), [])
        self.assertEqual({op: read.count(op) for op in (OP, OP[::-1])}, {OP: 1, OP[::-1]: 3})
        self.assertEqual(len(said), 1, "a journal that does not read is said, once")

    def test_who_acts_on_a_state_has_it_from_the_disk(self):
        """What the other end does cannot be taken back by a power cut that takes the state it rested on."""
        import sminos_move_far
        order = []
        self.new(side=J.DESTINATION)
        j = self.held()
        with mock.patch.object(J, "sync_dir", lambda d: order.append(os.path.basename(d.rstrip("/")))):
            self.assertEqual((sminos_move_far.status({"op": OP})["state"], order), ("receiving", []))
            j.to("ready")
            order.clear()
            self.assertEqual((sminos_move_far.status({"op": OP})["state"], order), ("ready", ["moves"]))
            J.say_word(OP, "committed")
            order.clear()
            J.say_word(OP, "committed")
            self.assertEqual(order, [OP], "a word said twice may lie there by a write that was cut short")
        j.close()
        with mock.patch.object(J, "sync_dir", side_effect=OSError("the disk")), self.assertRaises(OSError):
            sminos_move_far.status({"op": OP})
        J.forget(OP)
        self.new(peer={"machine": "b", "ref": "r", "ssh": "b"})
        j = self.held()
        while j.state != "committed":
            j.to(J.NEXT[J.SOURCE][j.state])
        a = W.Source(j, types.SimpleNamespace(home=types.SimpleNamespace(transfer=lambda s, op: order.append("transfer"))))
        real = J.sync_dir
        with mock.patch.dict(W.TIMES, {"worker_life": 0.05, "again": 0.01}), mock.patch.object(W.traceback, "print_exc"):
            with mock.patch.object(a, "far", side_effect=AssertionError("told before it was sure")), \
                    mock.patch.object(J, "sync_dir", side_effect=OSError("the disk")), contextlib.suppress(OSError):
                a.run()
            self.assertNotIn("transfer", order)
            heard = []

            def far(verb, obj=None, timeout=None):
                order.append(verb)
                heard.extend([verb] * (verb == "committed" and order.count("committed") > 1))   # the first is lost with B's power
                return {"state": "live" if heard else "ready", "heard": "committed" if heard else ""}
            with mock.patch.object(a, "far", far), mock.patch.object(a, "settled"), mock.patch.object(a, "tell_done"), \
                    mock.patch.object(J, "sync_dir", lambda d: order.append("sure") or real(d)):
                order.clear()
                a.run()
        self.assertEqual((order[0], J.read(OP)["state"]), ("sure", "done"))
        self.assertEqual([x for x in order if x in ("transfer", "committed")], ["transfer", "committed", "committed"])

    def test_what_a_step_found_outlives_a_part_that_fails(self):
        self.new(side=J.DESTINATION, peer={"machine": "a", "ref": "r", "ssh": "a"})
        j = self.held()
        lost = {"agents": [{"id": "x", "state": "missing"}]}

        def settle(op, remote):
            raise J.Refused("the clone is locked")
        b = W.Destination(j, types.SimpleNamespace(home=types.SimpleNamespace(arrived=lambda s, op: {}), cargo=types.SimpleNamespace(settle=settle),
                                                   gate=types.SimpleNamespace(settle=lambda s, op: None)))
        with mock.patch.object(b, "revival", lambda far: lost):
            b.revived()
        j.did("revived")
        rec = J.read(OP)
        self.assertEqual((rec["revival"], rec["problems"]), (lost, ["the record for a move back: the clone is locked"]))

    def test_a_process_that_goes_on_and_says_nothing_for_a_moment_is_not_ended(self):
        self.new(side=J.DESTINATION)
        j = self.held()
        j.save("opening", opening=True, launched={"pid": 7, "start": "x", "said": "X", "short": "s", "at": 1.0, "run": "r"})
        said, ended = [{"silent": True, "why": "no answer"}] * 3 + [{"open": True}], []
        engine = types.SimpleNamespace(running=lambda s: None if ended else {"pid": 7, "start": "x", "said": "X", "short": "s", "at": 1.0, "run": "r"}, end=lambda s, p: ended.append(p))
        gate = types.SimpleNamespace(proof=lambda s, op: said.pop(0) if len(said) > 1 else said[0], revival=lambda s, op: {"open": True, "running": True})
        b = W.Destination(j, types.SimpleNamespace(engine=engine, gate=gate))
        with mock.patch.dict(W.TIMES, {"start_wait": 2, "poll": 0.01}):
            self.assertEqual((b.bring_up({}, {}), ended), ({"open": True}, []))
            said[:] = [{"silent": True, "why": "no answer"}]
            W.TIMES["start_wait"] = 0.1
            with mock.patch.object(b, "nobody", side_effect=J.Refused("ended")), self.assertRaisesRegex(J.Refused, "ended"):
                b.bring_up({}, {})   # its time is over: it is started again
            self.assertEqual(len(ended), 1)

    def test_where_the_process_cannot_be_told_nothing_is_stopped_and_nothing_noted(self):
        """A stop is begun of a process that has a name, so that a way back knows it again."""
        self.new(peer={"machine": "b", "ref": "r", "ssh": "b", "back": "a"})
        j = self.held()
        j.to("copying")
        j.to("resting")
        said, asked, j.rec["thread"] = ["checked"], [], "t"

        def running(s):
            raise process.Unknown("whether a process has the session open cannot be told yet")
        engine = types.SimpleNamespace(running=running, flags=lambda s: {}, launch=lambda s: {}, hold_wake=lambda t, s: None)
        rest = types.SimpleNamespace(options=lambda s: {"model": "star"}, stop=lambda s, op: self.fail("stopped"))
        check = types.SimpleNamespace(model=lambda op, link, name: asked.append(name) or ([] if said else [{"text": "B has no way to star."}]))
        a = W.Source(j, types.SimpleNamespace(engine=engine, rest=rest, check=check))
        with mock.patch.object(a, "at_rest", lambda: {"at_rest": True}), mock.patch.object(W.Source, "link", None):
            with self.assertRaisesRegex(process.Refused, "cannot be told yet"):
                a.stop(types.SimpleNamespace(end=lambda s: None))
            del said[:]
            with self.assertRaisesRegex(process.Refused, "no way to star"):   # the model it would be started with, before it is stopped
                a.stop(types.SimpleNamespace(end=lambda s: None))
        self.assertEqual((j.state, "process" in j.rec and j.rec["process"], asked), ("resting", False, ["star"] * 2))

    def test_an_agent_s_time_counts_until_the_session_is_let_go(self):
        self.new(peer={"machine": "b", "ref": "r", "ssh": "b", "back": "a"}, limit=600)
        soon, said, now = time.time() * 1000 + 100_000, [], {"since": 1}
        a = W.Source(self.held(), types.SimpleNamespace(rest=types.SimpleNamespace(
            hold=lambda *x, **k: dict(now), state=lambda s, op: {**now, **said.pop(0)})))
        a.hold()
        self.addCleanup(a.lease.end)
        said[:] = [{"at_rest": True, "stall_at": soon}, {"at_rest": True, "stall_at": None}, {"at_rest": True, "stall_at": None}]
        self.assertIsNotNone(a.at_rest())
        with mock.patch.dict(W.TIMES, {"stall_left": 200}):
            self.assertIsNone(a.at_rest(), "the agent was ended for it, and no later answer tells of it")
            now["since"] = 2
            a.hold()
            self.assertIsNotNone(a.at_rest())

    def test_what_comes_up_is_held_to_this_machine_s_policy(self):
        """By the word of what runs, not only by what it was started with."""
        self.new(side=J.DESTINATION, peer={"machine": "a", "ref": "r"})
        J.say_word(OP, "place", {"plan": {"rest": {}}, "launch": {}, "options": {"model": "m"}, "account": ""})
        asked, ended = [], []
        check = types.SimpleNamespace(may_run=lambda options: asked.append(options) or ["not this mode"])
        b = W.Destination(self.held(), types.SimpleNamespace(check=check))
        with mock.patch.object(b, "bring_up", lambda *a: {"holds": True, "options": {"model": "m"}}), \
                mock.patch.object(b, "end", lambda: ended.append(1)), self.assertRaisesRegex(J.Refused, "not this mode"):
            b.up()
        self.assertEqual((asked, ended), ([{"model": "m"}], [1]))

    def test_a_machine_that_is_away_is_told_that_the_move_is_off_for_as_long_as_it_takes(self):
        self.new(owed={"peer": True}, peer={"machine": "b", "ref": "r", "ssh": "b"})
        j = self.held()
        j.undo("no", "failure")
        j.to("undone")
        j.save("park", at={"undone": time.time() - 30 * 86400})
        a = W.Source(j, types.SimpleNamespace())
        with mock.patch.dict(W.TIMES, {"again": 0.01, "again_max": 0.02}):
            with mock.patch.object(a, "far", side_effect=L.NoRoute("away")), mock.patch.object(W.traceback, "print_exc"):
                a.run()
            self.assertEqual(J.read(OP)["owed"], {"peer": True})
            self.assertAlmostEqual(J.read(OP)["wait_until"] - time.time(), 86400, delta=60)
            with mock.patch.object(a, "far", lambda verb: {"state": "dropped"}):
                a.run()
        self.assertFalse(J.owes(J.read(OP)))

    def test_only_the_daemon_s_own_start_carries_a_move(self):
        self.new()
        p = subprocess.run([sys.executable, "-B", W.__file__, OP], capture_output=True, text=True)
        self.assertEqual(p.returncode, 1)
        self.assertIn("sminos daemon run", p.stderr)
        self.assertIsNone(J.read(OP)["begun"])

    def test_a_start_that_fails_keeps_no_lock(self):
        self.new()
        real = os.open

        def full(p, *a, **k):
            if str(p).endswith("worker.log"):
                raise OSError(28, "No space left on device")
            return real(p, *a, **k)
        said = []
        with mock.patch.object(os, "open", full):
            self.assertEqual(W.duty(said.append), [])
        self.assertIn("No space left", said[0])
        self.assertIsNotNone(self.held(), "the next look has the lock")

    def test_a_decision_is_said_once(self):
        self.new(side=J.DESTINATION)
        self.assertTrue(J.say_word(OP, "committed"))
        self.assertFalse(J.say_word(OP, "committed"))
        with self.assertRaises(J.Refused):
            J.say_word(OP, "undone")
        self.assertEqual(J.decision(OP), "committed")
        with self.assertRaises(J.Refused):
            J.say_word("f" * 16, "undone")

    def test_due(self):
        rec = self.new()
        self.assertTrue(J.due(rec))
        j = self.held()
        j.park(100, J.words(OP))
        self.assertFalse(J.due(J.read(OP)))
        self.assertTrue(J.due(J.read(OP), time.time() + 101))
        J.say_word(OP, "cancel")
        self.assertTrue(J.due(J.read(OP)), "a word it has not seen")
        j.park(100, J.words(OP))
        self.assertFalse(J.due(J.read(OP)))
        j.save("opening", owed={"peer": True}, wait_until=None)
        j.undo("no", "failure")
        j.to("undone")
        self.assertTrue(J.due(J.read(OP)), "B has not heard")
        j.did("peer", ("peer",))
        self.assertFalse(J.due(J.read(OP)))

    def test_a_session_is_in_a_move_as_long_as_that_cannot_be_ruled_out(self):
        self.new(op=OP[::-1])
        p = J.path(OP[::-1])
        J.put(p, {**J.get(p), "v": 1})   # begun by the sminos before this one
        with self.assertRaisesRegex(J.Refused, "in another move here"):
            self.new()
        with open(p, "w") as f:
            f.write("{")
        with self.assertRaisesRegex(J.Refused, "cannot be read"):
            self.new()
        self.assertIsNone(J.read(OP))

    def test_what_cannot_be_read_is_no_absence(self):
        self.new()
        with open(J.path(OP), "w") as f:
            f.write('{"v": 1')
        with self.assertRaises(J.Refused):
            J.read(OP)
        J.put(J.path(OP), {"v": 99, "op": OP})
        with self.assertRaises(J.Refused):
            J.read(OP)
        for bad in ("", "../x", OP + "\n", OP.upper()):
            with self.assertRaises(J.Refused):
                J.path(bad)


class Link(Home):
    """Two homes; the far script of each is the one the daemon writes."""

    def setUp(self):
        super().setUp()
        self.far = os.path.join(self.home, "b")
        ssh = os.path.join(self.home, "ssh")
        with open(ssh, "w") as f:
            f.write('#!/bin/sh\necho "Welcome to $1"\n[ "$1" = gone ] && exit 255\n'
                    'SMINOS_HOME="%s/$1" exec /bin/sh -c "$2"\n' % self.home)
        os.chmod(ssh, 0o700)
        p = mock.patch.dict(os.environ, {"SMINOS_MOVE_SSH": ssh, "SMINOS_MOVE_PARTS": os.path.join(HERE, "move_parts_standin.py")})
        p.start()
        self.addCleanup(p.stop)
        with mock.patch.dict(os.environ, {"SMINOS_HOME": self.far}):
            J.write_far()
        os.makedirs(os.path.join(self.home, "old"))

    def test_the_answers_are_told_apart(self):
        self.assertEqual(L.Link("b").call("hello")["ref"], "ref-b")
        with self.assertRaises(L.NoRoute):
            L.Link("gone").call("hello", tries=1)
        with self.assertRaises(L.NoFar):
            L.Link("old").call("hello", tries=1)
        with self.assertRaisesRegex(J.Refused, "knows no move verb"):
            L.Link("b").call("nonsense")
        for host in ("-oProxyCommand=x", "a b", ""):
            with self.assertRaises(J.Refused):
                L.Link(host)

    def test_a_name_counts_by_who_answers(self):
        with self.assertRaisesRegex(L.NoRoute, "another machine"):
            L.reach("ref-other", ["b"])
        link, hello = L.reach("ref-b", ["", "gone", "b"])
        self.assertEqual((link.host, link.machine, L.known("ref-b")), ("b", "b", "b"))
        self.assertEqual(L.reach("ref-b", ["gone"])[0].host, "b", "the one that worked last")
        with self.assertRaises(L.NoFar):
            L.reach("ref-old", ["old"])
        with self.assertRaisesRegex(L.NoRoute, "gone: .*; old was not tried any more"):
            L.reach("ref-c", ["gone", "old"], within=0)

    def test_a_kept_connection_is_given_up(self):
        with mock.patch.dict(os.environ, {"SMINOS_MOVE_SSH": ""}), mock.patch.object(L.subprocess, "run") as ran:
            with mock.patch.object(J, "folder", lambda: "/s/" + "x" * 90):   # no room for a socket's name
                self.assertIn("ControlPath=/tmp/sminos-move-%d/cm-%%C" % os.getuid(), L.Link("b").argv("x"))
                with mock.patch.object(L.os, "getuid", lambda: 0):           # nor a folder of its own: no connection is kept
                    L.Link("b").afresh()
                os.rmdir("/tmp/sminos-move-0")
            ran.assert_not_called()
            with mock.patch.object(J, "folder", lambda: "/s"):
                L.Link("b").afresh()
            argv = ran.call_args[0][0]
            self.assertIn("ControlPath=/s/cm-%C", argv)
            self.assertEqual(argv[-4:], ["-O", "stop", "--", "b"])

    def test_both_ends_must_speak_one_version(self):
        with self.assertRaisesRegex(J.Refused, "different versions"):
            L.Link("b").call("open", {"v": 0, "op": OP, "session": S, "peer": {}})

    def test_a_folder_arrives_whole_or_not_at_all(self):
        L.Link("b").call("open", {"v": J.MOVE_V, "op": OP, "session": S, "peer": {"machine": "a", "ref": "ref-a"}})
        d = os.path.join(self.home, "it")
        os.makedirs(os.path.join(d, "deep"))
        with open(os.path.join(d, "deep", "one"), "w") as f:
            f.write("1")
        there = os.path.join(self.far, "moves", OP, "home")
        L.Link("b").send(OP, "home", d)
        self.assertEqual(os.listdir(os.path.join(there, "deep")), ["one"])
        os.rename(os.path.join(d, "deep", "one"), os.path.join(d, "two"))
        L.Link("b").send(OP, "home", d)
        self.assertEqual(sorted(os.listdir(there)), ["deep", "two"])
        with self.assertRaisesRegex(J.Refused, "cut short"):
            with open(os.path.join(d, "two"), "rb") as f:
                L.Link("b")._run("put", [OP, "home", "999", "0" * 64], f, 20)
        self.assertEqual(sorted(os.listdir(there)), ["deep", "two"])
        self.assertEqual([n for n in os.listdir(os.path.dirname(there)) if n.startswith(".in-")], [])

    def test_the_script_is_written_again_only_when_it_would_change(self):
        with mock.patch.dict(os.environ, {"SMINOS_HOME": self.far}):
            before = os.stat(J.write_far()).st_ino
            self.assertEqual(os.stat(J.write_far()).st_ino, before)
            with mock.patch.dict(os.environ, {"PATH": "/it's/here:" + os.environ["PATH"]}):
                p = J.write_far()
            self.assertNotEqual(os.stat(p).st_ino, before)
        self.assertEqual(json.loads(subprocess.run([p, "hello"], input=b"", stdout=subprocess.PIPE).stdout
                                    .decode()[len(L.MARK):])["machine"], "b")


if __name__ == "__main__":
    unittest.main()
