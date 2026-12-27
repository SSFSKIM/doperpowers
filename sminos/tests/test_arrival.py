#!/usr/bin/env python3
"""Whether a message entered a session's conversation, and what is done when it did not (sminos_arrival): a dropped
one sent again once and in order, a slow transcript sending nothing again, what is held back and in what order, an
install over cursors settled before, a restart, the bound on resends, the owner's one task an episode, and the off
switch. Hermetic: engine files, Unix inboxes and a transcript written as Claude Code 2.1.358 writes one
(test_threads_stopped.Rig, Queue)."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import sys
import time
import types
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads_stopped import Rig, wait_for  # noqa: E402
from test_threads import sminos as S  # noqa: E402
from test_loop import DaemonRun  # noqa: E402
import sminos_arrival as A  # noqa: E402
import sminos_policy as policy  # noqa: E402
import sminos_tasks as tasks  # noqa: E402

FULL = "Dropped a peer message from @peer (unknown): this session has too many undelivered peer messages queued."
OTHERS = FULL.replace("@peer", "@another-one")   # of a message some other session sent


class Queue:
    """The engine's side of a session's inbox: each frame is taken as it is handed over (Arrival.setUp) into a queue
    of `limit`, or dropped with the engine's notice (one, then silence, as the engine merges them), and read into the
    conversation when asked, each step written to the transcript as the engine writes it. `mode`: "rows" as
    said, "late" for a queue whose rows are not written yet, "gone" for one that loses each frame without a word."""

    def __init__(self, rig, sid, limit=50):
        self.rig, self.sid, self.limit = rig, sid, limit
        self.seen, self.waiting, self.noticed, self.mode, self.ahead = 0, [], False, "rows", 60

    @property
    def limit(self):
        return self._limit

    @limit.setter
    def limit(self, n):
        """The engine's limit; the module's own is one past it, so that a message can meet it here."""
        self._limit = n
        A.QUEUE_FULL = A.QUEUE_MAX = n + 1

    def row(self, **row):
        with open(S.transcript_now(self.sid), "a") as f:
            f.write(json.dumps(dict(row, sessionId=self.sid), separators=(",", ":")) + "\n")

    def op(self, operation, at=None, **more):
        self.row(type="queue-operation", operation=operation, timestamp=stamp(at), **more)

    def take(self):
        """The frames received since, each queued or dropped."""
        got = self.rig.inbox(self.sid)
        for frame in got[self.seen:]:
            if self.mode == "gone":
                continue
            if len(self.waiting) < self.limit:
                self.waiting.append(frame)
                if self.mode == "rows":
                    self.op("enqueue")
            elif not self.noticed:
                self.noticed = True
                self.row(type="system", subtype="informational", content=FULL, timestamp=stamp())
        self.seen = len(got)

    def read(self, n=None):
        """The oldest `n` waiting enter the conversation."""
        n = len(self.waiting) if n is None else n
        for frame in self.waiting[:n]:
            self.op("dequeue", at=time.time() + self.ahead)   # past every push's window: the queue moved on
            self.row(type="user", timestamp=stamp(), message={"role": "user", "content": "Another session:\n" + frame},
                     origin={"kind": "peer", "from": "unknown", "body": frame.partition("\n")[2].rpartition("\n")[0]})
        self.waiting = self.waiting[n:]


def stamp(at=None):
    at = time.time() if at is None else at
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".%03dZ" % (at % 1 * 1000)


class Arrival(DaemonRun, Rig):
    def setUp(self):
        super().setUp()
        for name, value in (("GRACE", 0.0), ("MARGIN", 0.0), ("PACE_MAX", 1000)):
            p = mock.patch.object(A, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.runs = mock.patch.object(A, "daemon_runs", return_value=True).start()   # its looks are `turn`'s
        self.addCleanup(mock.patch.stopall)
        self.sid, self.proc = self.opened(inbox=True)
        self.busy()
        self.writer = S.writer_id(str(uuid.uuid4()))
        for name in ("QUEUE_FULL", "QUEUE_MAX"):
            self.addCleanup(setattr, A, name, getattr(A, name))
        self.queue = Queue(self, self.sid)
        send = S.send_frame

        def handed(*a, **kw):
            ack = send(*a, **kw)
            self.queue.take()
            time.sleep(0.002)   # a row's time is cut to the millisecond
            return ack
        p = mock.patch.object(S, "send_frame", handed)
        p.start()
        self.addCleanup(p.stop)

    def busy(self, status="busy"):
        self.peer_set(self.proc, status=status, statusUpdatedAt=int(time.time() * 1000))
        S.forget_caches()

    def event(self, text, writer=None):
        return S.log_append(self.p, writer or self.writer, "say", **{
            "from": "peer", "to": [{"session": self.sid, "alias": "alpha"}], "text": text})

    def deliver(self):
        S.forget_caches()
        return S.deliver_next(self.p, self.member(self.sid))

    def turn(self):
        """What `daemon run` does at its looks: the ledgers, then the delivery they ask for (a loss is acted on
        at a look after the one that found it)."""
        for _ in range(2):
            S.forget_caches()
            A.visit_all()
            self.tick()

    def texts(self):
        return [re.search(r"\]\n(.*)", f.partition("\n")[2]).group(1) for f in self.inbox(self.sid)]

    def ledger(self):
        return A.load(self.sid)

    def policy(self, word):
        policy.cmd_policy(types.SimpleNamespace(read_only=None, ceiling=None, check_arrival=word))
        S.forget_caches()

    # ------------------------------------------------ lost, and sent again

    def test_a_dropped_message_is_sent_again_and_arrives_once(self):
        self.queue.limit = 2
        for i in range(4):
            self.event("m%d" % i)
        self.deliver()             # m0 and m1 queued, m2 dropped
        self.turn()
        self.assertEqual(self.texts(), ["m0", "m1", "m2"], "a full queue is sent nothing more")
        self.queue.read()
        self.turn()                # found lost, owed again in the writer's order, and delivered
        self.assertEqual(self.texts(), ["m0", "m1", "m2", "m2", "m3"])
        self.assertIn("Sent again (copy 2)", self.inbox(self.sid)[3])
        self.queue.read()
        for _ in range(3):
            self.turn()
        self.assertEqual(self.texts(), ["m0", "m1", "m2", "m2", "m3"], "each arrived once: nothing more is sent")
        self.assertEqual(self.owed_to(self.sid), [])

    def test_a_loss_without_a_notice_is_proved_by_a_later_arrival(self):
        """A frame the engine never says it dropped (#237): the queue is first in, first out."""
        lost = self.event("lost")
        self.queue.mode = "gone"
        self.deliver()
        self.queue.mode = "rows"
        self.event("later")
        self.deliver()
        self.turn()
        self.assertEqual(self.texts(), ["lost", "later"])
        self.queue.read()
        self.turn()
        self.assertEqual(self.texts(), ["lost", "later", "lost"])
        self.assertIn(S.event_ref(lost), self.inbox(self.sid)[2])

    def test_one_the_plugin_kept_during_a_move_and_gave_later_has_arrived(self):
        """A move that is undone gives what it caught from the plugin, after what came to the inbox since."""
        self.event("caught")
        self.deliver()
        [frame], self.queue.waiting = self.queue.waiting, []
        self.event("since")
        self.deliver()
        self.queue.read()
        for given in ({"type": "attachment", "attachment": {"type": "queued_command", "prompt": frame, "origin": {"kind": "plugin", "name": "sminos"}}},
                      {"type": "user", "message": {"role": "user", "content": "The sminos plugin sent a message:\n%s\n\nThis is how" % frame},
                       "origin": {"kind": "plugin", "name": "sminos"}}):
            with self.subTest(given["type"]):
                was = self.ledger()
                self.queue.row(timestamp=stamp(), **given)
                for _ in range(3):
                    self.turn()
                self.assertEqual((self.texts(), self.ledger()["sent"]), (["caught", "since"], []))
                A._save(self.sid, was)

    def test_a_lost_message_goes_before_what_its_writer_wrote_since(self):
        self.queue.limit = 1
        self.event("first")
        self.event("dropped")
        self.deliver()
        self.queue.read()
        with mock.patch.object(A, "GRACE", 3600.0):
            self.turn()            # known lost, not acted on yet
            self.queue.limit = 50
            self.event("since")
            self.deliver()
            self.assertEqual(self.texts(), ["first", "dropped"], "what follows a lost message waits for it")
        self.turn()
        self.turn()
        self.assertEqual(self.texts(), ["first", "dropped", "dropped", "since"])

    def test_a_message_waits_until_an_earlier_drop_is_known(self):
        """One of its writer's three was dropped, and which is known once the others are read."""
        self.queue.limit = 2
        for text in ("a", "b", "dropped"):
            self.event(text)
        self.deliver()
        self.event("since")
        self.assertIn("may have been dropped", self.deliver()["outcomes"][0][1])
        self.turn()
        self.assertEqual(self.texts(), ["a", "b", "dropped"])
        self.queue.read()
        self.turn()
        self.assertEqual(self.texts(), ["a", "b", "dropped", "dropped", "since"])

    def test_a_queue_lost_with_its_process_is_sent_to_the_next_one(self):
        self.event("queued")
        self.deliver()
        self.turn()
        self.end(self.proc)
        self.turn()
        self.assertEqual(len(self.inbox(self.sid)), 1, "no process runs it: nothing is woken for a loss")
        _, self.proc = self.live(sid=self.sid, inbox=True, started=int(time.time() * 1000) + 1000)
        self.busy()
        self.turn()
        self.assertEqual(self.texts(), ["queued", "queued"])
        self.assertIn("Sent again (copy 2)", self.inbox(self.sid)[1])

    def test_a_message_is_sent_again_three_times_at_most(self):
        self.event("doomed")
        self.queue.mode = "gone"
        self.deliver()
        for i in range(6):
            self.queue.mode = "rows"
            self.event("ok%d" % i)
            self.deliver()
            self.queue.read()
            self.queue.mode = "gone"   # each copy vanishes
            self.turn()
        self.assertEqual(self.texts().count("doomed"), 1 + A.RESENDS)
        self.assertIn("given up", self.daemon_log())
        self.assertEqual(self.owed_to(self.sid), [])

    def test_the_last_message_dropped_before_a_quick_drain_is_found(self):
        """Nothing follows it: the queue's own rows and the notice say so, seconds after."""
        self.queue.limit, self.queue.ahead = 1, 0.0
        self.event("kept")
        self.event("dropped")
        self.deliver()
        time.sleep(1.2)
        self.queue.read()
        with mock.patch.object(A, "MARGIN", 5.0):
            for _ in range(2):
                A.visit(self.sid, now=time.time() + 60)
                self.tick()
        self.assertEqual(self.texts(), ["kept", "dropped", "dropped"])

    def test_a_resend_goes_out_though_a_push_meets_the_drain_first(self):
        """The queue empties between two looks, and a delivery reads that before the watcher does."""
        self.queue.limit = 1
        self.event("kept")
        self.event("dropped")
        self.deliver()
        self.queue.read()
        self.deliver()
        self.turn()
        self.assertEqual(self.texts(), ["kept", "dropped", "dropped"])

    def test_a_loss_wakes_no_stopped_session_and_a_new_message_does(self):
        self.event("queued")
        self.deliver()
        led = self.ledger()
        led["sent"][0]["lost"] = [0.0, "restarted"]
        S.write_json(A._path(self.sid), led)
        A.visit(self.sid)
        self.end(self.proc)
        with mock.patch.object(S, "held_now", return_value=None), \
                mock.patch.object(S, "wake_member", return_value=("held:starting", None)) as wake:
            got = self.deliver()
            self.assertEqual(wake.call_count, 0)
            self.assertIn("runs in no process now", got["outcomes"][0][1])
            self.event("new")
            self.deliver()
            self.assertEqual(wake.call_count, 1)

    def test_a_loss_waits_for_a_hand_over_not_settled_yet(self):
        """An outcome that cannot be recorded leaves the push noted, its position open: the loss is kept for it."""
        e = self.event("queued")
        self.deliver()
        record = S.delivered_load(self.p, self.sid)
        S._delivered_write(self.p, self.sid, {self.writer: S._entry(0, e["seq"], 0, pushed=[e["seq"], "sent"])})
        led = self.ledger()
        led["sent"][0]["lost"] = [0.0, "restarted"]
        S.write_json(A._path(self.sid), led)
        A.visit(self.sid)
        self.assertEqual(len(self.ledger()["sent"]), 1)
        S._delivered_write(self.p, self.sid, record)
        self.turn()
        self.assertEqual(self.texts(), ["queued", "queued"])

    def test_a_session_changed_during_the_wait_is_sent_nothing(self):
        self.event("for-the-old-one")
        start = A._start

        def cleared(sid, led):
            start(sid, led)
            self.peer_set(self.proc, sessionId=str(uuid.uuid4()))   # a /clear: the same pid and socket
        with mock.patch.object(A, "_start", cleared):
            self.deliver()
        self.assertEqual(self.inbox(self.sid), [])

    def test_a_loss_is_kept_while_its_session_is_stopped_and_what_names_it_does_not_read(self):
        self.event("queued")
        self.deliver()
        led = self.ledger()
        led["sent"][0].update(lost=[0.0, "restarted"], t1=time.time() - 5 * 86400)
        S.write_json(A._path(self.sid), led)
        self.end(self.proc)
        self.turn()
        self.assertEqual(len(self.ledger()["sent"]), 1)
        _, self.proc = self.live(sid=self.sid, inbox=True, started=int(time.time() * 1000) + 1000)
        self.busy()
        with mock.patch.object(S, "known_project_strictly", side_effect=S.PositionsUnread("away")):
            self.turn()
        with mock.patch.object(S, "_own_events", lambda p, sid, unread=None, **k: unread.append("one") or []):
            A.visit(self.sid)
        self.assertEqual(len(self.ledger()["sent"]), 1)
        self.turn()
        self.assertEqual(self.texts(), ["queued", "queued"])

    def test_a_live_only_broadcast_wakes_nothing_for_a_loss(self):
        e = self.event("queued")
        led = dict(A._empty(), again={A.key_of(self.p.id, e): [1, time.time()]})
        os.makedirs(A.home(), exist_ok=True)
        S.write_json(A._path(self.sid), led)
        self.assertTrue(A.none_wakes(self.sid, self.p.id, [e, {"writer": "x/y", "seq": 1, "wake": True}]))
        self.assertFalse(A.none_wakes(self.sid, self.p.id, [e, {"writer": "x/y", "seq": 1}]))

    # ------------------------------------------------ never on an absence alone

    def test_two_pushes_close_together_leave_a_drop_undecided(self):
        """The accepted one's row could be either's: neither is sent again on it."""
        self.event("a")
        self.queue.mode = "late"
        self.deliver()
        self.event("b")
        self.queue.mode = "rows"
        self.deliver()
        self.queue.row(type="system", subtype="informational", timestamp=stamp(),
                       content="Dropped a peer message from @peer (unknown): sender exceeded the peer message rate limit.")
        self.queue.op("dequeue", at=time.time() + 60)
        with mock.patch.object(A, "MARGIN", 5.0):
            for _ in range(3):
                A.visit(self.sid, now=time.time() + 60)
                self.tick()
        self.assertEqual(self.texts(), ["a", "b"])

    def test_two_streams_messages_of_one_head_are_told_apart(self):
        short = str(uuid.uuid4())
        one, two = "testhost/%s" % short, "testhost/%s~g1" % short
        led = A._empty()
        for w, text in ((one, "[sminos chat my project %s:1 from peer → @you]\nfirst" % short[:8]),
                        (two, "[sminos chat my project %s:1 from peer → @you]\nsecond" % short[:8])):
            led["sent"].append({"key": w, "head": A.head_of(text), "print": A._print(text),
                                "t0": len(led["sent"]), "t1": len(led["sent"])})
        self.assertEqual(led["sent"][0]["head"], "my project %s:1" % short[:8], "a project's name can hold spaces")
        A._arrived(led, led["sent"][1]["head"], text + "\n[To reply, use MessageAgent]")
        self.assertEqual([x["key"] for x in led["sent"]], [one])

    def test_a_dead_process_full_queue_says_nothing_of_the_next_one(self):
        self.queue.limit = 1
        self.event("kept")
        self.event("dropped")
        self.deliver()
        self.end(self.proc)
        _, self.proc = self.live(sid=self.sid, inbox=True, started=int(time.time() * 1000) + 1000)
        self.busy()
        self.queue.limit, self.queue.waiting = 50, []
        self.turn()
        self.assertEqual(self.ledger()["notices"], [])
        self.assertEqual(self.texts()[2:], ["kept", "dropped"])

    def test_a_slow_transcript_sends_nothing_again(self):
        self.queue.mode = "late"                # taken in, no row written yet
        for i in range(5):
            self.event("m%d" % i)
        self.deliver()
        later = time.time() + 6 * 3600
        for _ in range(3):
            A.visit(self.sid, now=later)
            self.tick()
        self.queue.op("dequeue", at=time.time() + 3600)   # the queue's rows move on; the arrivals still late
        A.visit(self.sid, now=later)
        self.tick()
        self.assertEqual(self.texts(), ["m0", "m1", "m2", "m3", "m4"])
        self.assertEqual(len(self.ledger()["sent"]), 5, "watched still")
        self.queue.read()
        self.turn()
        self.assertEqual(len(self.texts()), 5)
        self.assertEqual(self.ledger()["sent"], [])

    def test_a_row_the_engine_writes_seconds_late_is_the_messages_own(self):
        """An engine far behind (1.4 s seen under load), another's notice standing at the time."""
        self.queue.mode = "late"
        self.event("queued")
        self.deliver()
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp(time.time() + 0.1))
        self.queue.op("dequeue", at=time.time() + 1.2)
        with mock.patch.object(A, "MARGIN", 5.0):
            A.visit(self.sid, now=time.time() + 10)
            self.queue.op("enqueue", at=time.time() + 1.4)
            self.queue.op("dequeue", at=time.time() + 60)
            for _ in range(2):
                A.visit(self.sid, now=time.time() + 60)
                self.tick()
        self.assertEqual(self.texts(), ["queued"])

    def test_a_notice_after_the_hand_over_is_no_evidence_while_the_queue_stands_still(self):
        self.queue.mode = "late"
        self.event("queued")
        self.deliver()
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp(time.time() + 0.3))
        with mock.patch.object(A, "MARGIN", 5.0):
            for _ in range(2):
                A.visit(self.sid, now=time.time() + 60)
                self.tick()
        self.assertEqual(self.texts(), ["queued"])

    def test_what_a_replaced_transcript_passed_over_is_never_said_lost(self):
        self.queue.mode = "late"
        self.event("queued")
        self.deliver()
        with mock.patch.object(A, "BIG", 100), mock.patch.object(A, "READ_MAX", 200):
            path = S.transcript_now(self.sid)
            with open(path + ".new", "w") as f:
                f.write(json.dumps({"type": "user", "pad": "x" * 4000}) + "\n")
            os.replace(path + ".new", path)
            self.end(self.proc)
            _, self.proc = self.live(sid=self.sid, inbox=True, started=int(time.time() * 1000) + 1000)
            self.busy()
            self.turn()
            self.queue.mode = "rows"
            self.event("later")
            self.deliver()
            self.queue.waiting = self.queue.waiting[-1:]
            self.queue.read()
            self.turn()
        self.assertEqual(self.texts(), ["queued", "later"])

    def test_a_transcript_that_begins_after_the_first_push_is_read_from_its_start(self):
        path = S.transcript_now(self.sid)
        os.rename(path, path + ".aside")
        S.forget_caches()
        self.event("first")
        with mock.patch.object(self.queue, "row"):   # nowhere to be written yet
            self.deliver()
        self.assertIsNone(self.ledger()["at"])
        os.rename(path + ".aside", path)
        self.queue.read()
        self.event("second")
        self.deliver()
        self.assertEqual([x["seq"] for x in self.ledger()["sent"]], [2])

    def test_a_row_of_the_same_head_and_another_text_proves_no_other_lost(self):
        self.queue.mode = "gone"
        self.event("first")
        self.event("second")
        self.deliver()
        led = self.ledger()
        A._arrived(led, led["sent"][1]["head"], "another text")
        self.assertEqual([x.get("lost") for x in led["sent"]], [None])

    def test_a_message_the_engine_queues_minutes_late_counts_as_waiting_and_is_not_lost(self):
        """26 December: the engine closed each connection at once, and wrote the row up to seven minutes after; a
        notice of another of the sender's came meanwhile, with rows of others before it."""
        self.queue.mode = "late"
        with mock.patch.object(A, "UNREAD_MAX", 3):
            for i in range(5):
                self.event("m%d" % i)
                self.deliver()
        self.assertEqual(self.texts(), ["m0", "m1", "m2"], "held at 3, though no row says that any waits")
        now = time.time()
        self.queue.op("enqueue", at=now + 200)   # m0's
        self.queue.row(type="system", subtype="informational", content=FULL, timestamp=stamp(now + 300))
        self.queue.op("enqueue", at=now + 420)
        with mock.patch.object(A, "MARGIN", 5.0), mock.patch.object(A, "UNREAD_MAX", 3):
            for _ in range(3):
                A.visit(self.sid, now=now + 500)
                self.tick()
        self.assertEqual(len(self.texts()), 3)
        self.assertEqual([x for x in self.ledger()["sent"] if "lost" in x], [], "one of the three, and which is not known")

    def test_a_notice_names_the_one_message_it_can_be_of(self):
        def entry(key, name, t0, **more):
            return dict({"key": key, "name": name, "t0": t0, "t1": t0}, **more)

        def dropped(sent, *notices):
            return sorted(A._dropped(dict(A._empty(), sent=sent, notices=[list(n) for n in notices])))
        a, b, other = entry("a", "peer", 10.0, row=20.0), entry("b", "peer", 30.0, row=50.0), entry("o", "other", 5.0)
        self.assertEqual(dropped([a, other], (40.0, "peer")), ["a"], "its sender's only one, whatever rows stand")
        self.assertEqual(dropped([a, b], (40.0, "peer")), [], "either")
        self.assertEqual(dropped([b, entry("c", "peer", 31.0)], (40.0, "peer")), ["b"], "neither queued yet: the first")
        self.assertEqual(dropped([b, entry("c", "peer", 31.0)], (40.0, "peer"), (41.0, "peer")), ["b", "c"])
        self.assertEqual(dropped([b, entry("c", "peer", 30.0, row=50.0)], (55.0, "peer")), ["b", "c"], "one frame's two")
        self.assertEqual(dropped([a], (9.0, "peer")), [], "before its hand-over")
        self.assertEqual(dropped([a], (10.0 + A.LAG + 1, "peer")), [])
        self.assertEqual(dropped([entry("n", "benchmark-evidence-audit", 1.0)], (2.0, "benchmark-evidence-a…")), ["n"])
        self.assertEqual(dropped([a, entry("x", "peer", 12.0, lost=[1, "overtaken"])], (40.0, "peer")), [])
        self.assertEqual(dropped([a, dict(entry("x", None, 12.0))], (40.0, "peer")), [], "one an older copy noted")

    def test_two_drops_under_one_notice_go_again_in_order(self):
        """The notice is of the first, and a later arrival proves both while the first's grace still runs."""
        self.queue.limit = 0
        self.event("a")
        self.event("b")
        with mock.patch.object(A, "look", return_value=(False, True)):
            self.deliver()         # both handed over before the notice's row is read
        self.queue.limit = 50
        A.QUEUE_MAX = 100          # room for another's while the drops are looked into
        with mock.patch.object(A, "GRACE", 3600.0):
            self.turn()
            self.assertEqual([x.get("lost", ["", ""])[1] for x in self.ledger()["sent"]], ["dropped", ""])
            self.event("other", writer=S.writer_id(str(uuid.uuid4())))
            self.deliver()
            self.queue.read()
            self.turn()
            self.assertEqual([x["lost"][1] for x in self.ledger()["sent"]], ["overtaken"] * 2)
        self.turn()
        self.assertEqual(self.texts(), ["a", "b", "other", "a", "b"])

    def test_a_ledger_an_older_copy_saved_keeps_what_was_proved_and_infers_no_more(self):
        """A session restarted days ago still hands over with the copy it began with, which drops the keys it does
        not know of the ledger's, keeps the entries' own, and may have read queue rows this copy never sees."""
        def older(led):
            S.write_json(A._path(self.sid), {k: v for k, v in led.items() if k not in ("notices", "left")})
            return self.ledger()
        entry = {"key": "a", "name": "peer", "t0": 10.0, "t1": 10.0, "proc": "", "writer": "w", "project": "p"}
        os.makedirs(A.home(), exist_ok=True)
        led = dict(A._empty(), sent=[entry], notices=[[20.0, "peer"]])
        A.judge(led, None, 30.0)
        led = older(led)
        A.judge(led, None, 40.0)
        self.assertEqual(led["sent"][0]["lost"], [30.0, "dropped"])
        led = older(dict(A._empty(), sent=[entry, dict(entry, key="b", t0=11.0)]))
        led["notices"] = [[20.0, "peer"]]
        A.judge(led, None, 30.0)
        self.assertEqual([x for x in led["sent"] if "lost" in x], [], "either may have a row that was read unseen")

    def test_older_copies_hold_back_by_what_this_one_writes(self):
        self.event("m0")
        self.deliver()
        A.QUEUE_FULL, A.QUEUE_MAX = 50, 30
        self.turn()
        self.assertTrue(self.ledger()["sent"][0]["in"])
        self.assertEqual(S.json_at(A._path(self.sid))["full"], 0.0)
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp())
        self.turn()
        self.assertGreater(S.json_at(A._path(self.sid))["full"], 0.0)

    def test_a_full_notice_older_than_every_push_fills_nothing(self):
        self.event("m0")
        self.deliver()
        A.QUEUE_FULL, A.QUEUE_MAX = 50, 30
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp(time.time() - 60))
        self.event("m1")
        self.deliver()
        self.assertEqual(self.texts(), ["m0", "m1"])

    def test_a_nearly_full_queue_is_sent_nothing_whoever_filled_it(self):
        self.event("m0")
        self.deliver()
        A.QUEUE_FULL, A.QUEUE_MAX = 50, 30
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp())
        self.event("m1")
        self.assertIn("nearly full", self.deliver()["outcomes"][0][1])
        for _ in range(20):
            self.queue.op("dequeue")
        self.turn()
        self.assertEqual(self.texts(), ["m0"], "one place free is no room")
        self.queue.op("dequeue")
        self.turn()
        self.assertEqual(self.texts(), ["m0", "m1"])

    def test_a_full_notice_written_after_the_drain_leaves_no_room_taken(self):
        self.event("m0")
        self.deliver()
        A.QUEUE_FULL, A.QUEUE_MAX = 50, 30
        at = time.time()
        for _ in range(50):
            self.queue.op("dequeue", at=at + 5)
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp(at + 1))
        self.event("m1")
        self.deliver()
        self.assertEqual(self.texts(), ["m0", "m1"])

    def test_a_notice_beside_a_message_that_was_queued_is_not_its_own(self):
        self.event("queued")
        self.deliver()
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp())
        self.queue.op("enqueue", at=time.time() + 60, content="<task-notification>")
        self.turn()
        self.assertEqual(self.texts(), ["queued"])
        self.assertNotIn("lost", self.ledger()["sent"][0])

    def test_nothing_settled_before_the_ledger_is_sent_again(self):
        """An install over existing cursors: a session with no ledger has nothing to be found lost."""
        self.policy("off")
        self.queue.mode = "gone"   # no row was ever written for them
        for i in range(30):
            self.event("old%d" % i)
        self.deliver()
        self.assertEqual(len(self.inbox(self.sid)), 30)
        self.queue.mode = "rows"
        self.policy("on")
        self.event("new")
        self.deliver()
        self.queue.read()
        for _ in range(3):
            self.turn()
        self.assertEqual(len(self.inbox(self.sid)), 31)

    # ------------------------------------------------ held back

    def test_what_is_held_back_goes_in_order_as_the_queue_empties(self):
        with mock.patch.object(A, "UNREAD_MAX", 3):
            other = S.writer_id(str(uuid.uuid4()))
            for i in range(8):
                self.event("m%d" % i)
                got = self.deliver()
            self.assertEqual(self.texts(), ["m0", "m1", "m2"])
            self.assertTrue(got["outcomes"][0][1].startswith("held:3 messages wait unread"), got["outcomes"])
            self.event("other", writer=other)
            self.turn()
            self.assertEqual(len(self.inbox(self.sid)), 3, "and so is every other writer's")
            for _ in range(12):
                self.queue.read(1)
                self.turn()
                self.assertLessEqual(len(self.queue.waiting), 3)
        mine = [t for t in self.texts() if t != "other"]
        self.assertEqual(mine, ["m%d" % i for i in range(8)])
        self.assertEqual(self.texts().count("other"), 1)
        self.assertEqual(self.owed_to(self.sid), [])

    def test_a_hand_over_is_paced_under_the_engines_rate_limit(self):
        with mock.patch.object(A, "PACE_MAX", 2):
            for i in range(3):
                self.event("m%d" % i)
            got = self.deliver()
            self.assertEqual(self.texts(), ["m0", "m1"])
            self.assertIn("follows shortly", got["outcomes"][-1][1])
            with mock.patch.object(A, "PACE_S", 1e-6):
                self.turn()
        self.assertEqual(self.texts(), ["m0", "m1", "m2"])

    def test_an_engine_that_writes_no_queue_rows_holds_nothing_back(self):
        self.queue.mode = "late"
        with mock.patch.object(A, "UNREAD_MAX", 2), mock.patch.object(A, "LAG", 0.0):
            for i in range(6):
                self.event("m%d" % i)
            self.deliver()
        self.assertEqual(len(self.texts()), 6)

    # ------------------------------------------------ the owner's notice

    def test_the_owner_is_told_once_an_episode_and_the_task_goes_by_itself(self):
        self.event("m0")
        self.deliver()
        self.turn()
        self.assertEqual(self.board(), [])
        late = time.time() + A.STUCK_S + 60
        self.steps(A.STUCK_STEPS)
        for _ in range(3):
            A.visit(self.sid, now=late)
        (one,) = self.board()
        self.assertEqual((one["state"], one["class"]), ("open", "needed"))
        self.assertIn("alpha has not read its messages since", one["title"])
        self.assertIn("press **↑**", one["body"])
        self.queue.read()
        A.visit(self.sid, now=late)
        self.assertEqual([t["state"] for t in self.board()], ["withdrawn"])
        self.event("m1")
        self.deliver()
        self.steps(A.STUCK_STEPS)
        A.visit(self.sid, now=time.time() + A.STUCK_S + 60)
        self.assertEqual([t["state"] for t in self.board()], ["withdrawn", "open"], "the next episode is told again")
        self.busy("idle")
        A.visit(self.sid, now=time.time() + A.STUCK_S + 60)
        self.assertEqual([t["state"] for t in self.board()], ["withdrawn"] * 2, "a session at rest is not stuck")

    def test_a_task_notice_queued_before_the_ledger_takes_no_messages_place(self):
        self.event("m0")
        self.deliver()
        notice = "<task-notification>\n<task-id>b1</task-id>"
        self.queue.op("remove", content=notice)   # queued before m0 was handed over
        self.queue.op("enqueue", content=notice)
        self.steps(A.STUCK_STEPS)
        A.visit(self.sid, now=time.time() + A.STUCK_S + 60)
        self.queue.op("remove", content=notice)
        A.visit(self.sid, now=time.time() + A.STUCK_S + 90)
        self.assertEqual([t["state"] for t in self.board()], ["open"], "m0 waits still: one episode, one task")
        self.queue.read()
        A.visit(self.sid, now=time.time() + A.STUCK_S + 120)
        self.assertEqual([t["state"] for t in self.board()], ["withdrawn"])

    def test_one_long_step_is_told_only_after_an_hour(self):
        self.event("m0")
        self.deliver()
        self.steps(A.STUCK_STEPS, at=time.time() - 60)   # begun before it was sent, their rows written late
        self.steps(A.STUCK_STEPS - 1)
        A.visit(self.sid, now=time.time() + A.STUCK_LONG - 60)
        self.assertEqual(self.board(), [])
        self.assertEqual(len(self.ledger()["requests"]), 2 * A.STUCK_STEPS - 1)
        self.busy("waiting")
        A.visit(self.sid, now=time.time() + A.STUCK_LONG + 60)
        (one,) = self.board()
        self.assertIn("It waits for you", one["body"])

    def steps(self, n, at=None):
        """`n` model steps begun now (or `at`), each of two rows, a later key of the row's name in its content."""
        for _ in range(n):
            rid = "msg_" + uuid.uuid4().hex
            for _ in range(2):
                self.queue.row(type="assistant", message={"id": rid, "role": "assistant", "content": [
                    {"type": "tool_use", "input": {"timestamp": "2020-01-01T00:00:00.000Z"}}]},
                    timestamp=stamp(at if at is not None else time.time() + 1))

    def board(self):
        state = tasks.read_state()
        return [] if state is None else [t for _, t in sorted(state["tasks"].items())]

    # ------------------------------------------------ off, and the loop

    def test_off_sends_and_forgets_as_before(self):
        self.event("watched")
        self.deliver()
        self.queue.row(type="system", subtype="informational", content=OTHERS, timestamp=stamp())
        A.visit(self.sid)
        self.assertTrue(A._full(self.ledger()))
        self.assertEqual(A.sessions(), [self.sid])
        self.policy("off")
        self.assertIn("check-arrival: off", policy.describe(policy.load()))
        self.turn()
        self.assertEqual(A.sessions(), [])
        with mock.patch.object(A, "UNREAD_MAX", 1):
            for i in range(4):
                self.event("m%d" % i)
            self.deliver()
        self.assertEqual(len(self.texts()), 5)
        self.assertEqual(A.sessions(), [])

    def test_a_message_owed_again_is_owed_once(self):
        self.event("queued")
        self.deliver()
        led = self.ledger()
        led["sent"][0]["lost"] = [0.0, "restarted"]
        S.write_json(A._path(self.sid), led)
        A.visit(self.sid)
        S.forget_caches()
        self.assertEqual(len(S.delivery_addressees(self.p, S.log_read(self.p))[self.sid]), 1)
        self.assertEqual(len(self.owed_to(self.sid)), 1)

    def test_a_push_while_no_daemon_runs_goes_as_before(self):
        self.runs.return_value = False
        with mock.patch.object(A, "UNREAD_MAX", 1):
            for i in range(3):
                self.event("m%d" % i)
            self.deliver()
        self.assertEqual(self.texts(), ["m0", "m1", "m2"])
        self.assertEqual(A.sessions(), [])

    def test_a_lost_message_holds_no_other_writers(self):
        self.queue.limit = 1
        self.event("first")
        self.event("dropped")
        self.deliver()
        self.queue.read()
        with mock.patch.object(A, "GRACE", 3600.0):
            self.turn()
            self.event("other", writer=S.writer_id(str(uuid.uuid4())))
            self.deliver()
        self.assertEqual(self.texts(), ["first", "dropped", "other"])

    def test_a_ledger_that_cannot_be_kept_stops_no_message(self):
        with mock.patch.object(A, "_save", side_effect=OSError("no space")):
            self.event("m0")
            self.deliver()
        self.assertEqual(self.texts(), ["m0"])
        self.assertEqual(self.owed_to(self.sid), [])

    def test_the_daemon_sends_a_dropped_message_again_by_itself(self):
        self.queue.limit = 1
        self.event("kept")
        self.event("dropped")
        self.deliver()
        self.queue.read()
        with mock.patch.object(A, "GRACE", 3600.0):
            A.visit(self.sid)
        led = self.ledger()
        led["sent"][0]["lost"][0] -= 60   # its grace over
        S.write_json(A._path(self.sid), led)
        self.start_daemon()
        self.assertTrue(wait_for(lambda: self.texts().count("dropped") == 2, 20), (self.daemon_log(), self.ledger()))
        self.queue.take()
        self.queue.read()
        self.assertTrue(wait_for(lambda: not self.ledger()["sent"] and not self.ledger()["again"], 20), self.ledger())
        self.assertEqual(self.texts(), ["kept", "dropped", "dropped"])


if __name__ == "__main__":
    unittest.main()
