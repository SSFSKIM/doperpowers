#!/usr/bin/env python3
"""`sminos channel act`'s retire through every interruption (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §5's keyed retire, K9 to K11; M3's "Proves",
retire). Every thread here is stopped (no process holds its session) unless a case says otherwise, and no delivery
asks the harness to stop anything (claude_stop is held to that by every case).

- Cut after the write that begins the end and before its entry is finished, for a seat and for a thread its human
  opened: the second delivery finishes the entry (one `retired` in the log) and answers `applied`.
- Cut after the verb returns: `applied`, nothing more written.
- A seat refilled between the two deliveries: `applied`, the new session not ended. A thread its human reopened in
  the same session between the two: `applied`, not ended again; the same, reopened and then moved to another
  project: `applied`, not ended again, and no `retired` in the second project.
- Cut after the intent and before the end, the thread then retired from a terminal: `refused` as the retire of an
  ended thread. A terminal's retire run inside the keyed path, after the door's lookup found no end and before the
  verb takes its locks, for a seat and for a thread its human opened: `refused` as already ended, one `retired` in
  the log, the terminal's.
- A thread a process runs: `refused` in K11's words at the plan; one a process takes between the plan and the end
  (its engine record made before the verb's look): `refused`, nothing written. A lane B session: refused at the
  plan, and by the keyed retire under its locks when it turned lane B after the plan.
- A line whose `session` is not the thread's current one, a thread of another machine, an id that names none:
  `refused`, nothing ended. A thread record that is there and does not load: no answer, the key left absent.
- The branch review's (K10): an engine record, or the session's record (its lane), there and unreadable, at the
  plan or under the wake lock; a seat's .smns moved after the plan (refused) or unreadable (no answer); a first
  delivery whose record turns unreadable after its begin (no answer, the board not told); a stream registry entry
  that names no audience. Its second round: an engine record of the session that names no process; a seat whose
  transcript, or whose linked worktree's main checkout's .smns, cannot be read; a seat in a protected folder (a
  stub of the privacy guard), no answer with nothing inside the folder looked at.

`begin`'s entry id is test_threads_ended.py's (Journal); `sminos retire` from a terminal is unchanged (the existing
suites).
Hermetic: channel_act_rig.Door.
Run: python3 -B sminos/tests/test_channel_act_retire.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import datetime
import json
import os
import sys
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from channel_act_rig import Door, Killed, door, sminos, threads  # noqa: E402
import sminos_records as records  # noqa: E402
import test_threads as T  # noqa: E402


class Retire(Door):
    def setUp(self):
        super().setUp()
        stop = mock.patch.object(sminos, "claude_stop", side_effect=AssertionError("the harness was asked to stop"))
        stop.start()
        self.addCleanup(stop.stop)

    def threads_of(self):
        """(name, a stopped thread of that kind: (thread id, session))."""
        return (("seat", self.stopped_seat()), ("human", self.stopped()))

    def ended(self, tid):
        sminos.forget_caches()
        return threads.record_ended(threads.get(tid))

    def as_terminal(self, *argv):
        code, out = self.cli(*argv)
        self.assertEqual(code, 0, out)
        return out

    def name_of(self, tid, sid):
        """The name a terminal retires the thread by: its seat's, else its member's alias."""
        seat = sminos.reload_seat(tid)
        return "%s/%s" % (seat["group"], seat["alias"]) if seat else self.member(sid).alias

    def test_cut_after_the_end_begins_the_second_delivery_finishes_it(self):
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                line = self.retire(tid, sid)
                real = threads.begin

                def begin(*a, **k):
                    got = real(*a, **k)
                    if got is not None and got["op"] == "end":
                        raise Killed()
                    return got
                with mock.patch.object(threads, "begin", begin), self.assertRaises(Killed):
                    self.act(line)
                end = self.ledger()["keys"][line["key"]]["intent"]["end"]
                self.assertEqual(threads.get(tid)["pending"]["id"], end, "begun under the intent's id")
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "applied"), err)
                self.assertIsNone(threads.get(tid).get("pending"), "finished")
                self.assertTrue(self.ended(tid))
                self.assertEqual([e["op"] for e in self.retireds(sid)], [end], "one retired, the entry's")

    def test_cut_after_the_verb_returns_answers_applied_and_writes_nothing_more(self):
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                line = self.retire(tid, sid)
                held = self.cut(line)
                self.assertEqual(held["verdict"], "applied")
                before = self.disk()
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "applied"), err)
                self.assertEqual({p: b for p, b in self.disk().items() if not p.endswith("ledger.json")},
                                 {p: b for p, b in before.items() if not p.endswith("ledger.json")})
                self.assertEqual(len(self.retireds(sid)), 1)

    def test_a_seat_refilled_between_the_deliveries_answers_applied_and_its_new_session_is_not_ended(self):
        tid, sid = self.stopped_seat()
        line = self.retire(tid, sid)
        self.cut(line)
        new, proc, out = T.Sessions.refill(self, tid, alias="w")
        self.end(proc)
        self.reconcile()
        self.assertEqual(threads.get(tid)["current"], new, out)
        self.assertFalse(self.ended(tid), "the refill returned it")
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertFalse(self.ended(tid), "its new session is not ended")
        self.assertEqual(self.retireds(new), [])

    def reopened(self, sid):
        """The thread's session run again by a process started after its end, which returns it."""
        _, proc = self.session(sid=sid)
        self.reconcile()
        return proc

    def test_a_thread_reopened_in_the_same_session_between_the_deliveries_is_not_ended_again(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        self.cut(line)
        proc = self.reopened(sid)
        self.assertFalse(self.ended(tid), "reopened")
        self.end(proc)
        self.reconcile()
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertFalse(self.ended(tid), "not ended again")
        self.assertEqual(len(self.retireds(sid)), 1)

    def test_a_thread_reopened_and_moved_between_the_deliveries_is_not_ended_again_in_either_project(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        self.cut(line)
        proc = self.reopened(sid)
        other = self.app
        self.assertNotEqual(other.id, self.p.id)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
            code, out = self.cli("join", other.name)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        self.reconcile(other)
        self.assertEqual(sminos.last_project(sid).id, other.id)
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertFalse(self.ended(tid), "not ended again")
        self.assertEqual(self.retireds(sid, other), [], "no retired in the second project")

    def test_an_end_a_terminal_made_after_the_intent_is_never_claimed(self):
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                line = self.retire(tid, sid)
                with mock.patch.object(sminos, "retire_keyed", side_effect=Killed), self.assertRaises(Killed):
                    self.act(line)
                self.as_terminal("retire", self.name_of(tid, sid))
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertIn("was retired already; nothing more was recorded", v["words"])
                self.assertEqual(len(self.retireds(sid)), 1, "the terminal's")
                end = self.ledger()["keys"][line["key"]]["intent"]["end"]
                self.assertNotIn(end, [e.get("op") for e in self.retireds(sid)])

    def test_a_terminals_retire_inside_the_keyed_path_before_its_locks_is_answered_as_an_ended_thread(self):
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                where = "lock_seat" if kind == "seat" else "held_settled"
                real, ran = getattr(sminos, where), []

                def locks_taken(*a, **k):
                    if not ran:
                        ran.append(True)
                        self.as_terminal("retire", self.name_of(tid, sid))
                    return real(*a, **k)
                with mock.patch.object(sminos, where, locks_taken):
                    code, [v], err = self.act(self.retire(tid, sid))
                self.assertTrue(ran)
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertIn("was retired already; nothing more was recorded", v["words"])
                self.assertEqual(len(self.retireds(sid)), 1, "one retired, the terminal's")

    def test_a_thread_a_process_runs_is_refused_at_the_plan_and_when_one_takes_it_before_the_end(self):
        tid, sid, _ = self.placed_thread()
        before = self.disk()
        code, [v], err = self.act(self.retire(tid, sid))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(v["words"], sminos.RETIRE_RUNNING % self.member(sid).alias)
        self.assertEqual({p: b for p, b in self.disk().items() if not p.endswith("ledger.json")},
                         {p: b for p, b in before.items() if not p.endswith("ledger.json")})
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                real = sminos.held_settled

                def taken(*a, **k):   # a process takes the session before the verb looks for one
                    self.session(sid=sid)
                    return real(*a, **k)
                before = self.disk()
                with mock.patch.object(sminos, "held_settled", taken):
                    code, [v], err = self.act(self.retire(tid, sid))
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertIn("is running now", v["words"])
                self.assertFalse(self.ended(tid))
                self.assertEqual(self.retireds(sid), [])
                self.assertEqual({p: b for p, b in self.disk().items() if "/log/" in p},
                                 {p: b for p, b in before.items() if "/log/" in p}, "nothing written")

    def test_a_lane_b_session_is_refused_at_the_plan_and_under_the_keyed_retires_locks(self):
        tid, sid = self.stopped()
        records.set_controller(sid, "B")
        code, [v], err = self.act(self.retire(tid, sid))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("is run by MAWS", v["words"])
        records.set_controller(sid, "A")
        real = sminos.held_settled

        def turned(*a, **k):
            records.set_controller(sid, "B")
            return real(*a, **k)
        with mock.patch.object(sminos, "held_settled", turned):
            code, [v], err = self.act(self.retire(tid, sid))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("is run by MAWS", v["words"])
        self.assertFalse(self.ended(tid))
        self.assertEqual(self.retireds(sid), [])

    def test_a_thread_maws_released_is_refused_as_lane_b(self):
        """A former thread MAWS released to save memory (sminos_release, #711): lane B, and refused as one."""
        tid, sid = self.stopped()
        records.set_controller(sid, "B")
        records.set_released(sid, True)
        code, [v], err = self.act(self.retire(tid, sid))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("is run by MAWS", v["words"])
        self.assertFalse(self.ended(tid))

    def test_a_retire_the_door_does_not_make_is_refused_with_nothing_ended(self):
        tid, sid = self.stopped()
        far_t, far_s, _ = self.far("faraway", chans=())
        nobody = str(uuidlib.uuid4())
        cases = {
            "another session": (self.retire(tid, str(uuidlib.uuid4())), "went on in another session since session"),
            "another machine": (self.retire(far_t, far_s), "faraway is on beta"),
            "no thread": (self.retire(nobody, sid), door.NO_THREAD % nobody),
        }
        for why, (line, words) in cases.items():
            with self.subTest(why):
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertIn(words, v["words"])
                self.assertEqual(self.ledger()["keys"][line["key"]]["verdict"], v, "kept")
        self.assertFalse(self.ended(tid))
        self.assertEqual(self.retireds(sid), [])

    def test_a_thread_record_that_does_not_load_is_no_answer(self):
        tid, sid = self.stopped()
        path = threads._human_path(tid)
        with open(path, "rb") as f:
            good = f.read()
        with open(path, "w") as f:
            f.write("{")
        try:
            line = self.retire(tid, sid)
            code, verdicts, err = self.act(line)
            self.assertEqual((code, verdicts), (1, []), err)
            self.assertFalse(os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"],
                             "the key is left absent")
        finally:
            with open(path, "wb") as f:
                f.write(good)
        self.assertEqual(self.retireds(sid), [])


    # ------------------------------------------------------------ the task review's findings (fix round 1)

    def test_a_process_started_after_the_keyed_look_is_not_recorded_as_the_one_the_end_saw(self):
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                real, started, looks = sminos.keyed_bars, [], []

                def then_started(session, label):
                    real(session, label)
                    looks.append(session)
                    if len(looks) == 2:   # the look under the wake lock (the plan's is the first)
                        started.append(self.session(sid=sid)[1].pid)   # between the look and anything after it
                with mock.patch.object(sminos, "keyed_bars", then_started):
                    code, [v], err = self.act(self.retire(tid, sid))
                self.assertEqual((code, v["verdict"], len(started)), (0, "applied", 1), err)
                sminos.forget_caches()
                ended = threads.get(tid).get("ended") or {}
                self.assertIsNone(ended.get("pid"), "the live process is not the one the end saw")
                self.assertNotIn(started[0], [e.get("pid") for e in self.retireds(sid)])

    def test_a_recovered_end_whose_record_turns_unreadable_is_no_answer_until_it_is_proved_finished(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        real_begin = threads.begin

        def begin(*a, **k):
            got = real_begin(*a, **k)
            if got is not None and got["op"] == "end":
                raise Killed()
            return got
        with mock.patch.object(threads, "begin", begin), self.assertRaises(Killed):
            self.act(line)
        end = self.ledger()["keys"][line["key"]]["intent"]["end"]
        path = threads._human_path(tid)
        real_found = door._end_found

        def found_then_unreadable(*a, **k):
            got = real_found(*a, **k)
            os.chmod(path, 0)
            threads._FILES.pop(path, None)
            return got
        try:
            with mock.patch.object(door, "_end_found", found_then_unreadable):
                code, verdicts, err = self.act(line)
        finally:
            os.chmod(path, 0o600)
            threads._FILES.pop(path, None)   # its stat key did not move: the cache would serve the unreadable read
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        sminos.forget_caches()
        self.assertEqual(threads.get(tid)["pending"]["id"], end, "the entry still open")
        self.assertEqual(self.retireds(sid), [])
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual([e["op"] for e in self.retireds(sid)], [end])

    def own_file(self, sid):
        return sminos.writer_path(self.p, sminos.writer_id(sid))

    def test_a_threads_project_that_cannot_be_read_at_the_plan_is_no_answer(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        with self.unreadable(self.own_file(sid)):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"],
                         "the key is left absent, never a kept refusal")
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)

    def test_a_begun_keys_project_registration_that_cannot_be_read_is_no_answer(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        with mock.patch.object(sminos, "retire_keyed", side_effect=Killed), self.assertRaises(Killed):
            self.act(line)
        with self.unreadable(os.path.join(self.p.home, "project.json")):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        self.assertFalse(self.ended(tid))
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)

    def test_a_membership_that_cannot_be_read_under_the_verbs_locks_is_no_answer(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        path, real = self.own_file(sid), sminos.held_settled

        def unreadable_then(*a, **k):
            os.chmod(path, 0)
            return real(*a, **k)
        try:
            with mock.patch.object(sminos, "held_settled", unreadable_then):
                code, verdicts, err = self.act(line)
        finally:
            os.chmod(path, 0o600)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        self.assertFalse(self.ended(tid))
        self.assertEqual(self.retireds(sid), [])
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)


    # ------------------------------------------------------------ the re-review's findings (fix round 2)

    def same_membership(self, sid):
        """The strict reading and the ordinary one agree: the membership in effect, and the project."""
        sminos.forget_caches()
        best, unread = sminos.membership_in_effect_strictly(sid)
        self.assertEqual(unread, [])
        ordinary = sminos._membership_in_effect(sid)
        self.assertEqual((best[0].id, best[1]), (ordinary[0].id, ordinary[1]))
        self.assertEqual(sminos.last_project_strictly(sid).id, sminos.last_project(sid).id)
        return best

    def test_a_retired_stamped_before_its_joined_is_read_in_its_files_order_as_the_ordinary_reader_reads_it(self):
        """Appended after the joined and stamped before it, between the plan and the verb's locks (a reconciliation
        would end the record from it first): the keyed guard reads it as the ordinary reader does, no member."""
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        path, real, seen = self.own_file(sid), sminos.held_settled, []

        def retired_meanwhile(*a, **k):
            with open(path) as f:
                last = [json.loads(x) for x in f if x.strip()][-1]
            with open(path, "a") as f:
                f.write(json.dumps({"ts": "2000-01-01T00:00:00.000Z", "writer": last["writer"],
                                    "seq": last["seq"] + 1, "kind": "retired", "session": sid, "by": "",
                                    "reason": "retire"}) + "\n")
            sminos.forget_caches()
            seen.append((sminos.membership_in_effect_strictly(sid)[0][1]["kind"],
                         sminos._membership_in_effect(sid)[1]["kind"]))
            return real(*a, **k)
        with mock.patch.object(sminos, "held_settled", retired_meanwhile):
            code, verdicts, err = self.act(line)
        self.assertEqual(seen, [("retired", "retired")], "strict and ordinary alike, in its writer's order")
        self.assertEqual((code, [v["verdict"] for v in verdicts]), (0, ["refused"]), err)
        v = verdicts[0]
        self.assertIn("no longer a member here", v["words"])
        end = self.ledger()["keys"][line["key"]]["intent"]["end"]
        self.assertNotIn(end, [e.get("op") for e in self.retireds(sid)], "no end of this key's")

    def test_a_thread_moved_with_its_destinations_joined_first_is_retired_there(self):
        tid, sid, proc = self.placed_thread()
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
            code, out = self.cli("join", "app")
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        self.reconcile(self.app)
        # The destination's joined written before the source's retired moved, as a reconciliation may write them.
        joined = threads.in_effect(self.own(sid, self.app))
        path = self.own_file(sid)
        with open(path) as f:
            events = [json.loads(x) for x in f if x.strip()]
        for e in events:
            if e["kind"] == "retired" and e.get("reason") == "moved":
                at = datetime.datetime.strptime(joined["ts"], "%Y-%m-%dT%H:%M:%S.%fZ") \
                    + datetime.timedelta(milliseconds=1)
                e["ts"] = at.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (at.microsecond // 1000)   # exact: no float
        with open(path, "w") as f:
            f.write("".join(json.dumps(e) + "\n" for e in events))
        best = self.same_membership(sid)
        self.assertEqual((best[1]["kind"], best[1].get("reason")), ("retired", "moved"), "the newest, the source's")
        self.assertEqual(sminos.last_project(sid).id, self.app.id)
        code, [v], err = self.act(self.retire(tid, sid))
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertTrue(self.ended(tid))
        self.assertEqual(len(self.retireds(sid, self.app)), 1, "ended in the project it moved to")

    def test_a_threads_project_directory_that_cannot_be_traversed_is_no_answer(self):
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        with self.unreadable(self.p.home):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"],
                         "the key is left absent, never a kept refusal")
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)

    def test_a_stream_registry_that_is_no_mapping_is_no_answer(self):
        """A registry there that names no streams cannot show that no audience stream holds a later `retired`."""
        import sminos_audience
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        path = sminos_audience.streams_path(self.p)
        with open(path, "w") as f:
            f.write("[]")
        code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(self.ended(tid))
        os.unlink(path)
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)


    # ------------------------------------------------------------ the branch review's findings

    def absent(self, line):
        return not (os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"])

    def test_a_live_process_whose_engine_record_cannot_be_read_is_no_answer(self):
        """At the plan, and again under the wake lock: a process whose engine record is there and unreadable may
        be the session's, so "no process runs it" is not concluded (K10, K11)."""
        for kind, (tid, sid) in self.threads_of():
            for where in ("plan", "lock"):
                with self.subTest(kind=kind, at=where):
                    procs = []

                    def live():
                        _, proc = self.session(sid=sid)
                        os.chmod(self.peer_path(proc.pid), 0)
                        procs.append(proc)
                    real = sminos.held_settled

                    def meanwhile(*a, **k):
                        live()
                        return real(*a, **k)
                    if where == "plan":
                        live()
                    line = self.retire(tid, sid)
                    with mock.patch.object(sminos, "held_settled", meanwhile if where == "lock" else real):
                        code, verdicts, err = self.act(line)
                    self.assertEqual((code, verdicts), (1, []), err)
                    self.assertTrue(self.absent(line) if where == "plan"
                                    else "verdict" not in self.ledger()["keys"][line["key"]], "nothing kept")
                    self.assertFalse(self.ended(tid))
                    self.assertEqual(self.retireds(sid), [])
                    self.end(procs[0])

    def test_a_session_record_that_cannot_be_read_is_no_answer_for_its_lane(self):
        """A lane B session's record made unreadable: lane_of(None) is A, so a tolerant read would end what MAWS
        runs (K11's last paragraph); at the plan, and under the wake lock for one that turned lane B after it."""
        for where in ("plan", "lock"):
            for kind, (tid, sid) in self.threads_of():
                with self.subTest(kind=kind, at=where):
                    path, real = records.record_path(sid), sminos.held_settled

                    def turned(*a, **k):
                        records.set_controller(sid, "B")
                        os.chmod(path, 0)
                        return real(*a, **k)
                    if where == "plan":
                        records.set_controller(sid, "B")
                        os.chmod(path, 0)
                    line = self.retire(tid, sid)
                    try:
                        with mock.patch.object(sminos, "held_settled", turned if where == "lock" else real):
                            code, verdicts, err = self.act(line)
                    finally:
                        os.chmod(path, 0o600)
                    self.assertEqual((code, verdicts), (1, []), err)
                    self.assertFalse(self.ended(tid), err)
                    self.assertEqual(self.retireds(sid), [])

    def test_a_seat_whose_project_moved_between_the_plan_and_the_locks_is_not_ended_in_the_old_one(self):
        """The seat's checkout's .smns changed after the plan: its project is read again under the locks, and the
        end is refused where it is another project now, and given no answer where the .smns cannot be read."""
        from test_channels_roster import APP, HUB
        tid, sid = self.stopped_seat()
        smns = os.path.join(sminos.reload_seat(tid)["cwd"], ".smns")
        self.assertFalse(os.path.lexists(smns))
        real = sminos.held_settled

        def moved(*a, **k):
            with open(smns, "w") as f:
                json.dump({"project": APP, "name": "app", "hub": {"org": HUB["org"]}}, f)
            return real(*a, **k)
        line = self.retire(tid, sid)
        try:
            with mock.patch.object(sminos, "held_settled", moved):
                code, [v], err = self.act(line)
        finally:
            os.unlink(smns)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("is in app now, not in the project its end was asked in", v["words"])
        self.assertFalse(self.ended(tid))
        self.assertEqual(self.retireds(sid), [])

        def unreadable(*a, **k):
            with open(smns, "w") as f:
                json.dump({"project": APP, "name": "app", "hub": {"org": HUB["org"]}}, f)
            os.chmod(smns, 0)
            return real(*a, **k)
        sminos.forget_caches()
        line = self.retire(tid, sid)
        try:
            with mock.patch.object(sminos, "held_settled", unreadable):
                code, verdicts, err = self.act(line)
        finally:
            os.chmod(smns, 0o600)
            os.unlink(smns)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        self.assertFalse(self.ended(tid))
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual(len(self.retireds(sid)), 1)

    def test_a_first_delivery_whose_record_turns_unreadable_after_its_begin_is_no_answer(self):
        """The record unreadable right after the write that begins the end: the tolerant finisher reads it as
        finished, so the first delivery proves the end finished strictly before it keeps `applied`."""
        tid, sid = self.stopped()
        line = self.retire(tid, sid)
        path, real_begin = threads._human_path(tid), threads.begin

        def begin(*a, **k):
            got = real_begin(*a, **k)
            if got is not None and got["op"] == "end":
                os.chmod(path, 0)
                threads._FILES.pop(path, None)
            return got
        told = []
        try:
            with mock.patch.object(threads, "begin", begin), \
                    mock.patch.object(sminos, "board_after_end", lambda *a: told.append(a)):
                code, verdicts, err = self.act(line)
        finally:
            os.chmod(path, 0o600)
            threads._FILES.pop(path, None)
        self.assertEqual((code, verdicts, told), (1, [], []), err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        end = self.ledger()["keys"][line["key"]]["intent"]["end"]
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertIsNone(threads.get(tid).get("pending"))
        self.assertEqual([e["op"] for e in self.retireds(sid)], [end])

    def test_a_stream_registry_entry_that_names_no_audience_is_no_answer(self):
        """A registry entry whose audience is invalid (null): its writer's events may hold the session's newest
        membership, so the strict reader counts it unread; the ordinary reader still skips it."""
        import sminos_audience
        tid, sid = self.stopped()
        path = sminos_audience.streams_path(self.p)
        self.assertFalse(os.path.exists(path))
        with open(path, "w") as f:
            json.dump({sminos.writer_id(sid) + "~0123456789abcdef": None}, f)
        line = self.retire(tid, sid)
        code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(self.ended(tid))
        self.assertEqual(sminos_audience.streams_of(self.p), {}, "the ordinary reader skips it")
        os.unlink(path)
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)


    # ------------------------------------------------------------ the branch review's second round

    def test_an_engine_record_of_the_session_that_names_no_process_is_no_answer(self):
        """A live session's engine record with its `pid` taken out: which process it is cannot be told, so the
        door does not conclude that none runs the session (K11)."""
        for kind, (tid, sid) in self.threads_of():
            with self.subTest(kind):
                _, proc = self.session(sid=sid)
                path = self.peer_path(proc.pid)
                with open(path) as f:
                    rec = json.load(f)
                rec.pop("pid")
                with open(path, "w") as f:
                    json.dump(rec, f)
                line = self.retire(tid, sid)
                code, verdicts, err = self.act(line)
                self.assertEqual((code, verdicts), (1, []), err)
                self.assertTrue(self.absent(line), "the key is left absent")
                self.assertFalse(self.ended(tid))
                self.end(proc)

    def relocated_seat(self, to):
        """A stopped seat in work whose transcript's latest `relocated` row moves it to `to`: (thread, session,
        the transcript's path)."""
        tid, sid = self.stopped_seat()
        d = os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, sid + ".jsonl")
        with open(path, "w") as f:
            f.write(json.dumps({"type": "user", "sessionId": sid, "cwd": self.root,
                                "message": {"role": "user", "content": "work"}}) + "\n")
            f.write(json.dumps({"type": "relocated", "sessionId": sid, "relocatedCwd": to}) + "\n")
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        sminos.forget_caches()
        return tid, sid, path

    def test_a_seat_whose_transcript_cannot_be_read_is_no_answer(self):
        """The transcript the launch directory is read from, unreadable: launch_cwd falls back to the seat's
        recorded directory, which is not where the engine moved it."""
        tid, sid, path = self.relocated_seat(self.app_root)
        self.assertEqual(sminos.seat_project(sminos.reload_seat(tid), fresh=True).id, self.app.id, "moved to app")
        for cached in (sminos.launch_cache_path(sid),):
            if os.path.exists(cached):
                os.unlink(cached)
        sminos._LAUNCH.clear()
        line = self.retire(tid, sid)
        with self.unreadable(path):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(self.ended(tid))
        self.assertEqual(self.retireds(sid), [], "no retired in the project it left")

    def test_a_worktrees_main_checkout_whose_smns_cannot_be_read_is_no_answer(self):
        """A seat in a linked worktree whose project is its main checkout's .smns: that file unreadable, the
        resolution falls through to another project, and the door does not end it there."""
        import subprocess
        from test_channels_roster import APP, HUB
        main = self.repo("main")
        git = ["git", "-C", main, "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run(git + ["commit", "-q", "--allow-empty", "-m", "one"], check=True)
        tree = os.path.join(self.home, "tree")
        subprocess.run(git + ["worktree", "add", "-q", tree], check=True)
        smns = os.path.join(main, ".smns")
        with open(smns, "w") as f:
            json.dump({"project": APP, "name": "app", "hub": {"org": HUB["org"]}}, f)
        sid, proc = self.session(root=tree)
        code, out = self.cli("seat", "add", "g", "t", "--session", sid, cwd=tree)
        self.assertEqual(code, 0, out)
        tid = threads.thread_of(sid)["thread"]
        self.end(proc)
        self.reconcile(self.app)
        self.assertEqual(sminos.seat_project(sminos.reload_seat(tid), fresh=True).id, APP, "its main checkout's")
        line = self.retire(tid, sid)
        with self.unreadable(smns):
            sminos.forget_caches()
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(self.ended(tid))
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual(len(self.retireds(sid, self.app)), 1, "ended in app")

    def guarded(self, folder):
        """The privacy guard on, `folder` a protected one this process is not in, and every look at a path inside
        it recorded: the list of those looks."""
        looks, real = [], {}
        roots = (folder, os.path.realpath(folder))

        def watched(name, fn):
            def look(p, *a, **k):
                if isinstance(p, (str, os.PathLike)):
                    q = os.fspath(p)
                    if any(q == r or q.startswith(r + "/") for r in roots):
                        looks.append((name, q))
                return fn(p, *a, **k)
            return look
        import builtins
        for mod, name in ((os, "stat"), (os, "lstat"), (os, "listdir"), (os, "scandir"), (builtins, "open")):
            real[(mod, name)] = getattr(mod, name)
            patcher = mock.patch.object(mod, name, watched(name, getattr(mod, name)))
            patcher.start()
            self.addCleanup(patcher.stop)
        for patcher in (mock.patch.object(sminos, "TCC", True),
                        mock.patch.object(sminos, "protected_folders", lambda: [folder]),
                        mock.patch.object(sminos, "_own_cwd", lambda: "/")):
            patcher.start()
            self.addCleanup(patcher.stop)
        return looks

    def test_a_seat_in_a_protected_folder_is_no_answer_before_anything_inside_it_is_looked_at(self):
        """macOS's privacy guard (read_refused): the seat's project cannot be read from here, and nothing inside
        its folder is looked at to say so, at the plan or under the locks. A stub of the guard: no real privacy
        folder is touched."""
        tid, sid = self.stopped_seat()
        line = self.retire(tid, sid)
        intent = door.plan(line)   # unguarded: the intent as a first delivery made it
        sminos.forget_caches()
        looks = self.guarded(self.root)
        with self.assertRaises(door.doors.Unanswered):
            door.plan(line)
        sminos.forget_caches()
        with self.assertRaises((door.doors.Unanswered, sminos.PositionsUnread)):
            door.apply(line, intent, True)
        self.assertEqual(looks, [], "nothing inside the protected folder was looked at")
        self.assertFalse(self.ended(tid))


if __name__ == "__main__":
    unittest.main()
