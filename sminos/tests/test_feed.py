#!/usr/bin/env python3
"""The projection's feed (sminos_feed), `daemon run` → the uplink, M4 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md: E8's
contract over the real socket, with a producer whose rows the test emits.

- a baseline cut at a generation, the deltas after it gap-free;
- a gap, a new epoch and a subscriber that fell behind each end in a new
  baseline, after which the consumer holds what the producer holds;
- a `sync` is answered after the rows it made;
- the socket is owner-only and a peer of another uid is refused.
Hermetic: SMINOS_HOME is temporary. Run: python3 -B sminos/tests/test_feed.py
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "skills", "sminos", "scripts")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smf.", dir="/tmp"))
os.environ.update(HOME=os.path.join(BASE, "h"), SMINOS_HOME=os.path.join(BASE, "s"))
for var in ("SMINOS_RL10", "MAWS_USER_DATA", "CLAUDE_CODE_SESSION_ID", "SMNS_INTERNAL", "CLAUDE_CONFIG_DIR"):
    os.environ.pop(var, None)
os.makedirs(os.environ["SMINOS_HOME"])
sys.path.insert(0, SCRIPTS)

import sminos_feed as feed_mod  # noqa: E402


class Sessions:
    def __init__(self):
        self.recs = {}

    def live_of(self, sids):
        return {s: self.recs[s] for s in sids if s in self.recs}


class Logs:
    projects = {}

    def drain(self):
        pass

    def homes_of(self, _sid):
        return []


def wait_for(pred, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(0.01)
    return False


class Rig(unittest.TestCase):
    """A producer behind a real Server, and a Feed on a Client of it."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="h", dir=BASE)
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.sessions = Sessions()
        self.producer = feed_mod.Producer(self.sessions, Logs(), None, home=self.home)
        self.producer.flush()   # ready
        self.syncs = []
        self.server = feed_mod.Server(self.home).bind()
        self.addCleanup(self.server.close)
        self.server.attach(self.producer, self.on_sync)
        self.woken = threading.Event()
        self.feed = feed_mod.Feed(wake=self.woken.set)
        feed_mod.connect(self.feed, home=self.home, wait=10)
        self.addCleanup(self.feed.close)
        self.assertEqual(self.feed.mode, "provider")

    def on_sync(self, sub, ident, project):
        self.syncs.append((ident, project))
        self.rows(project, {"members": {}, "here": {"s": "/x"}, "left": {}, "at": 1.0})
        self.producer.synced(sub, ident)

    def rows(self, pid, rows):
        with self.producer.lock:
            if rows is None:
                self.producer.rows.pop(pid, None)
            else:
                self.producer.rows[pid] = rows
        self.producer._emit({"t": "rows", "project": pid, "rows": rows})

    def live(self, sid, rec):
        if rec is None:
            self.sessions.recs.pop(sid, None)
        else:
            self.sessions.recs[sid] = rec
        self.producer.on_presence(sid)

    def caught_up(self, timeout=10.0):
        """The feed taken until it holds the producer's state at its generation."""
        def held():
            self.feed.take()
            return self.feed.gen == self.producer.gen and self.feed.epoch == self.producer.epoch
        self.assertTrue(wait_for(held, timeout), "caught up: feed at %s, producer at %s" % (
            self.feed.gen, self.producer.gen))
        self.assertEqual(self.feed.live, self.producer.live)
        self.assertEqual(self.feed.rows, self.producer.rows)


class Contract(Rig):

    def test_the_deltas_after_a_baseline_continue_its_generation(self):
        self.live("a", {"pid": 1, "status": "idle"})
        self.rows("p1", {"members": {}, "here": {"a": "/w"}, "left": {}, "at": 1.0})
        self.caught_up()
        self.assertEqual(self.feed.stats["baselines"], 1)
        before = self.feed.stats["deltas"]
        for i in range(1, 51):
            self.live("a", {"pid": 1, "status": "busy" if i % 2 else "idle"})
        self.live("a", None)
        self.caught_up()
        self.assertEqual(self.feed.stats["deltas"] - before, 51)
        self.assertEqual(self.feed.stats["gaps"], 0)
        self.assertNotIn("a", self.feed.live)

    def test_a_gap_takes_a_new_baseline(self):
        self.rows("p1", {"members": {}, "here": {"a": "/w"}, "left": {}, "at": 1.0})
        self.caught_up()
        with self.producer.lock:
            self.producer.gen += 1   # a message lost on the way: the next one is not the next
            self.producer.rows["p2"] = {"members": {}, "here": {"b": "/v"}, "left": {}, "at": 2.0}
        self.rows("p3", {"members": {}, "here": {"c": "/u"}, "left": {}, "at": 3.0})
        self.caught_up()
        self.assertEqual(self.feed.stats["gaps"], 1)
        self.assertEqual(self.feed.stats["baselines"], 2)
        self.assertIn("p2", self.feed.rows, "the baseline holds what the lost delta said")

    def test_another_epoch_takes_a_new_baseline(self):
        self.rows("p1", {"members": {}, "here": {"a": "/w"}, "left": {}, "at": 1.0})
        self.caught_up()
        # daemon run restarted: a new producer on the same socket path, another epoch.
        self.server.close()
        self.producer = feed_mod.Producer(self.sessions, Logs(), None, home=self.home)
        self.producer.flush()
        self.server = feed_mod.Server(self.home).bind()
        self.addCleanup(self.server.close)
        self.server.attach(self.producer, self.on_sync)
        self.rows("p9", {"members": {}, "here": {"z": "/z"}, "left": {}, "at": 9.0})
        self.caught_up(timeout=15)
        self.assertEqual(self.feed.stats["epochs"], 1)
        self.assertNotIn("p1", self.feed.rows, "what the old epoch held and the new one lacks is gone")

    def test_a_subscriber_that_falls_behind_takes_a_new_baseline(self):
        self.caught_up()
        with mock.patch.object(feed_mod, "QUEUE_MAX", 50):
            self.feed.inbox.limit = 50
            for i in range(400):
                self.live("s%d" % (i % 7), {"pid": i, "status": "idle"})
            self.caught_up()
        self.assertGreaterEqual(self.feed.stats["dropped"] + self.producer.stats["dropped"], 1)
        self.assertGreaterEqual(self.feed.stats["baselines"], 2)

    def test_a_sync_is_answered_after_the_rows_it_made(self):
        self.caught_up()
        ident = self.feed.sync("p7")
        seen_rows = False
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            ch = self.feed.take()
            seen_rows = seen_rows or "p7" in ch.rows
            if ident in ch.synced:
                break
            time.sleep(0.01)
        else:
            self.fail("the sync was answered")
        self.assertTrue(seen_rows, "its rows came first")
        self.assertIn("p7", self.feed.rows)
        self.assertEqual(self.syncs, [(ident, "p7")])


class Trust(Rig):

    def test_the_socket_is_the_owners_alone(self):
        mode = stat.S_IMODE(os.stat(self.server.path).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(feed_mod.peer_uid(self.feed.source.sock), os.getuid(), "the platform says who the peer is")

    def hello(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(self.server.path)
        try:
            s.sendall(b'{"t":"hello","v":1}\n')
        except BrokenPipeError:
            pass   # a peer refused at its accept is answered and closed before its hello is read
        s.settimeout(10)
        line = s.makefile("rb").readline()
        s.close()
        return json.loads(line)

    def test_a_peer_of_another_uid_is_refused(self):
        with mock.patch.object(feed_mod, "peer_uid", return_value=os.getuid() + 1):
            self.assertEqual(self.hello(), {"t": "refused", "why": "not this machine's user"})
        self.assertEqual(self.hello()["t"], "baseline", "this user's peer is served")

    def test_another_protocol_is_refused(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(self.server.path)
        s.sendall(b'{"t":"hello","v":99}\n')
        s.settimeout(10)
        self.assertEqual(json.loads(s.makefile("rb").readline())["t"], "refused")
        s.close()


class Races(unittest.TestCase):
    """The review's two orderings (M4, high): a put between the writer's wait
    and its take, and a start's seed interleaved with the waiter's exit."""

    def test_a_put_between_the_writers_wait_and_take_is_sent(self):
        sub = feed_mod.Subscriber()
        sent = []

        class Conn:
            def sendall(self, data):
                sent.extend(json.loads(line) for line in data.decode().splitlines())
                if len(sent) >= 2:
                    sub.close()

            def shutdown(self, _how):
                pass

        real = sub.wait_take
        once = []

        def interleaved(timeout=None):
            got = real(timeout)
            if not once:
                once.append(1)
                sub.put({"t": "live", "sid": "b", "rec": None})   # the producer, just after the writer's read
            return got
        sub.wait_take = interleaved
        sub.wait = lambda timeout=None: interleaved(timeout)   # the shape before the fix: wait, then take
        sub.put({"t": "live", "sid": "a", "rec": None})
        writer = threading.Thread(target=feed_mod.Server._write, args=(None, Conn(), sub), daemon=True)
        writer.start()
        writer.join(5)
        self.assertEqual([m["sid"] for m in sent], ["a", "b"], "the withdrawal put meanwhile is sent")

    def test_a_seed_and_an_exit_in_either_order_leave_the_exit(self):
        sessions = Sessions()
        sessions.recs["s"] = {"pid": 1, "status": "idle"}
        producer = feed_mod.Producer(sessions, Logs(), None, home=BASE)
        real = Sessions.live_of
        exited = threading.Event()

        def exit_now():
            sessions.recs.pop("s", None)   # the session layer saw the process end
            producer.on_presence("s")      # its listener, the waiter's
            exited.set()

        def seed_read(sids):
            got = real(sessions, sids)
            if not exited.is_set() and threading.current_thread() is threading.main_thread():
                t = threading.Thread(target=exit_now, daemon=True)
                t.start()
                t.join(0.5)   # serialized, it waits for the seed's section; unserialized, it finishes first
            return got
        sessions.live_of = seed_read
        producer.on_presence("s")   # the start's seed, on the owner thread
        self.assertTrue(exited.wait(5))
        self.assertNotIn("s", producer.live, "a dead process left emitted as running")


class Syncs(unittest.TestCase):
    """A sync is answered only after a whole read and its rows (the high review, M4): an unread file is no
    evidence a member is absent."""

    def test_a_sync_whose_read_failed_is_left_unanswered(self):
        import sminos_loop
        loop = sminos_loop.Loop.__new__(sminos_loop.Loop)
        project = types.SimpleNamespace(id="p1", home="/nowhere")
        whole = {"p1": False}
        loop.logs = types.SimpleNamespace(sync=lambda p: whole[p.id])
        loop.known = {"p1": project}
        loop.turns, loop.rows_owed = {}, set()
        answered = []
        loop.feed = types.SimpleNamespace(mark_pid=lambda pid: None, flush=lambda **k: None, failed=set(),
                                          synced=lambda sub, ident: answered.append(ident))
        import sminos
        strict = mock.patch.object(sminos, "known_project_strictly", return_value=project)
        strict.start()
        self.addCleanup(strict.stop)
        loop.syncs = [("sub", "s1", "p1")]
        loop.feed_flush()
        self.assertEqual(answered, [], "a partial read answers nothing")
        whole["p1"] = True
        loop.feed.failed = {"p1"}
        loop.syncs = [("sub", "s2", "p1")]
        loop.feed_flush()
        self.assertEqual(answered, [], "rows that could not be computed answer nothing")
        loop.feed.failed = set()
        loop.syncs = [("sub", "s3", "p1")]
        loop.feed_flush()
        self.assertEqual(answered, ["s3"])

    def test_a_sync_whose_registration_could_not_be_read_is_left_unanswered(self):
        import sminos
        import sminos_loop
        loop = sminos_loop.Loop.__new__(sminos_loop.Loop)
        loop.logs = types.SimpleNamespace(sync=lambda p: True)
        loop.known, loop.turns, loop.rows_owed = {}, {}, set()
        answered = []
        loop.feed = types.SimpleNamespace(mark_pid=lambda pid: None, flush=lambda **k: None, failed=set(),
                                          synced=lambda sub, ident: answered.append(ident))
        pid = "0e000000-0000-4000-8000-000000000001"
        with mock.patch.object(sminos, "known_project_strictly", side_effect=sminos.PositionsUnread("torn")):
            loop.syncs = [("sub", "s1", pid)]
            loop.feed_flush()
        self.assertEqual(answered, [], "an unreadable registration is no answer that it is none")
        with mock.patch.object(sminos, "known_project_strictly", return_value=None):
            loop.syncs = [("sub", "s2", pid)]
            loop.feed_flush()
        self.assertEqual(answered, ["s2"], "none registered: the answer is that")
        loop.known = {pid: types.SimpleNamespace(id=pid, home="/nowhere")}   # cached from an earlier read
        with mock.patch.object(sminos, "known_project_strictly", side_effect=sminos.PositionsUnread("torn")):
            loop.syncs = [("sub", "s3", pid)]
            loop.feed_flush()
        self.assertEqual(answered, ["s2"], "a project the loop knows is read strictly too: torn, unanswered")

    def test_a_flush_that_answers_a_sync_draws_its_rows_over_the_seats_read_now(self):
        """M8's review: the producer draws rows over the loop's seats (kept from facts), but a sync answers the
        files as they are now, so the flush that answers one reads the seats again (a seat's write may be done
        while its fact waits)."""
        import sminos
        import sminos_loop
        loop = sminos_loop.Loop.__new__(sminos_loop.Loop)
        project = types.SimpleNamespace(id="p1", home="/nowhere")
        loop.logs = types.SimpleNamespace(sync=lambda p: True)
        loop.known, loop.turns, loop.rows_owed = {"p1": project}, {}, set()
        flushed = []
        loop.feed = types.SimpleNamespace(mark_pid=lambda pid: None, failed=set(), synced=lambda sub, ident: None,
                                          flush=lambda seats=None: flushed.append(seats))
        now = [{"seat": "as written now"}]
        with mock.patch.object(sminos, "known_project_strictly", return_value=project), \
                mock.patch.object(sminos, "seats", return_value=now):
            loop.syncs = [("sub", "s1", "p1")]
            loop.feed_flush()
            loop.syncs = []
            loop.feed_flush()
        self.assertEqual(flushed, [now, None], "a sync's flush: the seats read now; another: the producer's own")
        drawn = []
        producer = feed_mod.Producer(Sessions(), types.SimpleNamespace(
            info=lambda home: {"s": {}}, projects={}, drain=lambda: None), types.SimpleNamespace(
            view=lambda p, all_seats=None, drain=True: drawn.append(all_seats) or types.SimpleNamespace(
                members=[], info={})), home=BASE, project_of=lambda pid: project, seats=lambda: ["the loop's"])
        with mock.patch.object(feed_mod, "here_of", return_value={"s": 1}):
            producer.mark_pid("p1")
            producer.flush(seats=now)
            producer.mark_pid("p1")
            producer.flush()
        self.assertEqual(drawn, [now, ["the loop's"]])

    def test_the_member_layer_says_a_read_was_not_whole(self):
        import sminos_members
        home = tempfile.mkdtemp(prefix="p", dir=BASE)
        logs = sminos_members.Logs.__new__(sminos_members.Logs)
        logs.unread, logs.projects_root = set(), os.path.dirname(home)
        self.assertFalse(logs.incomplete(home))
        logs.unread.add(os.path.join(home, "log", "w.jsonl"))
        self.assertTrue(logs.incomplete(home))


class Delivered(unittest.TestCase):
    """A delivery record's write is a poke the feed tells as a touch (the high review, M4): a head that moved
    wakes the uplink's words pass of its project, which no watched file would."""

    def test_a_delivery_record_is_poked_and_told(self):
        import sminos_poke
        self.assertEqual(sminos_poke.classify("projects/p1/delivered/k.json"), ("delivered", {"project": "p1"}))
        self.assertIsNone(sminos_poke.classify("projects/p1/delivered/k.notices.json"))
        producer = feed_mod.Producer(Sessions(), Logs(), None, home=BASE)
        sub = feed_mod.Subscriber()
        producer.subscribe(sub)
        producer.on_delivered("p1")
        msgs = sub.take()
        self.assertEqual([(m["t"], m.get("cls"), m.get("project")) for m in msgs][-1], ("touch", "delivered", "p1"))

    def test_the_record_writer_pokes(self):
        import sminos
        project = types.SimpleNamespace(id="p1", home=tempfile.mkdtemp(prefix="p", dir=BASE))
        with mock.patch.object(sminos, "poked") as poked, \
                mock.patch.object(sminos, "project_path", lambda p, *a: os.path.join(p.home, *a)):
            os.makedirs(os.path.join(project.home, "delivered"))
            sminos._delivered_write(project, "s1", {})
        self.assertEqual(len(poked.call_args_list), 1)
        self.assertIn(os.sep + "delivered" + os.sep, poked.call_args[0][0])


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        shutil.rmtree(BASE, ignore_errors=True)
