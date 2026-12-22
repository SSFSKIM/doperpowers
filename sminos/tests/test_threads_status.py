#!/usr/bin/env python3
"""The threads each spawner spawned, kept by `daemon run` (sminos_threads_status), M10 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md (E8's row "per-spawner threads status file"):
after each step of a spawner's life its file's `status` is what `sminos list --spawned --json` answers for it,
served by the executor and on today's path alike; it is written only when that moved, removed when the spawner
stops or has no row left, never made for a session that spawned nothing; the mark is current while the producer is,
and the tick's loop withdraws it.

The mod's side (trusting the file, falling back to the command) is agent-thread-spawn's (hooks/mods/threads.tsx).
Hermetic: a real `daemon run` over a temporary HOME and SMINOS_HOME (test_threads.Machine).
Run: python3 -B sminos/tests/test_threads_status.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
# A home under /tmp: macOS's own temporary directory is deep enough that a poke's socket path passes AF_UNIX's
# 104 bytes (test_thin.py's reason).
if sys.platform == "darwin" and os.path.isdir("/tmp"):
    os.environ["TMPDIR"] = "/tmp"
    tempfile.tempdir = None

from test_threads import SCRIPTS, sminos, threads  # noqa: E402
from test_threads_stopped import wait_for  # noqa: E402
from test_loop import CLI, Daemon  # noqa: E402

import sminos_threads_status as TS  # noqa: E402
import sminos_spawned as SP  # noqa: E402

CLI_MAIN = os.path.join(SCRIPTS, "sminos_cli.py")


def read(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def connectable(path):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


class Rig(Daemon):
    extra = {"SMINOS_THREADS_MARK_EVERY": "1"}

    def setUp(self):
        super().setUp()
        self.trace = os.path.join(self.home, "thin-trace.jsonl")

    def start_daemon(self, **env):
        proc = super().start_daemon(**env)
        sock = os.path.join(os.environ["SMINOS_HOME"], "daemon", "cli.sock")
        self.assertTrue(wait_for(lambda: connectable(sock), 30), "the executor serves: %s" % self.daemon_log())
        return proc

    def command(self, spawner, thin):
        """`list --spawned --json` as the spawner's mod runs it, served by the executor (`thin`) or on today's path,
        its `took` aside (the file's `status` has none)."""
        e = dict(os.environ, CLAUDE_CODE_SESSION_ID=spawner, SMINOS_THIN_TRACE=self.trace)
        if not thin:
            e["SMINOS_THIN"] = "0"
        r = subprocess.run([sys.executable, "-B", CLI_MAIN, "list", "--spawned", "--json"], cwd=self.root, env=e,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        out.pop("took", None)
        return out

    def served(self):
        """Whether the last thin call was served by the executor (its trace's last line)."""
        with open(self.trace) as f:
            return json.loads(f.read().splitlines()[-1])["served"]

    def file(self, spawner):
        return read(TS.spawner_path(spawner))

    def mark(self):
        return read(TS.mark_path())

    def agrees(self, spawner, seconds=10, check=None):
        """The spawner's file, once it holds what the command answers on today's path now, under the mark's epoch
        (and `check` holds of it); then the served command's answer is the same."""
        def same():
            f, m = self.file(spawner), self.mark()
            if f is None or m is None or f["epoch"] != m["epoch"] or f["spawner"] != spawner or f["v"] != TS.PROTOCOL:
                return False
            if check is not None and not check(f["status"]):
                return False
            return f["status"] == self.command(spawner, thin=False)
        self.assertTrue(wait_for(same, seconds, step=0.2),
                        "file %s\ncommand %s\n%s" % (self.file(spawner), self.command(spawner, thin=False),
                                                     self.daemon_log()))
        f = self.file(spawner)["status"]
        served = self.command(spawner, thin=True)
        self.assertTrue(self.served(), "the executor served the command")
        self.assertEqual(f, served, "served, the command answers what the file holds")
        return f

    def spawn(self, spawner, thread, alias="worker", machine=None, created=None):
        """A started spawn request of the spawner's, written as sminos_agent_threads writes one (whole, by rename)."""
        rid = uuid.uuid4().hex[:16]
        outcome = {"outcome": "started", "alias": alias, "address": "@" + alias, "session": thread,
                   "short": thread[:8], "project": self.p.id}
        if machine:
            outcome["machine"] = machine
        d = os.path.join(os.environ["SMINOS_HOME"], "spawns")
        os.makedirs(d, exist_ok=True)
        # Settled and acknowledged (`answer: call`), as a SpawnThread whose call returned leaves it: the daemon's
        # spawn duty has nothing to tell, so it never rewrites the file.
        sminos.write_json(os.path.join(d, rid + ".json"),
                          {"id": rid, "created": created or time.time(), "session": spawner, "project": self.p.id,
                           "report_to": "@x/" + spawner[:8], "outcome": outcome, "answer": "call",
                           "settled": time.time()})
        return rid

    def row(self, status, sid):
        return next((t for t in status["threads"] if t["session"] == sid), None)

    def remote_events(self, machine, sid, events):
        """Events of a session of another machine, as its log arrives here (a mirror's or the hub's write)."""
        writer = "%s/%s" % (machine, sid)
        path = sminos.writer_path(self.p, writer)
        seq = 0
        if os.path.exists(path):
            with open(path) as f:
                seq = max((json.loads(x)["seq"] for x in f if x.strip()), default=0)
        with open(path, "a") as f:
            for e in events:
                seq += 1
                time.sleep(0.002)
                f.write(json.dumps({"ts": sminos.now(ms=True), "writer": writer, "seq": seq, "session": sid, **e})
                        + "\n")


class Equality(Rig):
    def test_a_spawners_file_is_the_commands_answer_through_its_threads_life(self):
        lead, lead_proc = self.opened("lead", charge="leads")
        worker, worker_proc = self.opened("worker", charge="works")
        idle, _ = self.opened("bystander", charge="")
        self.start_daemon()
        m = self.mark()
        self.assertTrue(wait_for(lambda: self.mark() is not None, 10))
        self.assertIsNone(self.file(lead), "no request yet: no file")

        # A spawn started.
        self.spawn(lead, worker)
        s = self.agrees(lead)
        self.assertEqual([t["session"] for t in s["threads"]], [worker])

        # Working, then idle.
        self.peer_set(worker_proc, status="busy")
        busy = self.agrees(lead)["threads"][0]["state"]
        self.peer_set(worker_proc, status="idle")
        self.agrees(lead, check=lambda st: self.row(st, worker)["state"] != busy)

        # A say each way, one through a hub project's audience stream (`~<digest>`, which the exchange reads).
        self.append_say(lead, worker, "please review")
        self.agrees(lead, check=lambda st: (self.row(st, worker)["exchange"] or {}).get("text") == "please review")
        self.append_say(worker, lead, "two findings")
        self.agrees(lead, check=lambda st: (self.row(st, worker)["exchange"] or {}).get("dir") == "in")
        stream = os.path.join(os.path.dirname(sminos.writer_path(self.p, sminos.writer_id(lead))),
                              "%s.%s~d1g35t.jsonl" % (sminos.host_name(), lead))
        with open(stream, "a") as f:
            f.write(json.dumps({"ts": sminos.now(ms=True), "writer": sminos.writer_id(lead), "seq": 1, "kind": "say",
                                "from": "lead", "to": [{"session": worker, "alias": "worker"}],
                                "text": "approved"}) + "\n")
        self.agrees(lead, check=lambda st: (self.row(st, worker)["exchange"] or {}).get("text") == "approved")

        # An unannounced append before the beat (an older copy's: no poke) that moves the thread's in-charge line.
        path = sminos.writer_path(self.p, sminos.writer_id(worker))
        with open(path) as f:
            seq = max(json.loads(x)["seq"] for x in f if x.strip())
        with open(path, "a") as f:
            f.write(json.dumps({"ts": sminos.now(ms=True), "writer": sminos.writer_id(worker), "seq": seq + 1,
                                "session": worker, "kind": "in-charge", "text": "reviews the change",
                                "source": "set"}) + "\n")
        self.agrees(lead, check=lambda st: self.row(st, worker)["charge"] == "reviews the change")
        # And a rename (the engine's `/rename`: its record names the session anew).
        self.peer_set(worker_proc, name="reviewer")
        self.agrees(lead, check=lambda st: self.row(st, worker)["alias"] == "reviewer")

        # Stopped (its process ended, nothing written after it: the loop keeps its evidence through a grace, a
        # display does not), then retired.
        self.end(worker_proc)
        began = time.monotonic()
        self.agrees(lead, check=lambda st: self.row(st, worker)["state"] == "stopped")
        self.assertLess(time.monotonic() - began, 4.0, "its exit, not the grace's end")
        code, out = self.cli("retire", worker[:8])   # retired by hand, as its person's `sminos retire` does
        self.assertEqual(code, 0, out)
        self.agrees(lead, check=lambda st: self.row(st, worker)["state"] not in ("stopped", "idle"))

        # A thread on another machine: first a row from its request alone, then its member row from its log.
        far = str(uuid.uuid4())
        self.spawn(lead, far, alias="far", machine="mini")
        self.agrees(lead, check=lambda st: self.row(st, far) is not None)
        self.remote_events("mini", far, [{"kind": "joined", "alias": "far", "name_source": "user", "machine": "mini",
                                          "cwd": "/w", "worktree": "", "role": "", "seat": "", "by": "",
                                          "session_kind": "interactive"},
                                         {"kind": "state", "state": "working"}])
        self.agrees(lead, check=lambda st: self.row(st, far)["machine"] == "mini" and self.row(st, far)["state"])

        self.assertIsNone(self.file(idle), "a session that spawned nothing has no file")

        # The spawner stopping: its file goes.
        self.end(lead_proc)
        self.assertTrue(wait_for(lambda: self.file(lead) is None, 5), self.daemon_log())

    def test_a_thread_continued_under_another_session_and_ended_keeps_its_row_by_former_id(self):
        """The request names the session the thread started as; the row is its continuation's (the spawn's id is
        among its former ids), live and then ended."""
        lead, _ = self.opened("lead", charge="leads")
        old, old_proc = self.opened("handy", charge="owns the hand-off")
        self.spawn(lead, old, alias="handy")
        self.start_daemon()
        self.agrees(lead)
        new = str(uuid.uuid4())
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")
        with open(os.path.join(d, old + ".jsonl"), "a") as f:
            for r in ({"type": "assistant", "uuid": "h-" + old[:4], "message": {
                    "role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "ok"}]}},
                      {"type": "continued-in", "sessionId": old, "continuedInSessionId": new}):
                f.write(json.dumps(r) + "\n")
        self.end(old_proc)
        _, new_proc = self.session(kind="bg", sid=new, name="handyjob")
        self.peer_set(new_proc, nameSource="auto")
        self.transcript(new)
        s = self.agrees(lead, seconds=20, check=lambda st: self.row(st, new) is not None)
        self.assertEqual([t["session"] for t in s["threads"]], [new], "one row, the continuation's")
        self.close(new, new_proc)
        self.agrees(lead, seconds=20, check=lambda st: self.row(st, new)["state"] not in ("working", "idle"))


class Lifecycle(Rig):
    extra = {"SMINOS_THREADS_MARK_EVERY": "1", "SMINOS_WAITER_INJECT": "1"}

    def figures(self):
        """The producer's figures as of now (a pass asked, which writes the status file)."""
        st = os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")
        before = os.stat(st).st_mtime_ns
        sminos.sibling_module("sminos_projection").send_inject("sweep")
        wait_for(lambda: os.stat(st).st_mtime_ns != before, 10)
        return self.loop_figures().get("spawned", {})

    def test_a_title_its_in_charge_line_falls_back_to_reaches_the_file_by_the_beat(self):
        """A local row's in-charge line falls back to its transcript's title, which no fact of the loop's names:
        the beat looks at the transcripts of local rows."""
        lead, _ = self.opened("lead", charge="leads")
        worker, _ = self.session(name="w-derived")   # no name a person gave, no set line: its title stands in
        self.transcript(worker)
        self.reconcile()
        self.spawn(lead, worker)
        self.start_daemon()
        self.agrees(lead)
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")
        with open(os.path.join(d, worker + ".jsonl"), "a") as f:
            f.write(json.dumps({"type": "ai-title", "sessionId": worker, "aiTitle": "Reviewing the parser"}) + "\n")
        self.agrees(lead, seconds=10, check=lambda st: self.row(st, worker)["charge"])

    def test_written_only_when_its_answer_moved_and_the_mark_current(self):
        lead, _ = self.opened("lead", charge="leads")
        worker, _ = self.opened("worker", charge="works")
        self.spawn(lead, worker)
        self.start_daemon()
        self.agrees(lead)
        m = self.mark()
        self.assertEqual((m["v"], m["pid"], m["every"]), (TS.PROTOCOL, self.dproc.pid, 1.0))
        before = os.stat(TS.spawner_path(lead)).st_mtime_ns
        passed = m["pass"]
        by = self.figures()["by"]
        time.sleep(3)
        self.assertEqual(os.stat(TS.spawner_path(lead)).st_mtime_ns, before, "nothing moved: no write")
        f = self.figures()
        self.assertEqual((f["by"].get("beat"), f["by"].get("transcript")), (by.get("beat"), by.get("transcript")),
                         "and no beat's recompute: local rows wait for facts: %s" % f)
        self.assertGreater(self.mark()["pass"], passed, "and the mark stamped at each beat")

    def test_a_spawner_whose_threads_are_all_pruned_has_no_file(self):
        lead, _ = self.opened("lead", charge="leads")
        worker, _ = self.opened("worker", charge="works")
        rid = self.spawn(lead, worker)
        self.start_daemon()
        self.agrees(lead)
        os.unlink(os.path.join(os.environ["SMINOS_HOME"], "spawns", rid + ".json"))
        self.assertTrue(wait_for(lambda: self.file(lead) is None, 5), self.daemon_log())

    def test_a_local_rows_change_reaches_the_file_fast(self):
        """Item: a change that moves a local row reaches the file in under 1 s p95 (here bounded loosely, a loaded
        CI runner's; the bench reports the figure)."""
        lead, _ = self.opened("lead", charge="leads")
        worker, proc = self.opened("worker", charge="works")
        self.spawn(lead, worker)
        self.start_daemon(SMINOS_THREADS_MARK_EVERY="60")   # no beat in the window: facts alone
        self.agrees(lead)
        took = []
        for i in range(10):
            status = "busy" if i % 2 == 0 else "idle"
            before = self.row(self.file(lead)["status"], worker)["state"]
            began = time.monotonic()
            self.peer_set(proc, status=status)
            self.assertTrue(wait_for(lambda: self.row(self.file(lead)["status"], worker)["state"] != before, 10,
                                     step=0.01), "moved by its presence, not by a beat")
            took.append(time.monotonic() - began)
        took.sort()
        self.assertLess(took[-1], 3.0, took)

    def test_a_restart_in_place_is_a_new_epoch_and_every_file_written_again(self):
        scripts = os.path.join(self.home, "scripts")
        shutil.copytree(SCRIPTS, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        lead, _ = self.opened("lead", charge="leads")
        worker, _ = self.opened("worker", charge="works")
        self.spawn(lead, worker)
        import test_loop
        with mock.patch.object(test_loop, "CLI", os.path.join(scripts, "sminos.py")):
            proc = self.start_daemon()
        self.agrees(lead)
        epoch = self.mark()["epoch"]
        with open(os.path.join(scripts, "zz_m10_new.py"), "w") as f:
            f.write("# a script added: the code changed\n")
        self.assertTrue(wait_for(lambda: (self.mark() or {}).get("epoch") not in (None, epoch), 30),
                        self.daemon_log())
        self.assertEqual(self.mark()["pid"], proc.pid)
        self.assertTrue(wait_for(lambda: (self.file(lead) or {}).get("epoch") == self.mark()["epoch"], 10))


class Coverage(Rig):
    extra = {"SMINOS_THREADS_MARK_EVERY": "1", "SMINOS_WAITER_INJECT": "1"}

    def test_a_request_the_waiter_missed_is_found_by_the_coverage_pass(self):
        """A request written while the waiter heard nothing (a watch that died silently): no beat recomputes a
        local spawner, and the coverage pass (E6) finds the file, as it finds any write a hint missed."""
        lead, _ = self.opened("lead", charge="leads")
        worker, _ = self.opened("worker", charge="works")
        projection = sminos.sibling_module("sminos_projection")
        self.start_daemon()
        os.makedirs(os.path.join(os.environ["SMINOS_HOME"], "spawns"), exist_ok=True)
        time.sleep(0.5)
        projection.send_inject("deaf", 3.0)
        time.sleep(0.3)
        self.spawn(lead, worker)
        time.sleep(2.0)
        self.assertIsNone(self.file(lead), "missed by the waiter, and no beat for a local spawner")
        time.sleep(1.0)
        projection.send_inject("sweep")
        self.agrees(lead, seconds=10)


class NoReconcile(unittest.TestCase):
    def test_no_reconcile_is_the_calling_threads_own_and_nests(self):
        """daemon run's loop reads a display's rows under no_reconcile while its side thread reconciles channels:
        the flag is the thread's (sminos.reconciling)."""
        import threading
        seen = {}
        inside, done = threading.Event(), threading.Event()

        def other():
            inside.wait(5)
            seen["other"] = sminos.reconciling()
            done.set()
        t = threading.Thread(target=other)
        t.start()
        self.assertTrue(sminos.reconciling())
        with sminos.no_reconcile():
            with sminos.no_reconcile():
                self.assertFalse(sminos.reconciling())
            self.assertFalse(sminos.reconciling(), "nested: still inside the outer")
            inside.set()
            done.wait(5)
        t.join(5)
        self.assertTrue(seen["other"], "another thread still reconciles meanwhile")
        self.assertTrue(sminos.reconciling())


class TickLoop(Rig):
    def test_the_ticks_loop_withdraws_the_mark(self):
        lead, _ = self.opened("lead", charge="leads")
        worker, _ = self.opened("worker", charge="works")
        self.spawn(lead, worker)
        self.start_daemon()
        self.agrees(lead)
        self.stop_daemon(self.dproc)
        self.assertIsNotNone(self.mark(), "a stopped producer leaves its mark to age")
        e = dict(os.environ, SMINOS_DAEMON_LOOP="tick", SMINOS_SWEEP_EVERY="30")
        out = open(os.path.join(self.home, "tick.out"), "a")
        self.addCleanup(out.close)
        proc = subprocess.Popen([sys.executable, "-B", CLI, "daemon", "run", "--interval", "1"], env=e,
                                stdout=out, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop_daemon, proc)
        self.assertTrue(wait_for(lambda: self.mark() is None, 30), "withdrawn: %s" % self.daemon_log())


class FakeLoop:
    interval, sweep_every = 1.0, 60.0

    def __init__(self, live=()):
        self.deadlines = {}
        self.p = mock.Mock()
        self.p.sessions.live_of = lambda sids: {s: {"cwd": "/"} for s in sids if s in live}
        self.logs = mock.Mock(projects={})
        self.owner_thread = None

    def at(self, when, key):
        self.deadlines[key] = min(when, self.deadlines.get(key, when))


class ProducerSteps(unittest.TestCase):
    """The producer's obligations, its rows stubbed, over a temporary home."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="m10-")
        self.addCleanup(shutil.rmtree, self.home, True)
        os.makedirs(os.path.join(self.home, "daemon"))   # daemon run's own, made at its start
        env = mock.patch.dict(os.environ, {"SMINOS_HOME": self.home})
        env.start()
        self.addCleanup(env.stop)
        logged = mock.patch.object(TS.sminos, "daemon_log", lambda *a: None)
        logged.start()
        self.addCleanup(logged.stop)
        self.lead, self.worker = str(uuid.uuid4()), str(uuid.uuid4())
        self.loop = FakeLoop(live={self.lead})
        self.p = TS.Producer(self.loop)
        self.p.roll_every = 1e9   # the rolling pass is its own case's
        self.calls, self.failing, self.rows_local = [], False, True
        self.transcript = os.path.join(self.home, "t.jsonl")
        open(self.transcript, "w").close()
        self.paths = {}   # session → its transcript as sminos.transcript_path finds it (the worker's by default)
        found = mock.patch.object(TS.sminos, "transcript_path",
                                  lambda sid, fresh=False: self.paths.get(sid, self.transcript if sid == self.worker
                                                                          else ""))
        found.start()
        self.addCleanup(found.stop)
        self.compute_s = 0.0

        def rows(caller, cwd=None):
            self.calls.append(caller)
            if self.failing:
                raise OSError("no space")
            time.sleep(self.compute_s)
            return [{"session": t, "thread": None, "state": "idle", "local": self.rows_local,
                     "transcript": sminos.transcript_path(t) or None}
                    for s, t in self.p.requests.values() if s == caller]
        self.p.spawned = mock.Mock(rows=rows, PROTOCOL=1, STORE="spawns")

    def write_request(self, spawner=None, worker=None, rid="a" * 16):
        d = os.path.join(self.home, "spawns")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, rid + ".json")
        sminos.write_json(path, {"id": rid, "session": spawner or self.lead, "created": 1.0,
                                 "outcome": {"outcome": "started", "session": worker or self.worker}})
        return path

    def test_a_request_naming_no_session_id_names_no_file(self):
        """A spawner is a file's name (spawner_path): a request whose spawner is no whole session id is none."""
        os.makedirs(TS.status_dir(self.home))
        victim = os.path.join(self.home, "daemon", "victim.json")
        with open(victim, "w") as f:
            f.write("{}")
        self.write_request(spawner="../victim")
        self.p.begin()
        self.assertTrue(os.path.exists(victim))
        self.assertEqual(self.calls, [])

    def test_a_spawner_owed_again_waits_behind_the_one_owed_before_it(self):
        """The owed spawners are a FIFO across slices: one whose rows keep moving cannot hold another back."""
        other, worker2 = str(uuid.uuid4()), str(uuid.uuid4())
        self.loop.p.sessions.live_of = lambda sids: {s: {"cwd": "/"} for s in sids if s in (self.lead, other)}
        self.write_request()
        self.write_request(spawner=other, worker=worker2, rid="b" * 16)
        self.p.begin()
        self.calls.clear()
        self.compute_s = TS.SLICE * 1.5   # one computation fills a slice
        self.p.presence({self.worker})
        self.p.presence({worker2})
        self.p.step()
        self.p.presence({self.worker})   # the first one's rows moved again during its slice
        self.p.step()
        self.p.step()
        self.assertEqual(self.calls, [self.lead, other, self.lead])

    def test_a_child_its_origin_names_moves_its_spawner_while_no_row_shows_it(self):
        """A member that left (no row, no request) and came back: the spawner its origin names is owed by it."""
        child = str(uuid.uuid4())
        self.write_request()
        self.p.begin()
        self.p.origin(child, self.lead)
        self.p.step()
        self.calls.clear()
        self.p.presence({child})
        self.p.step()
        self.assertEqual(self.calls, [self.lead])

    def test_the_beat_sees_a_transcript_appear_and_a_newer_copy_chosen(self):
        self.paths[self.worker] = ""
        self.write_request()
        self.p.begin()
        self.calls.clear()
        self.p.due("mark")
        self.p.step()
        self.assertEqual(self.calls, [], "no transcript, nothing moved: nothing computed")
        self.paths[self.worker] = self.transcript
        self.p.due("mark")
        self.p.step()
        self.assertEqual(self.calls, [self.lead], "one appeared")
        newer = os.path.join(self.home, "elsewhere.jsonl")
        open(newer, "w").close()
        self.paths[self.worker] = newer   # the old copy untouched
        self.calls.clear()
        self.p.due("mark")
        self.p.step()
        self.assertEqual(self.calls, [self.lead], "another copy chosen")
        self.assertEqual(read(TS.spawner_path(self.lead, self.home))["status"]["threads"][0]["transcript"], newer)

    def drawn_as(self, read):
        """The rows stub served as a view of ours would have served them: the worker's title read as `read`."""
        if getattr(self, "read", "unset") == "unset":
            rows = self.p.spawned.rows

            def serving(caller, cwd=None):
                self.p.drawn[self.worker] = self.read
                return rows(caller, cwd)
            self.p.spawned.rows = serving
        self.read = read

    def beat_computes(self):
        self.calls.clear()
        self.p.due("mark")
        self.p.step()
        return list(self.calls)

    def test_a_title_read_before_its_transcript_moved_is_computed_again_at_the_beat(self):
        """The row's title is what the view read, which a view kept across slices read before this computation:
        the beat compares the transcript with the read the title came from, not with the file as the row was cut."""
        st = os.stat(self.transcript)
        self.drawn_as((self.transcript, st.st_size, st.st_mtime_ns))
        self.write_request()
        self.p.begin()
        self.assertEqual(self.beat_computes(), [], "the title read at the file as it is: nothing owed")
        # the kept view's read, older than the append, serves the next computation
        with open(self.transcript, "a") as f:
            f.write('{"type":"ai-title","aiTitle":"x"}\n')
        self.p.presence({self.worker})
        self.p.step()
        self.assertEqual(self.beat_computes(), [self.lead])

    def test_a_line_that_is_no_title_is_not_moved_by_its_transcript(self):
        """A working thread's transcript grows all the time; one whose line is no title is not the beat's."""
        self.drawn_as("-")
        self.write_request()
        self.p.begin()
        with open(self.transcript, "a") as f:
            f.write("{}\n")
        self.assertEqual(self.beat_computes(), [])

    def test_a_title_from_a_transcript_since_removed_is_computed_again_once(self):
        st = os.stat(self.transcript)
        self.drawn_as((self.transcript, st.st_size, st.st_mtime_ns))
        self.write_request()
        self.p.begin()
        self.paths[self.worker] = ""   # removed: the row has no path, the kept view's title came from the old one
        self.p.presence({self.worker})
        self.p.step()
        self.drawn_as(None)            # drawn again: no transcript, no title read
        self.assertEqual(self.beat_computes(), [self.lead])
        self.assertEqual(self.beat_computes(), [], "then settled")

    def test_titled_says_what_each_local_line_read(self):
        m = lambda sid, source, local=True: mock.Mock(session=sid, local=local, charge_source=source)
        a, b, c, d = (str(uuid.uuid4()) for _ in range(4))
        self.paths.update({a: self.transcript, b: self.transcript, c: ""})
        view = mock.Mock(members=[m(a, "title"), m(b, "set"), m(c, ""), m(d, "title", local=False)], ended=[])
        with mock.patch.dict(TS.sminos._TITLES, {a: ((self.transcript, 1, 2), ("", "t")),
                                                 c: (("/gone", 1, 2), ("", "old"))}):
            self.assertEqual(TS.Producer.titled(view, True), {a: (self.transcript, 1, 2), b: "-", c: None})
            self.assertEqual(TS.Producer.titled(view, False), {a: "-", b: "-", c: "-"})

    def test_a_session_the_engine_relocated_owes_every_spawner(self):
        import sminos_loop
        sid = str(uuid.uuid4())
        told = mock.Mock()
        loop = mock.Mock(launched={sid: "/before"}, _spawned_relocated=told, evidence_stale=False)
        loop.inputs.session.return_value = set()
        loop.inputs.read_seats.return_value = set()
        loop.inputs.peer_of = {}
        with mock.patch.object(sminos_loop.sminos, "launch_cwd", lambda s, fallback="": "/after"):
            sminos_loop.Loop.relocated(loop, {sid: {"cwd": "/after"}})
        self.assertEqual(told.call_count, 1, "a session the engine moved")
        sminos_loop.Loop.relocated(loop, {sid: {"cwd": "/after"}})
        self.assertEqual(told.call_count, 1, "and nothing when nothing moved")

    def test_the_rolling_pass_brings_every_spawner_round_within_its_interval_spread_across_beats(self):
        """Behind the facts, every spawner is computed again within ROLL_EVERY (an input of rows() no fact names
        is stale that long at most), a share of them a beat rather than all at one."""
        spawners = [str(uuid.uuid4()) for _ in range(6)]
        self.loop.p.sessions.live_of = lambda sids: {s: {"cwd": "/"} for s in sids}
        for i, s in enumerate(spawners):
            self.write_request(spawner=s, worker=str(uuid.uuid4()), rid="%016d" % i)
        self.p.begin()
        self.p.roll_every = self.p.mark_every * 3   # every spawner round within three beats
        seen, per_beat = set(), []
        for _ in range(3):
            got = self.beat_computes()
            per_beat.append(len(got))
            seen |= set(got)
        self.assertEqual(seen, set(spawners))
        self.assertEqual(per_beat, [2, 2, 2], "spread across the beats")
        for s in spawners[:5]:
            self.p.computed_at[s] = time.monotonic()   # moved by facts meanwhile
        got = self.beat_computes()
        self.assertEqual((len(got), spawners[5] in got), (2, True), "the one computed longest ago among the share")
        self.p.roll_every = 1e9
        self.p.computed_at[spawners[0]] = time.monotonic() - 2e9
        self.assertIn(spawners[0], self.beat_computes(), "and any not computed within the interval")
        ended = spawners[5]
        self.loop.p.sessions.live_of = lambda sids: {s: {"cwd": "/"} for s in sids if s != ended}
        self.p.computed_at[ended] = time.monotonic() - 2e9
        self.assertIn(ended, self.p.rolling(), "ended, its file still there: the pass's (its compute removes it)")
        self.p.presence({ended})
        self.p.step()
        self.assertIsNone(read(TS.spawner_path(ended, self.home)))
        self.p.computed_at[ended] = time.monotonic() - 2e9
        self.assertNotIn(ended, self.p.rolling(), "its file gone: no pass's (a request outlives its spawner)")

    def test_the_rolling_pass_keeps_its_bound_with_facts_off_the_beat(self):
        """The default periods, beats on time, each spawner also computed by facts at random moments: no spawner
        goes ROLL_EVERY without a computation, and the pass's share stays a batch of the fleet a beat."""
        import random
        rnd = random.Random(7)
        self.loop.p.sessions.live_of = lambda sids: {s: {"cwd": "/"} for s in sids}
        for n in (1, 2, 10, 13):
            p = TS.Producer(self.loop)
            spawners = [str(uuid.uuid4()) for _ in range(n)]
            p.known = set(spawners)
            clock = [1000.0]
            last = {s: clock[0] for s in spawners}
            p.computed_at = dict(last)
            worst, most = 0.0, 0
            with mock.patch.object(TS.time, "monotonic", lambda: clock[0]):
                for beat in range(200):
                    for s in spawners:   # facts between the beats
                        if rnd.random() < 0.1:
                            at = clock[0] + rnd.uniform(0, p.mark_every)
                            worst = max(worst, at - last[s])
                            last[s] = p.computed_at[s] = at
                    clock[0] += p.mark_every
                    taken = p.rolling()
                    most = max(most, len(taken))
                    for s in taken:
                        worst = max(worst, clock[0] - last[s])
                        last[s] = p.computed_at[s] = clock[0]
                    p.known = set(spawners)
            self.assertLessEqual(worst, p.roll_every, "n=%d" % n)
            batch = -(-n // TS.ROLL_BATCHES)
            self.assertLessEqual(most, max(2, 2 * batch), "n=%d: spread, %d at one beat" % (n, most))
            if n >= 10:
                self.assertLess(most, n, "n=%d: never every spawner at one beat" % n)

    def test_a_relocation_owes_every_spawner(self):
        self.write_request()
        self.p.begin()
        self.calls.clear()
        self.p.relocated()
        self.p.step()
        self.assertEqual(self.calls, [self.lead])

    def test_a_run_keeps_no_seat_read_of_its_own(self):
        """seats() is a new list at each draw: _seat_pids' entry for one drawn in a run is dropped with it."""
        kept = [{"current": None}]
        sminos._seat_pids(kept)   # the loop's own, which keep_resolution keeps
        self.addCleanup(sminos._SEAT_PIDS.pop, id(kept), None)
        rows = self.p.spawned.rows

        def drawing(caller, cwd=None):
            sminos._seat_pids([{"current": None}])
            return rows(caller, cwd)
        self.p.spawned.rows = drawing
        before = set(sminos._SEAT_PIDS)
        self.write_request()
        self.p.begin()
        self.assertEqual(set(sminos._SEAT_PIDS), before)

    def test_the_beat_computes_only_a_spawner_with_a_row_no_local_fact_covers(self):
        """The design session's ruling: a local row moves by facts (and the coverage pass); the beat recomputes a
        spawner only while it shows a thread on another machine or a row from its request alone."""
        self.write_request()
        self.p.begin()
        self.calls.clear()
        self.p.due("mark")
        self.p.step()
        self.assertEqual(self.calls, [], "local rows alone: the beat computes nothing")
        self.assertIsNotNone(read(TS.mark_path(self.home)), "and the mark is stamped all the same")
        self.rows_local = False
        self.p.presence({self.worker})
        self.p.step()
        self.calls.clear()
        self.p.due("mark")
        self.p.step()
        self.assertEqual(self.calls, [self.lead], "a remote row: recomputed at each beat")

    def test_only_the_spawners_a_fact_names_are_computed(self):
        path = self.write_request()
        self.p.begin()
        self.calls.clear()
        other = str(uuid.uuid4())
        self.p.fact("log", "/x/log/testhost.%s.jsonl" % other)
        self.p.presence({other})
        self.p.step()
        self.assertEqual(self.calls, [], "a stranger's write and presence move nothing")
        self.p.fact("log", "/x/log/testhost.%s~d1g35t.jsonl" % self.worker)
        self.p.step()
        self.assertEqual(self.calls, [self.lead], "a thread's audience stream moves its spawner")
        self.calls.clear()
        self.p.presence({self.worker})
        self.p.step()
        self.assertEqual(self.calls, [self.lead])
        self.calls.clear()
        self.p.fact("spawn", path)
        self.p.step()
        self.assertEqual(self.calls, [self.lead])

    def test_a_failure_is_retried_at_its_pace_whole_and_stamps_nothing(self):
        self.write_request()
        self.p.begin()
        marks = read(TS.mark_path(self.home))["pass"]
        self.failing = True
        self.p.presence({self.worker})
        self.p.step()
        n = len(self.calls)
        for _ in range(5):
            self.p.presence({self.worker})
            self.p.step()
        self.assertEqual(len(self.calls), n, "held until the retry")
        time.sleep(0.01)
        self.p.due("mark")
        self.p.step()
        self.assertEqual(read(TS.mark_path(self.home))["pass"], marks, "no mark while owed")
        self.failing = False
        self.p.due("retry")
        self.p.step()
        self.assertGreater(read(TS.mark_path(self.home))["pass"], marks, "stamped once current")
        self.assertFalse(self.p.owed_now())

    def test_a_spawner_no_longer_live_loses_its_file(self):
        self.write_request()
        self.p.begin()
        self.assertIsNotNone(read(TS.spawner_path(self.lead, self.home)))
        self.loop.p.sessions.live_of = lambda sids: {}
        self.p.presence({self.lead})
        self.p.step()
        self.assertIsNone(read(TS.spawner_path(self.lead, self.home)))

    def test_withdraw_removes_the_mark(self):
        os.makedirs(TS.status_dir(self.home))
        with open(TS.mark_path(self.home), "w") as f:
            f.write("{}")
        TS.withdraw(self.home)
        self.assertFalse(os.path.exists(TS.mark_path(self.home)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
