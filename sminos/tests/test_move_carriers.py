#!/usr/bin/env python3
"""What other programs keep for a session, taken along by its move (sminos_move_carriers): two sminos homes, a stand-in for
ssh that runs the other home's far script, and carriers that are small shell scripts. The model of the whole move
(test_move_worker.py) has one too: the mover killed at each point around it, the link cut, a move undone after an import.
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import os
import shutil
import signal
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "sminos", "scripts"))
import sminos_move_carriers as K  # noqa: E402
import sminos_move_check as check  # noqa: E402
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402

OP, S = "0123456789abcdef", "11111111-2222-4333-8444-555555555555"
SECRET = b"what nobody else may read \x00\xff\n" * 20000   # more than a pipe holds
# Keeps each session's state in $KEPT/<machine>; `say` in there, if any, is what it does instead of an answer, by verb.
CARRIER = """#!/bin/sh
d="$KEPT/${SMINOS_HOME##*/}"
echo "$1 $2" >> "$d/asked"
[ ! -e "$d/$1" ] || . "$d/$1"
case $1 in
  export) [ ! -e "$d/$2.state" ] || cat "$d/$2.state" ;;
  import) cat > "$d/$2.state" ;;
esac
"""


class Two(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="mvk.", dir="/tmp"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        ssh = os.path.join(self.root, "ssh")
        with open(ssh, "w") as f:
            f.write("#!/bin/sh\nSMINOS_HOME='%s'/$1 exec /bin/sh -c \"$2\"\n" % self.root)
        os.chmod(ssh, 0o700)
        p = mock.patch.dict(os.environ, {"SMINOS_MOVE_SSH": ssh, "KEPT": os.path.join(self.root, "kept"), "SMINOS_HOME": self.home("a"), "SMINOS_MOVE_NO_SYNC": "1"})
        p.start()
        self.addCleanup(p.stop)
        for m, side, other in (("b", J.DESTINATION, "a"), ("a", J.SOURCE, "b")):
            os.makedirs(os.path.join(os.environ["KEPT"], m))
            with mock.patch.dict(os.environ, {"SMINOS_HOME": self.home(m)}):
                J.write_far()
                J.create(OP, side, session=S, peer={"machine": other, "ref": "ref-" + other, "ssh": other})
            self.carrier(m)
        with open(self.kept("a", S + ".state"), "wb") as f:
            f.write(SECRET)
        self.addCleanup(self.private)

    def home(self, m):
        return os.path.join(self.root, m)

    def kept(self, m, name):
        return os.path.join(os.environ["KEPT"], m, name)

    def carrier(self, m, name="keeper", mode=0o700, text=CARRIER):
        d = os.path.join(self.home(m), "moves", "carriers")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as f:
            f.write(text)
        os.chmod(f.name, mode)

    def says(self, m, verb, what):
        with open(self.kept(m, verb), "w") as f:
            f.write(what + "\n")

    def asked(self, m):
        with open(self.kept(m, "asked")) as f:
            return f.read().split("\n")[:-1]

    def there(self):
        p = self.kept("b", S + ".state")
        if os.path.exists(p):
            with open(p, "rb") as f:
                return f.read()

    def carry(self, seconds=20, cancelled=lambda: False):
        return K.carry(S, OP, lambda name, data, left: L.Link("b").carry(OP, name, data, left), seconds, cancelled)

    def private(self):
        """Nothing of what was carried lies in either sminos home."""
        for m in "ab":
            for base, _, files in os.walk(self.home(m)):
                for n in files:
                    with open(os.path.join(base, n), "rb") as f:
                        self.assertNotIn(b"what nobody else", f.read(), os.path.join(base, n))

    def test_carried_and_again(self):
        for _ in range(2):   # as after a lost connection, or on a second move
            self.assertEqual(self.carry(), [])
            self.assertEqual(self.there(), SECRET)
        with open(self.kept("a", S + ".state"), "rb") as f:
            self.assertEqual(f.read(), SECRET, "nothing is taken away")

    def test_nothing_to_carry(self):
        os.unlink(self.kept("a", S + ".state"))
        self.assertEqual(self.carry(), [])
        self.assertFalse(os.path.exists(self.kept("b", "asked")), "nothing is imported")
        shutil.rmtree(os.path.join(self.home("a"), "moves", "carriers"))
        self.assertEqual((self.carry(), K.kept(S)), ([], {}))

    def test_busy_and_then_ready(self):
        for m, verb in (("a", "export"), ("b", "import")):
            self.says(m, verb, 'n="$d/busy"; [ -e "$n" ] || { : > "$n"; exit 75; }')
        with mock.patch.object(K, "AGAIN", 0.05):
            self.assertEqual(self.carry(), [])
        self.assertEqual(self.there(), SECRET)
        self.assertEqual((len(self.asked("a")), len(self.asked("b"))), (2, 2))

    def test_what_undoes_the_move(self):
        for m, verb, where in (("a", "export", "read"), ("b", "import", "put in place at the other machine")):
            for what, seconds, why in (("echo half; echo one >&2; echo 'its store is  locked.' >&2; exit 3", 20, "its store is locked"),
                                       ("exit 4", 20, "it ended with code 4"), ("kill -9 $$", 20, "it ended with signal 9"),
                                       ("exit 75", 1.5, "it stayed busy"), ("sleep 60", 1.5, "it did not end in its time"),
                                       ("sleep 60 & wait", 1.5, "it did not end in its time")):
                with self.subTest(m=m, what=what):
                    self.says(m, verb, what)
                    began = time.monotonic()
                    with self.assertRaises(J.Refused) as got:
                        self.carry(seconds)
                    self.assertEqual(str(got.exception), "what keeper keeps for the session could not be %s: %s" % (where, why))
                    self.assertLess(time.monotonic() - began, 15)
                    self.assertIsNone(self.there())
            os.unlink(self.kept(m, verb))
        self.carrier("a", text="#!/no/such/shell\n")
        with self.assertRaisesRegex(J.Refused, "could not be read: it could not be run"):
            self.carry()

    def test_the_time_is_one_for_both_ends(self):
        self.says("a", "export", "sleep 1")
        self.says("b", "import", "sleep 1.5")
        with self.assertRaisesRegex(J.Refused, "put in place at the other machine: it did not end in its time"):
            self.carry(2)

    def test_what_stays_and_stops_nothing(self):
        for m, verb in (("a", "export"), ("b", "import")):
            self.says(m, verb, "exit 69")
            self.assertRegex(self.carry()[0], "its program is not there$")
            os.unlink(self.kept(m, verb))
        self.carrier("b", mode=0o600)
        self.assertEqual(self.carry(), ["what keeper keeps for the session stayed here: keeper is not set up there"])
        self.assertIsNone(self.there())
        self.carrier("a", "second")   # one that stays keeps no other from coming
        self.carrier("b", "second")
        self.assertEqual((len(self.carry()), self.there()), (1, SECRET))

    def test_called_off(self):
        self.says("a", "export", "sleep 60")
        off = threading.Event()
        threading.Timer(0.3, off.set).start()
        began = time.monotonic()
        with self.assertRaisesRegex(J.Refused, "called off"):
            self.carry(60, off.is_set)
        self.assertLess(time.monotonic() - began, 10)

    def test_one_that_reads_late(self):
        self.says("b", "import", "sleep 0.8")
        self.assertEqual((self.carry(), self.there()), ([], SECRET))

    def test_an_import_counts_for_as_long_as_it_runs(self):
        """The far verb that started it is gone, and with it the connection."""
        with open(self.kept("a", S + ".state"), "wb") as f:
            f.write(SECRET[:500])   # all of it is in the pipe by then
        self.says("b", "import", 'echo $PPID > "$d/far.new"; mv "$d/far.new" "$d/far"; sleep 1.5')
        lost = threading.Thread(target=lambda: self.assertRaises(Exception, self.carry))
        lost.start()
        while not os.path.exists(self.kept("b", "far")):
            time.sleep(0.02)
        with open(self.kept("b", "far")) as f:
            os.kill(int(f.read()), signal.SIGKILL)
        lost.join()
        self.assertIsNone(self.there())
        with mock.patch.dict(os.environ, {"SMINOS_HOME": self.home("b")}):
            with self.assertRaisesRegex(J.Refused, "still under way"), K.at_it(OP, 0.1):
                pass
            with K.at_it(OP, 10):
                self.assertEqual(self.there(), SECRET[:500])

    def test_an_undone_move_ends_an_import(self):
        self.says("b", "import", ': > "$d/begun"; sleep 60')
        got = []

        def go():
            try:
                self.carry(60)
            except J.Refused as e:
                got.append(str(e))
        t = threading.Thread(target=go)
        t.start()
        while not os.path.exists(self.kept("b", "begun")):
            time.sleep(0.02)
        L.Link("b").call("undone", {"op": OP})
        t.join(15)
        self.assertEqual((got, self.there()), (["it was called off"], None))

    def test_none_begins_once_the_session_may_start_there(self):
        b = L.Link("b")
        self.says("b", "import", ': > "$d/begun"; sleep 1')
        first = threading.Thread(target=self.carry)
        first.start()
        while not os.path.exists(self.kept("b", "begun")):
            time.sleep(0.02)
        b.call("place", {"op": OP, "plan": {}, "launch": {}, "options": {}})
        self.assertEqual(self.there(), SECRET, "it waited for the one under way")
        first.join()
        with self.assertRaisesRegex(J.Refused, "takes nothing more here"):
            self.carry()
        for op, says in ((OP[::-1], "no move"), (OP, "cut short")):
            with self.assertRaisesRegex(J.Refused, says):
                b._run("carry", [op, "keeper", "5"], b"9\nshort" if op == OP else b"1\nx", 20)
        self.assertFalse(os.path.exists(os.path.join(self.home("b"), "moves", OP[::-1])))

    def test_told_by_the_check(self):
        """What stays behind, by name; nothing where nothing is kept."""
        absent, fails, none = "exit 69", "echo locked >&2; exit 1", 'rm -f "$d"/*.state'
        kept, gone, bad, nothing = ({"keeper": {"state": x, "why": "locked" if x == "failed" else ""}} for x in ("kept", "absent", "failed", "nothing"))
        for says, state in ((":", kept), ("exit 75", kept), (absent, gone), (fails, bad), (none, nothing)):
            self.says("a", "export", says)
            self.assertEqual(K.kept(S), state)
        for here, there, warns in (
                (kept, nothing, []), (kept, kept, []), (nothing, {}, []), (nothing, gone, []), ({}, {}, []),
                (kept, {}, ["What keeper keeps for the session stays on a: it is not set up as a carrier on b."]),
                (kept, gone, ["What keeper keeps for the session stays on a: its program is not there on b."]),
                (gone, nothing, ["What keeper keeps for the session on a, if anything, stays there: its program is not there to ask."]),
                ({}, nothing, ["What keeper keeps for the session on a, if anything, stays there: it is not set up as a carrier on a."]),
                (bad, nothing, ["What keeper keeps for the session is to come along, and it failed on a just now: locked. A move is undone where it still does."])):
            f = check.Findings()
            check.judge_carriers(f, "b", "a", here, {"carriers": there})
            self.assertEqual(([w["text"] for w in f.warnings], f.refusals), (warns, []))
        for far, says in (({}, "The sminos on b is older than this one"), ({"unread": {"carriers": "no access"}}, "could not be told: no access.")):
            f = check.Findings()
            check.judge_carriers(f, "b", "a", {**kept, "other": {"state": "nothing", "why": ""}}, far)
            self.assertEqual((len(f.refusals), says in f.refusals[0]["text"]), (1, True))
            f = check.Findings()
            check.judge_carriers(f, "b", "a", {}, far)
            self.assertEqual((f.refusals, f.warnings), ([], []))

    def test_the_other_machine_is_asked(self):
        self.assertEqual(check.there({"only": [], "carriers": S})["carriers"], {"keeper": {"state": "kept", "why": ""}})


if __name__ == "__main__":
    unittest.main()
