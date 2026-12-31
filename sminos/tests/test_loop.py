#!/usr/bin/env python3
"""`daemon run` on the projection (sminos_loop), M3 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md: item 9's
parts `daemon run` owns and item 4's local delivery, on a real `daemon run`
(the switched path, never a shadow).

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test
(test_threads.Machine); sessions are `sleep` processes with engine records
and inbox stand-ins; the daemon runs with a short --interval.
Run: python3 -B sminos/tests/test_loop.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import signal
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import SCRIPTS, sminos, threads  # noqa: E402
from test_threads_stopped import Rig, wait_for  # noqa: E402
from seat_fixture import seed_seat  # noqa: E402
import test_wake_seat  # noqa: E402
import test_words_asks  # noqa: E402

CLI = os.path.join(SCRIPTS, "sminos.py")
REFUSING = os.path.join(HERE, "refusing_inbox.py")
INBOX = os.path.join(HERE, "inbox_standin.py")
BIG = "x" * 400000   # past a unix socket's buffer: a refused frame fails in the sender's sendall


class DaemonRun:
    """`daemon run` on the projection over a test's home (a mixin: any machine rig)."""

    interval = 1.0
    extra = {}

    def start_daemon(self, **env):
        e = dict(os.environ)
        e.update({"SMINOS_SWEEP_EVERY": "30", "SMINOS_DERIVE_EVERY": "0", **self.extra, **env})
        self.dlog = open(os.path.join(self.home, "daemon.out"), "a")
        self.addCleanup(self.dlog.close)
        proc = subprocess.Popen([sys.executable, "-B", CLI, "daemon", "run", "--interval", str(self.interval)],
                                env=e, stdout=self.dlog, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop_daemon, proc)
        status = os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")
        # This daemon's start: a daemon killed before it (SIGKILL) leaves its own status file behind.
        self.assertTrue(wait_for(lambda: self.loop_figures(status, pid=proc.pid).get("startMs") is not None, 60),
                        "the loop started: %s" % self.daemon_log())
        self.dproc = proc
        return proc

    def loop_figures(self, status=None, pid=None):
        status = status or os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")
        try:
            with open(status) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return {}
        if pid is not None and d.get("pid") != pid:
            return {}
        return d.get("loop") or {}

    def stop_daemon(self, proc, sig=signal.SIGTERM):
        if proc.poll() is None:
            proc.send_signal(sig)
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    def daemon_log(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
                return f.read()[-3000:]
        except OSError:
            return ""


class Daemon(DaemonRun, Rig):
    """Rig, with `daemon run` on the projection over its home."""

    def append_say(self, sender, to, text):
        """An addressed `say` written to the log the way an older copy's (or the uplink's) write lands: appended,
        with no delivery of its own; this copy's _append pokes it."""
        e = {"kind": "say", "session": sender, "from": "s-" + sender[:4], "to": [{"session": to}], "text": text}
        return sminos._append(self.p, sminos.writer_id(sender), [e])

    def received(self, sid, text):
        return any(text in c for c in self.inbox(sid))

    def refusing(self, sid, proc):
        """The session's inbox refuses every frame from now (refusing_inbox.py); [refused count file]."""
        sock = os.path.join(self.home, "r-%s.sock" % sid[:8])
        count = sock + ".count"
        open(count, "a").close()
        server = subprocess.Popen([sys.executable, "-B", REFUSING, sock, count])
        self.addCleanup(lambda: (server.kill(), server.wait()))
        wait_for(lambda: sminos.socket_ok(sock))
        self.peer_set(proc, messagingSocketPath=sock)
        return server, count

    def answering(self, sid, proc):
        """The session's inbox answers again (inbox_standin.py)."""
        sock = os.path.join(self.home, "a-%s.sock" % sid[:8])
        self.inboxes[sid] = sock + ".received"
        open(self.inboxes[sid], "a").close()
        server = subprocess.Popen([sys.executable, "-B", INBOX, sock, self.inboxes[sid]])
        self.addCleanup(lambda: (server.kill(), server.wait()))
        wait_for(lambda: sminos.socket_ok(sock))
        self.peer_set(proc, messagingSocketPath=sock)

    def attempts_of(self, sid, writer):
        return sminos.delivered_load(self.p, sid).get(writer, {}).get("attempts", 0)

    def settled_of(self, sid, writer):
        return sminos.delivered_load(self.p, sid).get(writer, {}).get("settled", 0)


class LocalDelivery(Daemon):

    def test_an_appended_say_reaches_its_local_recipient_within_the_budget(self):
        a, _ = self.opened(name="alpha", inbox=True)
        b, _ = self.opened(name="beta", inbox=True)
        self.start_daemon()
        times = []
        for i in range(20):
            t0 = time.time()
            self.append_say(a, b, "hello %d" % i)
            self.assertTrue(wait_for(lambda: self.received(b, "hello %d" % i), 10, step=0.002), self.daemon_log())
            times.append(time.time() - t0)
        times.sort()
        print("local delivery p50 %.1f ms, p95 %.1f ms, max %.1f ms" % (
            1000 * times[len(times) // 2], 1000 * times[int(len(times) * 0.95) - 1], 1000 * times[-1]),
            file=sys.stderr)


    def test_an_older_copys_nudge_only_send_reaches_its_local_recipient(self):
        """An older copy writes no poke: its say is a line appended to a writer file that exists, and a touch of
        daemon/nudge (its nudge_daemon). The nudge's writer pass over the writers' stat keys finds the line
        (sminos_projection's _nudged): item 6's mixed-version latency, near today's tick on a nudge."""
        a, _ = self.opened(name="alpha", inbox=True)
        b, _ = self.opened(name="beta", inbox=True)
        self.append_say(a, b, "first")   # the writer's file, made by this copy
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.received(b, "first"), 10), self.daemon_log())
        writer = sminos.writer_id(a)
        path = sminos.writer_path(self.p, writer)
        nudge = os.path.join(os.environ["SMINOS_HOME"], "daemon", "nudge")
        times = []
        for i in range(10):
            with open(path) as f:
                seq = sum(1 for line in f if line.strip()) + 1
            e = {"ts": sminos.now(), "writer": writer, "seq": seq, "kind": "say", "session": a, "from": "s-alpha",
                 "to": [{"session": b}], "text": "older %d" % i}
            t0 = time.time()
            with open(path, "a") as f:
                f.write(json.dumps(e) + "\n")
            with open(nudge, "a"):
                pass
            os.utime(nudge)
            self.assertTrue(wait_for(lambda: self.received(b, "older %d" % i), 10, step=0.002), self.daemon_log())
            times.append(time.time() - t0)
            time.sleep(0.6)   # past the writer pass's spacing (NUDGE_PASS_MIN): each send its own pass
        times.sort()
        print("an older copy's nudge-only send: p50 %.1f ms, max %.1f ms" % (
            1000 * times[len(times) // 2], 1000 * times[-1]), file=sys.stderr)
        self.assertLess(times[-1], 2.0, "near today's: a tick on the nudge")


class WaiterWithoutKernel(Daemon):
    """A waiter whose kernel interface cannot be had at the start (a descriptor or instance limit; injected here:
    SMINOS_WAITER_INJECT=1 and daemon/inject-no-waiter) runs without it: coverage degraded and said so, its pass
    every BLIND_EVERY, so a say no hint and no poke announces is delivered within that; once the kernel interface
    can be had the loop restarts in place onto it and coverage is full again."""

    def report(self):
        try:
            with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def status(self):
        return subprocess.run([sys.executable, "-B", CLI, "daemon", "status"], capture_output=True, text=True,
                              timeout=60).stdout

    def raw_say(self, sender, to, text):
        """An addressed say appended to the sender's writer file, with no poke and no nudge."""
        writer = sminos.writer_id(sender)
        path = sminos.writer_path(self.p, writer)
        with open(path) as f:
            seq = sum(1 for line in f if line.strip()) + 1
        e = {"ts": sminos.now(), "writer": writer, "seq": seq, "kind": "say", "session": sender, "from": "s-x",
             "to": [{"session": to}], "text": text}
        with open(path, "a") as f:
            f.write(json.dumps(e) + "\n")

    def test_degraded_delivered_at_the_pass_then_full_once_it_can_be_had(self):
        sys.path.insert(0, SCRIPTS)
        import sminos_projection as P
        a, _ = self.opened(name="alpha", inbox=True)
        b, _ = self.opened(name="beta", inbox=True)
        self.append_say(a, b, "first")   # the writer's file, made by this copy
        hook = os.path.join(os.environ["SMINOS_HOME"], "daemon", P.INJECT_NO_WAITER)
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        open(hook, "a").close()
        proc = self.start_daemon(SMINOS_WAITER_INJECT="1")
        r = self.report()
        self.assertEqual(r["coverage"], "degraded", r)
        self.assertTrue(r["why"][0].startswith("the waiter failed: "), r["why"])
        self.assertEqual(r["sweepEvery"], P.BLIND_EVERY, "its pass runs at the blind cadence")
        out = self.status()
        self.assertIn("coverage degraded (the waiter failed: ", out)
        self.assertTrue(wait_for(lambda: self.received(b, "first"), 2 * P.BLIND_EVERY + 5), self.daemon_log())
        times = []
        for i in range(2):
            t0 = time.time()
            self.raw_say(a, b, "unannounced %d" % i)
            self.assertTrue(wait_for(lambda: self.received(b, "unannounced %d" % i), 2 * P.BLIND_EVERY + 5),
                            self.daemon_log())
            times.append(time.time() - t0)
        print("without a kernel waiter, an unannounced say: %s s" % ", ".join("%.2f" % t for t in times),
              file=sys.stderr)
        self.assertLess(max(times), P.BLIND_EVERY + 3.0, "within the pass's cadence (and slack for a loaded host)")
        epoch = r["epoch"]
        os.unlink(hook)
        self.assertTrue(wait_for(lambda: self.report().get("epoch") not in (None, epoch)
                                 and self.report().get("coverage") == "full"
                                 and (self.report().get("loop") or {}).get("startMs") is not None, 60),
                        "%s\n%s" % (self.report(), self.daemon_log()))
        self.assertIsNone(proc.poll(), "the same daemon run, restarted in place")
        self.assertEqual(self.report()["pid"], proc.pid)
        self.assertIn("coverage full", self.status())
        self.append_say(a, b, "after")
        self.assertTrue(wait_for(lambda: self.received(b, "after"), 10), self.daemon_log())


class RetiredLevers(Daemon):
    """A service installed before M9 can carry a retired lever in its environment: `daemon run` says once that
    it no longer reads them and runs on the projection all the same (sminos_daemon.RETIRED_LEVERS)."""

    def test_a_service_environment_naming_a_retired_lever_runs_on_the_projection(self):
        a, _ = self.opened(name="alpha", inbox=True)
        b, _ = self.opened(name="beta", inbox=True)
        # start_daemon waits for the loop's start in daemon/waiter.json: the projection's loop, not the tick's.
        self.start_daemon(SMINOS_DAEMON_LOOP="tick", SMINOS_UPLINK_LOOP="poll", SMINOS_THIN="0")
        said = "SMINOS_DAEMON_LOOP, SMINOS_UPLINK_LOOP, SMINOS_THIN in its environment, no longer read"
        with open(os.path.join(os.environ["SMINOS_HOME"], "daemon.log")) as f:
            log = f.read()
        self.assertEqual(log.count(said), 1, log[-3000:])
        self.append_say(a, b, "hello")
        self.assertTrue(wait_for(lambda: self.received(b, "hello"), 10), self.daemon_log())
        sock = os.path.join(os.environ["SMINOS_HOME"], "daemon", "cli.sock")
        self.assertTrue(wait_for(lambda: os.path.exists(sock), 30), "the executor started: %s" % self.daemon_log())


class Obligations(Daemon):
    """Item 9's parts `daemon run` owns (E5)."""

    def test_a_blocked_recipient_delays_no_unrelated_delivery(self):
        a, _ = self.opened(name="alpha", inbox=True)
        b, _ = self.opened(name="beta", inbox=True)
        c, _ = self.opened(name="gamma", inbox=True)
        self.start_daemon()
        open(self.inboxes[b] + ".hold", "w").close()   # beta's inbox takes the frame and never closes: 5 s a push
        self.addCleanup(lambda: os.path.exists(self.inboxes[b] + ".hold") and os.unlink(self.inboxes[b] + ".hold"))
        self.append_say(a, b, "to the blocked")
        self.assertTrue(wait_for(lambda: os.path.exists(self.inboxes[b] + ".held"), 10), "beta's push holds")
        times = []
        for i in range(20):
            t0 = time.time()
            self.append_say(a, c, "unrelated %d" % i)
            self.assertTrue(wait_for(lambda: self.received(c, "unrelated %d" % i), 10, step=0.002))
            times.append(time.time() - t0)
        times.sort()
        print("unrelated delivery while a push hangs: p50 %.1f ms, max %.1f ms" % (
            1000 * times[len(times) // 2], 1000 * times[-1]), file=sys.stderr)
        # Item 4's budget is of a machine to itself: beside other suites one or two may wait for a processor.
        self.assertLess(times[len(times) * 3 // 4 - 1], 0.05, "item 4's local budget, while beta's push hangs: %r" % times)
        self.assertLess(times[-1], 1.0, "and none waits for beta's push, 5 s: %r" % times)
        os.unlink(self.inboxes[b] + ".hold")

    def test_hints_never_count_a_retry_and_an_outage_spends_no_budget(self):
        """A failed push is tried again only at its retry deadline: a flood of unrelated writes to the same
        project (each a turn of it) and of nudges counts nothing. Without deliver_next's `paced` every turn
        would count an attempt. The recipient back after the outage gets its message."""
        a, _ = self.opened(name="alpha", inbox=True)
        b, bproc = self.opened(name="beta", inbox=True)
        c, _ = self.opened(name="gamma", inbox=True)
        _, refused = self.refusing(b, bproc)
        sminos.sibling_module("sminos_policy").write({"check_arrival": False})   # a flood is held back otherwise
        self.start_daemon()
        writer = sminos.writer_id(a)
        self.append_say(a, b, "big " + BIG)
        self.assertTrue(wait_for(lambda: self.attempts_of(b, writer) >= 1, 10), self.daemon_log())
        began, turns = time.time(), 0
        while time.time() - began < 6:
            self.append_say(a, c, "flood %d" % turns)   # a turn of the project each
            sminos.nudge_daemon()
            turns += 1
            time.sleep(0.05)
        self.assertTrue(wait_for(lambda: self.received(c, "flood %d" % (turns - 1)), 10))
        got = self.attempts_of(b, writer)
        self.assertGreaterEqual(turns, 60)
        self.assertEqual(self.settled_of(b, writer), 0, "not given up: %d attempts over %d turns" % (got, turns))
        # One at the start, one each interval (1 s) after: 6 s gives about 7, never one a turn.
        self.assertLessEqual(got, 9, "%d attempts over %d turns" % (got, turns))
        self.assertGreaterEqual(got, 3, "retried at its pace")
        self.answering(b, bproc)
        self.assertTrue(wait_for(lambda: self.received(b, "big "), 15), self.daemon_log())
        self.assertLess(self.attempts_of(b, writer) or 0, sminos.DELIVERY_ATTEMPTS)

    def test_restart_reconstructs_a_failed_delivery_and_completes_it(self):
        a, _ = self.opened(name="alpha", inbox=True)
        b, bproc = self.opened(name="beta", inbox=True)
        self.refusing(b, bproc)
        proc = self.start_daemon()
        writer = sminos.writer_id(a)
        self.append_say(a, b, "big " + BIG)
        self.assertTrue(wait_for(lambda: self.attempts_of(b, writer) >= 1, 10))
        self.stop_daemon(proc, signal.SIGKILL)
        self.answering(b, bproc)
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.received(b, "big "), 15), self.daemon_log())
        self.assertEqual(sum(1 for x in self.inbox(b) if "big " in x), 1, "once")


class FirstSight(Daemon):

    def test_a_project_first_seen_under_a_live_session_is_registered_and_its_session_joined(self):
        """No registration names it and no seat: the live record alone (the tick's map_sessions) admits it to
        the loop's known projects before its first full turn."""
        self.start_daemon()
        other = self.repo("other")
        q = sminos.resolve_project(other)
        sid, _ = self.session(root=other, name="newcomer")

        def joined():
            sminos.forget_caches()
            return os.path.exists(os.path.join(q.home, "project.json")) and \
                [e for e in sminos.log_read(q) if e.get("kind") == "joined" and e.get("session") == sid]
        self.assertTrue(wait_for(joined, 10), self.daemon_log())


class Quiet(Daemon):
    """Its status file is written at each of the waiter's passes (every 2 s here), the loop's pass, with its
    backstop, as often."""

    extra = {"SMINOS_SWEEP_EVERY": "2"}

    def figures_next(self):
        """The loop's figures at the status file's next write."""
        seen = self.loop_figures()
        wait_for(lambda: self.loop_figures() != seen, 10)
        return self.loop_figures()

    def test_a_quiet_machine_runs_no_turn(self):
        """Nothing said, nothing moving: a window of the loop's figures holds no turn (a clean scope stays
        unscheduled, the pass's backstop finds nothing owed, and the loop's own reads and writes tell it
        nothing)."""
        for name in ("alpha", "beta", "gamma"):
            self.opened(name=name, inbox=True)
        self.start_daemon()
        time.sleep(3)   # the start's own turns, and what they wrote, past
        before = self.figures_next()
        time.sleep(10)
        after = self.figures_next()
        turns = after.get("turns", 0) - before.get("turns", 0)
        print("a quiet window: %d turns, %d batches, the backstop %s ms" % (
            turns, after.get("batches", 0) - before.get("batches", 0), after.get("backstopMs")), file=sys.stderr)
        self.assertGreater(after.get("batches", 0), before.get("batches", 0), "the window was read")
        self.assertLessEqual(turns, 1, "%r → %r" % (before, after))

    def test_a_release_mark_long_past_its_expiry_costs_no_turn_while_its_process_runs(self):
        """The bench's quiet churn: a project with a release mark the listing never ends (its process runs, or
        it is lane A) took a turn a pass, each re-arming the next; its expiry is a deadline only while ahead."""
        sid, _ = self.opened(name="alpha", inbox=True)
        self.opened(name="beta", inbox=True)
        self.assertIsNotNone(sminos.records_module().set_released(sid, True, at="2000-01-01T00:00:00.000Z"))
        self.start_daemon()
        time.sleep(3)
        before = self.figures_next()
        time.sleep(10)
        after = self.figures_next()
        turns = after.get("turns", 0) - before.get("turns", 0)
        print("a quiet window with an old release mark: %d turns" % turns, file=sys.stderr)
        self.assertLessEqual(turns, 1, "%r → %r" % (before, after))


class Mirrored(Daemon):
    """A mirrored project: another machine reads its states, so they are published."""

    def setUp(self):
        super().setUp()
        bare = os.path.join(self.home, "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        with open(os.path.join(self.root, ".smns"), "w") as f:
            json.dump({"project": "p-mirrored", "name": "mirrored", "remote": bare}, f)
        self.p = self.project_of(self.root)
        self.assertTrue(self.p.remote, "a mirrored project: another machine reads its states")

    def states(self, sid):
        return [e["state"] for e in self.own(sid) if e["kind"] == "state"]


class Durations(Mirrored):
    """A state word's hold, and the stop's grace: durations, and nothing durable from what is not absence."""

    extra = {"SMINOS_STATE_HOLD": "2"}

    def test_the_first_state_at_once_and_a_later_one_after_its_hold(self):
        a, proc = self.live(name="alpha")
        self.transcript(a)
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.states(a), 10), "the first word, at once: %s" % self.daemon_log())
        first = self.states(a)[-1]
        t0 = time.time()
        self.peer_set(proc, status="busy" if first != "busy" else "idle")
        self.assertTrue(wait_for(lambda: len(self.states(a)) >= 2, 15), self.daemon_log())
        took = time.time() - t0
        self.assertGreaterEqual(took, 1.8, "held for STATE_HOLD (2 s) first")
        self.assertLess(took, 6)

    def test_a_held_word_survives_a_restart(self):
        a, proc = self.live(name="alpha")
        self.transcript(a)
        d = self.start_daemon()
        self.assertTrue(wait_for(lambda: self.states(a), 10))
        self.peer_set(proc, status="busy" if self.states(a)[-1] != "busy" else "idle")
        time.sleep(0.8)
        self.stop_daemon(d, signal.SIGKILL)
        self.start_daemon()
        self.assertTrue(wait_for(lambda: len(self.states(a)) >= 2, 15), "published after its hold, kept across")


class Flips(Mirrored):
    """A busy/idle flip of a live member costs that session alone (E3: a flip does not rebuild a project): its
    state candidate and its hold, no full turn and no whole-log read."""

    extra = {"SMINOS_STATE_HOLD": "0.5", "SMINOS_SWEEP_EVERY": "1"}   # each pass writes the loop's figures

    def test_a_flip_gives_no_full_turn_and_no_whole_log_read(self):
        a, proc = self.live(name="alpha")
        b, _ = self.live(name="beta")
        for sid in (a, b):
            self.transcript(sid)
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.states(a) and self.states(b), 15), self.daemon_log())

        def settled():
            f1 = self.loop_figures()
            time.sleep(1.5)
            f2 = self.loop_figures()
            return (f1.get("full"), f1.get("whole")) == (f2.get("full"), f2.get("whole")) and not f2.get("owed")
        self.assertTrue(wait_for(settled, 30), "the start's turns done: %s" % self.loop_figures())
        before = self.loop_figures()
        status, published = self.states(a)[-1], len(self.states(a))
        for _ in range(4):
            status = "busy" if status != "busy" else "idle"
            self.peer_set(proc, status=status)
            time.sleep(1.2)
        self.assertTrue(wait_for(lambda: self.states(a)[-1] == status, 10), "the last flip published")
        time.sleep(1.0)
        after = self.loop_figures()
        self.assertGreaterEqual(len(self.states(a)) - published, 4, "each flip's word published")
        self.assertGreater(after["turns"], before["turns"], "the figures read are the flips' own")
        # The pass's rolling whole reconciliation (one project in RESOLVE_WHOLE a pass, here a pass a second)
        # is no flip's: its full turns, and what they read whole, are left out.
        rolled = after.get("rolled", 0) - before.get("rolled", 0)
        self.assertEqual(after["full"] - before["full"], rolled,
                         "flips gave full turns: before %s after %s" % (before, after))
        self.assertLessEqual(after["whole"] - before["whole"], rolled,
                             "flips read the log whole: before %s after %s" % (before, after))
        self.assertGreaterEqual(after.get("scoped", 0) - before.get("scoped", 0), 4, "each flip's turn its own")


class ReturnedWithinTheGrace(Daemon):
    """A thread retired as its process ended and reopened before the daemon's grace for that process was over."""

    extra = {"SMINOS_ABSENT_GRACE": "60"}

    def test_a_reopened_thread_rejoins_by_the_daemon_alone(self):
        a, proc = self.opened(name="alpha")
        self.start_daemon()
        rec = json.load(open(self.peer_path(proc.pid)))
        self.end(proc)
        code, out = self.cli("retire", "alpha#" + a[:8])
        self.assertEqual(code, 0, out)
        self.assertEqual([e["kind"] for e in self.own(a) if e["kind"] in ("joined", "retired")], ["joined", "retired"])
        new = subprocess.Popen(["sleep", "600"])
        self.procs.append(new)
        with open(self.peer_path(new.pid), "w") as f:
            json.dump(dict(rec, pid=new.pid), f)
        self.assertTrue(wait_for(lambda: [e["kind"] for e in self.own(a) if e["kind"] in ("joined", "retired")][-1]
                                 == "joined", 20), self.daemon_log())


class NoDurableEffect(Daemon):
    """None of these produces a stop mark, an end or a retirement (item 9, E2): checked on the thread records and
    the log, not on member rows."""

    extra = {"SMINOS_SWEEP_EVERY": "4"}

    def quiet_for(self, tid, sid, seconds):
        end = time.time() + seconds
        while time.time() < end:
            t = threads.get(tid) or {}
            self.assertFalse(t.get("stopped"), "no stop mark: %s" % self.daemon_log())
            self.assertFalse(threads.record_ended(t))
            self.assertFalse([e for e in self.own(sid) if e["kind"] == "retired"], "no retirement")
            time.sleep(0.2)

    def test_a_resume_within_the_grace(self):
        a, proc = self.opened(name="alpha")
        tid = threads.stamp(a)
        self.start_daemon()
        rec = json.load(open(self.peer_path(proc.pid)))
        self.end(proc)   # its process gone, its record with it
        new = subprocess.Popen(["sleep", "600"])
        self.procs.append(new)
        with open(self.peer_path(new.pid), "w") as f:
            json.dump(dict(rec, pid=new.pid), f)   # resumed in another process, within the grace (2 s)
        self.quiet_for(tid, a, 5)

    def test_overlapping_holders(self):
        a, proc = self.opened(name="alpha")
        tid = threads.stamp(a)
        rec = json.load(open(self.peer_path(proc.pid)))
        second = subprocess.Popen(["sleep", "600"])
        self.procs.append(second)
        with open(self.peer_path(second.pid), "w") as f:
            json.dump(dict(rec, pid=second.pid), f)
        self.start_daemon()
        self.end(proc)   # one holder exits; the other still holds the session
        self.quiet_for(tid, a, 5)

    def test_an_unreaped_zombie(self):
        a, proc = self.opened(name="alpha")
        tid = threads.stamp(a)
        self.start_daemon()
        proc.kill()   # never waited for: a zombie of this process, which kill(0) still answers
        self.quiet_for(tid, a, 6)
        proc.wait()   # reaped: its absence is positive now, and the pass (4 s) finds it
        self.assertTrue(wait_for(lambda: (threads.get(tid) or {}).get("stopped"), 20), self.daemon_log())

    def test_a_torn_record_replaced_through_the_grace(self):
        a, proc = self.opened(name="alpha")
        tid = threads.stamp(a)
        self.start_daemon()
        path = self.peer_path(proc.pid)
        whole = open(path).read()
        with open(path, "w") as f:
            f.write(whole[:len(whole) // 2])   # torn, for longer than the grace
        self.quiet_for(tid, a, 6)
        with open(path, "w") as f:
            f.write(whole)
        self.quiet_for(tid, a, 2)

    def test_a_same_pid_clear_ends_nothing_of_the_new_session(self):
        a, proc = self.opened(name="alpha")
        self.start_daemon()
        new = "11111111-2222-4333-8444-555555555555"
        self.peer_set(proc, sessionId=new)   # the engine's /clear: the same process, another session
        self.assertTrue(wait_for(lambda: [e for e in self.own(new) if e["kind"] == "joined"], 10),
                        "the new session joined: %s" % self.daemon_log())
        end = time.time() + 5
        while time.time() < end:
            self.assertFalse([e for e in self.own(new) if e["kind"] == "retired"], "the new session stays")
            t = threads.thread_of(new)
            self.assertFalse((t or {}).get("stopped"))
            time.sleep(0.2)


class SheetAnswers(DaemonRun, test_wake_seat.Wakers):
    def setUp(self):
        super().setUp()
        self.sheet = sminos.sibling_module("sminos_sheet")
        self.daemon = sminos.daemon_module()
        os.makedirs(os.path.join(sminos.root(), "daemon"), exist_ok=True)

    def questions(self, sid):
        step = self.sheet.STEP()
        at = sminos.now(ms=True)
        state, *_ = step.apply(None, b"", {"event": "start", "start": {"source": "startup"}}, at, sid)
        call = {"callId": "toolu_q", "asker": "main", "withdraw": [],
                "entries": [{"entry": {"question": q}, "captures": []} for q in ("Which?", "When?")]}
        state, *_ = step.apply(state, b"", {"event": "call", "call": call}, at, sid, {"name": "test"})
        os.makedirs(self.sheet.record_dir(sid), exist_ok=True)
        sminos.write_json(os.path.join(self.sheet.record_dir(sid), "state.json"), state)

    def put(self, sid, kind="answer", n=1, press=False):
        line = {"v": 1, "by": "cli", "kind": kind, "key": "%s-key-%d" % (kind, n)}
        if kind == "retract":
            line.update(target="answer-key-%d" % n)
        else:
            line.update(id="q%d" % n, revision=1)
        if kind == "answer":
            line.update(text="yes")
        if press:
            question = self.sheet.snapshot(sid)[0]["questions"][n - 1]
            line.update(press={"at": sminos.now(ms=True)}, by="desk",
                        bound={"id": line["id"], "revision": 1, "digest": self.sheet.question_digest(question)})
        result = self.sheet.put(sid, (json.dumps(line) + "\n").encode())
        self.assertEqual(result["results"][0]["state"], "queued")

    def test_queued_answer_wakes_once_even_after_restart_and_another_answer_wakes_again(self):
        _, sid = self.human_thread()
        self.questions(sid)
        proc = self.start_daemon()
        self.put(sid, press=True)
        self.assertTrue(wait_for(lambda: self.record(sid) is not None, 10), self.daemon_log())
        self.stop_daemon(proc)
        self.assertEqual(len(self.resumes(sid)), 1, self.daemon_log())
        self.stop(sid)
        # Its module never started, then a start applied it but didn't deliver it. Neither gives another wake.
        self.daemon._SHEETS.clear()
        self.daemon.sheet_pass()
        out = self.sheet.run_step(sid, json.dumps({"event": "start", "start": {"source": "resume"}}))
        self.assertTrue(out["view"]["ready"][0]["wakes"])
        self.daemon.sheet_pass()
        self.assertEqual(len(self.resumes(sid)), 1)
        self.assertIn("gave up waking", self.daemon_log())
        self.put(sid, n=2)
        self.daemon.sheet_pass(nudged=True)
        self.assertEqual(len(self.resumes(sid)), 2, self.daemon_log())
        self.assertIsNone(sminos.wake_line_for(self.record(sid), sid),
                          "the next unrelated message must not claim it woke the session")

    def test_a_clear_left_the_old_thread_joined_but_its_answers_are_for_removal(self):
        _, sid = self.human_thread()
        self.questions(sid)
        rec = self.sheet.record_dir(sid)
        identity = self.sheet.record_identity(rec, mint=True)
        note = sminos.cleared_note_path(4242001)
        witness = os.path.splitext(note)[0] + ".sheet"
        os.makedirs(os.path.dirname(note), exist_ok=True)
        with open(witness, "w") as f:
            f.write(self.sheet.identity_text(identity))
        sminos.write_json(note, {"session_id": sid, "reason": "clear"})
        self.put(sid)
        self.assertIs(self.daemon._cleared_sheet(sid, os.stat(note).st_mtime, identity), True)
        self.daemon.sheet_pass()
        self.assertEqual(self.resumes(sid), [])
        with open(witness, "w") as f:
            f.write("unreadable")
        self.daemon.sheet_pass()
        self.assertEqual(self.resumes(sid), [], "an unreadable witness defers the wake")
        with open(witness, "w") as f:
            f.write(self.sheet.identity_text((*identity[:2], "a" * 32)))
        self.daemon.sheet_pass()
        self.assertEqual(len(self.resumes(sid)), 1, "a different record is not the one cleared")

    def test_a_terminal_took_over_a_release_and_stopped_before_its_inbox_answered(self):
        _, sid = self.human_thread()
        self.questions(sid)
        self.put(sid)
        records = sminos.records_module()
        self.assertTrue(records.set_controller(sid, "B"))
        self.assertTrue(records.set_released(sid, True))
        self.daemon.sheet_pass()
        self.assertEqual(self.resumes(sid), [])
        self.assertTrue(records.set_controller(sid, "A"))
        self.assertIsNotNone(sminos.release_module().holding(sid))
        self.assertIsNone(sminos.release_module().mark_of(sid))
        self.daemon.sheet_pass()
        self.assertEqual(len(self.resumes(sid)), 1, self.daemon_log())

    def test_no_wake_for_a_dismissal_or_a_retracted_answer(self):
        _, sid = self.human_thread()
        self.questions(sid)
        self.put(sid, "dismiss")
        self.daemon.sheet_pass()
        self.put(sid, n=2)
        self.put(sid, "retract", 2)
        self.daemon.sheet_pass()
        self.assertEqual(self.resumes(sid), [])

    def test_backstop_finds_a_seats_pending_answer_but_never_launches_for_maws(self):
        sid = self.seat()["current"]
        self.questions(sid)
        self.put(sid)
        self.sheet.run_step(sid, json.dumps({"event": "start", "start": {"source": "resume"}}))
        sminos.records_module().set_controller(sid, "B")
        self.daemon.sheet_pass()
        self.assertEqual(self.resumes(sid), [])
        sminos.records_module().set_controller(sid, "A")
        self.daemon.sheet_pass()
        self.assertEqual(len(self.resumes(sid)), 1, self.daemon_log())


class Restarted(DaemonRun, test_wake_seat.Wakers):
    """R3-17, M3's "restart reconstruction of wakes and asks" on the switched path: `daemon run` killed (SIGKILL)
    and started again finds what is pending in the files alone — no fact of it after the restart — keeps its due
    time, and completes it. The engine stand-in is first on PATH (test_wake_seat.Wakers)."""

    extra = {"SMINOS_WAKE_RETRY": "4", "SMINOS_SWEEP_EVERY": "30"}

    def say_to(self, sid, text):
        sender = "31111111-2222-4333-8444-555555555555"
        e = {"kind": "say", "session": sender, "from": "s-3111", "to": [{"session": sid}], "text": text}
        return sminos._append(self.p, sminos.writer_id(sender), [e])

    def arrived(self, sid, text):
        return any(text in json.dumps(f) for f in self.inputs(sid))

    def test_a_failed_wakes_backoff_survives_a_restart_and_the_wake_completes(self):
        tid, sid = self.human_thread()
        self.assertTrue(threads.wake_failed(tid, sid, None))   # a failure before the restart: its backoff runs
        failed_at = sminos._ts_epoch(threads.waking(threads.get(tid), sid)["at"])
        due = failed_at + 4
        self.say_to(sid, "after the backoff")
        d = self.start_daemon()
        self.stop_daemon(d, signal.SIGKILL)
        self.start_daemon()   # the replacement, its own start waited for
        while time.time() < due - 0.3:
            self.assertEqual(self.launches(), 0, "no wake before its due time")
            time.sleep(0.05)
        self.assertTrue(wait_for(lambda: self.arrived(sid, "after the backoff"), 30),
                        "woken at its due time and delivered: %s" % self.daemon_log())
        self.assertEqual(self.launches(), 1)

    def test_a_starting_wakes_grace_survives_a_restart_and_the_wake_completes(self):
        """A wake whose banner named a job still `working` in the job list, its process never seen: no wake
        launches beside it until its grace (3 s here) has passed; then it is counted failed, its backoff runs,
        and the next wake delivers."""
        import wake_engine
        tid, sid = self.human_thread()
        short = "abcd1234"
        wake_engine.write_json(wake_engine.job_path(short), {"id": short, "sessionId": sid, "kind": "background",
                                                             "name": "x", "cwd": self.root, "state": "working",
                                                             "status": ""})
        self.assertTrue(threads.wake_job(tid, sid, short))
        grace_end = sminos._ts_epoch(threads.waking(threads.get(tid), sid)["job"]["at"]) + 3
        self.say_to(sid, "after the grace")
        env = {"SMINOS_WAKE_GRACE": "3"}
        d = self.start_daemon(**env)
        self.stop_daemon(d, signal.SIGKILL)
        self.start_daemon(**env)
        while time.time() < grace_end - 0.3:
            self.assertEqual(self.launches(), 0, "no launch beside a job still starting")
            time.sleep(0.05)
        self.assertTrue(wait_for(lambda: self.arrived(sid, "after the grace"), 30),
                        "counted failed at its grace's end, woken after its backoff: %s" % self.daemon_log())
        w = threads.waking(threads.get(tid), sid)
        self.assertNotIn("job", w if isinstance(w, dict) else {})

    def test_an_owed_reply_whose_session_retired_while_down_is_ended_by_the_replacement(self):
        """A reply waiting on the endpoint's word whose session retired while no daemon ran: the replacement's
        reply pass, at its start, gives it its end (`ended`) with no fact of it. (The ask itself, observed and
        asked again: AskRestarted.)"""
        import uuid
        import sminos_doors as doors
        import sminos_words as words
        tid, sid = self.human_thread()
        sminos.forget_caches()
        alias = next(m.alias for m in sminos.view_of(self.p).members if m.session == sid)
        with doors.Door("words").held():
            r = words.publish(self.p, sid, str(uuid.uuid4()), "go on", {"at": "2026-01-02T09:05:41.123Z",
                                                                        "proof": "AAAA"}, alias, tid)
        d = self.start_daemon()
        self.stop_daemon(d, signal.SIGKILL)
        self.assertFalse((words.read(r["key"]) or {}).get("settled"), "unanswered: owed")
        code, out = self.cli("retire", alias)
        self.assertEqual(code, 0, out)
        began = time.time()
        self.start_daemon()
        self.assertTrue(wait_for(lambda: ((words.read(r["key"]) or {}).get("settled") or {}).get("outcome")
                                 == "ended", 15), self.daemon_log())
        print("the ask settled %.1f s after the replacement was started" % (time.time() - began), file=sys.stderr)
        self.assertEqual(self.launches(), 0, "nothing woken for it")


class AskRestarted(DaemonRun, test_words_asks.Asks):
    """C6, the ask half of M3's restart criterion on the switched path: `daemon run` and the uplink it keeps,
    an endpoint stand-in that observes the `press?` ask and withholds its answer; the daemon killed (SIGKILL: its
    uplink ends with its parent), and the replacement's uplink asks again from the files and settles the reply
    once on the answer."""

    def setUp(self):
        import shutil
        import tempfile
        from unittest import mock
        import test_threads
        # A short home: the session's bridge socket lives under SMINOS_HOME, and a socket's path is bounded.
        short = os.path.realpath(tempfile.mkdtemp(prefix="sml.", dir="/tmp"))
        self.addCleanup(shutil.rmtree, short, True)
        with mock.patch.object(test_threads, "BASE", short):
            super().setUp()
        data = tempfile.mkdtemp(prefix="smm.", dir="/tmp")   # short: the endpoint's socket path is bounded
        self.addCleanup(shutil.rmtree, data, True)
        p = mock.patch.dict(os.environ, {"MAWS_USER_DATA": data})
        p.start()
        self.addCleanup(p.stop)
        self.epdir = os.path.join(data, "mawsd", "endpoint")

    def test_an_unanswered_ask_is_asked_again_by_the_replacement_and_settles_once(self):
        import bridge_standin
        import endpoint_standin
        sid, _ = self.live()
        bridge = bridge_standin.StandIn(os.path.join(SCRIPTS, "sminos"), sid, ops=["deliver"], env=dict(os.environ), cwd=self.root)
        self.addCleanup(bridge.stop)   # the session's bridge: a reply goes as the owner's by it alone
        r = self.reply(sid, "go on")
        ep = endpoint_standin.Endpoint(self.epdir, capabilities=["access", "reach", "press"])   # no verdict: held
        ep.start()
        self.addCleanup(ep.stop)

        def asked():
            return [f for f in ep.frames("press?") if (f.get("reply") or {}).get("key") == r["key"]]
        d = self.start_daemon()
        self.assertTrue(wait_for(lambda: asked(), 60), "asked: %s" % self.daemon_log())
        time.sleep(1.0)
        before = len(asked())
        self.assertEqual(before, 1, "one ask out, its answer withheld")
        self.stop_daemon(d, signal.SIGKILL)
        self.assertTrue(wait_for(lambda: not ep.state()["connected"], 20), "its uplink ended with it")
        self.assertNotIn("settled", self.stored(r), "unanswered: owed")
        ep.press_verdict = "words"
        began = time.time()
        self.start_daemon()
        self.assertTrue(wait_for(lambda: len(asked()) > before, 60), "asked again: %s" % self.daemon_log())
        again = time.time() - began
        print("asked again %.1f s after the replacement was started" % again, file=sys.stderr)
        # At the replacement uplink's first words pass once welcomed, not after an ask's wait (PRESS_WAIT).
        self.assertLess(again, test_words_asks.uplink.PRESS_WAIT)
        self.assertTrue(wait_for(lambda: "settled" in self.stored(r), 30), self.daemon_log())
        settled = self.stored(r)["settled"]
        self.assertEqual(settled["outcome"], "sent", settled)
        time.sleep(2.0)
        self.assertEqual(self.stored(r)["settled"], settled, "settled once")
        self.assertEqual(len(asked()), before + 1, "asked about no more once settled")
        self.assertEqual(len([t for t in bridge.delivered if "go on" in (t or "")]), 1, "handed over once")


class ResolutionSig(unittest.TestCase):
    """E6's T1 inputs by stat key (sminos_loop.resolution_sig): what moves a
    directory's project moves its signature, what does not leaves it, so a
    pass resolves again only what moved."""

    def setUp(self):
        import tempfile
        sys.path.insert(0, SCRIPTS)
        import sminos_loop
        self.sig = sminos_loop.resolution_sig
        self.tmp = tempfile.mkdtemp(prefix="smsig.")
        self.addCleanup(subprocess.run, ["rm", "-rf", self.tmp])
        self.repo = os.path.join(self.tmp, "repo")
        self.sub = os.path.join(self.repo, "a", "b")
        os.makedirs(self.sub)
        subprocess.run(["git", "init", "-q", self.repo], check=True)

    def moved(self, change):
        before = self.sig(self.sub)
        time.sleep(0.01)
        change()
        return self.sig(self.sub) != before

    def test_what_moves_a_resolution_moves_it(self):
        smns = os.path.join(self.repo, ".smns")
        self.assertTrue(self.moved(lambda: open(smns, "w").write('{"project": "p1"}')), "a .smns made")
        self.assertTrue(self.moved(lambda: open(smns, "w").write('{"project": "p1", "hub": {"org": "o"}}')),
                        "a .smns edited in place")
        self.assertTrue(self.moved(lambda: open(os.path.join(self.sub, ".smns"), "w").write('{"project": "p2"}')),
                        "a nearer .smns")
        self.assertTrue(self.moved(lambda: subprocess.run(
            ["git", "-C", self.repo, "remote", "add", "origin", "https://example.com/x.git"], check=True)),
            "a remote added")
        self.assertTrue(self.moved(lambda: os.remove(smns)), "a .smns removed")

    def test_what_does_not_leaves_it(self):
        self.assertFalse(self.moved(lambda: open(os.path.join(self.repo, "notes.txt"), "w").write("x")),
                         "a file made beside it")
        self.assertFalse(self.moved(lambda: os.makedirs(os.path.join(self.sub, "c"))), "a folder made below")

    def test_a_separate_git_dir_signs_its_config_and_nothing_above_it(self):
        """A .git file is followed to a main checkout only for a linked worktree (its gitdir holds a
        `commondir`): a checkout whose git dir lives elsewhere signs that dir's config alone."""
        deep = os.path.join(self.tmp, "elsewhere", "deep")
        os.makedirs(deep)
        sep = os.path.join(self.tmp, "sep")
        subprocess.run(["git", "init", "-q", "--separate-git-dir", os.path.join(deep, "store"), sep], check=True)
        self.sub = sep
        self.assertFalse(self.moved(lambda: open(os.path.join(deep, ".smns"), "w").write('{"project": "p3"}')),
                         "a .smns beside the git dir is no folder of the checkout")
        self.assertTrue(self.moved(lambda: subprocess.run(
            ["git", "-C", sep, "remote", "add", "origin", "https://example.com/y.git"], check=True)),
            "its config is signed")

    def test_a_git_dir_this_process_may_not_look_at_is_neither_opened_nor_signed(self):
        from unittest import mock
        import sminos_loop
        wt = os.path.join(self.tmp, "wt")
        subprocess.run(["git", "-C", self.repo, "commit", "-q", "--allow-empty", "-m", "x"], check=True,
                       env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                GIT_COMMITTER_EMAIL="t@t"))
        subprocess.run(["git", "-C", self.repo, "worktree", "add", "-q", wt], check=True)
        git = os.path.join(os.path.realpath(self.repo), ".git")
        sminos_loop._GITFILES.clear()
        opened = []
        real_open = open

        def watch(path, *a, **k):
            opened.append(str(path))
            return real_open(path, *a, **k)
        with mock.patch.object(sminos, "withheld", lambda path: os.path.realpath(path).startswith(git)), \
                mock.patch.object(sminos, "TCC", True), mock.patch("builtins.open", watch):
            sig = self.sig(wt)
        self.assertIn("?", repr(sig))
        self.assertFalse([x for x in opened if os.path.realpath(x).startswith(git)], opened)

    def test_a_link_into_a_folder_this_process_may_not_look_at_is_not_followed(self):
        """Round 2: a .git file naming its gitdir through a symlink into a protected folder: the resolved
        target is asked (sminos.withheld is lexical), so nothing there is opened or stat'd."""
        from unittest import mock
        import sminos_loop
        prot = os.path.join(os.path.realpath(self.tmp), "Documents")
        repo, wt = os.path.join(prot, "repo"), os.path.join(self.tmp, "wt2")
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                   GIT_COMMITTER_EMAIL="t@t")
        subprocess.run(["git", "init", "-q", repo], check=True)
        subprocess.run(["git", "-C", repo, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=env)
        subprocess.run(["git", "-C", repo, "worktree", "add", "-q", wt], check=True)
        link = os.path.join(self.tmp, "link")
        os.symlink(os.path.join(repo, ".git"), link)
        with open(os.path.join(wt, ".git"), "w") as f:
            f.write("gitdir: %s\n" % os.path.join(link, "worktrees", "wt2"))
        sminos_loop._GITFILES.clear()
        looked = []
        real_open, real_stat = open, os.stat

        def watch_open(path, *a, **k):
            looked.append(str(path))
            return real_open(path, *a, **k)

        def watch_stat(path, *a, **k):
            looked.append(str(path))
            return real_stat(path, *a, **k)
        with mock.patch.object(sminos, "withheld", lambda path: os.path.abspath(path).startswith(prot)), \
                mock.patch.object(sminos, "TCC", True), \
                mock.patch("builtins.open", watch_open), mock.patch.object(sminos_loop.os, "stat", watch_stat):
            sig = self.sig(wt)
        self.assertIn("?", repr(sig))
        self.assertFalse([x for x in looked if os.path.realpath(x).startswith(prot)], looked)


class Stub:
    """A projection that never started its thread: what Loop reads of one."""

    def __init__(self, home, ready=True, failed=None):
        import threading
        import types
        sys.path.insert(0, SCRIPTS)
        import sminos_members
        self.logs = sminos_members.Logs(home)
        self.ready = threading.Event()
        if ready:
            self.ready.set()
        self.failed = failed
        self.recovered = False
        self.owner = None
        self.sessions = types.SimpleNamespace(live=lambda: {}, live_of=lambda sids: {}, presence=lambda sid: "absent",
                                              peer_records=lambda: ([], []), subscribe=lambda fn: None,
                                              record_listeners=[])

    def note_loop(self, figures):
        pass

    def is_alive(self):
        return True


class Units(Rig):
    """The branch review's loop fixes (M3, high), each failing on the code before its fix, on a Loop over a
    projection that never started (Stub) or on the function itself."""

    def loop(self, **kw):
        sys.path.insert(0, SCRIPTS)
        import sminos_loop
        return sminos_loop, sminos_loop.Loop(Stub(os.environ["SMINOS_HOME"], **kw), interval=1.0)

    def test_a_waiter_not_ready_in_time_is_said_once_and_waited_for(self):
        """No other path delivers: the loop says it once and goes on waiting, nothing installed meanwhile; a
        SIGTERM while it waits ends it."""
        import threading
        from unittest import mock
        mod, loop = self.loop(ready=False)
        said, stop, got, told = [], [], [], []
        loop.log = said.append
        loop.p.not_ready = lambda: told.append(1)
        with mock.patch.object(mod, "READY_WAIT", 0.05):
            t = threading.Thread(target=lambda: got.append(loop.run(stop)))
            t.start()
            self.assertTrue(wait_for(lambda: said, 5), "said")
            time.sleep(0.6)
            self.assertEqual(len(said), 1, said)
            self.assertIn("not ready in 0.05s; still waiting", said[0])
            self.assertEqual(told, [1], "and the status file says so, once")
            self.assertTrue(t.is_alive(), "still waiting")
            self.assertEqual(sminos.LOCAL_SESSIONS, [], "nothing installed")
            self.assertIsNone(loop.p.owner)
            stop.append(True)
            t.join(5)
        self.assertEqual(got, [False])

    def test_a_waiter_ready_late_starts_the_loop(self):
        import threading
        from unittest import mock
        mod, loop = self.loop(ready=False)
        loop.log = lambda line: None
        stop, batches = [], []
        timer = threading.Timer(0.3, loop.p.ready.set)
        timer.start()
        self.addCleanup(timer.cancel)
        with mock.patch.object(mod, "READY_WAIT", 0.05):
            got = loop.run(stop, lambda: batches.append(1) or stop.append(True) or False)
        self.assertEqual((got, batches), (False, [1]), "it ran a batch once the waiter was ready")

    def test_a_waiter_that_failed_at_its_start_ends_the_run_before_anything_is_installed(self):
        """Its setup failed (anything but the kernel interface, which the projection runs without): daemon run
        exits for its service manager to start it again."""
        mod, loop = self.loop(failed="RuntimeError('boom')")
        said = []
        loop.log = said.append
        self.assertEqual(loop.run([]), mod.FAILED)
        self.assertEqual(sminos.LOCAL_SESSIONS, [], "nothing installed")
        self.assertIsNone(loop.p.owner)
        self.assertIn("failed at its start (RuntimeError('boom'))", said[0])

    def test_a_waiter_thread_that_ended_before_its_setup_was_done_ends_the_run(self):
        """A waiter thread gone with its ready event unset (a report that raised on its way out) will never be
        ready: the run ends, FAILED, rather than wait for it."""
        mod, loop = self.loop(ready=False)
        loop.p.is_alive = lambda: False
        said = []
        loop.log = said.append
        self.assertEqual(loop.run([]), mod.FAILED)
        self.assertEqual(sminos.LOCAL_SESSIONS, [], "nothing installed")
        self.assertIn("ended before its setup was done", said[0])

    def test_a_waiter_that_can_have_its_kernel_interface_again_asks_for_a_restart_in_place(self):
        mod, loop = self.loop()
        loop.log = lambda line: None
        loop.p.recovered = True
        self.assertIs(loop.run([]), True)

    def test_only_a_failed_channel_head_is_paced(self):
        """Round 3: a pass that went well throttles no later one (a fresh channel event goes at once); a thread's
        head whose push failed is not tried again before the interval after it, however many passes run, and is
        tried again at that deadline."""
        mod, loop = self.loop()
        ran = []
        loop._side = lambda jobs, *a: ran.append(jobs)
        loop.ask_side("channels")
        loop.start_side()
        wait_for(lambda: ran, 2)
        loop.side_done(["channels"], [], ok={"channels": True}, heads={})
        loop.ask_side("channels")
        loop.start_side()
        self.assertTrue(wait_for(lambda: len(ran) == 2, 2), "a second ask runs at once")
        loop.side_done(["channels"], [], ok={"channels": True}, unclean={"c1"}, heads={"c1": [("t1", "w", 4)]})
        self.assertAlmostEqual(loop.keyed.get(("channels",)), time.time() + loop.interval, delta=0.2)
        paced = loop.channel_paced("c1")
        w = {"pending": 4, "attempts": 1}
        self.assertTrue(paced("t1", "w", w, {"seq": 4}), "its retry not due")
        self.assertFalse(paced("t2", "w", w, {"seq": 4}), "another thread's head is not paced")
        self.assertFalse(loop.channel_paced("c2")("t1", "w", w, {"seq": 4}), "nor another channel's")
        loop.channel_fail_at[("c1", "t1", "w", 4)] -= loop.interval
        self.assertFalse(paced("t1", "w", w, {"seq": 4}), "due at the interval")

    def test_failed_pushes_that_no_longer_stand_are_dropped(self):
        mod, loop = self.loop()
        sid = "11111111-2222-4333-8444-555555555555"
        key = (self.p.id, sid)
        d = os.path.join(self.p.home, "delivered")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, sminos.reader_key(sid) + ".json"), "w") as f:
            json.dump({"w1": {"settled": 3, "pending": 4, "attempts": 1}, "w2": {"settled": 5, "pending": None}}, f)
        now = time.time()
        loop.deliveries.fail_at.update({(key, "w1", 4): now, (key, "w1", 2): now, (key, "w2", 5): now,
                                        (key, "w2", 6): now, (("other", sid), "w1", 9): now})
        import types
        loop.deliveries.prune(mod.Job(key, self.p, types.SimpleNamespace(session=sid, record={}), None, False, None,
                                      None))
        self.assertEqual(sorted(loop.deliveries.fail_at), sorted([(key, "w1", 4), (("other", sid), "w1", 9)]),
                         "the one still pending stays, settled ones and a writer moved on go, another's untouched")

    def test_absence_is_not_told_by_a_scan_that_could_not_be_read(self):
        from unittest import mock
        with mock.patch.object(sminos, "running_now", return_value=None), \
                mock.patch.object(sminos, "running_elsewhere", side_effect=OSError("EMFILE")):
            self.assertFalse(sminos.absent_now("11111111-2222-4333-8444-555555555555"))
        with mock.patch.object(sminos, "running_now", return_value=None), \
                mock.patch.object(sminos, "running_elsewhere", return_value=None):
            self.assertTrue(sminos.absent_now("11111111-2222-4333-8444-555555555555"))

    def link(self):
        import types
        sys.path.insert(0, SCRIPTS)
        import sminos_uplink
        Link = sminos_uplink.Link
        link = types.SimpleNamespace(smns_seen={}, reg_seen={}, verdicts={}, cred={"org": "o"})
        for name in ("UNSURE", "UNREGISTERED", "ANOTHER", "MISREGISTERED"):
            setattr(link, name, getattr(Link, name, "x"))
        link._registration = lambda pid: Link._registration(link, pid)
        if hasattr(Link, "_withdrawn"):
            link._withdrawn = lambda p: Link._withdrawn(link, p)
        return lambda p: Link.withdrawn(link, p)

    def carried(self, pid="carried"):
        smns = os.path.join(self.root, ".smns")
        with open(smns, "w") as f:
            json.dump({"project": pid, "hub": {"url": "http://127.0.0.1:9", "org": "o"}}, f)
        p = self.project_of(self.root)   # registered: root and hub
        self.assertEqual(p.id, pid)
        return p, smns

    def test_an_unreadable_smns_withholds_and_is_never_kept_as_permission(self):
        """Publishing asks the root .smns at the upload boundary (E8): one that cannot be read withholds, at
        each look, and the next readable one decides."""
        withdrawn = self.link()
        p, smns = self.carried()
        self.assertEqual(withdrawn(p), "", "carried")
        with open(smns, "w") as f:
            f.write('{"project": "carried", "hub": ')   # torn mid-save
        self.assertTrue(withdrawn(p), "withheld")
        self.assertTrue(withdrawn(p), "asked again: nothing was kept as permission")
        with open(smns, "w") as f:
            json.dump({"project": "carried", "hub": {"url": "http://127.0.0.1:9", "org": "o"}, "x": 1}, f)
        self.assertEqual(withdrawn(p), "", "readable again")

    def test_the_current_registration_decides_before_any_checkout(self):
        """Round 2: a registration that names no hub withholds whatever an old checkout's .smns says; a .smns at
        the registered root naming another project withholds; one gone from it (a checkout moved out) stays
        permission."""
        withdrawn = self.link()
        p, smns = self.carried()
        reg = os.path.join(p.home, "project.json")
        with open(reg) as f:
            d = json.load(f)
        with open(reg, "w") as f:
            json.dump({k: v for k, v in d.items() if k != "hub"}, f)
        self.assertTrue(withdrawn(p), "the registration left the hub: withheld, the .smns still naming it")
        with open(reg, "w") as f:
            json.dump(d, f)
        self.assertEqual(withdrawn(p), "")
        with open(smns, "w") as f:
            json.dump({"project": "another", "hub": {"url": "http://127.0.0.1:9", "org": "o"}}, f)
        self.assertTrue(withdrawn(p), "the registered root's .smns names another project")
        os.remove(smns)
        self.assertEqual(withdrawn(p), "", "a checkout moved out: the registration stands for it")

    def test_absence_reads_a_matching_records_process_start_afresh(self):
        """Round 2: this generation's proc_start may answer for an earlier process on the same pid; the strict
        scan reads a matching record's start afresh, so a live holder is never taken for absent."""
        from unittest import mock
        sid, proc = self.session()
        self.peer_set(proc, procStart=sminos.read_proc_start(proc.pid))
        with mock.patch.object(sminos, "proc_start", return_value="Mon Jan  1 00:00:00 2024"):
            self.assertFalse(sminos.absent_now(sid))

    def test_a_stop_is_not_marked_for_a_holder_that_resumed_while_its_lock_was_waited_for(self):
        from unittest import mock
        sid, _ = self.opened(name="alpha")
        tid = threads.stamp(sid)
        looks = iter([True])   # the first look says absent; every later one, under the lock, says it runs
        with mock.patch.object(sminos, "absent_now", lambda s: next(looks, False)), \
                mock.patch.object(sminos.wake_module(), "starting", return_value=None):
            self.daemon.stop_and_close(threads, tid, sid, None)
        self.assertFalse((threads.get(tid) or {}).get("stopped"), "no stop mark for a session that runs")

    def released(self, sid):
        records = sminos.records_module()
        rec = records.read(sid) or {}
        mark = records.set_released(sid, True)
        return (mark or {}).get("released") if mark else rec.get("released")

    def test_a_release_end_keeps_its_mark_when_absence_cannot_be_told(self):
        """Round 2: an uncertain scan (a torn record) is no running process: the mark stays, the end asked
        again; a release made while the lock was waited for is not settled as the old one's."""
        from unittest import mock
        sid, proc = self.opened(name="alpha")
        rel = sminos.sibling_module("sminos_release")
        self.end(proc)
        mark = self.released(sid)
        if not isinstance(mark, dict):
            self.skipTest("no lane B record here to release")
        with mock.patch.object(sminos, "running_now", return_value=None), \
                mock.patch.object(sminos, "absence_now", return_value="uncertain"):
            self.assertFalse(rel.end(self.p, sid, expect=mark))
        self.assertEqual((sminos.records_module().read(sid) or {}).get("released"), mark, "the mark kept")
        outcomes = sminos.sibling_module("sminos_outcomes")
        other = dict(mark, at="2000-01-01T00:00:00.000Z")
        self.assertEqual(outcomes.settle_ended(self.p, sid, absent=True, release=other), "superseded")

    def test_the_loop_thread_waits_on_no_other_process_delivery_lock(self):
        import fcntl
        sid, _ = self.opened(name="alpha")
        outcomes = sminos.sibling_module("sminos_outcomes")
        path = sminos.project_path(self.p, "delivered", sminos.reader_key(sid) + ".lock")
        with open(path, "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            sminos.bound_locks(0.05)
            try:
                t0 = time.time()
                self.assertFalse(outcomes.settle_ended(self.p, sid))
                self.assertLess(time.time() - t0, 1.0, "not SETTLE_WAIT")
            finally:
                sminos.bound_locks(None)

    def test_a_reported_refusal_asks_for_no_recipients_lock(self):
        import types
        sid = "11111111-2222-4333-8444-555555555555"
        p = self.p._replace(hub={"url": "", "org": "o"})
        bridge = sminos.sibling_module("sminos_bridge")
        os.makedirs(bridge.bridge_dir(), exist_ok=True)
        key = {"project": p.id, "writer": "hub/x", "seq": 3}
        with open(bridge.kept_path(sid), "w") as f:
            json.dump({"refused": [{"key": key, "reason": "dropped"}]}, f)
        sminos.write_json(sminos.project_path(p, "refused", sminos.reader_key(sid) + ".json"), [["hub/x", 3]])
        sminos.forget_caches()
        asked = []
        outcomes = sminos.sibling_module("sminos_outcomes")
        outcomes.report_refused(p, types.SimpleNamespace(info={sid: {}}, events=[]), skip=asked.append)
        self.assertEqual(asked, [], "reported already: no skip, no turn after its done")

    # ---------------------------------------------------------------- dirty until clean, and the backstop

    def test_a_turn_that_defers_or_raises_stays_owed_and_runs_again_at_its_pace(self):
        from unittest import mock
        mod, loop = self.loop()
        loop.known = {self.p.id: self.p}
        loop.started = True
        scope = ("project", self.p.id)

        def deferring(*a, **k):
            sminos.deferred("a journal not finished")
            return []
        with mock.patch.object(sminos, "_reconcile", deferring):
            loop.dirty(self.p.id, mod.FULL)
            loop.batch([])
        self.assertIn(scope, loop.owed, "deferred: owed")
        due = loop.keyed.get(("retry", scope))
        self.assertAlmostEqual(due, time.time() + loop.interval, delta=0.3)
        with mock.patch.object(loop, "turn", side_effect=RuntimeError("boom")):
            loop.due(("retry", scope))
            try:
                loop.batch([])
            except RuntimeError:
                pass
        loop.due(("retry", scope))   # the retry, as its deadline brings it
        self.assertEqual(loop.turns.get(self.p.id), mod.FULL, "run again, nothing armed by the caller")
        loop.batch([])
        self.assertNotIn(scope, loop.owed, "a clean run clears it")

    def test_the_pass_backstop_finds_a_recipient_whose_fact_was_lost(self):
        mod, loop = self.loop()
        a, _ = self.opened(name="alpha")
        b, bproc = self.opened(name="beta")
        sminos._append(self.p, sminos.writer_id(a), [{"kind": "say", "session": a, "from": "s-a",
                                                      "to": [{"session": b}], "text": "lost"}])
        loop.logs.drain()   # the member layer read it; no fact reached the loop
        loop.known = {self.p.id: self.p}
        rec = json.load(open(self.peer_path(bproc.pid)))
        loop.inputs.peer_part = {self.p.id: {b: rec}}
        loop.turns.clear()
        loop.backstop()
        self.assertEqual(loop.turns.get(self.p.id), mod.LOG, "the owed recipient's project turned")
        loop.turns.clear()
        sminos.delivered_settle(self.p, b, sminos.writer_id(a), 10 ** 6)
        loop.backstop()
        self.assertNotIn(self.p.id, loop.turns, "owed nothing: no turn")
        loop.backstop()
        self.assertNotIn(self.p.id, loop.turns)

    def test_a_channel_pass_that_left_a_push_owed_runs_again(self):
        mod, loop = self.loop()
        loop.channels = {"c1": None, "c2": None}
        loop.side_done(["channels"], [], ok={"channels": True}, unclean={"c1"}, heads={})
        self.assertIn(("channel", "c1"), loop.owed)
        self.assertNotIn(("channel", "c2"), loop.owed)
        self.assertIsNotNone(loop.keyed.get(("retry", ("channel", "c1"))))

    def test_one_failed_inbox_item_loses_no_completion(self):
        from unittest import mock
        import types
        mod, loop = self.loop()
        key = (self.p.id, "11111111-2222-4333-8444-555555555555")
        loop.deliveries.running.add(key)
        job = mod.Job(key, self.p, types.SimpleNamespace(session=key[1], record={}, alias="x"), None, False, None,
                      None)
        with mock.patch.object(loop, "fact", side_effect=RuntimeError("bad fact")):
            loop.batch([("fact", None), ("done", job, {"outcomes": []}, None, None, 1.0)])
        self.assertNotIn(key, loop.deliveries.running, "the worker's slot released")

    def test_the_side_result_and_a_local_turn_each_keep_only_their_fields(self):
        mod, loop = self.loop()
        D = loop.D
        D.keep_record(self.p, {"result": {"reconciled": 2}, "error": "sync p: unreachable"}, {})
        loop.side_done([("mirror", "x")], [], fields=[(self.p, {"result": {"integrated": True, "pushed": False},
                                                                 "error": ""})])
        rec = D.daemon_record(self.p)
        self.assertEqual(rec["result"], {"reconciled": 2, "integrated": True, "pushed": False})
        self.assertEqual(rec["error"], "")

    def test_a_project_that_becomes_a_mirror_is_synced_and_one_that_stops_is_forgotten(self):
        mod, loop = self.loop()
        local = self.p._replace(remote="", hub=None)
        mirror = self.p._replace(remote="https://example.com/m.git", hub=None)
        loop.known = {self.p.id: mirror}
        loop.mirrors_moved({self.p.id: local})
        self.assertIn(("mirror", self.p.id), loop.side["again"])
        loop.mirror_due[self.p.id] = time.time() + 5
        loop.known = {self.p.id: local}
        loop.mirrors_moved({self.p.id: mirror})
        self.assertNotIn(self.p.id, loop.mirror_due)

    def test_a_rootless_registration_takes_its_first_local_checkout(self):
        mod, loop = self.loop()
        reg = os.path.join(self.p.home, "project.json")
        with open(reg) as f:
            d = json.load(f)
        d["root"] = ""
        sminos.write_json(reg, d)
        loop.known = {self.p.id: self.p._replace(root="")}
        sminos.forget_caches()
        loop.admit(self.p, "x")
        with open(reg) as f:
            self.assertEqual(json.load(f).get("root"), self.p.root)
        self.assertEqual(loop.known[self.p.id].root, self.p.root)

    def test_a_new_binding_seeds_its_launch_directory(self):
        mod, loop = self.loop()
        sid, proc = self.session()
        rec = json.load(open(self.peer_path(proc.pid)))
        loop.inputs.session(sid, {sid: rec})
        self.assertEqual(loop.launched.get(sid), self.root)

    def test_a_return_within_the_grace_gives_a_later_departure_a_whole_grace(self):
        mod, loop = self.loop()
        sid, proc = self.session()
        rec = json.load(open(self.peer_path(proc.pid)))
        loop.inputs.session(sid, {sid: rec})
        loop.inputs.session(sid, {})            # gone
        first = loop.keyed.get(("absent", sid))
        loop.inputs.session(sid, {sid: rec})    # back within the grace
        self.assertIsNone(loop.keyed.get(("absent", sid)), "its deadline cancelled")
        time.sleep(0.05)
        loop.inputs.session(sid, {})            # gone again
        self.assertGreater(loop.keyed[("absent", sid)], first, "a grace of its own")
        loop.inputs.lingering[sid] = time.time() - 0.01   # a stale deadline met early
        self.assertEqual(loop.inputs.absent(sid, "absent"), set(), "not dropped before its grace")
        self.assertIn(sid, loop.inputs.lingering)


    # ---------------------------------------------------------------- round 3: undone with no deadline

    def test_an_older_copys_end_of_a_session_is_not_adopted_while_its_absence_is_not_told(self):
        """R3-1: the projection may lack a resumed holder (session_running None); the end asks absence afresh:
        running ends nothing, uncertain ends nothing and is owed."""
        from unittest import mock
        records = sminos.records_module()
        for absence in ("running", "uncertain"):
            if absence != "running":
                self.fresh()
            sid, proc = self.session()
            self.write_own(sid, [self.old_joined(sid)])   # an older copy's join, then its end
            tid = threads.ensure(sid, project=self.p)["thread"]
            self.write_own(sid, [{"kind": "retired", "by": "", "reason": "ended"}])
            records.establish(sid, records.default_provenance())
            records.set_controller(sid, "B")
            with mock.patch.object(sminos, "session_running", return_value=None), \
                    mock.patch.object(sminos, "absence_now", return_value=absence):
                sminos.deferred_reset()
                self.reconcile()
                self.assertFalse(threads.record_ended(threads.get(tid) or {}), "%s: not ended" % absence)
                self.assertEqual(bool(sminos.deferred()), absence == "uncertain", absence)

    def test_a_closing_append_asks_the_stop_again_under_its_writers_locks(self):
        """R3-2: a resume while the closing waited for its writer's locks leaves the question open."""
        sid, _ = self.opened(name="alpha")
        tid = threads.stamp(sid)
        sminos.append_host(self.p, sid, [{"kind": "question", "session": sid, "src": "ask-1", "text": "go?"}])
        looks = iter([True])   # the look before the append says stopped; the one under the locks says resumed
        got = sminos.close_questions(threads.get(tid), still=lambda: next(looks, False))
        self.assertEqual(got, [])
        own = sminos._own_events(self.p, sid) + sminos._own_events(self.p, sid, sminos.HOST_STORE)
        self.assertFalse([e for e in own if e["kind"] == "answered"], "the question stays open")

    def test_a_changed_binding_is_registered_by_its_full_turn(self):
        """R3-3: a hub removed from a quiet checkout's .smns: its full turn writes the registration as the
        binding says, whatever the daemon record did."""
        mod, loop = self.loop()
        p, smns = self.carried()
        loop.known = {p.id: p}
        loop.started = True
        for _ in range(2):
            sminos.forget_caches()
            loop.turn(p, mod.FULL)   # quiet: its daemon record settled, a later turn writes none
        with open(smns, "w") as f:
            json.dump({"project": p.id}, f)
        sminos.forget_caches()
        local = sminos.resolve_project(self.root)
        self.assertIsNone(local.hub)
        loop.known = {p.id: local}
        loop.turn(local, mod.FULL)
        with open(os.path.join(p.home, "project.json")) as f:
            self.assertNotIn("hub", json.load(f), "the registration follows the binding")

    def test_a_registration_naming_another_project_withholds(self):
        """R3-4: known_projects' rule: a registration whose `project` is not this one's is none of its consent."""
        withdrawn = self.link()
        p, _ = self.carried()
        self.assertEqual(withdrawn(p), "")
        reg = os.path.join(p.home, "project.json")
        sminos.write_json(reg, {"project": "another", "hub": {"url": "http://127.0.0.1:9", "org": "o"}})
        self.assertTrue(withdrawn(p))

    def test_a_bounded_thread_waits_on_no_writers_lock_and_counts_it_owed(self):
        """R3-5: bound_locks bounds every lock taken through flock_until (an append's writer lock included),
        and what it gave up is owed."""
        import fcntl
        import threading
        sid, _ = self.opened(name="alpha")
        path = sminos.writer_path(self.p, sminos.writer_id(sid)) + ".lock"
        got = {}

        def bounded():   # the loop's thread, bounded as daemon run bounds it
            sminos.bound_locks(0.05)
            sminos.deferred_reset()
            t0 = time.time()
            got["out"] = sminos.lifecycle(self.p, sid, "state", required=False, state="idle", machine="m")
            got["took"], got["owed"] = time.time() - t0, sminos.deferred()
        with open(path, "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            t = threading.Thread(target=bounded, daemon=True)
            t.start()
            t.join(1.0)
            self.assertFalse(t.is_alive(), "it waited on the holder")
        self.assertEqual(got["out"], [])
        self.assertLess(got["took"], 0.2, "not the holder's whole hold")
        self.assertTrue(got["owed"], "owed")

    def test_an_exit_not_reaped_is_owed_until_it_is(self):
        """R3-6: a lane B process the session layer saw exit still answers kill(0) while unreaped: its end is
        owed (deferred), not passed by."""
        from unittest import mock
        records = sminos.records_module()
        sid, proc = self.session()
        records.establish(sid, records.default_provenance())
        records.set_controller(sid, "B")
        self.reconcile()
        rec = json.load(open(self.peer_path(proc.pid)))
        sminos.PRESENCE[:] = [lambda s: "absent"]
        self.addCleanup(lambda: sminos.PRESENCE.clear())
        with mock.patch.object(sminos, "_local_sessions", return_value={}), \
                mock.patch.object(sminos, "session_running", lambda s: rec if s == sid else None):
            sminos.deferred_reset()
            self.reconcile()
        self.assertTrue(sminos.deferred(), "owed until reaped")
        self.assertNotEqual(threads.in_effect(self.own(sid))["kind"], "retired")

    def test_a_spawned_childs_seat_wait_is_a_full_turn_at_its_bound(self):
        """R3-7: a background child no seat holds is waited on until the spawner's bound; that moment is armed
        as its project's full turn, since no fact comes when its launcher failed."""
        from unittest import mock
        mod, loop = self.loop()
        sid, proc = self.session(kind="bg", started=int(time.time() * 1000))
        peer = json.load(open(self.peer_path(proc.pid)))
        sminos.deferred_reset()
        self.assertTrue(sminos.awaits_seat_owed(sid, peer, False))
        started = sminos.process_started(peer)
        bound = threads.spawner_bound()
        self.assertAlmostEqual(sminos.due_at(None), started + bound, delta=0.2)

        def waiting(*a, **k):
            sminos.due_at(time.time() + 30)
            return []
        loop.known = {self.p.id: self.p}
        loop.started = True
        with mock.patch.object(sminos, "_reconcile", waiting):
            loop.turn(self.p, mod.FULL)
        self.assertAlmostEqual(loop.keyed.get(("turn", self.p.id, mod.FULL)), time.time() + 30, delta=0.5)

    def test_a_hand_off_refused_before_its_journal_is_owed(self):
        """R3-8: nothing is journaled, so nothing in the files asks again: counted owed."""
        from unittest import mock
        T = sminos.threads_module()
        old, new = "11111111-2222-4333-8444-555555555555", "21111111-2222-4333-8444-555555555555"
        with mock.patch.object(T, "thread_of", return_value={"thread": "t1", "current": old, "pending": {"op": "x"}}), \
                mock.patch.object(sminos, "finish_thread", return_value=False):
            sminos.deferred_reset()
            self.assertEqual(sminos.hand_off(self.p, old, new), [])
            self.assertTrue(sminos.deferred(), "an open entry it could not finish")
        with mock.patch.object(T, "thread_of", return_value=None), mock.patch.object(T, "lane_a", return_value=True), \
                mock.patch.object(T, "ensure", side_effect=sminos.LockBusy()):
            sminos.deferred_reset()
            self.assertEqual(sminos.hand_off(self.p, old, new), [])
            self.assertTrue(sminos.deferred(), "a lock")

    def test_settled_refusals_are_reported_before_a_turn_submits_a_push(self):
        """R3-9: a recipient made busy by this turn's own submission would skip its report every time."""
        from unittest import mock
        mod, loop = self.loop()
        a, _ = self.opened(name="alpha")
        b, bproc = self.opened(name="beta")
        sminos._append(self.p, sminos.writer_id(a), [{"kind": "say", "session": a, "from": "s-a",
                                                      "to": [{"session": b}], "text": "x"}])
        loop.logs.drain()
        rec = json.load(open(self.peer_path(bproc.pid)))
        loop.inputs.peer_part = {self.p.id: {b: rec}}
        loop.known = {self.p.id: self.p}
        order = []
        outcomes = sminos.sibling_module("sminos_outcomes")
        with mock.patch.object(outcomes, "report_refused",
                               lambda p, view, skip=None: order.append(("report", skip(b)))), \
                mock.patch.object(loop.deliveries, "submit", lambda job: order.append(("submit", job.key[1]))):
            loop.deliver(self.p, loop.members.drawn(self.p, loop.inputs.seats))
        self.assertEqual(order[0], ("report", False), order)
        self.assertIn(("submit", b), order)

    def test_a_read_only_refusal_whose_outcome_failed_is_owed(self):
        """R3-10."""
        from unittest import mock
        outcomes = sminos.sibling_module("sminos_outcomes")
        a, _ = self.opened(name="alpha")
        b = "11111111-2222-4333-8444-555555555555"
        sminos._append(self.p, "hub/x", [{"kind": "say", "session": "", "from": "x", "to": [{"session": b}],
                                          "text": "y"}])
        events = sminos.log_read(self.p)
        with mock.patch.object(outcomes, "record", return_value=False):
            sminos.deferred_reset()
            self.assertEqual(outcomes.refuse_owed(self.p, b, events, {}), 0)
        self.assertTrue(sminos.deferred())

    def test_a_title_whose_publication_failed_is_looked_at_again(self):
        """R3-11."""
        from unittest import mock
        mod, loop = self.loop()
        sid = "11111111-2222-4333-8444-555555555555"
        loop.known = {self.p.id: self.p}
        loop.inputs.peer_part = {self.p.id: {sid: {}}}
        with mock.patch.object(loop.D, "shared", return_value=True), \
                mock.patch.object(sminos, "transcript_title", return_value="T"), \
                mock.patch.object(loop.D, "publish_titles", lambda p, view: sminos.deferred("append failed") and 0), \
                mock.patch.object(loop.members, "drawn", return_value=None):
            loop.titles()
        self.assertNotIn(sid, loop.titled, "not remembered: the next pass publishes it again")

    def test_a_policy_change_gives_every_shared_project_a_state_turn(self):
        """R3-12: `daemon policy` nudges with no project; the endpoint's policy is written with no nudge at all
        (the pass reads it)."""
        from unittest import mock
        mod, loop = self.loop()
        loop.known = {self.p.id: self.p}
        policy = sminos.sibling_module("sminos_policy")
        with mock.patch.object(loop.D, "shared", return_value=True):
            loop.policy_moved()   # seeded
            loop.turns.clear()
            loop.nudged()
            self.assertNotIn(self.p.id, loop.turns, "unchanged: nothing")
            policy.write({"read_only": True})
            loop.nudged()
            self.assertEqual(loop.turns.get(self.p.id), mod.STATE)

    def test_a_flip_draws_and_delivers_only_its_own_session(self):
        """R3-14: a record alone moved (a busy/idle flip): its state turn makes its own row alone, and runs no
        project-wide delivery, settlement or release pass."""
        from unittest import mock
        mod, loop = self.loop()
        recs = {}
        sids = []
        for name in ("alpha", "beta", "gamma"):
            sid, proc = self.opened(name=name)
            recs[sid] = json.load(open(self.peer_path(proc.pid)))
            sids.append(sid)
        loop.logs.drain()
        loop.known = {self.p.id: self.p}
        loop.started = True
        loop.p.sessions.live_of = lambda want: {s: recs[s] for s in want if s in recs}
        for sid in sids:
            loop.inputs.session(sid, recs)
        loop.turns.clear()
        loop.inputs.restated = {}
        recs[sids[0]] = dict(recs[sids[0]], status="busy")   # the engine's flip: a new record object
        made, handed, whole = [], [], []
        real_member = sminos._member
        with mock.patch.object(loop.D, "shared", return_value=True), \
                mock.patch.object(sminos, "_member", lambda sid, *a, **k: made.append(sid) or real_member(sid, *a, **k)), \
                mock.patch.object(loop, "deliver", lambda *a: whole.append(a) or True), \
                mock.patch.object(loop, "deliver_members", lambda p, view, members, present=None:
                                  handed.extend(m.session for m in members) or True):
            loop.batch([("records", (sids[0],))])
        self.assertEqual(made, [sids[0]], "its own row alone")
        self.assertEqual(handed, [sids[0]])
        self.assertEqual(whole, [], "no project-wide delivery")
        self.assertEqual(loop.stats.get("full"), 0)

    def test_a_recipient_no_longer_deliverable_here_is_owed_nothing(self):
        """R3-15: its member left (or its project is known here no more): its scope is retired."""
        mod, loop = self.loop()
        gone = "11111111-2222-4333-8444-555555555555"
        loop.known = {self.p.id: self.p}
        loop.owed[("recipient", self.p.id, gone)] = {"tries": 1, "kind": None}
        loop.owed[("recipient", "forgotten", gone)] = {"tries": 1, "kind": None}
        loop.owed[("project", "forgotten")] = {"tries": 1, "kind": mod.FULL}
        loop.deliver(self.p, loop.members.drawn(self.p, loop.inputs.seats))
        self.assertNotIn(("recipient", self.p.id, gone), loop.owed)
        loop.forget_scopes()
        self.assertEqual(loop.owed, {})

    def test_an_emptied_restatement_file_owes_no_turn(self):
        """R3-16: `{}` is what _restatements leaves once its last entry is admitted or dropped."""
        mod, loop = self.loop()
        p = self.p._replace(hub={"url": "", "org": "o"})
        loop.known = {p.id: p}
        loop.passes = (loop.slot_of(p.id) + 1) % mod.RESOLVE_WHOLE   # not its rolling turn's pass
        path = os.path.join(p.home, loop.D.RESTATE_FILE)
        sminos.write_json(path, {})
        loop.backstop()
        self.assertNotIn(p.id, loop.turns)
        sminos.write_json(path, {"s": {"state": {"writer": "w", "seq": 1, "ts": "x"}}})
        loop.backstop()
        self.assertEqual(loop.turns.get(p.id), mod.FULL)

    def test_the_rolling_reconciliation_reaches_each_project_here_once_in_its_passes(self):
        """Every project with local evidence here a full turn once every RESOLVE_WHOLE passes, its pass fixed
        by its id whatever else comes or goes."""
        mod, loop = self.loop()
        pids = ["p%03d" % i for i in range(50)]
        loop.known = {pid: self.p._replace(id=pid, home=os.path.join(self.home, pid)) for pid in pids}
        loop.inputs.peer_part = {pid: {} for pid in pids}
        seen = {}
        for n in range(mod.RESOLVE_WHOLE):
            loop.passes = n
            loop.turns.clear()
            loop.backstop()
            for pid in loop.turns:
                seen[pid] = seen.get(pid, 0) + 1
        self.assertEqual(seen, {pid: 1 for pid in pids})

    # ---------------------------------------------------------------- round 3, the medium review

    def test_a_withdrawn_registration_is_not_restored_from_a_kept_resolution(self):
        """C1: the hub's resolution kept, then the hub removed from the .smns and the registration: the
        registration's fact gives a full turn that registers the checkout as it is now, never the snapshot."""
        import types
        mod, loop = self.loop()
        loop.install()
        self.addCleanup(loop.uninstall)
        p, smns = self.carried()
        sminos.forget_caches()
        self.assertIsNotNone(sminos.resolve_project(self.root).hub, "primed: the hub's resolution kept")
        loop.known = {p.id: p}
        loop.started = True
        with open(smns, "w") as f:
            json.dump({"project": p.id}, f)
        reg = os.path.join(p.home, "project.json")
        with open(reg) as f:
            d = json.load(f)
        sminos.write_json(reg, {k: v for k, v in d.items() if k != "hub"})
        loop.batch([("fact", types.SimpleNamespace(cls="project", path=reg))])
        with open(reg) as f:
            self.assertNotIn("hub", json.load(f), "the old org not put back")
        self.assertIsNone(loop.known[p.id].hub)

    def test_a_registration_lock_the_bound_gave_up_leaves_the_turn_owed(self):
        """C2: project.json.lock held past the loop's bound: the turn is unclean and owed, nothing escapes, and
        no second registration is tried to say so; an admission at the start is owed the same way."""
        import fcntl
        mod, loop = self.loop()
        p, smns = self.carried()
        with open(smns, "w") as f:
            json.dump({"project": p.id}, f)   # a changed binding: its full turn registers
        sminos.forget_caches()
        local = sminos.resolve_project(self.root)
        loop.known = {p.id: local}
        loop.started = True
        with open(os.path.join(p.home, "project.json.lock"), "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            sminos.bound_locks(0.01)
            try:
                loop.dirty(p.id, mod.FULL)
                loop.batch([])
                self.assertIn(("project", p.id), loop.owed, "owed, run again at its pace")
                loop.known = {}
                sminos.forget_caches()
                sid, proc = self.session()
                loop.p.sessions.live = lambda: {sid: json.load(open(self.peer_path(proc.pid)))}
                loop.admit(local, sid)
                self.assertIn(("admit", p.id), loop.owed)
            finally:
                sminos.bound_locks(None)
        sminos.forget_caches()
        loop.rerun(("admit", p.id))
        self.assertIn(p.id, loop.known, "admitted once the lock was free")
        self.assertNotIn(("admit", p.id), loop.owed)

    # ---------------------------------------------------------------- round 3, the convergence review

    def failed_admission(self, mod, loop, sessions=1):
        """A carried checkout's sessions admitted while project.json.lock is held past the loop's bound (its
        registration gone, so admitting writes): the admission owed, with the hub's binding."""
        import fcntl
        p, smns = self.carried()
        reg = os.path.join(p.home, "project.json")
        os.unlink(reg)
        procs = dict(self.session() for _ in range(sessions))
        sid = next(iter(procs))
        loop.p.sessions.live = lambda: {s: json.load(open(self.peer_path(proc.pid))) for s, proc in procs.items()}
        loop.started = True
        sminos.forget_caches()
        with open(reg + ".lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            sminos.bound_locks(0.01)
            try:
                for pid in loop.inputs.all_sessions(loop.p.sessions.live()):
                    loop.dirty(pid, mod.FULL)
            finally:
                sminos.bound_locks(None)
        self.assertIn(("admit", p.id), loop.owed)
        self.assertIsNotNone(loop.admits[p.id][0].hub, "saved with the hub")
        return p, smns, reg, sid

    def test_a_failed_admissions_retry_registers_the_checkout_as_it_is_now(self):
        """F2: the hub removed from the .smns while the admission waited: its retry registers the checkout as it
        resolves now, and the full turn in the same batch (its home already looked at) leaves no hub."""
        mod, loop = self.loop()
        loop.install()
        self.addCleanup(loop.uninstall)
        p, smns, reg, sid = self.failed_admission(mod, loop)
        with open(smns, "w") as f:
            json.dump({"project": p.id}, f)
        loop.rerun(("admit", p.id))   # no forget_caches between: one batch's backstop, then its turns
        self.assertNotIn(("admit", p.id), loop.owed)
        loop.turn(loop.known.get(p.id, p), mod.FULL)
        with open(reg) as f:
            self.assertNotIn("hub", json.load(f), "the withdrawn org not registered")
        self.assertIsNone(loop.known[p.id].hub)

    def test_an_admission_that_no_longer_applies_is_retired(self):
        """F2: the checkout another project's by the retry, or its session gone: nothing written, nothing owed."""
        mod, loop = self.loop()
        loop.install()
        self.addCleanup(loop.uninstall)
        p, smns, reg, sid = self.failed_admission(mod, loop)
        with open(smns, "w") as f:
            json.dump({"project": "other"}, f)
        loop.rerun(("admit", p.id))
        self.assertFalse(os.path.exists(reg), "not registered")
        self.assertNotIn(("admit", p.id), loop.owed)
        self.assertNotIn(p.id, loop.admits)
        self.assertNotIn(p.id, loop.known)

    def test_an_admission_another_registration_satisfied_is_owed_no_more(self):
        """F4: another process registered the project and refresh_known saw it before the retry: the admission
        retired, and no full turn asked for it, at that pass or any later one."""
        mod, loop = self.loop()
        p, smns, reg, sid = self.failed_admission(mod, loop)
        sminos.forget_caches()
        sminos.project_path(p, "log")   # another process's registration
        loop.refresh_known()
        self.assertIn(p.id, loop.known)
        loop.turns.clear()
        for _ in range(2):
            for scope in list(loop.owed):
                loop.rerun(scope)
        self.assertNotIn(("admit", p.id), loop.owed)
        self.assertNotIn(p.id, loop.admits)
        self.assertNotIn(p.id, loop.turns, "no full turn")

    def test_a_retry_takes_every_session_in_its_checkout_again(self):
        """The final review: two sessions in the checkout, the .smns naming another project before the retry: the
        retry drops the checkout's kept resolution for both, so neither stays in the old project and the pass that
        follows registers nothing of it."""
        mod, loop = self.loop()
        loop.install()
        self.addCleanup(loop.uninstall)
        p, smns, reg, sid = self.failed_admission(mod, loop, sessions=2)
        live = loop.p.sessions.live()
        self.assertEqual({s: loop.inputs.projects_of(s) for s in live}, {s: {p.id} for s in live})
        with open(smns, "w") as f:
            json.dump({"project": "other"}, f)
        loop.rerun(("admit", p.id))
        loop.stale_resolutions()   # the pass's look (pass_): by signature, then every session's evidence
        loop.inputs.all_sessions(live)
        self.assertEqual({s: loop.inputs.projects_of(s) for s in live}, {s: {"other"} for s in live})
        self.assertFalse(os.path.exists(reg), "the old project not registered from stale evidence")
        self.assertNotIn(("admit", p.id), loop.owed)

    def test_a_retry_that_fails_again_backs_off(self):
        """The final review: a lock that stays busy: each retry keeps the admission's debt, its tries counted, so
        the interval to the next grows."""
        import fcntl
        mod, loop = self.loop()
        loop.install()
        self.addCleanup(loop.uninstall)
        p, smns, reg, sid = self.failed_admission(mod, loop)
        scope = ("admit", p.id)
        gaps = []
        with open(reg + ".lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            sminos.bound_locks(0.01)
            try:
                for _ in range(3):
                    loop.keyed.pop(("retry", scope), None)   # due: its deadline taken (Loop.batch)
                    loop.rerun(scope)
                    self.assertIn(scope, loop.owed)
                    gaps.append(loop.keyed[("retry", scope)] - time.time())
            finally:
                sminos.bound_locks(None)
        self.assertEqual(loop.owed[scope]["tries"], 4)
        self.assertTrue(gaps[0] < gaps[1] < gaps[2], gaps)

    def seated(self, loop):
        """A carried checkout with a seat in it, the loop's seat partitions read (its resolution kept)."""
        loop.install()
        self.addCleanup(loop.uninstall)
        p, smns = self.carried()
        sid, proc = self.session()
        seed_seat("g", "w", session=sid, cwd=self.root)
        loop.inputs.read_seats()
        self.assertEqual(loop.inputs.projects_of(sid), {p.id})
        loop.started = True
        with open(smns, "w") as f:
            json.dump({"project": "other"}, f)
        return p, sid

    def test_a_registrations_fact_takes_the_seats_again_over_a_dropped_resolution(self):
        """F3: the fact's look drops the seat's kept resolution: the seat partitions are read again with it (the
        next pass's look finds nothing stale, so it would not), whatever the turns then write."""
        import types
        mod, loop = self.loop()
        p, sid = self.seated(loop)
        loop.fact(types.SimpleNamespace(cls="project", path=os.path.join(p.home, "project.json")))
        self.assertEqual(loop.inputs.projects_of(sid), {"other"})
        self.assertIn("other", loop.turns, "the project it moved to a full turn")

    def test_a_full_turns_dropped_resolution_takes_the_seats_again(self):
        """F3: binding_now's own drop of a moved resolution does the same."""
        mod, loop = self.loop()
        p, sid = self.seated(loop)
        loop.known = {p.id: p}
        loop.dirty(p.id, mod.FULL)
        loop.batch([])
        self.assertEqual(loop.inputs.projects_of(sid), {"other"})

    def echo_rig(self):
        from unittest import mock
        mod, loop = self.loop()
        recs, sids = {}, []
        for name in ("alpha", "beta", "gamma"):
            sid, proc = self.opened(name=name)
            recs[sid] = json.load(open(self.peer_path(proc.pid)))
            sids.append(sid)
        loop.install()   # the member layer's listeners, as daemon run has them
        self.addCleanup(loop.uninstall)
        sminos.PEER_RECORDS[:] = []   # the engine's records read from the files (the stub keeps none)
        sminos.PRESENCE[:] = []
        loop.logs.drain()
        loop.known = {self.p.id: self.p}
        loop.started = True
        loop.p.sessions.live_of = lambda want: {s: recs[s] for s in want if s in recs}
        for sid in sids:
            loop.inputs.session(sid, recs)
        loop.turns.clear()
        loop.inputs.restated = {}
        p = mock.patch.object(loop.D, "shared", return_value=True)
        p.start()
        self.addCleanup(p.stop)
        return mod, loop, recs, sids

    def test_a_flips_published_word_echoes_no_project_turn(self):
        """C3: the scoped state turn publishes the flipped session's word; that write's log fact, fed back,
        moves its row and asks for no log turn: no other member's row drawn, no project-wide delivery."""
        import types
        from unittest import mock
        mod, loop, recs, sids = self.echo_rig()
        recs[sids[0]] = dict(recs[sids[0]], status="busy")
        made, whole = [], []
        real_member, real_deliver = sminos._member, loop.deliver
        with mock.patch.object(sminos, "_member", lambda sid, *a, **k: made.append(sid) or real_member(sid, *a, **k)), \
                mock.patch.object(loop, "deliver", lambda *a: whole.append(a) or real_deliver(*a)):
            loop.batch([("records", (sids[0],))])
            self.assertEqual([e["kind"] for e in self.own(sids[0])][-1], "state", "its word published")
            path = sminos.writer_path(self.p, sminos.writer_id(sids[0]))
            loop.batch([("fact", types.SimpleNamespace(cls="log", path=path))])   # the publication's own fact
            loop.batch([])
        self.assertEqual(made, [sids[0]], "its own row alone, before and after the echo")
        self.assertEqual(whole, [])
        f = loop.figures()
        self.assertEqual((f["scoped"], f["log"], f["state"], f["full"]), (1, 0, 0, 0), f)
        self.assertEqual(f.get("words"), 1, "the echo was read, as words alone")

    def test_an_addressed_append_beside_the_echo_still_gets_its_log_turn(self):
        """C3: the same echo with a say addressed to a member written beside it: its log turn runs."""
        import types
        mod, loop, recs, sids = self.echo_rig()
        recs[sids[0]] = dict(recs[sids[0]], status="busy")
        loop.batch([("records", (sids[0],))])
        sminos._append(self.p, sminos.writer_id(sids[1]), [{"kind": "say", "session": sids[1], "from": "s-b",
                                                            "to": [{"session": sids[2]}], "text": "beside"}])
        paths = [sminos.writer_path(self.p, sminos.writer_id(s)) for s in sids[:2]]
        loop.batch([("fact", types.SimpleNamespace(cls="log", path=x)) for x in paths])
        self.assertEqual(loop.figures()["log"], 1, loop.figures())

    def test_a_title_published_is_not_published_again_before_the_drain(self):
        """RL10: the pass's titles publish a rename; a full turn after it in the same batch (the rolling
        reconciliation's), its view drawn before the drain read that append back, publishes it no second time."""
        mod, loop, recs, sids = self.echo_rig()
        sid = sids[0]
        with open(os.path.join(os.environ["HOME"], ".claude", "projects", "p-work", sid + ".jsonl"), "a") as f:
            f.write(json.dumps({"type": "custom-title", "customTitle": "renamed", "sessionId": sid}) + "\n")
        loop.titles()
        loop.turn(self.p, mod.FULL)
        sminos.forget_caches()
        self.assertEqual([e["title"] for e in self.own(sid) if e["kind"] == "titled"], ["renamed"])
        with open(os.path.join(os.environ["HOME"], ".claude", "projects", "p-work", sid + ".jsonl"), "a") as f:
            f.write(json.dumps({"type": "custom-title", "customTitle": "again", "sessionId": sid}) + "\n")
        loop.turn(self.p, mod.FULL)   # a full turn publishes it; the next, before the drain, does not
        loop.turn(self.p, mod.FULL)
        sminos.forget_caches()
        self.assertEqual([e["title"] for e in self.own(sid) if e["kind"] == "titled"], ["renamed", "again"])

    def test_a_partial_sweep_keeps_a_whole_sweeps_debt(self):
        """C5: a stop or a closing a sweep left undone stays owed until a whole sweep is clean."""
        from unittest import mock
        mod, loop = self.loop()

        def deferring(**k):
            sminos.deferred("a wake lock held")
        with mock.patch.object(loop.D, "sweep_threads", deferring):
            loop.threads_owed = None
            loop.sweep()
        self.assertIn(("sweep",), loop.owed)
        with mock.patch.object(loop.D, "sweep_threads", lambda **k: None):
            loop.threads_owed = {"other"}
            loop.sweep()
            self.assertIn(("sweep",), loop.owed, "a part clears nothing")
            loop.rerun(("sweep",))
            self.assertIsNone(loop.threads_owed, "run again whole")
            loop.sweep()
        self.assertNotIn(("sweep",), loop.owed)

    def test_the_service_carries_what_it_needs_and_no_retired_lever(self):
        """service_env: the machine name and devcloud's keys when set, and none of the levers M9 retired, so a
        service installed now, and the sessions it launches (launch_env), carry none."""
        from unittest import mock
        levers = {k: "x" for k in self.daemon.RETIRED_LEVERS}
        kept = {"DAEMON_HOST": "h1", "DEVCLOUD_SEED_FILE": "/seed", "DEVCLOUD_PROFILE": "p"}
        with mock.patch.dict(os.environ, {**levers, **kept}):
            env = self.daemon.service_env()
        self.assertEqual({k: env.get(k) for k in kept}, kept)
        self.assertEqual([k for k in levers if k in env], [])
        self.assertEqual(env["SMINOS_HOME"], sminos.root())
        with mock.patch.dict(os.environ, env, clear=True):
            launched = sminos.launch_env({"model": "x"})
        self.assertEqual([k for k in levers if k in launched], [])


class HistoryFlat(Rig):
    """M7 of the events spec: the rolling full turn of a project whose local member has a final record and a
    current publication reads nothing of the log whole (sminos_members.ProjectedLog: Logs.stats["whole"]), so its
    cost does not grow with the log's history; nor does a hub project's look for writers under a former name."""

    def fill(self, n, seed=0, writers=40, prefix="otherhost"):
        """n events by `writers` other writers: joins, states, says, `continued` retirements, rejoins."""
        import random
        import uuid
        rng = random.Random(seed)
        sids = [str(uuid.UUID(int=rng.getrandbits(128), version=4)) for _ in range(writers)]
        seqs, files, joined = {s: 0 for s in sids}, {s: [] for s in sids}, set()
        t0 = time.time() - n - 60
        for i in range(n):
            sid = rng.choice(sids)
            seqs[sid] += 1
            e = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t0 + i)) + ".000Z",
                 "writer": "%s/%s" % (prefix, sid), "seq": seqs[sid], "session": sid}
            r = rng.random()
            if sid not in joined or r < 0.03:
                e.update(kind="joined", alias="a" + sid[:4], machine=prefix, cwd="/x", by="",
                         origin={"kind": "terminal"})
                joined.add(sid)
            elif r < 0.05:
                e.update(kind="retired", by="", reason="continued", to=rng.choice(sids))
                joined.discard(sid)
            elif r < 0.3:
                e.update(kind="state", state=rng.choice(["busy", "idle"]))
            else:
                e.update(kind="say", text="hello %d" % i)
            files[sid].append(e)
        for sid, evs in files.items():
            with open(sminos.writer_path(self.p, "%s/%s" % (prefix, sid)), "a") as f:
                f.write("".join(json.dumps(e) + "\n" for e in evs))
        sminos.forget_caches()
        return sids

    def quiet_turns(self, n, turns=5):
        """(CPU seconds a quiet full turn, whole reads over them, the old whole-log index's scans), at a log of n
        events besides the member's own."""
        from unittest import mock
        self.fresh()
        sys.path.insert(0, SCRIPTS)
        import sminos_loop as mod
        records = sminos.records_module()
        sid, _ = self.opened(name="alpha")
        records.establish(sid, records.default_provenance("hook"))   # final: publish_owners is reached
        self.fill(n, seed=n)
        loop = mod.Loop(Stub(os.environ["SMINOS_HOME"]), interval=1.0)
        loop.known = {self.p.id: self.p}
        loop.started = True
        sminos.RESOLUTION_SIG[:] = [mod.resolution_sig]
        self.addCleanup(sminos.RESOLUTION_SIG.clear)

        def turn():
            sminos.forget_caches(keep_resolution=True)
            loop.logs.sync(self.p)   # what the waiter's facts would have drained
            loop.turn(self.p, mod.FULL)
        for _ in range(3):
            turn()   # its publication made, and read back: quiet from here
        self.assertTrue(sminos.publication_current(
            sminos.publication(loop.logs.lineage(self.p.home)[1][sid]), sminos.published_provenance(sid)))
        whole = loop.logs.stats["whole"]
        scans = []
        real = sminos._lineage_scan
        with mock.patch.object(sminos, "_lineage_scan", lambda events: scans.append(1) or real(events)):
            best = None
            for _ in range(turns):
                t0 = time.process_time()
                turn()
                took = time.process_time() - t0
                best = took if best is None else min(best, took)
        return best, loop.logs.stats["whole"] - whole, len(scans)

    def test_a_quiet_full_turn_reads_no_whole_log_and_does_not_grow_with_history(self):
        small = self.quiet_turns(1000)
        big = self.quiet_turns(10000)
        for n, (cpu, whole, scans) in ((1000, small), (10000, big)):
            self.assertEqual(whole, 0, "%d events: the log read whole on a quiet full turn" % n)
            self.assertEqual(scans, 0, "%d events: the lineage index scanned from the log" % n)
        # The structural assertions above are the proof; the CPU ratio has generous slack for loaded runners
        # (the measured figures, about 1.0, are in the spec's Outcomes).
        self.assertLess(big[0], max(small[0], 0.002) * 3.0,
                        "CPU %.4f s at 10k against %.4f s at 1k" % (big[0], small[0]))

    def test_the_former_writers_look_reads_no_log_unless_a_late_writer_is_unsaid(self):
        """notice_former_writers on a hub project of a renamed machine: a writer under a former name that wrote
        only before the enrollment costs no read of the log; one that wrote a second past it is said once."""
        from unittest import mock
        sys.path.insert(0, SCRIPTS)
        import sminos_members
        olds = self.fill(2000, prefix="oldname")
        since = int(time.time()) - 30   # every filled event is before it
        logs = sminos_members.Logs(os.environ["SMINOS_HOME"])
        logs.sync(self.p)
        said = []
        with mock.patch.object(sminos, "machine_identity", return_value=("testhost", {"oldname": frozenset()})), \
                mock.patch.object(self.daemon, "enrolled_at", return_value=since), \
                mock.patch.object(sminos, "daemon_log", lambda text: said.append(text)):
            record = {}

            def look():
                view = sminos.View([], [], [], sminos_members.ProjectedLog(logs, self.p), logs.info(self.p.home), 0,
                                   ())
                self.daemon.notice_former_writers(self.p, view, record)
            look()
            self.assertEqual((logs.stats["whole"], said), (0, []), "only before the enrollment: nothing read")
            w = "oldname/" + olds[0]
            with open(sminos.writer_path(self.p, w), "a") as f:
                f.write(json.dumps({"ts": sminos.now(ms=True), "writer": w, "seq": 10 ** 6, "session": olds[0],
                                    "kind": "say", "text": "late"}) + "\n")
            logs.sync(self.p)
            look()
            self.assertEqual(logs.stats["whole"], 1, "a late writer not said yet: the log read to say it")
            self.assertEqual(len(said), 1, said)
            self.assertIn("still writes as oldname", said[0])
            self.assertEqual(record.get("former_writers"), [w])
            look()
            self.assertEqual((logs.stats["whole"], len(said)), (1, 1), "said: never read again for it")
            # A writer under a former name whose late events all came from the hub (they carry `mac`): read once,
            # never said, and not read again until its file moves (the events spec's M8).
            w2 = "oldname/" + olds[1]

            def hub_event(text, mac=True, ts=None):
                with open(sminos.writer_path(self.p, w2), "a") as f:
                    f.write(json.dumps({"ts": ts or sminos.now(ms=True), "writer": w2, "seq": 10 ** 6 + len(text),
                                        "session": olds[1], "kind": "say", "text": text,
                                        **({"mac": "x" * 8} if mac else {})}) + "\n")
                logs.sync(self.p)
            hub_event("from the hub")
            look()
            self.assertEqual((logs.stats["whole"], len(said)), (2, 1), "the hub's late event: read once, not said")
            for _ in range(3):
                look()
            self.assertEqual(logs.stats["whole"], 2, "nothing of it moved: never read again")
            time.sleep(0.002)
            hub_event("from the hub again")
            look()
            self.assertEqual((logs.stats["whole"], len(said)), (3, 1), "its file moved: read again")
            time.sleep(0.002)
            # One of this machine's whose ts is a second earlier than the hub's last (a skewed clock), still past
            # the enrollment: the writer's latest ts does not move, its file does, and it is said.
            earlier = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 1)) + ".000Z"
            hub_event("this machine's", mac=False, ts=earlier)
            look()
            self.assertEqual((logs.stats["whole"], len(said)), (4, 2), "one of this machine's: said")
            self.assertEqual(record.get("former_writers"), [w, w2])


class PeerReadKept(Rig):
    """M8 of the events spec: a fresh read of the engine's records (sminos.running_now, every delivery's
    hold_now) parses a record again only once its file's stat key moved (sminos._peer_file), and keeps no parse
    of a file written within REGISTRY_RACY_NS."""

    def write(self, path, rec):
        with open(path, "w") as f:
            json.dump(rec, f)

    def test_a_record_is_parsed_again_only_once_its_file_moved(self):
        from unittest import mock
        d = os.path.join(os.environ["HOME"], ".claude", "sessions")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "4242.json")
        rec = {"pid": 4242, "sessionId": "11111111-2222-4333-8444-555555555555", "cwd": "/x", "kind": "interactive"}
        other = dict(rec, sessionId="11111111-2222-4333-8444-666666666666")   # the same size
        real_ns = time.time_ns
        self.write(path, rec)
        sminos.forget_caches()

        def ids(later=0.0):
            """The record's session as a fresh read gives it, `later` seconds from now on the reader's clock."""
            with mock.patch.object(sminos.time, "time_ns", lambda: real_ns() + int(later * 1e9)):
                return [r["sessionId"] for r in sminos._peer_files()[0] if r.get("pid") == 4242]
        # Written just now: read, and its parse not kept, so a rewrite in the same clock tick is read too.
        self.assertEqual(ids(), [rec["sessionId"]])
        self.assertNotIn(path, sminos._PEER_KEPT)
        self.write(path, other)
        self.assertEqual(ids(), [other["sessionId"]])
        # Its mtime put back far in the past: the ctime of the write is recent, so nothing is kept yet.
        t = time.time() - 60
        os.utime(path, (t, t))
        self.assertEqual(ids(), [other["sessionId"]])
        self.assertNotIn(path, sminos._PEER_KEPT, "a recent ctime is no file that held still")
        # Held still past REGISTRY_RACY_NS: kept, and not parsed again while nothing of it moves.
        self.assertEqual(ids(later=2), [other["sessionId"]])
        self.assertIn(path, sminos._PEER_KEPT)
        with mock.patch.object(sminos.json, "load", side_effect=AssertionError("parsed again")):
            self.assertEqual(ids(later=3), [other["sessionId"]], "held still and unmoved: not parsed again")
        # Written in place, the same size, its mtime put back as it was: the ctime moved, so it is read again.
        # On a filesystem whose clock is coarse the first rewrite can land in the ctime it already had: write
        # again until the ctime moves (bounded), so the case is the one named whatever the clock's resolution.
        st = os.stat(path)
        deadline = time.time() + 3
        while True:
            self.write(path, rec)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            if os.stat(path).st_ctime_ns != st.st_ctime_ns or time.time() > deadline:
                break
            time.sleep(0.05)
        self.assertNotEqual(os.stat(path).st_ctime_ns, st.st_ctime_ns, "the ctime never moved")
        self.assertEqual(ids(later=3), [rec["sessionId"]])
        os.unlink(path)
        self.assertEqual(ids(), [])


class FleetFlat(Rig):
    """M7 of the events spec: the coverage pass (Loop.pass_) over a fleet of registered checkouts where nothing
    moved resolves no root again (refresh_known's resolutions are kept by resolution_sig), and costs about the
    same per project at 10x the projects; a .smns written under one root is resolved again at the next pass,
    that root alone, and every root at the RESOLVE_WHOLE pass."""

    def fleet(self, n):
        import shutil
        template = os.path.join(self.home, "template")
        if not os.path.isdir(template):
            subprocess.run(["git", "init", "-q", template], check=True)
        base = os.path.join(self.home, "fleet%d" % n)
        roots = []
        for i in range(n):
            root = os.path.join(base, "r%05d" % i)
            os.makedirs(root)
            shutil.copytree(os.path.join(template, ".git"), os.path.join(root, ".git"))
            sminos.project_path(sminos.resolve_project(root), "log")
            roots.append(root)
        sminos.forget_caches()
        return roots

    def passes(self, n, quiet=4):
        """(CPU seconds of the cheapest quiet pass, roots resolved over the quiet passes, the loop, its roots)."""
        from unittest import mock
        self.fresh()
        sys.path.insert(0, SCRIPTS)
        import sminos_loop as mod
        roots = self.fleet(n)
        loop = mod.Loop(Stub(os.environ["SMINOS_HOME"]), interval=1.0)
        sminos.RESOLUTION_SIG[:] = [mod.resolution_sig]
        self.addCleanup(sminos.RESOLUTION_SIG.clear)
        loop.started = True
        for i in range(2):
            loop.passes = i   # the first is the RESOLVE_WHOLE pass
            sminos.forget_caches(keep_resolution=True)
            loop.pass_()
        resolved = []
        real = sminos._read_project
        best = None
        with mock.patch.object(sminos, "_read_project", lambda cwd, fresh: resolved.append(cwd) or real(cwd, fresh)):
            for i in range(quiet):
                loop.passes = 10 * i   # pass_ adds one: never the RESOLVE_WHOLE pass
                sminos.forget_caches(keep_resolution=True)
                t0 = time.process_time()
                loop.pass_()
                took = time.process_time() - t0
                best = took if best is None else min(best, took)
        return best, resolved, loop, roots

    def test_a_quiet_pass_resolves_nothing_again_and_costs_the_same_per_project(self):
        small, resolved, _, _ = self.passes(30)
        self.assertEqual(resolved, [], "30 projects: a quiet pass resolved a root again")
        big, resolved, loop, roots = self.passes(300)
        self.assertEqual(resolved, [], "300 projects: a quiet pass resolved a root again")
        self.assertGreaterEqual(len(loop.known), 300)
        # Per project, with generous slack for loaded runners (the measured ratio, about 1.0, is in the spec's
        # Outcomes): no part of the pass grows faster than the fleet.
        self.assertLess(big / 300, max(small / 30, 0.00005) * 3.0,
                        "CPU %.4f s at 300 projects against %.4f s at 30" % (big, small))

    def test_a_smns_written_is_seen_at_the_next_pass_and_only_its_root_resolved(self):
        from unittest import mock
        _, _, loop, roots = self.passes(20, quiet=1)
        target = roots[7]
        before = loop.known.copy()
        with open(os.path.join(target, ".smns"), "w") as f:
            json.dump({"project": "moved-here"}, f)
        resolved = []
        real = sminos._read_project
        with mock.patch.object(sminos, "_read_project", lambda cwd, fresh: resolved.append(cwd) or real(cwd, fresh)):
            loop.passes = 20
            sminos.forget_caches(keep_resolution=True)
            loop.pass_()
            self.assertEqual(sorted(set(resolved)), [os.path.abspath(target)], "that root alone")
            self.assertEqual(sminos.resolve_project(target).id, "moved-here")
            del resolved[:]
            loop.passes = 29   # pass_ makes it 30: the RESOLVE_WHOLE pass
            sminos.forget_caches(keep_resolution=True)
            loop.pass_()
        self.assertTrue(set(map(os.path.abspath, roots)) <= set(resolved), "every root at the RESOLVE_WHOLE pass")
        self.assertEqual(set(before) - set(loop.known), set(), "no registration lost")



class OwnFleet(Rig):
    """A fleet of registered checkouts and one session's own events in them (JoinFlat)."""

    SID = "11111111-2222-4333-8444-555555555555"

    def setup_fleet(self, n):
        self.fresh()
        sys.path.insert(0, SCRIPTS)
        import sminos_members
        roots = FleetFlat.fleet(self, n)
        projects = [sminos.resolve_project(r) for r in roots]
        logs = sminos_members.Logs(os.environ["SMINOS_HOME"])
        self.addCleanup(sminos.SESSION_HOMES.clear)
        return projects, logs

    def own(self, p, kind, **fields):
        e = {"kind": kind, "session": self.SID, "alias": "x", "by": "", **fields}
        sminos._append(p, sminos.writer_id(self.SID), [e])


class JoinFlat(OwnFleet):
    """M7 of the events spec: a join's look for where the session comes from (sminos.moved_here, every join on
    sight) reads the session's own files only in the logs the member layer says may hold an event of its own
    (Logs.own_homes, sminos.SESSION_HOMES), not in every project known here, so it does not grow with the
    fleet; its answer is the one a read of every project gives."""

    def answers(self, projects, logs, target):
        """moved_here's answer with the hook and without it, and the projects whose files it read with it."""
        from unittest import mock
        logs.sync_all()   # what the waiter would have noted
        sminos.SESSION_HOMES[:] = []
        sminos.forget_caches()
        whole = sminos.moved_here(target, self.SID)
        sminos.SESSION_HOMES[:] = [logs.own_homes]
        read = []
        real = sminos._own_events
        with mock.patch.object(sminos, "_own_events", lambda p, sid, *a, **k: read.append(p.id) or real(p, sid, *a, **k)):
            sminos.forget_caches()
            hooked = sminos.moved_here(target, self.SID)
        return whole, hooked, read

    def test_the_answer_is_every_project_reads_and_only_the_sessions_logs_are_read(self):
        projects, logs = self.setup_fleet(12)
        target, elsewhere, third = projects[0], projects[5], projects[9]
        self.assertEqual(self.answers(projects, logs, target)[:2], (False, False), "no event of its own anywhere")
        self.own(elsewhere, "joined")
        whole, hooked, read = self.answers(projects, logs, target)
        self.assertEqual((whole, hooked), (True, True), "a member elsewhere: a move %r %r" % (
            logs.own_homes(self.SID), elsewhere.home))
        self.assertEqual(read, [elsewhere.id], "its one log read")
        self.own(elsewhere, "retired", reason="moved", project=third.id)
        self.assertEqual(self.answers(projects, logs, target)[:2], (False, False), "moved to another project")
        self.own(elsewhere, "joined")
        self.own(elsewhere, "retired", reason="moved", project=target.id)
        self.assertEqual(self.answers(projects, logs, target)[:2], (True, True), "moved here")
        logs.synced = False   # before the baseline (the start's first slice): no answer, every project read
        sminos.SESSION_HOMES[:] = [logs.own_homes]
        self.assertIsNone(logs.own_homes(self.SID))
        logs.synced = True
        bad = os.path.join(third.home, "log")
        logs.unread.add(third.home)   # a project whose read failed is read again here: unread is never absence
        self.assertIn(os.path.abspath(third.home), logs.own_homes(self.SID))
        logs.unread.discard(third.home)
        self.assertTrue(os.path.isdir(bad))

    def test_an_unannounced_join_in_a_file_known_only_for_its_words_is_found(self):
        """A writer file of the session that held only `say`s gives it no row there, but it is a file of its own:
        a `joined` appended to it that nobody announced (an older copy on macOS writes no fact) is in the
        answer, as a read of every project finds it."""
        projects, logs = self.setup_fleet(6)
        target, elsewhere = projects[0], projects[3]
        self.own(elsewhere, "say", text="hi")
        logs.sync_all()
        self.assertNotIn(self.SID, logs.where, "a `say` alone is no row")
        self.own(elsewhere, "joined")   # unannounced: no sync, no note
        sminos.SESSION_HOMES[:] = []
        sminos.forget_caches()
        whole = sminos.moved_here(target, self.SID)
        sminos.SESSION_HOMES[:] = [logs.own_homes]
        sminos.forget_caches()
        hooked = sminos.moved_here(target, self.SID)
        self.assertEqual((whole, hooked), (True, True), logs.own_homes(self.SID))
        self.assertEqual(logs.own_homes(self.SID), {os.path.abspath(elsewhere.home)})

    def test_a_writer_files_session_is_read_from_its_name(self):
        import sminos_members
        sid = self.SID
        for name, want in (("mac.local.%s.jsonl" % sid, sid), ("h.%s~0123456789abcdef.jsonl" % sid, sid),
                           ("a.b.c.%s.jsonl" % sid, sid), ("host.human.jsonl", None), ("%s.jsonl" % sid, None),
                           ("hx%s.jsonl" % sid, None), ("h.%s~short.jsonl" % sid, None), ("h.%s.json" % sid, None),
                           # a host given with a `~` (DAEMON_HOST as set, before an enrolment): its plain file, its stream
                           ("lab~mac.%s.jsonl" % sid, sid), ("lab~mac.%s~0123456789abcdef.jsonl" % sid, sid)):
            self.assertEqual(sminos_members.file_session(name), want, name)

    def test_the_loop_drains_first_so_an_announced_write_is_in_the_answer_and_answers_on_its_own_thread_alone(self):
        import threading
        projects, logs = self.setup_fleet(6)
        import sminos_loop
        loop = sminos_loop.Loop(Stub(os.environ["SMINOS_HOME"]), interval=1.0)
        loop.logs.sync_all()   # the baseline
        loop.owner_thread = threading.get_ident()
        self.own(projects[2], "joined")
        loop.logs.note(os.path.join(projects[2].home, "log", sminos.writer_id(self.SID).replace("/", ".") + ".jsonl"))
        self.assertEqual(loop.session_homes(self.SID), {os.path.abspath(projects[2].home)},
                         "noted and not yet drained: drained first")
        other = []
        t = threading.Thread(target=lambda: other.append(loop.session_homes(self.SID)))
        t.start()
        t.join()
        self.assertEqual(other, [None], "another thread: no answer, every project read")

    def test_a_joins_look_does_not_grow_with_the_fleet(self):
        figures = {}
        for n in (30, 300):
            projects, logs = self.setup_fleet(n)
            self.own(projects[3], "joined")
            logs.sync_all()   # what the waiter would have noted
            sminos.SESSION_HOMES[:] = [logs.own_homes]
            best = None
            for _ in range(5):
                sminos.forget_caches(keep_resolution=True)
                sminos.known_logs()   # warm, as a turn's caches are
                t0 = time.process_time()
                self.assertTrue(sminos.moved_here(projects[0], self.SID))
                took = time.process_time() - t0
                best = took if best is None else min(best, took)
            figures[n] = best
        # Generous slack for loaded runners (the measured figures are in the spec's Outcomes).
        self.assertLess(figures[300], max(figures[30], 0.0005) * 3.0, figures)


class LiveStub(Stub):
    """Stub, with these live sessions (their engine records) as the session layer would hold them."""

    def __init__(self, home, live):
        super().__init__(home)
        self.sessions.live = lambda: dict(live)
        self.sessions.live_of = lambda sids: {s: live[s] for s in sids if s in live}
        self.sessions.presence = lambda sid: "running" if sid in live else "absent"


class StartFlat(Rig):
    """M7 of the events spec: the start's first delivery. Before the member layer's baseline (every project's log
    read) the start reads the projects with local evidence here alone and gives them their start turns, so a say
    pending for a local recipient is handed to its delivery pass at a cost that does not grow with the projects
    this machine knows; nothing in that window reads a project not read yet as empty."""

    def fleet(self, n, events=10):
        import shutil
        import uuid
        template = os.path.join(self.home, "template")
        if not os.path.isdir(template):
            subprocess.run(["git", "init", "-q", template], check=True)
        for i in range(n):
            root = os.path.join(self.home, "fleet", "r%05d" % i)
            os.makedirs(root)
            shutil.copytree(os.path.join(template, ".git"), os.path.join(root, ".git"))
            q = sminos.resolve_project(root)
            sminos.project_path(q, "log")
            sids = [str(uuid.uuid4()) for _ in range(3)]
            for k, sid in enumerate(sids):
                evs = [{"kind": "joined", "session": sid, "alias": "r%d" % k, "machine": "remote%d" % k}]
                evs += [{"kind": "say", "session": sid, "from": "r%d" % k, "to": [{"session": sids[(k + 1) % 3]}],
                         "text": "hello %d" % j} for j in range(events)]
                sminos._append(q, "remote%d/%s" % (k, sid), evs)
        sminos.forget_caches()

    def live_records(self):
        out = {}
        d = os.path.join(os.environ["HOME"], ".claude", "sessions")
        for name in os.listdir(d):
            with open(os.path.join(d, name)) as f:
                r = json.load(f)
            out[r["sessionId"]] = r
        return out

    def start(self, n, cold=False):
        """(CPU seconds from begin to the first delivery pass of the pending say, the projects the member layer
        had read then, the reads of the member layer in that window of a project not read yet, the loop)."""
        from unittest import mock
        self.fresh()
        sys.path.insert(0, SCRIPTS)
        import sminos_loop as mod
        a, _ = self.opened(name="alpha")
        if cold:
            b, _ = self.live(name="beta")   # a recipient no join names yet: a member once reconciled
        else:
            b, _ = self.opened(name="beta")
        self.fleet(n)
        sminos._append(self.p, sminos.writer_id(a),
                       [{"kind": "say", "session": a, "from": "s-alpha", "to": [{"session": b}], "text": "pending"}])
        sminos.forget_caches()
        loop = mod.Loop(LiveStub(os.environ["SMINOS_HOME"], self.live_records()), interval=1.0)
        logs = loop.logs
        first, unread = [], []
        t0 = []

        def submit(job):
            if not first and job.key == (self.p.id, b):
                first.append((time.process_time() - t0[0], len(logs.projects)))

        def watched(name):
            real = getattr(logs, name)

            def call(home, *a, **k):
                home = os.path.abspath(home)
                if not logs.synced and home not in logs.ahead:
                    unread.append((name, os.path.basename(home)))
                return real(home, *a, **k)
            return call
        loop.deliveries.submit = submit
        self.turns_taken = []
        real_turn = loop.turn

        def turn(q, kind, *a, **k):
            self.turns_taken.append((q.id, kind))
            return real_turn(q, kind, *a, **k)
        loop.turn = turn
        with mock.patch.multiple(logs, **{x: watched(x) for x in ("info", "memberships", "lineage", "delivery",
                                                                  "writer_marks", "log_generation")}):
            loop.install()
            try:
                t0.append(time.process_time())
                loop.begin()
                for _ in range(200):
                    if not loop.backlog and not loop.turns:
                        break
                    loop.batch([])
            finally:
                loop.uninstall()
        self.assertTrue(first, "the pending say was handed to its delivery pass")
        self.assertFalse(loop.backlog, "every project's first full turn taken")
        self.assertTrue(logs.synced and len(logs.projects) >= n + 1, "every project read after the slice")
        return first[0][0], first[0][1], unread, loop

    def test_the_first_delivery_reads_the_projects_here_alone_and_does_not_grow_with_the_fleet(self):
        small, read, unread, _ = self.start(30)
        self.assertEqual(unread, [], "a project not read yet was read as empty")
        self.assertEqual(read, 1, "the projects here alone read before the first delivery")
        big, read, unread, _ = self.start(300)
        self.assertEqual(unread, [])
        self.assertEqual(read, 1, "the projects here alone, whatever the fleet")
        # The structural assertion above is the proof; the CPU ratio has generous slack for loaded runners (the
        # measured figures are in the spec's Outcomes).
        self.assertLess(big, max(small, 0.01) * 3.0, "CPU %.3f s at 300 projects against %.3f s at 30" % (big, small))

    def test_a_cold_homes_recipient_is_joined_and_delivered_before_the_baseline(self):
        _, read, unread, loop = self.start(30, cold=True)
        self.assertEqual(unread, [])
        self.assertEqual(read, 1, "its full turn joined it, its delivery handed over, before the rest was read")
        self.assertNotIn(self.p.id, loop.backlog)

    def test_a_quiet_project_here_takes_one_full_turn_at_the_start(self):
        """Its full turn ahead of the baseline settles what its read ahead asked for: the drain after it brings no
        second one (outside the slice's budget), since nothing of it moved since."""
        import sminos_loop as mod
        _, _, _, loop = self.start(5)
        self.assertEqual([k for q, k in self.turns_taken if q == self.p.id], [mod.LOG, mod.FULL],
                         "its start's log turn and one full turn")

    def test_the_projects_that_may_owe_a_local_recipient_are_read_first_and_the_small_before_the_large(self):
        """M8 (the start at 300 live): each project here is read and given its log turn in ahead_order, so the
        first delivery waits for its own project's read, not for every log with local evidence."""
        import types
        sys.path.insert(0, SCRIPTS)
        import sminos_loop as mod
        self.fresh()
        loop = mod.Loop(Stub(os.environ["SMINOS_HOME"]), interval=1.0)
        sid = "11111111-2222-4333-8444-555555555555"
        projects = {}
        for name, size, delivered in (("quiet-big", 50000, "after"), ("quiet-small", 10, "after"),
                                      ("owed-big", 40000, "before"), ("never", 20, None)):
            home = os.path.join(self.home, "order", name)
            os.makedirs(os.path.join(home, "log"))
            os.makedirs(os.path.join(home, "delivered"))
            log = os.path.join(home, "log", "w.%s.jsonl" % sid)
            with open(log, "w") as f:
                f.write("x" * size)
            os.utime(log, (time.time() - 100, time.time() - 100))
            if delivered:
                rec = os.path.join(home, "delivered", sminos.reader_key(sid) + ".json")
                with open(rec, "w") as f:
                    f.write("{}")
                t = time.time() - (50 if delivered == "after" else 200)
                os.utime(rec, (t, t))
            projects[name] = types.SimpleNamespace(id=name, home=home)
        loop.inputs.local = lambda p, _all=None: {sid: {}}
        order = [p.id for p in sorted(projects.values(), key=loop.ahead_order)]
        self.assertEqual(order, ["never", "owed-big", "quiet-small", "quiet-big"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
