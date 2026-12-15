#!/usr/bin/env python3
"""The Task Board's per-session status kept by `daemon run` (sminos_task_status), M5 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md (E4, E8, item 10's producer side): each live
session's file holds what `sminos task status --session <id> --json` answers, through the store's changes, a
board's address coming and going (its process ending, its heartbeat going stale), a thread handed off,
sessions starting and ending, a day turning; written only when its answer moved; the mark current while the
producer is, stale while it is stopped, and a new epoch at every image (a restart in place keeps the pid).

The mod's side of item 10 (fall back, return, an incompatible mark) is tests/mods/tasks.test.ts.
Hermetic: a real `daemon run` over a temporary HOME and SMINOS_HOME (test_threads.Machine).
Run: python3 -B sminos/tests/test_task_status.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import SCRIPTS, sminos  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402
import test_tasks  # noqa: E402
from test_loop import DaemonRun  # noqa: E402

import sminos_task_status as TS  # noqa: E402

tasks = test_tasks.tasks


def read(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


class Rig(DaemonRun, test_tasks.Board):
    extra = {"SMINOS_TASKS_MARK_EVERY": "1"}

    def status(self, sid):
        return json.loads(self.ok("status", "--session", sid, "--json"))

    def file(self, sid):
        return read(TS.session_path(sid))

    def mark(self):
        return read(TS.mark_path())

    def agrees(self, sid, seconds=10):
        """The session's file, once it says what `task status` says now (and under the mark's epoch)."""
        def same():
            f, m = self.file(sid), self.mark()
            return f is not None and m is not None and f["epoch"] == m["epoch"] and f["session"] == sid \
                and f["status"] == self.status(sid)
        return wait_for(same, seconds)

    def surface(self, name, pid, beat_age=0.0, url="http://127.0.0.1:9/board", reach="local"):
        d = os.path.join(tasks.tasks_dir(), "surfaces")
        os.makedirs(d, exist_ok=True)
        beat = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - beat_age)) + ".000Z"
        tmp = os.path.join(d, ".%s.tmp" % name)
        with open(tmp, "w") as f:
            json.dump({"v": 1, "name": name, "pid": pid, "url": url, "reach": reach, "heartbeatAt": beat}, f)
        os.replace(tmp, os.path.join(d, name + ".json"))

    def sleeper(self):
        p = subprocess.Popen(["sleep", "300"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        return p


class StatusFiles(Rig):
    def test_a_each_live_session_has_task_statuss_answer_and_the_mark_is_current(self):
        s1, _ = self.live(name="alpha")
        s2, _ = self.live(name="beta")
        self.start_daemon()
        self.assertTrue(self.agrees(s1) and self.agrees(s2), "each file is task status's answer")
        m = self.mark()
        self.assertEqual((m["v"], m["pid"]), (TS.PROTOCOL, self.dproc.pid))
        self.assertLess(time.time() * 1000 - m["pass"], 5000)

        tid = self.assign(s1, title="sign the form")
        self.assertTrue(self.agrees(s1, 5) and self.agrees(s2, 5), "a new task, in both answers (its seq)")
        self.assertEqual([t["id"] for t in self.file(s1)["status"]["mine"]], [tid])

        before = os.stat(TS.session_path(s1)).st_mtime_ns
        passed = self.mark()["pass"]
        time.sleep(3)
        self.assertEqual(os.stat(TS.session_path(s1)).st_mtime_ns, before, "nothing moved: no write")
        self.assertGreater(self.mark()["pass"], passed, "and the mark stamped while current")

    def test_b_the_boards_address_follows_its_process_and_its_heartbeat(self):
        s1, _ = self.live(name="alpha")
        self.start_daemon()
        self.assertTrue(self.agrees(s1))
        board = self.sleeper()
        self.surface("mawsd", board.pid)
        self.assertTrue(wait_for(lambda: (self.file(s1) or {}).get("status", {}).get("board") is not None, 5))
        self.assertTrue(self.agrees(s1))
        board.kill()
        board.wait()
        began = time.monotonic()
        self.assertTrue(wait_for(lambda: self.file(s1)["status"]["board"] is None, 5), "its process ended")
        self.assertLess(time.monotonic() - began, 3.0, "an exit watch, not a pass")
        self.assertTrue(self.agrees(s1))
        other = self.sleeper()
        self.surface("other", other.pid, beat_age=27.0, url="http://127.0.0.1:9/other")
        self.assertTrue(wait_for(lambda: self.file(s1)["status"]["board"] == {"url": "http://127.0.0.1:9/other"}, 5))
        self.assertTrue(wait_for(lambda: self.file(s1)["status"]["board"] is None, 8),
                        "its heartbeat went stale with no write: a deadline")
        self.assertTrue(self.agrees(s1))

    def test_c_a_thread_handed_off_moves_the_count(self):
        s1, _ = self.live(name="alpha")
        s2, _ = self.live(name="beta")
        tid = self.thread(s1)
        self.assign(s1, cls="needed", title="look at this")
        self.assertEqual(self.state()["tasks"]["t1"]["askers"][0].get("thread"), tid, "asked by the thread")
        self.start_daemon()
        self.assertTrue(self.agrees(s1) and self.agrees(s2), (self.file(s1), self.status(s1)))
        self.assertEqual(self.file(s1)["status"]["open"]["count"], 1)
        self.thread(s2, sessions=[s1, s2], tid=tid)   # handed off: the thread's current is beta now
        self.assertTrue(wait_for(lambda: self.file(s2)["status"]["open"]["count"] == 1, 5), self.file(s2))
        self.assertTrue(self.agrees(s1) and self.agrees(s2))
        self.assertEqual(self.file(s1)["status"]["open"]["count"], 0)

    def test_d_sessions_coming_and_going(self):
        s1, _ = self.live(name="alpha")
        self.start_daemon()
        self.assertTrue(self.agrees(s1))
        s2, p2 = self.live(name="beta")
        self.assertTrue(self.agrees(s2, 5), "a session that starts has its file")
        p2.kill()
        p2.wait()
        self.assertTrue(wait_for(lambda: self.file(s2) is None, 10), "one that ends has none")

    def test_e_a_restart_in_place_is_a_new_epoch_and_a_stopped_producer_a_stale_mark(self):
        """The image's epoch is new at a restart in place (same pid, same start); every file is written again
        under it. A producer that stops (SIGSTOP) stamps nothing: its mark ages, which the mods read as stale."""
        scripts = os.path.join(self.home, "scripts")
        shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        s1, _ = self.live(name="alpha")
        import test_loop
        with mock.patch.object(test_loop, "CLI", os.path.join(scripts, "sminos.py")):
            proc = self.start_daemon()
        self.assertTrue(self.agrees(s1))
        epoch = self.mark()["epoch"]
        with open(os.path.join(scripts, "zz_m5_new.py"), "w") as f:
            f.write("# a script added: the code changed\n")
        self.assertTrue(wait_for(lambda: (self.mark() or {}).get("epoch") not in (None, epoch), 30),
                        "a new epoch after the restart in place: %s" % self.daemon_log())
        self.assertEqual(self.mark()["pid"], proc.pid, "the same process")
        self.assertTrue(self.agrees(s1), "the file written again under it")

        proc.send_signal(signal.SIGSTOP)
        try:
            passed = self.mark()["pass"]
            time.sleep(3)
            self.assertEqual(self.mark()["pass"], passed, "a stopped producer stamps nothing")
        finally:
            proc.send_signal(signal.SIGCONT)
        self.assertTrue(wait_for(lambda: self.mark()["pass"] > passed, 5), "and stamps again once it runs")

    def test_f_a_session_over_ssh_has_its_own_address_beside_the_local_one(self):
        """The address depends on the asker's SSH_CONNECTION, which the daemon's own environment is not: the
        file carries both, `status` the local one (task status's answer here) and `remoteBoard` the other."""
        s1, _ = self.live(name="alpha")
        self.start_daemon()
        self.assertTrue(self.agrees(s1))
        local, remote = self.sleeper(), self.sleeper()
        self.surface("mawsd", local.pid, url="http://127.0.0.1:9/local")
        self.surface("tailnet", remote.pid, url="https://board.example/remote", reach="remote")
        self.assertTrue(wait_for(lambda: (self.file(s1) or {}).get("remoteBoard") is not None, 5))
        f = self.file(s1)
        self.assertEqual(f["status"]["board"], {"url": "http://127.0.0.1:9/local"})
        self.assertEqual(f["remoteBoard"], {"url": "https://board.example/remote"})
        self.assertTrue(self.agrees(s1))

        def mods_answer(ssh):
            """What tasks.tsx takes from the file in a session with that SSH_CONNECTION (its fromFiles)."""
            return dict(f["status"], board=f["remoteBoard"]) if ssh else f["status"]
        # Whatever address the client reached this machine by (its tailnet, its LAN): the rule asks only whether
        # the session is over SSH, so one remoteBoard is every such session's answer.
        for ssh in ("", "100.101.102.103 50000 100.64.0.7 22", "192.168.1.20 50001 192.168.1.10 22"):
            told = json.loads(self.ok("status", "--session", s1, "--json", env={"SSH_CONNECTION": ssh}))
            self.assertEqual(mods_answer(ssh), told, "the mod's answer is task status's under SSH_CONNECTION=%r" % ssh)

    def test_g_a_failed_write_stays_owed_whole_and_no_mark_is_stamped_meanwhile(self):
        """A board that came while no file could be written: once they can, every file has it (the address is
        not taken as known until it is written), and the mark stood still meanwhile."""
        s1, _ = self.live(name="alpha")
        self.start_daemon()
        self.assertTrue(self.agrees(s1))
        d = TS.status_dir()
        os.chmod(d, 0o500)
        self.addCleanup(os.chmod, d, 0o700)
        board = self.sleeper()
        self.surface("mawsd", board.pid)
        time.sleep(2.5)
        passed = self.mark()["pass"]
        time.sleep(2.0)
        self.assertEqual(self.mark()["pass"], passed, "no mark while the work is owed")
        self.assertIsNone(self.file(s1)["status"]["board"])
        os.chmod(d, 0o700)
        self.assertTrue(wait_for(lambda: self.file(s1)["status"]["board"] is not None, 20), self.daemon_log())
        self.assertTrue(self.agrees(s1))
        self.assertTrue(wait_for(lambda: self.mark()["pass"] > passed, 5), "and the mark again")


class FakeLoop:
    interval, sweep_every = 1.0, 60.0

    def __init__(self):
        self.deadlines = {}
        self.p = mock.Mock()

    def at(self, when, key):
        self.deadlines[key] = min(when, self.deadlines.get(key, when))


class ProducerSteps(unittest.TestCase):
    """The producer's obligations, its work stubbed: a beat of the mark that falls while work is owed is stamped
    by the run that does it; a failure's retry is held to its pace whatever facts come meanwhile."""

    def setUp(self):
        self.p = TS.Producer(FakeLoop())
        self.runs, self.marks, self.fail = 0, 0, False
        self.p.compute = self.compute
        self.p.stamp = self.stamp
        self.p.passed = 1   # stamped once already
        logged = mock.patch.object(TS.sminos, "daemon_log", lambda *a: None)
        logged.start()
        self.addCleanup(logged.stop)

    def compute(self, *a):
        self.runs += 1
        self.args = a
        if self.fail:
            raise OSError("no space")
        return 1

    def stamp(self):
        self.marks += 1

    def test_a_mark_due_in_a_busy_batch_is_stamped_once_its_work_is_done(self):
        self.p.whole = False
        self.p.board = False
        for i in range(4):
            self.p.presence({"s%d" % i})   # a batch with an engine record's change in it, and the beat
            self.p.due("mark")
            self.p.step()
            self.assertEqual(self.marks, i + 1, "stamped by the step after the work")

    def test_a_failure_is_retried_at_its_pace_not_at_every_batch(self):
        self.fail = True
        self.p.step()
        self.assertEqual(self.runs, 1)
        for i in range(5):
            self.p.presence({"s%d" % i})
            self.p.step()
        self.assertEqual(self.runs, 1, "held until the retry")
        self.p.due("mark")
        self.assertEqual(self.marks, 0, "no mark while owed")
        self.fail = False
        self.p.due("retry")
        self.p.step()
        self.assertEqual(self.runs, 2)
        self.assertTrue(self.args[0] and self.args[1], "the run after a failure is whole, the board read again")
        self.assertEqual(self.marks, 1, "the beat that fell meanwhile, stamped once current")
        self.assertFalse(self.p.owed())


class Units(unittest.TestCase):
    def test_the_next_midnight_is_local(self):
        now = time.mktime((2026, 12, 14, 23, 59, 30, 0, 0, -1))
        self.assertEqual(time.localtime(TS._next_midnight(now))[:6], (2026, 12, 15, 0, 0, 1))
        now = time.mktime((2026, 12, 31, 12, 0, 0, 0, 0, -1))
        self.assertEqual(time.localtime(TS._next_midnight(now))[:3], (2027, 1, 1))

    def test_a_deferral_ends_with_its_day_in_the_answer(self):
        """The answer status_answer gives on each side of a deferral's day: what the midnight deadline moves."""
        t = {"id": "t1", "state": "open", "class": "needed", "title": "x", "born": 2, "outcomes": [], "reopens": [],
             "askers": [{"session": "s"}],
             "deferred": {"seq": 2, "until": "2026-12-15", "at": "2026-12-14T00:00:00.000Z", "text": "",
                          "outcome": "o1"}}
        state = {"seq": 3, "tasks": {"t1": t}}
        with mock.patch.object(tasks, "target_session", lambda st, task, memo=None: "s"), \
                mock.patch.object(tasks, "OUTCOME_KEY", mock.Mock(fullmatch=lambda v: True)):
            before = tasks.status_answer("s", state, {}, "2026-12-14", None)
            after = tasks.status_answer("s", state, {}, "2026-12-15", None)
        self.assertEqual(before["open"]["count"], 0, "deferred on the 14th")
        self.assertEqual(after["open"]["count"], 1, "waiting on the human from the 15th")

    def test_the_tick_and_a_producer_turned_off_withdraw_the_mark(self):
        d = tempfile.mkdtemp(dir="/tmp")
        try:
            os.makedirs(os.path.join(d, "daemon", "tasks-status"))
            with open(TS.mark_path(d), "w") as f:
                f.write("{}")
            TS.withdraw(d)
            self.assertFalse(os.path.exists(TS.mark_path(d)))
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
