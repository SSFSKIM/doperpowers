#!/usr/bin/env python3
"""Delivery across a foreground → job fork. Hermetic engine files and Unix inboxes (test_threads_stopped.Rig)."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import datetime
import json
import os
import sys
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from test_threads_stopped import Rig, wait_for  # noqa: E402
from test_threads import sminos as S, threads, records, Killed  # noqa: E402
from test_loop import DaemonRun  # noqa: E402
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

    def test_a_push_settled_after_the_fork_but_only_enqueued_is_rescued_not_the_copy_in_the_fork(self):
        # The queue row for a peer names neither the frame nor the event. An older sender already said sent.
        self.transcript(self.job)
        kept = self.event("present-token")
        fork = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=14)
        self.move(fork.strftime("%Y-%m-%dT%H:%M:%S.%fZ"))
        for sid in (self.old, self.job):
            self.append(sid, type="attachment", attachment={"type": "queued_command", "prompt": "envelope",
                        "origin": {"kind": "peer", "body": S.frame_of(self.p, kept)}})
        lost = self.event("lost-token")
        self.append(self.old, type="queue-operation", operation="enqueue", timestamp=S.now(ms=True))
        S.delivered_settle(self.p, self.old, self.writer, lost["seq"])
        self.start()
        self.tick()
        self.tick()
        frames = "".join(self.inbox(self.job))
        self.assertEqual((frames.count("lost-token"), frames.count("present-token")), (1, 0))
        self.assertIn("may already have seen", frames)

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

    def test_the_job_gets_a_new_message_but_not_a_second_copy_of_a_frame_that_landed_late(self):
        e = self.event("already-in-fork")
        self.move()
        self.start()
        self.transcript(self.job)
        self.append(self.job, type="user", message={"content": S.frame_of(self.p, e)},
                    origin={"kind": "plugin", "name": "sminos"})
        self.event("for-successor", to=[{"session": self.job}])
        self.tick()
        self.tick()
        frames = "".join(self.inbox(self.job))
        self.assertEqual((frames.count("already-in-fork"), frames.count("for-successor")), (0, 1))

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
