#!/usr/bin/env python3
"""The projection's first layers (sminos_projection), M1 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, on macOS and
Linux alike:

- item 5's recovery cases on the waiter: a dropped poke, an older copy's
  append to a cold writer, an injected overflow (a write made during the
  repair kept), a dead watch, each found within one coverage pass;
- the session layer's presence facts against a reader of every record
  (engine_records.Records.scan): a start, a status change, a death by kill,
  a reused pid, a same-pid /clear, two holders of one session, a torn
  record, a spare, a registered config dir, a clean exit, and a zombie
  as the one expected difference;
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
import zlib
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "sminos" / "scripts"
CLI = str(SCRIPTS / "sminos.py")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smj.", dir="/tmp"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "DAEMON_HOST",
            "MAWS_LANE", "SMNS_MEMBER", "SMNS_INTERNAL", "XDG_CONFIG_HOME", "CLAUDE_CONFIG_DIR",
            "SMINOS_WAITER_INJECT", "SMINOS_WAITER_TRACE", "SMINOS_SWEEP_EVERY"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), SMINOS_DERIVE_EVERY="0")
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import engine_records  # noqa: E402
import sminos  # noqa: E402
import sminos_poke as poke  # noqa: E402
import sminos_projection as P  # noqa: E402
import sminos_waiter as W  # noqa: E402

SWEEP = 1.5   # the coverage pass in these tests: "within one pass" is within this, plus the pass itself
SID = "11111111-1111-4111-8111-111111111111"
SID2 = "22222222-2222-4222-8222-222222222222"


def wait_for(test, timeout=10.0, every=0.02):
    """`test()` until it holds. A test reading the projection's own figures from this thread (report()) can meet
    the waiter thread changing them (RuntimeError), and one reading a file the waiter has not written yet meets
    its absence: both are tried again."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            got = test()
        except (RuntimeError, FileNotFoundError):
            got = None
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
        got = self.found(self.cold, t, 10.0)
        self.assertTrue(got, "announced")
        self.assertIn(got[0]["source"], ("poke", "os"), "by its poke (or the OS), not by a pass")

    def test_c_a_dropped_poke_is_recovered_within_one_pass(self):
        self.start()
        self.inject("drop-pokes", 30)
        time.sleep(0.1)
        t, n0 = time.time(), self.p.coverage.pass_n
        self.append(self.cold)
        poke.wrote(self.cold, root=self.sh)
        got = self.found(self.cold, t, self.sweep + 10)
        self.assertTrue(got, "found within one pass")
        self.assertTrue(wait_for(lambda: self.p.pokes["dropped"] >= 1), "the poke was dropped")
        if W.LINUX:
            self.assertEqual(got[0]["source"], "os", "a directory's watch saw the append by name")
        else:
            self.assertEqual(got[0]["source"], "sweep", "a cold writer on macOS: only the pass sees it")
            self.assertLessEqual(got[0]["pass"], n0 + 1, "the pass running at the write, or the next")
            self.assertGreaterEqual(self.p.coverage.stats["recovered"], 1)

    def test_d_an_older_copys_append_to_a_cold_writer_is_found_within_one_pass(self):
        """No poke at all, as a copy older than M1 writes; on macOS a
        directory's descriptor never reports it and the writer has no watch
        of its own: the pass's known-contents check finds it."""
        self.start()
        t, n0 = time.time(), self.p.coverage.pass_n
        self.append(self.cold, "older")
        got = self.found(self.cold, t, self.sweep + 10)
        self.assertTrue(got, "found within one pass")
        self.assertEqual(got[0]["source"], "os" if W.LINUX else "sweep")
        if not W.LINUX:
            self.assertLessEqual(got[0]["pass"], n0 + 1, "the pass running at the write, or the next")
        if not W.LINUX:
            rec = self.p.report()["lastRecovered"]
            self.assertEqual(rec["path"], self.cold)
            # Once found, it is hot: the next append is a hint.
            t = time.time()
            self.append(self.cold, "again")
            got = self.found(self.cold, t, 10.0)
            self.assertTrue(got)
            self.assertEqual(got[0]["source"], "os")

    def test_e_an_injected_overflow_degrades_coverage_until_its_repair_and_a_write_during_it_is_kept(self):
        self.start()
        status = P.status_path(self.sh)
        self.inject("hold-repair", 1.5)
        time.sleep(0.05)
        self.inject("overflow")
        degraded = wait_for(lambda: P_read(status)["coverage"] == "degraded", 10)
        self.assertTrue(degraded, "the status file says degraded")
        why = P_read(status)["why"]
        self.assertTrue(any("injected overflow" in w for w in why), why)
        # A write while the repair holds: its poke waits in the socket, its OS hint in the kernel.
        time.sleep(0.3)
        t = time.time()
        self.append(self.other, "during")
        poke.wrote(self.other, root=self.sh)
        self.assertTrue(self.found(self.other, t, self.sweep + 10), "the write made during the repair is not lost")
        self.assertTrue(wait_for(lambda: P_read(status)["coverage"] == "full", 10), "back to full")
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
        t, n0 = time.time(), self.p.coverage.pass_n
        with open(fresh, "w") as f:
            f.write('{"seq": 1}\n')
        got = self.found(fresh, t, self.sweep + 10)
        self.assertTrue(got, "found within one pass after the hints came back")
        if got[0]["source"] == "sweep":
            self.assertGreaterEqual(self.p.coverage.stats["deadWatches"], 1)
            self.assertLessEqual(got[0]["pass"], n0 + 1, "the pass running at the swap, or the next")
        self.assertTrue(self.p.w.watching(self.log))
        # Written just after a pass ends, so the hint has the whole interval to
        # arrive before the next pass reads the file: on a loaded runner a write
        # at a random moment lost that race to a pass now and then (issue #89).
        n = self.p.coverage.stats["passes"]   # counted as a pass ends (pass_n is set as one begins)
        until = time.time() + self.sweep * 3
        while self.p.coverage.stats["passes"] == n and time.time() < until:
            time.sleep(0.01)
        t = time.time()
        self.append(fresh, "after")
        poke.wrote(fresh, root=self.sh)
        got = self.found(fresh, t, 10.0)
        self.assertTrue(got, "the new directory is watched")
        self.assertIn(got[0]["source"], ("poke", "os"))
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
        got = self.found(w, t, 10.0)
        self.assertTrue(got)
        self.assertEqual(got[0]["source"], "os", "a writer in a new project, by OS hints alone")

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
        self.assertTrue(self.found(self.cold, t, self.sweep + 10), "the pass covers what has no watch")


# ------------------------------------------------------------------ sessions


class Engine(Home):
    """Engine records under a holder process each, and the comparison with today's reader."""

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

    def agree(self, timeout=8.0):
        """The projection's live sessions as today's reader reads them, within `timeout`."""
        def same():
            mine = P.presence_view(self.p.sessions.live())
            return (mine,) if mine == P.presence_view(engine_records.Records().scan()) else None   # none is a view too
        got = wait_for(same, timeout)
        if got is None:
            self.fail("projection %r, today %r" % (P.presence_view(self.p.sessions.live()),
                                                   P.presence_view(engine_records.Records().scan())))
        return got[0]


class SessionsTest(Engine):
    sweep = 30.0   # every fact here comes from a hint: no pass within a test

    def test_first_session_after_setup_needs_no_coverage_pass(self):
        os.rmdir(self.sessions)
        self.start()
        os.makedirs(self.sessions, exist_ok=True)
        pid = self.holder()
        self.record(pid, status="waiting")
        self.assertEqual(self.agree()[SID][1]["status"], "waiting")
        self.record(pid)
        self.assertEqual(self.agree()[SID][1]["status"], "idle")
        self.assertFalse(self.p.w.watching(os.path.dirname(self.sessions)), "parent watch released")
        shutil.rmtree(self.sessions)
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live()))
        os.mkdir(self.sessions)
        self.record(pid, sid=SID2)
        self.assertIn(SID2, self.agree())

    def test_registered_root_created_after_its_registration(self):
        other = Path(self.home, "alt")
        registrations = Path(self.sh, sminos.CONFIG_DIRS)
        registrations.mkdir()
        (registrations / (SID + ".json")).write_text(json.dumps({"configDir": str(other)}))
        self.start()
        self.sessions = str(other / "sessions")
        os.makedirs(self.sessions, exist_ok=True)
        self.record(self.holder())
        self.assertIn(SID, self.agree())

    def test_the_target_of_a_registered_profile_link_arrives_later(self):
        alias = Path(self.home, "link")
        dest = Path(self.home, "profiles", "alt")
        dest.parent.mkdir()
        alias.symlink_to(dest)
        registrations = Path(self.sh, sminos.CONFIG_DIRS)
        registrations.mkdir()
        (registrations / (SID + ".json")).write_text(json.dumps({"configDir": str(alias)}))
        self.start()
        self.sessions = str(dest / "sessions")
        os.makedirs(self.sessions)
        self.record(self.holder())
        self.assertIn(SID, self.agree())

    def test_two_absent_profiles_below_one_directory_by_two_names(self):
        base = Path(self.home, "profiles")
        alias = Path(self.home, "link")
        base.mkdir()
        alias.symlink_to(base)
        registrations = Path(self.sh, sminos.CONFIG_DIRS)
        registrations.mkdir()
        profiles = [(alias / "a", SID), (base / "b", SID2)]
        for profile, sid in profiles:
            (registrations / (sid + ".json")).write_text(json.dumps({"configDir": str(profile)}))
        self.start()
        for profile, sid in profiles:
            self.sessions = str(profile / "sessions")
            os.makedirs(self.sessions)
            self.record(self.holder(), sid=sid)
            self.assertIn(sid, self.agree())

    def test_project_and_ledger_created_after_start_need_no_coverage_pass(self):
        shutil.rmtree(Path(self.sh, "projects"))
        self.start()
        for relative in ("projects/atlas/log/studio.jsonl", "doors/words/replies/receipt"):
            path = Path(self.sh, relative)
            path.parent.mkdir(parents=True)
            path.write_text("{}\n")
            self.assertTrue(self.found(str(path), 0, 5), relative)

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
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 10), "the exit said it")
        self.assertLess(time.monotonic() - t, 10)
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
        self.assertTrue(wait_for(lambda: self.p.sessions.live().get(SID, {}).get("pid") == old, 10))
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

    def test_l_a_zombie_is_absent_here_and_an_expected_difference_to_todays_reader(self):
        child = subprocess.Popen(["sleep", "60"])   # ours, so it stays a zombie until we reap it
        self.addCleanup(lambda: (kill(child.pid), child.wait()))
        self.record(child.pid)
        self.start()
        self.agree()
        os.kill(child.pid, signal.SIGKILL)
        self.assertTrue(wait_for(lambda: W.process_state(child.pid) == "zombie"))
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 10), "the exit hint ends it")
        self.assertIn(SID, engine_records.Records().scan(), "today's reader: kill(0) still succeeds on a zombie")
        mine, theirs = P.presence_view(self.p.sessions.live()), P.presence_view(engine_records.Records().scan())
        self.assertEqual({s for s in set(mine) | set(theirs) if mine.get(s) != theirs.get(s)}, {SID},
                         "the zombie is the one difference")
        self.assertEqual(self.p.sessions.presence(SID), "absent")

    def test_m_an_unreadable_record_past_its_rereads_is_uncertain_never_absent(self):
        pid = self.holder()
        path = self.record(pid)
        self.start()
        self.agree()
        with open(path, "w") as f:
            f.write("{torn")
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 15), "as today's reader, after its re-reads")
        self.assertEqual(self.p.sessions.presence(SID), "uncertain")
        self.assertEqual(self.agree(), {})

    def test_n_a_pid_reused_between_two_looks_is_withdrawn_by_the_next_pass(self):
        """The engine exits and its pid is reused between two looks: the pid never seen dead (no exit fact),
        its record never rewritten, only its process's start time changed. The coverage pass's fresh identity
        check (Sessions.revalidate, pid_exit) withdraws the session."""
        pid = self.holder()   # stays alive: the kernel says no exit for it
        self.record(pid)
        self.start()
        self.assertIn(SID, self.agree())
        sminos.proc_start(pid)   # the old process's start held in the invocation's cache: only a fresh read sees past it
        self.addCleanup(sminos._PSTART.pop, str(pid), None)
        real = sminos.read_proc_start
        sminos.read_proc_start = lambda p: "Fri Oct 16 11:00:00 2026" if str(p) == str(pid) else real(p)
        self.addCleanup(setattr, sminos, "read_proc_start", real)
        time.sleep(0.3)
        self.assertEqual(self.p.sessions.presence(SID), "running", "no hint says it: the pass is what finds it")
        self.inject("sweep")
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), 10), "the pass read its start again")
        self.assertEqual(self.p.sessions.presence(SID), "absent")
        self.assertEqual(self.p.sessions.holders(SID)[0][2], "exited")
        self.assertEqual(self.p.sessions.stats["exits"], 0, "no exit fact")
        self.assertGreaterEqual(self.p.sessions.stats["missedExits"], 1)


class ReviewedTest(Engine):
    """The branch review's cases: each a wrong answer under full coverage before its fix."""
    sweep = 1.5

    def test_r2_a_registry_change_takes_the_peers_again(self):
        """M3's round 2: a second session registering a watched config dir changes who its records speak for
        with no engine-file fact; peer_records, kept by the records' generation, is taken again."""
        other = os.path.join(self.home, "alt2")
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
        self.assertTrue(wait_for(lambda: SID in {r.get("sessionId") for r in self.p.sessions.peer_records()[0]}))
        time.sleep(1.5)   # past each record's racy re-read (RACY_S): no record fact is left to come
        self.assertNotIn(SID2, {r.get("sessionId") for r in self.p.sessions.peer_records()[0]})
        with open(os.path.join(self.sh, sminos.CONFIG_DIRS, SID2 + ".json"), "w") as f:
            json.dump({"configDir": other, "at": sminos.now()}, f)
        self.assertTrue(wait_for(lambda: SID2 in {r.get("sessionId") for r in self.p.sessions.peer_records()[0]},
                                 0.8), "the second session's record speaks for it now")

    def test_a_no_exit_watch_to_be_had_is_degraded_and_the_pass_finds_the_exit(self):
        import errno
        self.start()
        real = self.p.w.watch_pid

        def refused(pid):
            raise OSError(errno.EMFILE, "Too many open files")
        self.p.w.watch_pid = refused
        pid = self.holder()
        self.record(pid)
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.record(dead.pid, sid=SID2)
        self.assertEqual(set(self.agree()), {SID}, "identity read without a watch; a dead pid never published")
        self.assertTrue(wait_for(lambda: self.p.report()["coverage"] == "degraded"))
        kill(pid)
        self.assertTrue(wait_for(lambda: SID not in self.p.sessions.live(), self.sweep + 10), "the pass found it")
        self.p.w.watch_pid = real

    def test_b_a_replaced_sessions_directory_has_its_records_watched_again(self):
        self.sweep = 30.0
        pid = self.holder()
        self.record(pid)
        self.start()
        self.agree()
        os.rename(self.sessions, self.sessions + ".old")
        os.mkdir(self.sessions)
        self.record(pid)
        self.inject("sweep")
        time.sleep(P.RACY_S + 0.5)   # past the pass's own re-read of a recent file
        self.record(pid, status="waiting")
        self.assertEqual(self.agree(5)[SID][1]["status"], "waiting", "the new file's in-place write is a hint")

    def test_c_an_unreadable_sessions_directory_is_no_absence(self):
        pid = self.holder()
        self.record(pid)
        self.start()
        self.agree()
        os.chmod(self.sessions, 0)
        self.addCleanup(os.chmod, self.sessions, 0o700)
        self.inject("sweep")
        self.assertTrue(wait_for(lambda: any("unreadable" in w for w in self.p.report()["why"]), 10), "degraded")
        self.assertEqual(self.p.sessions.presence(SID), "running", "what it held stands")
        os.chmod(self.sessions, 0o700)
        self.assertTrue(wait_for(lambda: self.p.report()["coverage"] == "full", self.sweep + 10))

    def test_d_a_record_whose_first_look_failed_is_looked_at_again(self):
        import errno
        self.start()
        pid = self.holder()
        target = os.path.join(self.sessions, "%d.json" % pid)
        real, failed = os.stat, []

        def once(path, *a, **k):
            if path == target and not failed:
                failed.append(1)
                raise OSError(errno.EIO, "Input/output error")
            return real(path, *a, **k)
        P.os.stat = once
        try:
            self.record(pid)
            self.assertTrue(wait_for(lambda: failed, 10))
        finally:
            P.os.stat = real
        self.assertTrue(wait_for(lambda: SID in self.p.sessions.live(), self.sweep + 10), "the pass read it")

    def test_e_a_same_size_rewrite_in_the_same_mtime_whose_hint_is_lost_is_read_again(self):
        pid = self.holder()
        self.start()
        path = self.record(pid, status="idle")
        self.agree()
        st = os.stat(path)
        self.inject("deaf", 0.6)
        time.sleep(0.05)
        self.record(pid, status="busy")   # the same length
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(os.stat(path).st_size, st.st_size)
        self.assertEqual(self.agree(8)[SID][1]["status"], "busy")

    def test_f_a_reused_pid_whose_record_names_no_start_is_established_again(self):
        pid = self.holder()
        real = W.process_state
        P.waiter_mod.process_state = lambda p: "gone" if p == pid else real(p)
        try:
            self.start()
            self.record(pid, procstart="")
            self.assertTrue(wait_for(lambda: self.p.sessions.holders(SID) and
                                     self.p.sessions.holders(SID)[0][2] == "exited"))
        finally:
            P.waiter_mod.process_state = real
        # Another engine on the same pid rewrites the file, with no start either: the key is the same.
        self.record(pid, procstart="", status="busy")
        self.assertEqual(self.agree()[SID][1]["status"], "busy")

    def test_g_a_failed_pass_keeps_the_next_one_due(self):
        self.start()
        real, calls = self.p.coverage.rescan, []

        def failing(source):
            calls.append(source)
            if len(calls) == 1:
                raise RuntimeError("a pass that fails")
            return real(source)
        self.p.coverage.rescan = failing
        self.assertTrue(wait_for(lambda: any("pass" in w for w in self.p.report()["why"]), self.sweep + 10))
        self.assertTrue(wait_for(lambda: len(calls) >= 2, self.sweep + 10), "the next pass ran")
        self.assertTrue(wait_for(lambda: self.p.report()["coverage"] == "full", 10))

    def test_h_a_fact_recomputes_its_own_session_alone(self):
        holders = [self.holder() for _ in range(20)]
        sids = ["%08d-0000-4000-8000-000000000000" % i for i in range(20)]
        for pid, sid in zip(holders, sids):
            self.record(pid, sid=sid)
        self.start()
        self.assertEqual(len(self.agree()), 20)
        real, asked = self.p.sessions._winner, []
        self.p.sessions._winner = lambda sid: (asked.append(sid), real(sid))[1]
        self.record(holders[3], sid=sids[3], status="busy")
        self.assertTrue(wait_for(lambda: self.p.sessions.live()[sids[3]]["status"] == "busy"))
        time.sleep(0.2)
        self.assertEqual(set(asked), {sids[3]})

    def test_i_an_unreadable_replacement_is_no_absence(self):
        self.sweep = 30.0
        pid = self.holder()
        self.record(pid)
        self.start()
        self.agree()
        self.inject("deaf", 1.0)
        time.sleep(0.05)
        os.rename(self.sessions, self.sessions + ".old")
        os.mkdir(self.sessions)
        self.record(pid)
        os.chmod(self.sessions, 0)
        self.addCleanup(os.chmod, self.sessions, 0o700)
        time.sleep(1.1)
        self.inject("sweep")
        self.assertTrue(wait_for(lambda: any("unreadable" in w for w in self.p.report()["why"])))
        self.assertEqual(self.p.sessions.presence(SID), "running", "what it held stands")
        self.assertEqual(self.p.sessions.presence(SID2), "uncertain", "a session not seen is not known absent")
        os.chmod(self.sessions, 0o700)
        self.inject("sweep")
        self.assertTrue(wait_for(lambda: self.p.report()["coverage"] == "full"))
        self.assertEqual(self.p.sessions.presence(SID2), "absent")
        self.assertIn(SID, self.agree())

    def test_j_a_bad_registration_hides_no_healthy_root(self):
        pid = self.holder()
        self.record(pid)
        os.makedirs(os.path.join(self.sh, sminos.CONFIG_DIRS))
        with open(os.path.join(self.sh, sminos.CONFIG_DIRS, SID2 + ".json"), "w") as f:
            f.write("{not json")
        self.start()
        self.assertIn(SID, self.agree(), "the default dir is covered")
        self.assertTrue(any("registry" in w for w in self.p.report()["why"]))
        self.assertEqual(self.p.sessions.presence(SID2), "uncertain")

    def test_k_an_incarnation_reactivated_moves_every_session_it_names(self):
        self.sweep = 30.0
        pid = self.holder()
        real = W.process_state
        P.waiter_mod.process_state = lambda p: "gone" if p == pid else real(p)
        try:
            self.start()
            self.record(pid, sid=SID, procstart="")
            self.assertTrue(wait_for(lambda: self.p.sessions.holders(SID) and
                                     self.p.sessions.holders(SID)[0][2] == "exited"))
            time.sleep(P.RACY_S + 0.5)   # past the first record's own re-read, which would establish it again
        finally:
            P.waiter_mod.process_state = real
        self.record(pid, sid=SID2, name="other", procstart="")
        self.assertEqual(set(self.agree()), {SID, SID2}, "both records name the incarnation, now running")

    def test_l_a_root_its_parent_will_not_let_be_read_is_a_gap_from_the_first_pass(self):
        self.sweep = 30.0
        other = os.path.join(self.home, "alt")
        os.makedirs(os.path.join(other, "sessions"))
        pid = self.holder()
        with open(os.path.join(other, "sessions", "%d.json" % pid), "w") as f:
            json.dump({"pid": pid, "sessionId": SID, "procStart": sminos.read_proc_start(pid), "status": "idle"}, f)
        os.makedirs(os.path.join(self.sh, sminos.CONFIG_DIRS))
        with open(os.path.join(self.sh, sminos.CONFIG_DIRS, SID + ".json"), "w") as f:
            json.dump({"configDir": other, "at": sminos.now()}, f)
        os.chmod(other, 0)
        self.addCleanup(os.chmod, other, 0o700)
        self.start()
        n = self.p.coverage.stats["passes"]
        self.inject("sweep")
        self.assertTrue(wait_for(lambda: self.p.coverage.stats["passes"] > n), "the pass ran")
        self.assertEqual(self.p.report()["coverage"], "degraded", "still a gap after a pass")
        self.assertEqual(self.p.sessions.presence(SID), "uncertain")
        os.chmod(other, 0o700)
        self.inject("sweep")
        self.assertIn(SID, self.agree())

    def test_m_a_registration_that_moved_is_honoured_while_another_will_not_read(self):
        a_dir, b_dir = os.path.join(self.home, "a"), os.path.join(self.home, "b")
        for d in (a_dir, b_dir):
            os.makedirs(os.path.join(d, "sessions"))
        reg = os.path.join(self.sh, sminos.CONFIG_DIRS)
        os.makedirs(reg)
        with open(os.path.join(reg, SID + ".json"), "w") as f:
            json.dump({"configDir": a_dir, "at": sminos.now()}, f)
        pid = self.holder()
        with open(os.path.join(a_dir, "sessions", "%d.json" % pid), "w") as f:
            json.dump({"pid": pid, "sessionId": SID, "procStart": sminos.read_proc_start(pid), "status": "idle"}, f)
        self.start()
        self.assertIn(SID, self.agree())
        with open(os.path.join(reg, SID2 + ".json"), "w") as f:
            f.write("{not json")
        with open(os.path.join(reg, SID + ".json"), "w") as f:
            json.dump({"configDir": b_dir, "at": sminos.now()}, f)
        self.assertEqual(self.agree(), {}, "its record at a speaks for it no more")


# ------------------------------------------------------------------ M7 item 5: the pass's listings


class RuleTest(unittest.TestCase):
    """What the waiter tracks by name: a `.tmp` file is a write in flight and is not tracked, but a project's
    directory may be named so (a checkout `x.tmp`), and its log is watched like any other (M8's review: an
    org-wide `@alias#short` relies on a new writer there being a fact)."""

    def test_a_project_named_tmp_is_tracked_and_a_tmp_file_is_not(self):
        import sminos_projection as proj
        self.assertEqual(proj._rule("projects", "local-x.tmp", True), ("dir", "project"))
        self.assertIsNone(proj._rule("projects", "local-x.tmp", False))
        self.assertIsNone(proj._rule("log", "host.sid.jsonl.tmp", False))
        self.assertEqual(proj._rule("log", "host.sid.jsonl", False)[0], "file")
        self.assertIsNone(proj._rule("home", "state.json.tmp", False))


class QuietPassTest(unittest.TestCase):
    """The coverage pass lists a directory again only when its key moved,
    its last listing was racy or incomplete, or its rolling slice is due;
    every known file's stat stays (an older copy's append to a cold writer
    moves no directory). Driven on this thread: a Coverage over a waiter
    whose hints are never read, so a pass alone finds each change."""

    def setUp(self):
        d = tempfile.mkdtemp(dir=BASE)
        self.sh = os.path.join(d, "s")
        self.old = time.time() - 7200
        for i in range(12):
            log = os.path.join(self.sh, "projects", "p%02d" % i, "log")
            os.makedirs(log)
            self.write(os.path.join(self.sh, "projects", "p%02d" % i, "project.json"))
            for k in range(2):
                self.write(os.path.join(log, "m.s%d.jsonl" % k))
        os.makedirs(os.path.join(self.sh, "daemon"))
        for root, _dirs, _files in os.walk(self.sh):
            os.utime(root, (self.old, self.old))
        self.w = W.Waiter()
        self.addCleanup(self.w.close)
        self.facts = []
        self.cov = P.Coverage(self.w, self.sh, self.facts.append)
        self.cov.arm(self.sh, "home")
        self.listed, self.stats = [], 0
        real = self.cov._entries

        def counted(path):
            self.listed.append(path)
            return real(path)
        self.cov._entries = counted
        real_observe = self.cov.observe

        def observed(*a):
            self.stats += 1
            return real_observe(*a)
        self.cov.observe = observed

    def write(self, path, old=True):
        with open(path, "a") as f:
            f.write('{"seq": 1}\n')
        if old:
            os.utime(path, (self.old, self.old))

    def sweep(self):
        self.listed, self.stats = [], 0
        self.facts.clear()
        self.cov.rescan("sweep")
        return set(self.listed)

    def log(self, i):
        return os.path.join(self.sh, "projects", "p%02d" % i, "log")

    def test_unrelated_unnamed_hint_keeps_the_parent_watch(self):
        parent = os.path.dirname(self.sh)
        self.cov.set_engine([os.path.join(parent, "alt", "sessions")])
        dropped = []
        unwatch = self.w.unwatch

        def count(path):
            dropped.append(path)
            unwatch(path)
        self.w.unwatch = count
        self.cov.dir_hint(parent, None)   # macOS: no entry name
        self.assertEqual(dropped, [])
        self.assertEqual(self.listed, [])

    def test_a_a_quiet_pass_lists_its_rolling_slice_alone_and_stats_every_file(self):
        seen = set()
        for _ in range(P.LIST_WHOLE):
            listed = self.sweep()
            due = {p for p in self.cov.dirs if self.cov.slice_due(p)}
            self.assertEqual(listed, due, "a quiet pass lists the slice due and nothing else")
            self.assertLess(len(listed), len(self.cov.dirs) / 2)
            self.assertEqual(self.stats, len(self.cov.files), "every known file's stat, every pass")
            self.assertEqual(self.facts, [])
            seen |= listed
        self.assertEqual(seen, set(self.cov.dirs), "every directory listed whole within LIST_WHOLE passes")

    def test_b_an_older_copys_append_to_a_cold_writer_is_found_by_its_stat(self):
        self.sweep()
        cold = os.path.join(self.log(3), "m.s1.jsonl")
        self.write(cold, old=False)
        listed = self.sweep()
        self.assertEqual([(f.kind, f.path, f.source) for f in self.facts], [("changed", cold, "sweep")])
        self.assertEqual(self.log(3) in listed, self.cov.slice_due(self.log(3)), "no listing for an append")

    def test_c_a_directory_whose_listing_changed_is_listed_again(self):
        self.cov.list_whole = None
        self.sweep()
        new, gone = os.path.join(self.log(5), "m.new.jsonl"), os.path.join(self.log(6), "m.s0.jsonl")
        self.write(new)
        os.unlink(gone)
        listed = self.sweep()
        self.assertEqual(listed, {self.log(5), self.log(6)})
        self.assertEqual({(f.kind, f.path) for f in self.facts}, {("changed", new), ("gone", gone)})
        project = os.path.join(self.sh, "projects", "p99")
        os.makedirs(os.path.join(project, "log"))
        fresh = os.path.join(project, "log", "m.s.jsonl")
        self.write(fresh)
        self.sweep()
        self.assertIn(("changed", fresh), {(f.kind, f.path) for f in self.facts}, "a new project's writer")

    def test_d_a_racy_directory_is_listed_again(self):
        self.cov.list_whole = None
        self.addCleanup(setattr, P, "RACY_S", P.RACY_S)
        P.RACY_S = 0.3
        self.sweep()
        self.write(os.path.join(self.log(2), "m.new.jsonl"))   # its directory's mtime is now
        self.assertIn(self.log(2), self.sweep(), "its key moved")
        self.assertIn(self.log(2), self.sweep(), "listed within RACY_S of its mtime: listed again, key or not")
        time.sleep(P.RACY_S + 0.1)
        self.assertIn(self.log(2), self.sweep(), "the last listing was racy")
        self.assertNotIn(self.log(2), self.sweep(), "a listing past RACY_S is trusted until the key moves")

    def test_e_a_replaced_directory_is_listed_and_its_watch_armed_again(self):
        self.cov.list_whole = None
        self.sweep()
        log = self.log(7)
        os.rename(log, log + ".old")
        os.mkdir(log)
        fresh = os.path.join(log, "m.s9.jsonl")
        self.write(fresh)
        os.utime(log, (self.old, self.old))   # its key can be any: the inode is another
        self.sweep()
        self.assertEqual(self.cov.stats["deadWatches"], 1)
        got = {(f.kind, f.path) for f in self.facts}
        self.assertIn(("changed", fresh), got)
        self.assertIn(("gone", os.path.join(log, "m.s0.jsonl")), got)
        self.assertTrue(self.w.watching(log))
        self.assertEqual(self.cov.dirs[log].ident[1], os.stat(log).st_ino)

    def test_f_a_file_whose_first_look_failed_keeps_its_directory_listed(self):
        import errno
        self.cov.list_whole = None
        target = os.path.join(self.log(4), "m.late.jsonl")
        self.write(target)
        os.utime(self.log(4), (self.old, self.old))
        real = os.stat

        def failing(path, *a, **k):
            if path == target:
                raise OSError(errno.EIO, "Input/output error")
            return real(path, *a, **k)
        P.os.stat = failing
        try:
            self.assertIn(self.log(4), self.sweep())
        finally:
            P.os.stat = real
        self.assertNotIn(target, self.cov.files)
        self.assertIn(self.log(4), self.sweep(), "an entry not tracked yet: listed again")
        self.assertIn(("changed", target), {(f.kind, f.path) for f in self.facts})
        self.assertNotIn(self.log(4), self.sweep())

    def test_g_a_directory_made_unreadable_is_a_gap_at_the_next_pass(self):
        self.cov.list_whole = None
        self.sweep()
        os.chmod(self.log(8), 0)
        self.addCleanup(os.chmod, self.log(8), 0o700)
        self.sweep()
        self.assertIn(self.log(8), self.cov.unreadable, "its mode moved its key (ctime)")
        self.assertTrue(self.cov.gaps("log"))
        os.chmod(self.log(8), 0o700)
        self.sweep()
        self.assertNotIn(self.log(8), self.cov.unreadable)

    def test_i_a_name_that_is_not_utf8_has_its_slot(self):
        """A name the filesystem holds as bytes that are not UTF-8 is a str with surrogate escapes here (what
        scandir gives on Linux): its slot is taken from its bytes, never refused."""
        path = os.path.join(self.sh, "projects", "p\udcff", "log")
        self.assertIn(self.cov.slice_due(path), (True, False))
        self.cov.pass_n = zlib.crc32(os.fsencode(path)) % self.cov.list_whole
        self.assertTrue(self.cov.slice_due(path))

    def test_j_a_project_named_in_bytes_that_are_not_utf8_leaves_every_pass_whole(self):
        try:
            os.makedirs(os.path.join(os.fsencode(self.sh), b"projects", b"p\xff", b"log"))
        except OSError as e:
            self.skipTest("this filesystem refuses a name that is not UTF-8 (%s)" % e)
        odd = os.path.join(self.sh, "projects", os.fsdecode(b"p\xff"), "log")
        self.write(os.path.join(odd, "m.s0.jsonl"))
        for _ in range(P.LIST_WHOLE + 1):
            self.sweep()   # every directory's slot comes due once in these
        self.assertIn(odd, self.cov.dirs)
        self.assertIn(os.path.join(odd, "m.s0.jsonl"), self.cov.files)
        cold = os.path.join(self.log(3), "m.s1.jsonl")
        self.write(cold, old=False)
        self.sweep()
        self.assertIn(("changed", cold), {(f.kind, f.path) for f in self.facts}, "the pass reached its known files")

    def test_h_a_keyed_pass_finds_what_a_pass_listing_every_directory_finds(self):
        """The oracle is the pass before M7, kept here: every directory listed at every pass (unmoved never
        true). After writes, removals, a new project and a replaced directory, both find the same facts."""
        w = W.Waiter()
        self.addCleanup(w.close)
        facts = []
        oracle = P.Coverage(w, self.sh, facts.append)
        oracle.unmoved = lambda d, path, st: False
        oracle.arm(self.sh, "home")
        self.sweep()
        oracle.rescan("sweep")
        facts.clear()
        self.write(os.path.join(self.log(1), "m.new.jsonl"))
        self.write(os.path.join(self.log(2), "m.s0.jsonl"), old=False)
        os.unlink(os.path.join(self.log(3), "m.s1.jsonl"))
        fresh = os.path.join(self.sh, "projects", "p77", "log")
        os.makedirs(fresh)
        self.write(os.path.join(fresh, "m.s.jsonl"))
        shutil.rmtree(self.log(4))
        os.makedirs(self.log(4))
        self.write(os.path.join(self.log(4), "m.after.jsonl"))
        mine = set()
        for _ in range(3):   # a racy listing is listed again: three passes settle both
            self.sweep()
            mine |= {(f.kind, f.path) for f in self.facts}
            oracle.rescan("sweep")
        self.assertEqual(mine, {(f.kind, f.path) for f in facts})
        self.assertEqual(set(self.cov.files), set(oracle.files))
        self.assertEqual(set(self.cov.dirs), set(oracle.dirs))
        self.assertIn(("changed", os.path.join(fresh, "m.s.jsonl")), mine)
        self.assertIn(("gone", os.path.join(self.log(3), "m.s1.jsonl")), mine)


# ------------------------------------------------------------------ item 11


class NotReady(unittest.TestCase):
    def test_a_setup_not_done_is_said_degraded_and_nothing_once_ready(self):
        """The loop's thread says a setup that ran past READY_WAIT (Projection.not_ready), and writes nothing once
        the waiter is ready: the setup's own status is the one that stands."""
        home = tempfile.mkdtemp(dir=BASE)
        os.makedirs(os.path.join(home, "daemon"))
        p = P.Projection(home=home)
        p.not_ready()
        r = P_read(P.status_path(home))
        self.assertEqual((r["coverage"], r["why"], r["pid"]),
                         ("degraded", ["the waiter is not ready (its setup runs)"], os.getpid()))
        os.unlink(P.status_path(home))
        p.ready.set()
        p.not_ready()
        self.assertFalse(os.path.exists(P.status_path(home)))


class NotReadyMidScan(Home):
    """The review of M9: a setup held inside its first scan (Coverage.arm), past the point where `coverage` is
    assigned, still reads "not ready" — from the loop's not_ready and from the waiter's own writes — and the
    loop's thread never walks the tables the waiter is filling."""

    def test_a_setup_held_in_its_scan_is_said_not_ready(self):
        import threading
        from unittest import mock
        entered, release = threading.Event(), threading.Event()
        arm = P.Coverage.arm

        def held(cov, path, kind, source="baseline"):
            if kind == "home":
                entered.set()
                release.wait(10)
            return arm(cov, path, kind, source)
        self.addCleanup(release.set)
        with mock.patch.object(P.Coverage, "arm", held):
            self.p = P.Projection(home=self.sh, sweep_every=self.sweep, inject=True, trace=self.trace)
            walked = []
            report = self.p.report
            self.p.report = lambda: walked.append(threading.current_thread().name) or report()
            self.p.start()
            self.assertTrue(entered.wait(10), "the setup reached its scan")
            self.assertIsNotNone(self.p.coverage, "past the point where coverage is assigned")
            self.p.not_ready()
            r = P_read(P.status_path(self.sh))
            self.assertEqual(r["coverage"], "degraded", r)
            self.assertEqual(r["why"][0], "the waiter is not ready (its setup runs)", r)
            self.assertEqual(r["pid"], os.getpid())
            self.assertNotIn("MainThread", walked, "the loop's thread built no report over the waiter's tables")
            release.set()
            self.assertTrue(self.p.ready.wait(10))
        self.assertTrue(wait_for(lambda: P_read(P.status_path(self.sh))["coverage"] == "full", 10),
                        P_read(P.status_path(self.sh)))


def open_fds():
    return len(os.listdir("/proc/self/fd" if sys.platform.startswith("linux") else "/dev/fd"))


class KernelRetry(unittest.TestCase):
    """The review of M9: a blind projection asks for a kernel waiter after every pass (_try_kernel); a waiter
    whose construction fails after its wake pipe exists leaves no descriptor behind, however often it is asked."""

    def retries(self, failing):
        from unittest import mock
        home = tempfile.mkdtemp(dir=BASE)
        os.makedirs(os.path.join(home, "daemon"))
        p = P.Projection(home=home, inject=False)
        with failing(mock):
            p._try_kernel()
            before = open_fds()
            for _ in range(5):
                p._try_kernel()
            self.assertEqual(open_fds(), before, "no descriptor left by a refused waiter")
        self.assertFalse(p.recovered)

    def test_a_kernel_interface_refused_after_the_pipe_leaks_nothing(self):
        refused = OSError(24, "Too many open files (the test)")
        if sys.platform.startswith("linux"):
            import selectors
            self.retries(lambda mock: mock.patch.object(selectors, "DefaultSelector", side_effect=refused))
        else:
            self.retries(lambda mock: mock.patch.object(W.select, "kqueue", side_effect=refused))

    def test_a_failure_after_the_kernel_interface_opened_leaks_nothing(self):
        refused = OSError(24, "Too many open files (the test)")
        if sys.platform.startswith("linux"):
            real = W.Waiter._inotify_init

            def failing(self):
                real(self)
                raise refused
            self.retries(lambda mock: mock.patch.object(W.Waiter, "_inotify_init", failing))
        else:
            self.retries(lambda mock: mock.patch.object(W.Waiter, "_read", side_effect=refused))


class DaemonTest(unittest.TestCase):
    """A real `daemon run` (no endpoint, so no uplink) with the injection
    hook on, started as launchd starts it: a descriptor limit of 256."""

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp(dir=BASE)
        cls.env = dict(os.environ, HOME=os.path.join(d, "h"), SMINOS_HOME=os.path.join(d, "s"),
                       SMINOS_WAITER_INJECT="1", SMINOS_SWEEP_EVERY="2")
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
        self.assertTrue(wait_for(lambda: (self.report().get("loop") or {}).get("batches"), 30))
        self.assertIn("loop: on the projection", self.status())
        self.assertEqual(self.report()["sessions"]["live"], 1)

    def test_b_an_injected_overflow_shows_degraded_then_full(self):
        self.assertTrue(wait_for(lambda: (self.report() or {}).get("pid") == self.daemon.pid, 30))
        P.send_inject("hold-repair", 3, root=self.env["SMINOS_HOME"])
        time.sleep(0.1)
        P.send_inject("overflow", root=self.env["SMINOS_HOME"])
        self.assertTrue(wait_for(lambda: self.report()["coverage"] == "degraded", 10))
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
