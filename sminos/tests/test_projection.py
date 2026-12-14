#!/usr/bin/env python3
"""The projection's first layers (sminos_projection), M1 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, on macOS and
Linux alike:

- item 5's recovery cases on the waiter: a dropped poke, an older copy's
  append to a cold writer, an injected overflow (a write made during the
  repair kept), a dead watch, each found within one coverage pass;
- the session layer's presence facts against today's reader
  (sminos_plane.Records.scan): a start, a status change, a death by kill,
  a reused pid, a same-pid /clear, two holders of one session, a torn
  record, a spare, a registered config dir, a clean exit; the shadow that
  compares them in `daemon run`;
- item 11 on a real `daemon run`: `daemon status` shows the waiter's
  coverage, an injected overflow degraded and back to full, and the
  descriptor limit raised from launchd's 256.
Hermetic: every test has its own HOME and SMINOS_HOME under /tmp.
Run: python3 -B sminos/tests/test_projection.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
CLI = str(SCRIPTS / "sminos.py")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smj.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "DAEMON_HOST",
            "MAWS_LANE", "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR",
            "SMINOS_WAITER_INJECT", "SMINOS_WAITER_TRACE", "SMINOS_SWEEP_EVERY", "SMINOS_SHADOW_EVERY"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0")
sys.path.insert(0, str(SCRIPTS))

import sminos  # noqa: E402
import sminos_plane as plane  # noqa: E402
import sminos_poke as poke  # noqa: E402
import sminos_projection as P  # noqa: E402
import sminos_waiter as W  # noqa: E402

SWEEP = 1.5   # the coverage pass in these tests: "within one pass" is within this, plus the pass itself
SID = "11111111-1111-4111-8111-111111111111"
SID2 = "22222222-2222-4222-8222-222222222222"


def wait_for(test, timeout=5.0, every=0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = test()
        if got:
            return got
        time.sleep(every)
    return test()


def P_read(path):
    with open(path) as f:
        return json.load(f)


def orphan():
    out = subprocess.run(["/bin/sh", "-c", "sleep 60 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True)
    return int(out.stdout)


def kill(pid):
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


class Home(unittest.TestCase):
    """A fresh HOME and SMINOS_HOME, a project with two writers, and a
    projection over them (`self.p`), its facts traced (`self.facts()`)."""
    sweep = SWEEP

    def setUp(self):
        d = tempfile.mkdtemp(dir=BASE)
        self.home, self.sh = os.path.join(d, "h"), os.path.join(d, "s")
        os.environ.update(HOME=self.home, SMINOS_HOME=self.sh)
        self.sessions = os.path.join(self.home, ".claude", "sessions")
        os.makedirs(self.sessions)
        self.log = os.path.join(self.sh, "projects", "p1", "log")
        os.makedirs(self.log)
        os.makedirs(os.path.join(self.sh, "daemon"))
        self.cold = os.path.join(self.log, "old.s1.jsonl")
        self.other = os.path.join(self.log, "old.s2.jsonl")
        for w in (self.cold, self.other):
            with open(w, "w") as f:
                f.write('{"seq": 1}\n')
            old = time.time() - 3600   # cold: no write within the hot window
            os.utime(w, (old, old))
        self.trace = os.path.join(d, "trace.jsonl")
        self.pids = []
        self.p = None

    def tearDown(self):
        if self.p is not None:
            self.p.stop()
        for pid in self.pids:
            kill(pid)

    def start(self, **kw):
        self.p = P.Projection(home=self.sh, sweep_every=self.sweep, inject=True, trace=self.trace, **kw)
        self.p.start()
        self.assertTrue(self.p.ready.wait(10), "the waiter came up")
        self.assertIsNone(self.p.failed)
        return self.p

    def facts(self, path=None, since=0.0):
        try:
            with open(self.trace) as f:
                rows = [json.loads(line) for line in f if line.strip()]
        except FileNotFoundError:
            return []
        return [r for r in rows if (path is None or r["path"] == path) and r["at"] >= since]

    def found(self, path, since, timeout):
        return wait_for(lambda: self.facts(path, since), timeout)

    def append(self, path, text="x"):
        with open(path, "a") as f:
            f.write('{"seq": 2, "text": "%s"}\n' % text)

    def inject(self, what, seconds=None):
        P.send_inject(what, seconds, root=self.sh)


# ------------------------------------------------------------------ item 5


class RecoveryTest(Home):
    def test_a_the_baseline_reads_what_is_there(self):
        self.start()
        self.assertEqual({r["source"] for r in self.facts(self.cold)}, {"baseline"})
        self.assertEqual(self.p.report()["coverage"], "full", self.p.report()["why"])

    def test_b_a_poke_announces_an_append_to_a_cold_writer_at_once(self):
        self.start()
        t = time.time()
        self.append(self.cold)
        poke.wrote(self.cold, root=self.sh)
        got = self.found(self.cold, t, 1.0)
        self.assertTrue(got, "announced within a second, long before a pass")
        self.assertIn(got[0]["source"], ("poke", "os"))

    def test_c_a_dropped_poke_is_recovered_within_one_pass(self):
        self.start()
        self.inject("drop-pokes", 30)
        time.sleep(0.1)
        t = time.time()
        self.append(self.cold)
        poke.wrote(self.cold, root=self.sh)
        got = self.found(self.cold, t, self.sweep + 2)
        self.assertTrue(got, "found within one pass")
        self.assertTrue(wait_for(lambda: self.p.pokes["dropped"] >= 1), "the poke was dropped")
        if W.LINUX:
            self.assertEqual(got[0]["source"], "os", "a directory's watch saw the append by name")
        else:
            self.assertEqual(got[0]["source"], "sweep", "a cold writer on macOS: only the pass sees it")
            self.assertGreaterEqual(self.p.coverage.stats["recovered"], 1)

    def test_d_an_older_copys_append_to_a_cold_writer_is_found_within_one_pass(self):
        """No poke at all, as a copy older than M1 writes; on macOS a
        directory's descriptor never reports it and the writer has no watch
        of its own: the pass's known-contents check finds it."""
        self.start()
        t = time.time()
        self.append(self.cold, "older")
        got = self.found(self.cold, t, self.sweep + 2)
        self.assertTrue(got, "found within one pass")
        self.assertEqual(got[0]["source"], "os" if W.LINUX else "sweep")
        if not W.LINUX:
            rec = self.p.report()["lastRecovered"]
            self.assertEqual(rec["path"], self.cold)
            # Once found, it is hot: the next append is a hint.
            t = time.time()
            self.append(self.cold, "again")
            got = self.found(self.cold, t, 1.0)
            self.assertTrue(got)
            self.assertEqual(got[0]["source"], "os")

    def test_e_an_injected_overflow_degrades_coverage_until_its_repair_and_a_write_during_it_is_kept(self):
        self.start()
        status = P.status_path(self.sh)
        self.inject("hold-repair", 1.5)
        time.sleep(0.05)
        self.inject("overflow")
        degraded = wait_for(lambda: P_read(status)["coverage"] == "degraded", 3)
        self.assertTrue(degraded, "the status file says degraded")
        why = P_read(status)["why"]
        self.assertTrue(any("injected overflow" in w for w in why), why)
        # A write while the repair holds: its poke waits in the socket, its OS hint in the kernel.
        time.sleep(0.3)
        t = time.time()
        self.append(self.other, "during")
        poke.wrote(self.other, root=self.sh)
        self.assertTrue(self.found(self.other, t, self.sweep + 3), "the write made during the repair is not lost")
        self.assertTrue(wait_for(lambda: P_read(status)["coverage"] == "full", 5), "back to full")
        self.assertEqual(self.p.coverage.stats["repairs"], 1)

    def test_f_a_burst_of_overflows_is_one_repair_with_a_trailing_one(self):
        self.start()
        for _ in range(50):
            self.p.w.inject_overflow()
        self.assertTrue(wait_for(lambda: self.p.coverage.repair_since is None and self.p.coverage.stats["repairs"]))
        time.sleep(0.2)
        self.assertLessEqual(self.p.coverage.stats["repairs"], 2, "coalesced, never one a signal")
        self.assertEqual(self.p.coverage.stats["overflows"], 50)

    def test_g_a_dead_watch_is_found_by_the_pass_and_armed_again(self):
        """The log directory replaced while the kernel's hints were lost: its
        old watch holds the old directory. The pass finds the path is another
        inode, arms it again and reads what is in it."""
        self.start()
        self.inject("deaf", 0.6)
        time.sleep(0.05)
        os.rename(self.log, self.log + ".old")
        os.mkdir(self.log)
        fresh = os.path.join(self.log, "old.s3.jsonl")
        t = time.time()
        with open(fresh, "w") as f:
            f.write('{"seq": 1}\n')
        got = self.found(fresh, t, self.sweep + 2.5)
        self.assertTrue(got, "found within one pass after the hints came back")
        if got[0]["source"] == "sweep":
            self.assertGreaterEqual(self.p.coverage.stats["deadWatches"], 1)
        self.assertTrue(self.p.w.watching(self.log))
        t = time.time()
        self.append(fresh, "after")
        poke.wrote(fresh, root=self.sh)
        self.assertTrue(self.found(fresh, t, 1.0), "the new directory is watched")
        gone = [r for r in self.facts(self.cold) if r["kind"] == "gone"]
        self.assertTrue(gone, "the old directory's writers are gone from this path")

    def test_h_a_new_project_is_armed_as_it_appears(self):
        self.start()
        log = os.path.join(self.sh, "projects", "p2", "log")
        os.makedirs(log)
        w = os.path.join(log, "m.s.jsonl")
        t = time.time()
        with open(w, "w") as f:
            f.write("{}\n")
        got = self.found(w, t, 1.5)
        self.assertTrue(got, "a writer in a new project, by OS hints alone")

    def test_i_status_tells_pokes_and_watches(self):
        self.start()
        r = self.p.report()
        self.assertTrue(r["pokes"]["listening"])
        self.assertGreater(r["watches"]["dirs"], 3)
        self.assertEqual(r["waiter"], W.KIND)
        self.assertGreaterEqual(r["limits"]["nofile"], 1)

    def test_j_a_descriptor_budget_reached_is_degraded_coverage_still_covered_by_the_pass(self):
        if W.LINUX:
            self.skipTest("inotify watches take no descriptor")
        self.start(fd_budget=2)
        r = self.p.report()
        self.assertEqual(r["coverage"], "degraded")
        self.assertTrue(any("descriptor" in w for w in r["why"]), r["why"])
        t = time.time()
        self.append(self.cold, "budget")
        self.assertTrue(self.found(self.cold, t, self.sweep + 2), "the pass covers what has no watch")


# ------------------------------------------------------------------ sessions


class SessionsTest(Home):
    sweep = 30.0   # every fact here comes from a hint: no pass within a test

    def record(self, pid, sid=SID, name=None, procstart=None, **fields):
        path = os.path.join(self.sessions, "%s.json" % (name or pid))
        rec = {"pid": pid, "sessionId": sid, "cwd": self.home, "kind": "interactive",
               "procStart": procstart if procstart is not None else sminos.read_proc_start(pid),
               "status": "idle", **fields}
        with open(path, "w") as f:   # in place, as the engine writes it
            json.dump(rec, f)
        return path

    def holder(self):
        pid = orphan()
        self.pids.append(pid)
        return pid

    def agree(self, timeout=3.0):
        """The projection's live sessions as today's reader reads them, within `timeout`."""
        def same():
            mine = P.presence_view(self.p.sessions.live())
            return mine if mine == P.presence_view(plane.Records().scan()) else None
        got = wait_for(same, timeout)
        if got is None:
            self.fail("projection %r, today %r" % (P.presence_view(self.p.sessions.live()),
                                                   P.presence_view(plane.Records().scan())))
        return got

    def test_a_a_session_starts_and_changes_status(self):
        self.start()
        pid = self.holder()
        path = self.record(pid)
        self.assertIn(SID, self.agree())
        self.record(pid, status="busy")
        self.assertEqual(self.agree()[SID][1]["status"], "busy")
        self.assertEqual(self.p.sessions.presence(SID), "running")
        self.assertEqual(self.p.sessions.holders(SID)[0][2], "running")
        del path

    def test_b_a_killed_session_leaves_its_record_and_is_absent_by_its_exit(self):
        pid = self.holder()
        self.record(pid)
        self.start()
        self.assertIn(SID, self.agree())
        t = time.monotonic()
        kill(pid)
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 2), "the exit said it")
        self.assertLess(time.monotonic() - t, 2)
        self.assertEqual(self.agree(), {})
        self.assertEqual(self.p.sessions.presence(SID), "absent")
        self.assertEqual(self.p.sessions.holders(SID)[0][2], "exited")
        self.assertEqual(self.p.sessions.stats["exits"], 1)

    def test_c_a_reused_pid_is_not_the_session(self):
        pid = self.holder()
        self.record(pid, procstart="Mon Jan  1 00:00:00 2001")
        self.start()
        self.assertEqual(self.agree(), {})
        self.assertEqual(self.p.sessions.holders(SID)[0][2], "stale")
        self.assertNotIn(pid, self.p.w.pids(), "another process's exit is nothing of ours")

    def test_d_a_same_pid_clear_moves_presence_to_the_new_session(self):
        pid = self.holder()
        self.record(pid, sid=SID)
        self.start()
        self.assertIn(SID, self.agree())
        self.record(pid, sid=SID2)
        self.assertEqual(set(self.agree()), {SID2})
        self.assertEqual(self.p.sessions.presence(SID), "absent")

    def test_e_two_holders_of_one_session_the_newer_record_then_the_other(self):
        old, new = self.holder(), self.holder()
        self.record(old, updatedAt=1000)
        self.record(new, updatedAt=2000)
        self.start()
        self.assertEqual(self.agree()[SID][0], new)
        kill(new)
        self.assertTrue(wait_for(lambda: self.p.sessions.live().get(SID, {}).get("pid") == old, 2))
        self.assertEqual(self.agree()[SID][0], old)

    def test_f_a_torn_record_is_read_again_and_never_taken_as_an_absence(self):
        pid = self.holder()
        path = self.record(pid)
        self.start()
        self.assertIn(SID, self.agree())
        with open(path, "w") as f:
            f.write('{"pid": %d, "sess' % pid)   # half a rewrite
        time.sleep(0.15)
        self.assertEqual(self.p.sessions.presence(SID), "running", "its last good reading stands")
        self.assertIn(SID, self.p.sessions.live())
        self.record(pid, status="busy")
        self.assertEqual(self.agree()[SID][1]["status"], "busy")
        self.assertGreaterEqual(self.p.sessions.stats["torn"], 1)

    def test_g_a_spare_is_no_session_until_claimed(self):
        pid = self.holder()
        self.record(pid, spare=True)
        self.start()
        self.assertEqual(self.agree(), {})
        self.record(pid)
        self.assertIn(SID, self.agree())

    def test_h_a_registered_config_dir_speaks_for_its_sessions_only(self):
        other = os.path.join(self.home, "alt")
        os.makedirs(os.path.join(other, "sessions"))
        self.start()
        a, b = self.holder(), self.holder()
        os.makedirs(os.path.join(self.sh, sminos.CONFIG_DIRS), exist_ok=True)
        with open(os.path.join(self.sh, sminos.CONFIG_DIRS, SID + ".json"), "w") as f:
            json.dump({"configDir": other, "at": sminos.now()}, f)
        time.sleep(0.3)
        for pid, sid in ((a, SID), (b, SID2)):
            with open(os.path.join(other, "sessions", "%d.json" % pid), "w") as f:
                json.dump({"pid": pid, "sessionId": sid, "procStart": sminos.read_proc_start(pid), "status": "idle"}, f)
        got = self.agree()
        self.assertEqual(set(got), {SID}, "a copied dir's other records speak for no one")

    def test_i_a_clean_exit_removes_its_record(self):
        pid = self.holder()
        path = self.record(pid)
        self.start()
        self.assertIn(SID, self.agree())
        os.unlink(path)
        self.assertEqual(self.agree(), {})
        self.assertEqual(self.p.sessions.presence(SID), "absent")

    def test_j_a_subscriber_hears_each_change_of_a_session(self):
        heard = []
        self.start()
        self.p.sessions.subscribe(heard.append)
        pid = self.holder()
        self.record(pid)
        self.assertTrue(wait_for(lambda: SID in heard))
        g = self.p.sessions.generation
        kill(pid)
        self.assertTrue(wait_for(lambda: self.p.sessions.generation > g))

    def test_k_the_shadow_agrees_and_confirms_only_a_lasting_difference(self):
        pid = self.holder()
        self.record(pid)
        self.start()
        self.agree()
        s = P.Shadow(self.p, every=0.01)
        self.assertEqual(s.compare(), {})
        self.assertEqual(s.figures["agreed"], 1)
        real = self.p.sessions.live
        self.p.sessions.live = lambda: {SID: {**real()[SID], "status": "busy"}}
        self.assertEqual(s.compare(), {}, "once is a race")
        self.assertIn(SID, s.compare(), "twice is a mismatch")
        self.assertEqual(s.figures["mismatches"], 1)
        self.assertTrue(wait_for(lambda: P_read(P.status_path(self.sh))["shadow"].get("mismatches") == 1),
                        "the status file says so")


    def test_l_a_zombie_is_absent_here_and_an_expected_difference_to_todays_reader(self):
        child = subprocess.Popen(["sleep", "60"])   # ours, so it stays a zombie until we reap it
        self.addCleanup(lambda: (kill(child.pid), child.wait()))
        self.record(child.pid)
        self.start()
        self.agree()
        os.kill(child.pid, signal.SIGKILL)
        self.assertTrue(wait_for(lambda: W.process_state(child.pid) == "zombie"))
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 2), "the exit hint ends it")
        self.assertIn(SID, plane.Records().scan(), "today's reader: kill(0) still succeeds on a zombie")
        s = P.Shadow(self.p, every=0.01)
        s.compare()
        self.assertEqual(s.compare(), {}, "not a mismatch")
        self.assertEqual((s.figures["expected"], s.figures["mismatches"]), (1, 0))
        self.assertEqual(self.p.sessions.presence(SID), "absent")

    def test_m_an_unreadable_record_past_its_rereads_is_uncertain_never_absent(self):
        pid = self.holder()
        path = self.record(pid)
        self.start()
        self.agree()
        with open(path, "w") as f:
            f.write("{torn")
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 6), "as today's reader, after its re-reads")
        self.assertEqual(self.p.sessions.presence(SID), "uncertain")
        self.assertEqual(self.agree(), {})


# ------------------------------------------------------------------ item 11


class DaemonTest(unittest.TestCase):
    """A real `daemon run` (no endpoint, so no uplink) with the injection
    hook on, started as launchd starts it: a descriptor limit of 256."""

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(dir=BASE)
        cls.env = dict(os.environ, HOME=os.path.join(d, "h"), SMINOS_HOME=os.path.join(d, "s"),
                       SMINOS_WAITER_INJECT="1", SMINOS_SWEEP_EVERY="2", SMINOS_SHADOW_EVERY="0.5")
        os.makedirs(os.path.join(cls.env["HOME"], ".claude", "sessions"))
        os.makedirs(os.path.join(cls.env["SMINOS_HOME"], "projects", "p1", "log"))
        cls.holder = orphan()
        with open(os.path.join(cls.env["HOME"], ".claude", "sessions", "%d.json" % cls.holder), "w") as f:
            json.dump({"pid": cls.holder, "sessionId": SID, "procStart": sminos.read_proc_start(cls.holder),
                       "status": "idle"}, f)

        def low():
            resource.setrlimit(resource.RLIMIT_NOFILE, (256, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
        cls.daemon = subprocess.Popen([sys.executable, "-B", CLI, "daemon", "run", "--interval", "1"], env=cls.env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=low)
        cls.status_file = os.path.join(cls.env["SMINOS_HOME"], "daemon", "waiter.json")

    @classmethod
    def tearDownClass(cls):
        cls.daemon.terminate()
        try:
            cls.daemon.wait(15)
        except subprocess.TimeoutExpired:
            cls.daemon.kill()
        kill(cls.holder)

    def status(self):
        return subprocess.run([sys.executable, "-B", CLI, "daemon", "status"], env=self.env, capture_output=True,
                              text=True, timeout=60).stdout

    def report(self):
        try:
            with open(self.status_file) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def test_a_status_shows_full_coverage_and_the_raised_limit(self):
        self.assertTrue(wait_for(lambda: (self.report() or {}).get("pid") == self.daemon.pid, 30), "reported")
        out = self.status()
        self.assertIn("waiter: %s, coverage full" % W.KIND, out)
        self.assertIn("no fact waiting", out)
        self.assertGreaterEqual(self.report()["limits"]["nofile"], 4096, "raised from launchd's 256")
        self.assertTrue(wait_for(lambda: (self.report().get("shadow") or {}).get("compared"), 30))
        out = self.status()
        self.assertIn("presence shadow:", out)
        self.assertIn("0 mismatches", out)
        self.assertEqual(self.report()["sessions"]["live"], 1)

    def test_b_an_injected_overflow_shows_degraded_then_full(self):
        self.assertTrue(wait_for(lambda: (self.report() or {}).get("pid") == self.daemon.pid, 30))
        P.send_inject("hold-repair", 3, root=self.env["SMINOS_HOME"])
        time.sleep(0.1)
        P.send_inject("overflow", root=self.env["SMINOS_HOME"])
        self.assertTrue(wait_for(lambda: self.report()["coverage"] == "degraded", 5))
        out = self.status()
        self.assertIn("coverage degraded (repair in progress (injected overflow))", out)
        self.assertTrue(wait_for(lambda: self.report()["coverage"] == "full", 15))
        self.assertIn("coverage full", self.status())

    def test_c_a_stopped_daemon_shows_no_waiter(self):
        env = dict(self.env, SMINOS_HOME=os.path.join(BASE, "never"))
        out = subprocess.run([sys.executable, "-B", CLI, "daemon", "status"], env=env, capture_output=True,
                             text=True, timeout=60).stdout
        self.assertNotIn("waiter:", out)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=1)
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
