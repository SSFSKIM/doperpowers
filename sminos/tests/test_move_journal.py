#!/usr/bin/env python3
"""The journal of a session's move (sminos_move_journal: D1's tables, the two decisions, the words, what is due) and
the way between the two ends (sminos_move_link, sminos_move_far) with a shell in ssh's place.
Run: python3 -B sminos/tests/test_move_journal.py"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "sminos", "scripts"))
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402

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
        j.park(100)
        self.assertFalse(J.due(J.read(OP)))
        self.assertTrue(J.due(J.read(OP), time.time() + 101))
        J.say_word(OP, "cancel")
        self.assertTrue(J.due(J.read(OP)), "a word it has not seen")
        j.park(100)
        self.assertFalse(J.due(J.read(OP)))
        j.save("opening", owed={"peer": True}, wait_until=None)
        j.undo("no", "failure")
        j.to("undone")
        self.assertTrue(J.due(J.read(OP)), "B has not heard")
        j.did("peer", ("peer",))
        self.assertFalse(J.due(J.read(OP)))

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
