#!/usr/bin/env python3
"""Which process one is (sminos_move_process): its name while it runs, stands frozen, has ended and is not collected, and is gone; what cannot
be looked at, which is no answer; what an engine's record means and what it only may mean; Linux's side from a stand-in of its /proc.

Run: python3 -B sminos/tests/test_move_process.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "skills", "sminos", "scripts"), HERE]
import sminos_move_process as P  # noqa: E402
import wake_engine  # noqa: E402

BOOT = "0f0e0d0c-0b0a-4908-8706-050403020100"


def once(what, wait=0):
    return what()


class Real(unittest.TestCase):
    """A process of this machine's, macOS or Linux."""

    def setUp(self):
        self.p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(lambda: (self.p.kill(), self.p.wait()))
        self.name = P.name(self.p.pid)

    def until(self, is_so):
        end = time.monotonic() + 5
        while not is_so() and time.monotonic() < end:
            time.sleep(0.01)
        self.assertTrue(is_so())

    def test_a_life(self):
        self.assertTrue(self.name["start"])
        self.assertTrue(P.runs(self.name))
        self.assertTrue(P.send(self.name, signal.SIGSTOP))
        self.until(lambda: P.state(self.name) == "T")
        self.assertEqual(P.name(self.p.pid), self.name, "frozen, it is the same one")
        self.assertTrue(P.send(self.name, signal.SIGCONT))
        self.until(lambda: P.state(self.name) != "T")
        self.assertTrue(P.send(self.name, signal.SIGKILL))
        self.until(lambda: not P.runs(self.name))   # ended, and not collected yet
        self.assertEqual((P.state(self.name), P.name(self.p.pid), P.send(self.name, signal.SIGKILL)), ("", None, False))
        self.p.wait()
        self.assertEqual((P.state(self.name), P.name(self.p.pid)), ("", None))

    @unittest.skipIf(P.is_linux(), "a Mac's names")
    def test_a_name_that_an_earlier_release_wrote(self):
        """1.151.0 to 1.152.0: as ps prints it, in the zone in force. Journals, notes and orders of stand-ins hold such names."""
        old = {"pid": self.p.pid, "start": wake_engine.ps_start(self.p.pid)}
        self.assertNotEqual(old, self.name)
        self.assertTrue(P.runs(old))
        self.assertTrue(P.runs({**old, "start": time.asctime(time.localtime(P._seen(self.p.pid)[2]))}))   # a day of one digit has two spaces there
        self.assertFalse(P.runs({**old, "start": "Mon Jan 1 00:00:00 2001"}))
        self.assertTrue(P.send(old, signal.SIGKILL))
        self.p.wait()
        self.assertEqual((P.state(old), P.send(old, signal.SIGKILL)), ("", False))

    def test_a_name_is_the_same_in_every_zone(self):
        """A stand-in follows a command for days, and a laptop travels; and what reads the name by ssh may have a zone of its own."""
        for zone in ("Pacific/Kiritimati", "America/Los_Angeles", "UTC"):
            with self.subTest(zone):
                said = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import sminos_move_process as P\n"
                                       "print(P.runs({'pid': int(sys.argv[2]), 'start': sys.argv[3]}))", os.path.dirname(P.__file__), str(self.p.pid), self.name["start"]],
                                      env={**os.environ, "TZ": zone}, capture_output=True, text=True, check=True).stdout
                self.assertEqual(said, "True\n")

    def test_another_ones_pid_gets_no_signal(self):
        with mock.patch.object(os, "kill", side_effect=AssertionError("a signal")):
            self.assertFalse(P.send({**self.name, "start": "another"}, signal.SIGKILL))
            with self.assertRaises(P.Unknown):   # as a release before noted what it could not look at
                P.send({**self.name, "start": ""}, signal.SIGKILL, 0)

    def test_what_cannot_be_looked_at_is_asked_again_and_is_no_answer(self):
        left, real = [1, 1, 1], P._seen

        def seen(pid):
            if left:
                left.pop()
                raise P.Unknown("no")
            return real(pid)
        with mock.patch.object(P, "_seen", seen):
            self.assertTrue(P.runs(self.name))
            for ask in (P.name, lambda pid, wait: P.runs(self.name, wait), lambda pid, wait: P.send(self.name, 0, wait)):
                left[:] = [1] * 99
                with self.assertRaises(P.Refused):
                    ask(self.p.pid, 0.05)

    def test_the_engine_s_record(self):
        rec = {"pid": self.p.pid, "procStart": wake_engine.began(self.p.pid), "startedAt": time.time() * 1000}
        self.assertEqual(P.of_record(rec), self.name)
        self.assertIsNone(P.of_record({**rec, "procStart": "7" if P.is_linux() else "Mon Jan  1 00:00:00 2001"}), "a pid used again")
        with self.assertRaises(P.Unknown):
            P.of_record({**rec, "procStart": None})
        self.p.kill()
        self.p.wait()
        self.assertIsNone(P.of_record(rec))


class Words(unittest.TestCase):
    """What a record says, read nine hours from UTC."""

    def setUp(self):
        old = os.environ.get("TZ")
        os.environ["TZ"] = "KST-9"
        time.tzset()

        def back():
            os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
            time.tzset()
        self.addCleanup(back)

    def test_on_macos_the_reading_in_utc_alone_is_a_yes(self):
        at = 1_790_000_000
        said = " ".join(time.asctime(time.gmtime(at)).split())
        with mock.patch.object(P, "is_linux", lambda: False):
            for now, answer in ((at, True), (at + 1, True), (at + 60, None), (at - 9 * 3600, P.Unknown)):
                with self.subTest(now - at), mock.patch.object(P, "_seen", lambda pid: ("x", "S", now)):
                    if answer is P.Unknown:   # the same words in the local zone, by a process that began at another time
                        with self.assertRaises(P.Unknown):
                            P.of_record({"pid": 5, "procStart": said})
                    else:
                        self.assertEqual(P.of_record({"pid": 5, "procStart": said}), {"pid": 5, "start": "x"} if answer else None)

    def test_two_words_of_the_engine_s_for_one_process(self):
        now = {"pid": 5, "start": "local", "said": "utc"}
        self.assertTrue(P.same(now, now))
        self.assertTrue(P.same(now, {"pid": 5, "start": "utc"}), "as 1.152.0 noted it")
        for was in ({"pid": 5, "start": "local"}, {"pid": 6, "start": "utc"}, {"pid": 5, "start": "utc", "said": "utc"}, {"pid": 5, "start": ""}, None):
            self.assertFalse(P.same(now, was), was)
        self.assertFalse(P.same(None, now))


class Linux(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.write("sys/kernel/random/boot_id", BOOT + "\n")
        self.write("stat", "cpu 1 2 3\nbtime 5000\n")
        self.process()
        for at, name, value in ((P.sys, "platform", "linux"), (P, "PROC", self.dir), (P, "asked", once)):
            p = mock.patch.object(at, name, value)
            p.start()
            self.addCleanup(p.stop)

    def write(self, rel, text):
        path = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def process(self, ticks=500, state="S"):
        self.write("7/stat", "7 (a (name) x) %s 1 %s %d 0 0\n" % (state, " ".join("0" * 17), ticks))

    def test_a_clock_that_was_set_makes_no_process_another(self):
        was = P.name(7)
        self.assertEqual(was, {"pid": 7, "start": BOOT.replace("-", "") + "-500"})
        self.write("stat", "btime 9000\n")
        self.assertTrue(P.runs(was))
        self.process(ticks=501)
        self.assertFalse(P.runs(was))
        self.process(state="Z")
        self.assertIsNone(P.name(7))
        self.assertIsNone(P.name(8))

    def test_what_is_there_and_does_not_read_is_not_gone(self):
        was = P.name(7)
        self.write("sys/kernel/random/boot_id", "")
        self.assertRaises(P.Unknown, P.runs, was)
        self.write("sys/kernel/random/boot_id", BOOT)
        for text in ("", "7 (x) S 1"):
            self.write("7/stat", text)
            self.assertRaises(P.Unknown, P.runs, was)
        os.unlink(os.path.join(self.dir, "7/stat"))
        self.assertRaises(P.Unknown, P.runs, was)

    def test_the_ticks_of_a_record_count_in_its_own_boot(self):
        rec = {"pid": 7, "procStart": "500", "startedAt": 5_006_000}
        self.assertEqual(P.of_record(rec), P.name(7))
        self.assertIsNone(P.of_record({**rec, "procStart": "499"}))
        for at in (4_970_000, None):
            with self.assertRaises(P.Unknown):
                P.of_record({**rec, "startedAt": at})
        self.write("stat", "")
        self.assertRaises(P.Unknown, P.of_record, rec)
        self.write("stat", "btime 5000\n")
        began = time.asctime(time.gmtime(5000 + 500 // os.sysconf("SC_CLK_TCK")))   # as an older engine wrote it
        self.assertEqual(P.of_record({"pid": 7, "procStart": began}), P.name(7))


if __name__ == "__main__":
    unittest.main()
