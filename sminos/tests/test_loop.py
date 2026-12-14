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

CLI = os.path.join(SCRIPTS, "sminos.py")
REFUSING = os.path.join(HERE, "refusing_inbox.py")
INBOX = os.path.join(HERE, "inbox_standin.py")
BIG = "x" * 400000   # past a unix socket's buffer: a refused frame fails in the sender's sendall


class Daemon(Rig):
    """Rig, with `daemon run` on the projection over its home."""

    interval = 1.0
    extra = {}

    def start_daemon(self, **env):
        e = dict(os.environ)
        e.update({"SMINOS_SWEEP_EVERY": "30", "SMINOS_DERIVE_EVERY": "0", **self.extra, **env})
        e.pop("SMINOS_DAEMON_LOOP", None)
        self.dlog = open(os.path.join(self.home, "daemon.out"), "a")
        self.addCleanup(self.dlog.close)
        proc = subprocess.Popen([sys.executable, "-B", CLI, "daemon", "run", "--interval", str(self.interval)],
                                env=e, stdout=self.dlog, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop_daemon, proc)
        status = os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")
        self.assertTrue(wait_for(lambda: self.loop_figures(status).get("startMs") is not None, 60),
                        "the loop started: %s" % self.daemon_log())
        self.dproc = proc
        return proc

    def loop_figures(self, status=None):
        status = status or os.path.join(os.environ["SMINOS_HOME"], "daemon", "waiter.json")
        try:
            with open(status) as f:
                return json.load(f).get("loop") or {}
        except (OSError, ValueError):
            return {}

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
        for i in range(5):
            t0 = time.time()
            self.append_say(a, c, "unrelated %d" % i)
            self.assertTrue(wait_for(lambda: self.received(c, "unrelated %d" % i), 10, step=0.002))
            times.append(time.time() - t0)
        self.assertLess(max(times), 0.5, "gamma's deliveries while beta's push hangs: %r" % times)
        os.unlink(self.inboxes[b] + ".hold")

    def test_hints_never_count_a_retry_and_an_outage_spends_no_budget(self):
        """A failed push is tried again only at its retry deadline: a flood of unrelated writes to the same
        project (each a turn of it) and of nudges counts nothing. Without deliver_next's `paced` every turn
        would count an attempt. The recipient back after the outage gets its message."""
        a, _ = self.opened(name="alpha", inbox=True)
        b, bproc = self.opened(name="beta", inbox=True)
        c, _ = self.opened(name="gamma", inbox=True)
        _, refused = self.refusing(b, bproc)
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
        self.assertEqual((after["full"] - before["full"], after["whole"] - before["whole"]), (0, 0),
                         "flips gave full turns or whole reads: before %s after %s" % (before, after))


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
                mock.patch("builtins.open", watch):
            sig = self.sig(wt)
        self.assertIn("?", repr(sig))
        self.assertFalse([x for x in opened if os.path.realpath(x).startswith(git)], opened)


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
        self.owner = None
        self.sessions = types.SimpleNamespace(live=lambda: {}, presence=lambda sid: "absent", peer_records=lambda: [],
                                              subscribe=lambda fn: None, record_listeners=[])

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

    def test_a_waiter_that_failed_or_never_got_ready_falls_back_before_anything_is_installed(self):
        from unittest import mock
        mod, loop = self.loop(ready=False)
        with mock.patch.object(mod, "READY_WAIT", 0.05):
            self.assertEqual(loop.run([]), mod.FALLBACK)
        self.assertEqual(sminos.LOCAL_SESSIONS, [], "nothing installed")
        mod, loop = self.loop(failed="OSError('no kqueue')")
        self.assertEqual(loop.run([]), mod.FALLBACK)
        self.assertIsNone(loop.p.owner)

    def test_the_channels_pass_runs_at_most_once_an_interval(self):
        """Its pushes count attempts (sminos_channels.deliver): a flood of asks is one pass an interval, the
        later ask taken at its deadline."""
        mod, loop = self.loop()
        ran = []
        loop._side = lambda jobs, *a: ran.append(jobs)
        loop.ask_side("channels")
        loop.start_side()
        wait_for(lambda: ran, 2)
        self.assertEqual(ran, [["channels"]])
        loop.side["running"] = None   # its done
        loop.ask_side("channels", "replies")
        loop.start_side()
        wait_for(lambda: len(ran) == 2, 2)
        self.assertEqual(ran[1], ["replies"], "the replies at once, the channels at their deadline")
        due = loop.keyed.get(("channels",))
        self.assertIsNotNone(due)
        self.assertAlmostEqual(due, loop.side["channels_at"] + loop.interval, delta=0.01)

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

    def test_an_unreadable_smns_withholds_and_is_never_kept_as_permission(self):
        """Publishing asks the root .smns at the upload boundary (E8): one that cannot be read withholds, at
        each look, and the next readable one decides."""
        import types
        sys.path.insert(0, SCRIPTS)
        import sminos_uplink
        smns = os.path.join(self.root, ".smns")
        with open(smns, "w") as f:
            json.dump({"project": "carried", "hub": {"url": "http://127.0.0.1:9", "org": "o"}}, f)
        p = self.project_of(self.root)
        self.assertEqual(p.id, "carried")
        Link = sminos_uplink.Link
        link = types.SimpleNamespace(smns_seen={}, cred={"org": "o"}, UNSURE=getattr(Link, "UNSURE", ""))
        link.unsure = lambda p, seen: Link.unsure(link, p, seen)
        self.assertEqual(Link.withdrawn(link, p), "", "carried")
        with open(smns, "w") as f:
            f.write('{"project": "carried", "hub": ')   # torn mid-save
        self.assertTrue(Link.withdrawn(link, p), "withheld")
        self.assertTrue(Link.withdrawn(link, p), "asked again: nothing was kept as permission")
        with open(smns, "w") as f:
            json.dump({"project": "carried", "hub": {"url": "http://127.0.0.1:9", "org": "o"}, "x": 1}, f)
        self.assertEqual(Link.withdrawn(link, p), "", "readable again")


if __name__ == "__main__":
    unittest.main(verbosity=1)
