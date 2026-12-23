#!/usr/bin/env python3
"""Delivery across a foreground → job fork. Hermetic engine files and Unix inboxes (test_threads_stopped.Rig)."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import json
import os
import sys
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads_stopped import Rig, wait_for  # noqa: E402
from test_threads import sminos as S, threads, records, Killed  # noqa: E402
from test_loop import DaemonRun, Stub  # noqa: E402
import sminos_loop as L  # noqa: E402
import sminos_members as M  # noqa: E402
import sminos_outcomes as outcomes  # noqa: E402


class Background(DaemonRun, Rig):
    def setUp(self):
        super().setUp()
        self.old, self.proc = self.opened(inbox=True)
        self.job = str(uuid.uuid4())
        self.writer = S.writer_id(str(uuid.uuid4()))
        self.tid = threads.stamp(self.old)

    def append(self, sid, **row):
        with open(S.transcript_now(sid), "a") as f:
            f.write(json.dumps(dict(row, sessionId=sid)) + "\n")

    def move(self, at=None):
        self.append(self.old, type="continued-in", continuedInSessionId=self.job, timestamp=at or S.now(ms=True))

    def event(self, token, writer=None, **fields):
        return S.log_append(self.p, writer or self.writer, fields.pop("kind", "say"), **{
            "from": "peer", "to": [{"session": self.old, "alias": "alpha"}], "text": token, **fields})

    def start(self):
        self.live(sid=self.job, inbox=True, kind="bg")
        self.reconcile()
        self.end(self.proc)
        self.reconcile()

    def projected(self):
        logs = M.Logs()
        logs.sync(self.p)
        return M.ProjectedLog(logs, self.p)

    def frame_row(self, sid, frame):
        self.append(sid, type="attachment", attachment={"type": "queued_command", "prompt": "envelope",
                    "origin": {"kind": "peer", "body": frame}})

    def test_a_frame_queued_behind_a_long_tool_call_is_not_inherited(self):
        # Claude Code 2.1.355: the terminal recorded a peer enqueue, then
        # continued-in. The job inherited the interrupted tool_result,
        # not the queue. Neither transcript contained a delivery row.
        e = self.event("queued-token", ts="2026-01-01T00:00:00.000Z")
        self.append(self.old, type="assistant", message={"stop_reason": "tool_use"})
        S.deliver_next(self.p, self.member(self.old))
        self.append(self.old, type="queue-operation", operation="enqueue",
                    timestamp="2026-01-01T00:00:01.000Z", content=self.inbox(self.old)[0])
        self.move("2026-01-01T00:30:00.000Z")
        self.transcript(self.job)
        for sid in (self.old, self.job):
            self.append(sid, type="user", message={"content": [{"type": "tool_result", "is_error": True}]})
        self.start()
        self.tick()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count(e["text"]), 1)
        self.assertIn("possibly repeated", self.inbox(self.job)[0])

    def test_the_last_push_noted_before_the_lock_is_seen(self):
        target = S.project_path(self.p, "delivered", self.old + ".lock")
        lock = S.flocked
        e = self.event("last-token")
        self.move()

        @contextlib.contextmanager
        def finish_first(path, *a, **kw):
            if path == target:
                S.sibling_module("sminos_handoff").note(self.p, self.old, [e])
                S.delivered_settle(self.p, self.old, self.writer, e["seq"])
            with lock(path, *a, **kw):
                yield
        with mock.patch.object(S, "flocked", finish_first):
            S.hand_off(self.p, self.old, self.job)
        self.start()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count(e["text"]), 1)

    def test_a_frame_on_the_wrong_side_of_the_fork_does_not_prove_delivery(self):
        e = self.event("wrong-side")
        self.move()
        self.frame_row(self.old, S.frame_of(self.p, e))
        self.start()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count(e["text"]), 1)

    def test_an_unadmitted_receipt_attachment_is_no_proof(self):
        e = self.event("gate-token")
        hd = S.holder_module()
        hd.activate(self.proc.pid, "here", self.old)
        S.deliver_next(self.p, self.member(self.old))
        self.assertTrue(hd.exists(self.p.id, self.old, e))
        self.assertFalse(hd.admitted(self.p.id, self.old, e))
        self.transcript(self.job)
        for sid in (self.old, self.job):
            self.frame_row(sid, self.inbox(self.old)[0].partition(">\n")[2])
        self.move()
        self.start()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count(e["text"]), 1)

    def test_a_late_append_follows_two_moves(self):
        middle, last = self.job, str(uuid.uuid4())
        self.move()
        self.transcript(middle)
        _, proc = self.live(sid=middle, inbox=True, kind="bg")
        self.end(self.proc)
        self.tick()
        self.append(middle, type="continued-in", continuedInSessionId=last, timestamp=S.now(ms=True))
        self.end(proc)
        self.live(sid=last, inbox=True, kind="bg")
        self.tick()
        self.assertEqual(threads.stamp(last), self.tid)
        self.event("late-chain-token")
        self.tick()
        self.tick()
        self.assertEqual([len(self.inbox(sid)) for sid in (self.old, middle, last)], [0, 0, 1])

    def test_a_prejoined_job_can_be_named_without_having_taken_the_broadcast(self):
        _, proc = self.live(sid=self.job, kind="bg")
        self.reconcile()
        to = [{"session": m.session, "alias": m.alias} for m in S.members(self.p) if m.state in S.FILLED]
        self.assertEqual(len(to), 2)
        e = self.event("both", wake=True, to=to)
        S.deliver_say(self.p, e, self.writer, to)
        self.assertEqual(len(self.inbox(self.old)), 1)
        self.move()
        self.end(self.proc)
        self.reconcile()
        self.end(proc)
        self.live(sid=self.job, kind="bg", inbox=True)
        self.tick()
        self.assertEqual(len(self.inbox(self.job)), 1)

    def inherited(self):
        events = [self.event("received-%d" % i) for i in range(20)]
        S.deliver_next(self.p, self.member(self.old))
        for e in events:
            self.frame_row(self.old, S.frame_of(self.p, e))
        self.move()
        self.start()
        return self.member(self.job)

    def test_an_inbox_appearing_after_the_first_look_cannot_skip_the_scan(self):
        job = self.inherited()
        peer = S.peer_for_session
        first = [None]

        def late(sid):
            return first.pop() if first else peer(sid)
        with mock.patch.object(S, "peer_for_session", side_effect=late):
            S.deliver_next(self.p, job)
        self.tick()
        self.assertEqual(self.inbox(self.job), [])
        self.assertEqual(S.owed(self.p, self.member(self.job)), [])

    def test_a_crash_after_each_delivery_write_cannot_replay_inherited_frames(self):
        job = self.inherited()
        write = S._delivered_write

        def interrupt(project, key, *a, **kw):
            write(project, key, *a, **kw)
            if key == self.job:
                raise Killed()
        for _ in range(24):   # kill after the scan and every successive settlement
            try:
                with mock.patch.object(S, "_delivered_write", side_effect=interrupt):
                    S.deliver_next(self.p, job)
                break
            except Killed:
                S.forget_caches()
        self.tick()
        self.assertEqual(self.inbox(self.job), [])
        self.assertEqual(S.owed(self.p, self.member(self.job)), [])

    def test_a_past_move_does_not_change_how_a_later_held_broadcast_reopens(self):
        self.move()
        self.transcript(self.job)
        _, proc = self.live(sid=self.job, kind="bg", inbox=True)
        self.end(self.proc)
        self.reconcile()
        self.tick()
        self.event("after-move", wake=True, to=[{"session": self.job}])
        with mock.patch.object(S, "push_member", return_value=S.hold_outcome("mode")):
            S.deliver_next(self.p, self.member(self.job))
        self.end(proc)
        self.reconcile()
        S.deliver_next(self.p, self.member(self.job))
        self.live(sid=self.job, inbox=True)
        self.tick()
        self.assertEqual(len(self.inbox(self.job)), 1)

    def test_a_torn_push_note_does_not_swallow_the_next_one(self):
        self.event("after-cut")
        with open(S.sibling_module("sminos_handoff")._path(self.p, self.old), "ab") as f:
            f.write(b'[["partial')
        S.deliver_next(self.p, self.member(self.old))
        self.move()
        self.start()
        self.tick()
        self.assertEqual(len(self.inbox(self.job)), 1)

    def test_a_broadcast_addressed_to_the_job_waits_for_its_inbox(self):
        self.move()
        self.end(self.proc)
        _, starting = self.live(sid=self.job, kind="bg")
        self.reconcile()
        self.event("during-start", wake=True, to=[{"session": self.job}])
        self.tick()
        self.end(starting)
        self.live(sid=self.job, kind="bg", inbox=True)
        self.tick()
        self.assertIn("during-start", "".join(self.inbox(self.job)))

    def test_without_a_move_a_held_broadcast_still_arrives_on_reopen(self):
        e = self.event("held-before-stop", wake=True)
        S.delivered_held(self.p, self.old, self.writer, e["seq"], self.tid)
        self.end(self.proc)
        self.tick()
        self.live(sid=self.old, inbox=True)
        self.tick()
        self.assertIn("held-before-stop", "".join(self.inbox(self.old)))

    def test_an_unrelated_enqueue_cannot_resurrect_an_unpushed_broadcast(self):
        e = self.event("not-pushed", wake=True)
        S.delivered_settle(self.p, self.old, self.writer, e["seq"])
        self.append(self.old, type="queue-operation", operation="enqueue", timestamp=S.now(ms=True))
        self.move()
        self.start()
        self.tick()
        self.assertEqual(self.inbox(self.job), [])

    def test_a_carried_broadcast_to_a_stopped_job_cannot_block_the_next_wake(self):
        self.event("live-only", wake=True)
        self.move()
        self.end(self.proc)
        self.transcript(self.job, mode="auto")
        self.reconcile()
        self.event("direct", to=[{"session": self.job}])
        with mock.patch.object(S, "wake_member", return_value=("held:starting", None)) as wake:
            S.deliver_next(self.p, self.member(self.job))
        self.assertEqual([call.args[3]["text"] for call in wake.call_args_list], ["direct"])

    def test_a_later_prefix_does_not_sweep_a_transferred_receipt(self):
        _, proc = self.live(sid=self.job, inbox=True, kind="bg")
        self.reconcile()
        e = self.event("pending-gate")
        later = self.event("ordinary", to=[{"session": self.job}])
        S.delivered_settle(self.p, self.job, self.writer, later["seq"])
        self.move()
        self.end(self.proc)
        self.reconcile()
        hd = S.holder_module()
        hd.activate(proc.pid, "there", self.job)
        S.deliver_next(self.p, self.member(self.job))
        hd.sweep(lambda _: self.p)
        self.assertTrue(hd.exists(self.p.id, self.job, e))
        S.deliver_next(self.p, self.member(self.job))
        self.assertEqual(len(self.inbox(self.job)), 1)

    def test_a_single_socket_push_records_every_position_of_the_batch(self):
        self.event("first-token")
        last = self.event("second-token")
        send = S.SendDelivery(self.p, self.old, self.writer, last)
        self.addCleanup(send.release)
        with mock.patch.object(S.sibling_module("sminos_handoff"), "TAIL", 1):
            send.push(None, self.old, True)
            send.settle()
            self.move()
            self.start()
        self.assertEqual(len(self.inbox(self.old)), 1)
        self.tick()
        self.tick()
        frames = "".join(self.inbox(self.job))
        self.assertEqual([frames.count(token) for token in ("first-token", "second-token")], [1, 1])

    def test_the_pass_backstop_finds_a_late_append_even_if_its_fact_was_lost(self):
        self.move()
        self.start()
        self.event("lost-fact")
        loop = L.Loop(Stub(os.environ["SMINOS_HOME"]), interval=1.0)
        loop.known = {self.p.id: self.p}
        loop.logs.sync(self.p)
        loop.inputs.peer_part = {self.p.id: {self.job: {}}}
        loop.passes = loop.slot_of(self.p.id) + 1   # not a rolling whole reconciliation
        loop.turns.clear()
        loop.backstop()
        self.assertEqual(loop.turns.get(self.p.id), L.LOG)

    def test_a_batch_already_in_the_fork_is_not_pushed_again_even_after_a_crash(self):
        batch = [self.event("first", msg_id="1"), self.event("second", msg_id="2")]
        self.move()
        self.start()
        self.transcript(self.job)
        self.frame_row(self.job, "\n\n".join(S.frame_of(self.p, e) for e in batch))
        self.tick()
        self.assertEqual(self.inbox(self.job), [])

    def test_a_coalesced_state_turn_still_forwards_a_late_append(self):
        self.move()
        self.start()
        self.event("coalesced")
        loop = L.Loop(Stub(os.environ["SMINOS_HOME"]), interval=1.0)
        loop.known = {self.p.id: self.p}
        loop.started = True
        loop.logs.sync(self.p)
        loop.dirty(self.p.id, L.LOG)
        loop.dirty(self.p.id, L.STATE, sids={self.job})
        kind = loop.turns.pop(self.p.id)
        self.assertNotIn(self.p.id, loop.scoped)

        def synchronous(p, view):
            m = next(m for m in view.members if m.session == self.job)
            S.deliver_next(p, m, log=view.events.for_delivery(self.job))
            return True
        with mock.patch.object(loop, "deliver", side_effect=synchronous):
            self.assertTrue(loop.turn(self.p, kind))
        self.assertEqual(len(self.inbox(self.job)), 1)

    def test_neither_a_delivery_pass_nor_a_direct_send_hands_the_exiting_process_a_frame(self):
        m = self.member(self.old)
        self.move()
        self.event("one")
        S.deliver_next(self.p, m, log=self.projected().for_delivery(self.old))
        S.send_to_member(self.p, m, "sender", "", "two", "msg-2")
        self.assertEqual(self.inbox(self.old), [])
        self.start()
        for _ in range(2):
            S.deliver_next(self.p, self.member(self.job), log=self.projected().for_delivery(self.job))
        frames = "".join(self.inbox(self.job))
        self.assertEqual((frames.count("one"), frames.count("two")), (1, 1))

    def test_carry_replays_after_destination_write_and_a_stale_target_still_follows(self):
        self.event("before-token")
        self.move()
        self.live(sid=self.job, inbox=True, kind="bg")
        write = S._delivered_write

        def die(p, key, *a, **kw):
            write(p, key, *a, **kw)
            if key == self.job:
                raise Killed()
        with mock.patch.object(S, "_delivered_write", side_effect=die), self.assertRaises(Killed):
            S.hand_off(self.p, self.old, self.job)
        self.reconcile()
        self.event("late-token")
        self.tick()
        self.tick()
        self.assertEqual(self.inbox(self.old), [])
        frames = "".join(self.inbox(self.job))
        self.assertEqual((frames.count("before-token"), frames.count("late-token")), (1, 1))

    def test_the_projection_moves_a_prejoined_job_without_waiting_for_exit_and_follows_a_late_append(self):
        self.live(sid=self.job, inbox=True, kind="bg")
        self.reconcile()
        self.start_daemon()
        self.move()
        self.event("at-fork")
        self.assertTrue(wait_for(lambda: "at-fork" in "".join(self.inbox(self.job)), 12), self.daemon_log())
        self.event("late-append")
        self.assertTrue(wait_for(lambda: "late-append" in "".join(self.inbox(self.job)), 12), self.daemon_log())
        self.assertEqual(self.inbox(self.old), [])
        self.assertEqual(len(self.inbox(self.job)), 2)

    def test_a_racing_socket_write_leaves_its_event_owed_even_for_a_writer_with_an_old_clock(self):
        member = self.member(self.old)
        self.racing_write(member, uncertain=False)

    def test_a_socket_close_error_across_the_fork_also_leaves_the_event_owed(self):
        self.racing_write(self.member(self.old), uncertain=True)

    def test_an_uncertain_push_is_not_told_as_delivered_and_still_moves(self):
        """#940: the note of a push that may not have arrived is no evidence for its sender, and still carries the
        event to the job."""
        e = self.event("maybe-token")
        with mock.patch.object(S, "send_frame", side_effect=S.SendFailed("after", "socket closed")):
            S.deliver_next(self.p, self.member(self.old))
        self.assertTrue(S.settled_already(self.p, self.old, e["writer"], e["seq"]))
        self.addCleanup(S._SETTLE_BY.__setitem__, 0, None)
        with mock.patch.object(S, "SETTLE_LOOK_S", 0):
            self.assertEqual(S.settled_words(self.p, self.old, e, "x"), (False, S.SETTLED_UNSEEN % "x"))
        self.move()
        self.start()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count(e["text"]), 1)

    def racing_write(self, member, uncertain):
        e = self.event("socket-token")

        def fork(*a, **kw):
            self.move("2030-01-01T00:00:00.000Z")
            self.append(self.old, type="queue-operation", operation="enqueue", timestamp="2030-01-01T00:00:01.000Z")
            if uncertain:
                raise S.SendFailed("after", "socket closed")
        with mock.patch.object(S, "send_frame", side_effect=fork):
            S.deliver_next(self.p, member)
        self.start()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count(e["text"]), 1)

    def test_a_live_broadcast_in_the_gap_before_the_job_starts_does_not_wake_or_disappear(self):
        self.event("broadcast-token", wake=True)
        self.move()
        self.end(self.proc)
        self.tick()
        self.live(sid=self.job, inbox=True, kind="bg")
        self.tick()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count("broadcast-token"), 1)

    def test_a_remote_event_keeps_its_body_and_reports_the_addressed_session_after_a_new_verdict(self):
        self.p = self.p._replace(hub="hub")
        e = self.event("remote-token", writer="hub/member", kind="human")
        self.move()
        self.start()
        member = self.member(self.job)
        log = self.projected()
        self.assertEqual(S.words_due(self.p, [member], log=log), {self.job: [e]})
        self.assertEqual(outcomes.Outbox(self.p).read(), [])
        self.assertEqual(S.deliver_verdict(self.p, member, e, "peer", log=log.for_delivery(self.job)), "sent")
        self.assertEqual([(x["session"], x["outcome"]) for x in outcomes.Outbox(self.p).read()],
                         [(self.old, "delivered")])
        self.assertEqual(S.words_due(self.p, [member]), {})

    def test_a_board_notice_stays_owed_until_the_job_takes_it_then_the_original_key_has_the_receipt(self):
        e = self.event("board-token", writer=S.writer_id(), kind="human", notice=S.TASKS_NOTICE)
        self.move()
        self.start()
        self.assertEqual(S.notice_debt(self.p.id, self.old, e["writer"], e["seq"]), "owed")
        self.tick()
        receipts = S.notice_receipts(self.p.id, self.old)
        self.assertEqual(receipts[e["writer"]][str(e["seq"])]["outcome"], "sent")
        self.assertEqual("".join(self.inbox(self.job)).count("board-token"), 1)

    def test_an_earlier_event_is_not_buried_by_a_prejoined_jobs_later_delivery(self):
        self.live(sid=self.job, inbox=True, kind="bg")
        self.reconcile()
        self.event("unread-token")
        self.event("already-token", to=[{"session": self.job}])
        S.deliver_next(self.p, self.member(self.job))
        self.move()
        self.end(self.proc)
        self.tick()
        self.tick()
        frames = "".join(self.inbox(self.job))
        self.assertEqual((frames.count("unread-token"), frames.count("already-token")), (1, 1))

    def test_a_refusal_notice_follows_the_senders_conversation(self):
        import sminos_hublog as hublog
        writer = S.writer_id(self.old)
        e = self.event("withheld-token", writer=writer, to=[{"session": str(uuid.uuid4()), "alias": "elsewhere"}])
        link = hublog.HubLog(self.p, {"key": None, "machine": S.host_name()})
        self.assertTrue(link.withhold_own(writer, e["seq"]))
        self.move()
        link.show_notices()
        self.assertEqual(self.inbox(self.old), [])
        self.start()
        link.show_notices()
        link.show_notices()
        self.assertEqual("".join(self.inbox(self.job)).count("elsewhere"), 1)

    def test_lane_b_has_no_thread_journal_but_its_message_still_moves(self):
        records.set_controller(self.old, "B")
        self.event("untracked-token")
        self.move()
        S.hand_off_untracked(self.p, self.old, self.job)
        self.start()
        self.tick()
        self.tick()
        self.assertEqual("".join(self.inbox(self.job)).count("untracked-token"), 1)


if __name__ == "__main__":
    unittest.main()
