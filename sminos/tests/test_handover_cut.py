#!/usr/bin/env python3
"""A hand-over whose deliverer is killed (sminos_arrival.cut_off): at each point of it the conversation has the message
once and the event is settled, for a session at work and one at rest, one that was stopped meanwhile, a batch, and a
copy of sminos that knows no such mark. The deliverer is a process of its own, ended where it stands; the rest is
test_arrival's: an inbox, and a transcript written as the engine writes one."""
import os.path, runpy  # noqa: E401
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import test_arrival  # noqa: E402 — the module, so that its own cases are not run here
from test_threads import sminos as S  # noqa: E402
import sminos_arrival as A  # noqa: E402

POINTS = ("before", "marked", "written", "noted", "settled")
WRITTEN = ("written", "noted", "settled")


OWN = {name: None for name in dir(test_arrival.Arrival) if name.startswith("test_")}


class Cut(type("Rig", (test_arrival.Arrival,), OWN)):
    def killed(self, point, deliver=None):
        """`deliver` by a process that ends at `point`: before the mark, after it, after the write, after its note,
        after the settlement."""
        pid = os.fork()
        if pid == 0:
            code = 1
            try:
                def end(*_a, **_kw):
                    os._exit(9)

                def after(fn):
                    def run(*a, **kw):
                        fn(*a, **kw)
                        end()
                    return run
                send = S.send_frame
                seam = {"before": (A.Handover, "mark", end), "marked": (S, "send_frame", end),
                        "written": (S, "send_frame", after(send)), "noted": (S, "_conclude", end),
                        "settled": (S, "delivered_settle", after(S.delivered_settle))}[point]
                setattr(*seam)
                (deliver or self.deliver)()
                code = 2
            finally:
                os._exit(code)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 9, "it ended at `%s`" % point)
        S.forget_caches()

    def later(self):
        """The looks a quarter of an hour on: whoever is idle has been so long enough, and this process has looked."""
        return mock.patch.multiple(A, RESTS=-1.0, QUIET=-1.0, WATCHED=-1.0)

    def settle(self, rounds=4):
        for _ in range(rounds):
            self.turn()
            self.queue.take()
            self.queue.read()

    def assertOnce(self, words):
        self.assertEqual(self.texts(), words)
        self.assertEqual(self.owed_to(self.sid), [])
        self.assertEqual(self.ledger()["sent"], [])

    def test_at_rest_it_is_there_once_wherever_the_deliverer_ended(self):
        for point in POINTS:
            with self.subTest(point):
                self.fresh()
                self.event("m")
                self.busy("idle")
                self.killed(point)
                self.queue.take()
                self.deliver()
                self.assertLessEqual(len(self.texts()), 1, "nothing goes again before it is known")
                self.queue.read()
                with self.later():
                    self.settle()
                self.assertOnce(["m"])

    def test_at_work_a_later_arrival_tells(self):
        for point in POINTS:
            with self.subTest(point):
                self.fresh()
                self.event("m")
                self.killed(point)
                self.queue.take()
                self.settle(1)
                other = S.writer_id("7a000001-0000-4000-8000-0000000000a7")
                self.event("later", writer=other)
                self.settle()
                self.assertEqual(sorted(self.texts()), ["later", "m"])
                self.assertEqual(self.owed_to(self.sid), [])

    def test_at_work_with_nothing_to_tell_it_waits_and_holds_what_its_writer_wrote_since(self):
        self.event("m")
        self.killed("marked")
        self.event("since")
        with self.later():
            for _ in range(3):
                self.turn()
        self.assertEqual(self.texts(), [])
        self.assertIn("interrupted", self.deliver()["outcomes"][0][1])
        self.busy("idle")
        with self.later():
            self.settle()
        self.assertOnce(["m", "since"])

    def test_one_the_session_took_with_it_goes_to_the_next_process(self):
        for point in ("marked", "written"):
            with self.subTest(point):
                self.fresh()
                self.event("m")
                self.killed(point)
                n = len(self.texts())
                self.end(self.proc)
                self.proc = self.live(sid=self.sid, inbox=True, started=int(time.time() * 1000) + 1000)[1]
                self.busy()
                self.queue.waiting, self.queue.seen = [], n
                self.settle()
                self.assertEqual(self.texts(), ["m"] * (n + 1), "the queue of the one that ended is gone with it")
                self.assertEqual(self.owed_to(self.sid), [])

    def test_a_pass_with_nothing_to_look_with_never_sends_it_again(self):
        """An older copy's, one with the check off: the mark alone, settled as uncertain."""
        for written in (True, False):
            with self.subTest(written=written):
                self.fresh()
                self.event("m")
                self.killed("written" if written else "marked")
                os.unlink(A._path(self.sid))
                got = self.deliver()
                self.assertEqual([o for _, o in got["outcomes"]], ["sent?"])
                with self.later():
                    self.settle()
                self.assertEqual(self.texts(), ["m"] if written else [])
                self.assertEqual(self.owed_to(self.sid), [])

    def test_a_session_that_stands_still_with_it_unread_is_not_sent_it_again(self):
        """Idle by its record, and minutes late to take up what was written (seven were seen)."""
        self.event("m")
        self.busy("idle")
        self.killed("written")
        with mock.patch.multiple(A, RESTS=-1.0, WATCHED=-1.0):
            for _ in range(3):
                self.turn()
        self.assertEqual(self.texts(), ["m"])
        self.queue.take()
        self.settle()
        self.assertOnce(["m"])

    def test_a_laptop_that_slept_with_it_on_its_way_waits_for_its_own_look(self):
        self.event("m")
        self.busy("idle")
        self.killed("written")
        with mock.patch.multiple(A, RESTS=-1.0, QUIET=-1.0):
            for _ in range(3):
                self.turn()
        self.assertEqual(self.texts(), ["m"])

    def test_one_it_read_is_not_given_to_its_next_process_while_its_conversation_is_half_read(self):
        self.event("m")
        self.killed("written")
        with open(S.transcript_now(self.sid), "a") as f:
            f.write(('{"type":"progress","pad":"%s"}\n' % ("x" * 1000)) * 40)
        self.queue.take()
        self.queue.read()
        self.end(self.proc)
        self.proc = self.live(sid=self.sid, inbox=True, started=int(time.time() * 1000) + 1000)[1]
        self.busy()
        with mock.patch.object(A, "READ_MAX", 10000):
            for _ in range(3):
                self.turn()
                self.assertEqual(self.texts(), ["m"])
        self.settle()
        self.assertOnce(["m"])

    def older(self):
        """A copy before this one: it knows no entry of a hand-over not known to have been made, and keeps none."""
        load = A.load
        return mock.patch.object(A, "load", lambda sid: dict(load(sid), sent=[
            x for x in load(sid)["sent"] if "open" not in x]))

    def test_an_older_copy_neither_sends_it_again_nor_holds_what_follows(self):
        for written in (True, False):
            with self.subTest(written=written):
                self.fresh()
                self.event("m")
                self.killed("written" if written else "marked")
                self.assertEqual(S.json_at(A._path(self.sid))["sent"], [], "where it reads, nothing to look for")
                self.queue.take()
                with self.older():
                    self.event("other", writer=S.writer_id("7a000001-0000-4000-8000-0000000000a7"))
                    self.busy("idle")
                    with self.later():
                        self.settle()
                self.event("since")
                with self.later():
                    self.settle()
                self.assertOnce(["m", "other", "since"] if written else ["other", "since"])

    def send(self, event):
        """`sminos send`'s own delivery of what it wrote, with what its writer has owed before it."""
        d = S.SendDelivery(self.p, self.sid, self.writer, event)
        try:
            if not d.held and d.queue:
                d.push(S.peer_for_session(self.sid), self.sid, live=True)
                d.settle()
        finally:
            d.release()

    def test_a_frame_that_carried_two_is_not_sent_again_by_the_next_send(self):
        self.event("one")
        two = self.event("two")
        self.killed("written", lambda: self.send(two))
        self.queue.take()
        self.queue.read()
        self.assertEqual(len(self.texts()), 1, "one frame, both in it")
        self.send(self.event("three"))
        self.assertEqual(len(self.texts()), 2)
        self.assertEqual(self.texts()[1], "three")
        self.assertEqual(self.owed_to(self.sid), [])

    def test_a_frame_of_two_that_was_never_written_goes_again_whole(self):
        for look in ("cut off", "watched"):
            with self.subTest(look):
                self.fresh()
                self.busy("idle")
                self.event("one")
                two = self.event("two")
                self.killed("marked", lambda: self.send(two))
                self.assertEqual(len(S.json_at(A._path(self.sid))["open"]), 2)
                self.event("three")
                with self.later():
                    if look == "watched":
                        self.settle()
                    else:
                        A.visit(self.sid), self.deliver(), self.deliver()
                        self.queue.take(), self.queue.read()
                        self.settle(1)
                self.assertOnce(["one", "two", "three"])

    def test_a_registration_that_does_not_read_for_a_moment_loses_no_evidence(self):
        self.event("m")
        self.busy("idle")
        self.killed("marked")
        path = os.path.join(self.p.home, "project.json")
        with open(path) as f:
            kept = f.read()
        with open(path, "w") as f:
            f.write("{")
        S.forget_caches()
        A.visit(self.sid)
        with open(path, "w") as f:
            f.write(kept)
        S.forget_caches()
        with self.later():
            self.settle()
        self.assertOnce(["m"])

    def test_one_to_a_subagent_that_came_to_the_main_loop_is_not_sent_twice(self):
        S.log_append(self.p, self.writer, "say", **{"from": "peer", "text": "to the agent", "to": [
            {"session": self.sid, "alias": "alpha", "agent": "a0123456789abcdef"}]})
        self.killed("written")
        self.assertEqual(len(self.texts()), 1)
        self.assertEqual([o for _, o in self.deliver()["outcomes"]], ["sent?"])
        with self.later():
            self.settle()
        self.assertEqual(len(self.texts()), 1)
        self.assertEqual(self.owed_to(self.sid), [])

    def test_a_recovery_cut_off_itself_still_sends_it(self):
        for at in ((S, "delivered_handoff_clear"), (A, "_spend")):
            with self.subTest(at[1]):
                self.fresh()
                self.event("m")
                self.busy("idle")
                self.killed("marked")

                def recover():
                    fn = getattr(*at)
                    setattr(*at, lambda *a, **kw: (fn(*a, **kw), os._exit(9)))
                    with self.later():
                        self.settle(2)
                self.killed("settled", recover)
                self.assertEqual(self.texts(), [])
                with self.later():
                    self.settle()
                self.assertOnce(["m"])

    def test_a_process_that_took_up_another_session_after_the_mark_gets_nothing(self):
        self.event("m")
        mark = A.Handover.mark

        def cleared(h):
            mark(h)
            self.peer_set(self.proc, sessionId="7a000001-0000-4000-8000-0000000000aa")
        with mock.patch.object(A.Handover, "mark", cleared):
            self.deliver()
        self.assertEqual((self.texts(), self.owed_to(self.sid) != []), ([], True))


if __name__ == "__main__":
    unittest.main()
