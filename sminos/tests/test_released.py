#!/usr/bin/env python3
"""A session MAWS released to save memory (doperpowers#711; sminos_release).

- `sminos release` marks it; its process ends; it stays a member, stopped,
  `released: true` in list --json and who --thread, never retired. Without
  the mark it is retired and a message to it refused, as before.
- say and send to it are held, `held:lane`: their line names the hold, plain
  say and send exit 0, `say --exit-held` 3; nothing is pushed or woken.
- The listing (`sminos owed --lane --json`) and the daemon's file change
  with each hold and carry no text; with nothing released a pass reads no
  log for it.
- Delivered exactly once on the session's return, whichever opens it first:
  MAWS (lane B again) or a person's `claude --resume` in a terminal (lane
  A), and never twice when both do.
- Only MAWS ends it: retire and remove refuse it; `release --end` retires
  it and settles what was held; no three-day end; the 30-day backstop.
- A thread (a terminal session MAWS opened) released the same way.

Hermetic, as test_threads_stopped.py (its Rig).
Run: python3 -B sminos/tests/test_released.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import ms_ago, records, sminos, threads  # noqa: E402
from test_threads_stopped import Rig  # noqa: E402
import sheet_schema  # noqa: E402

TYPES = os.path.join(os.path.dirname(HERE), "types", "released")

release = sminos.release_module()
LANE_LINE = "recorded and held (held:lane): MAWS stopped the session to save memory; it gets this once MAWS runs it again"


def ago(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds))


class Released(Rig):
    def setUp(self):
        super().setUp()
        release._STATE.clear()
        os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        env = mock.patch.dict(os.environ, {"MAWS_USER_DATA": self.home})
        env.start()
        self.addCleanup(env.stop)

    # ------------------------------------------------------------ the rig

    def maws(self, name="bee", sid=None, inbox=False, started=None):
        """A session MAWS's engine host runs (lane B), joined, with a transcript."""
        sid, proc = self.live(sid=sid, name=name, inbox=inbox, started=started)
        records.establish(sid, records.default_provenance())
        records.set_controller(sid, "B")
        self.transcript(sid)
        self.reconcile()
        return sid, proc

    def released(self, name="bee"):
        """A lane B session MAWS released, then stopped, the project reconciled: (sid, a peer's sid)."""
        sid, proc = self.maws(name=name)
        peer, _ = self.opened(name="alpha", charge="")
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        return sid, peer

    def send(self, sid, text, sender):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sender}):
            return self.cli("send", "--session", sid, "--", sid, text)

    def listing(self):
        code, out = self.cli("owed", "--lane", "--json")
        self.assertEqual(code, 0, out)
        return json.loads(out)

    def held_file(self):
        try:
            with open(release.held_path()) as f:
                return json.load(f)
        except FileNotFoundError:
            return None

    def row(self, sid):
        code, out = self.cli("list", "--all", "--json")
        self.assertEqual(code, 0, out)
        return next((r for r in json.loads(out) if r["session"] == sid), None)

    def reopen_maws(self, sid, name="bee"):
        """MAWS runs it again: lane B, an inbox, its SessionStart hook."""
        _, proc = self.live(sid=sid, name=name, inbox=True, started=ms_ago(0))
        self.hook(sid)
        return proc

    def reopen_terminal(self, sid, name="bee"):
        """A person's `claude --resume <id>` in a terminal: the bridge says lane A, then its hook."""
        _, proc = self.live(sid=sid, name=name, inbox=True, started=ms_ago(0))
        records.set_controller(sid, "A")
        self.hook(sid)
        return proc

    # ------------------------------------------------------------ the member

    def declare(self, rows):
        path = os.path.join(self.home, "mawsd", "endpoint", "app-sessions.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w") as f:
            json.dump({"version": 1, "sessions": {sid: {"app": "app", "project": self.p.id, "reason": reason}
                                                for sid, reason in rows.items()}}, f)
        os.replace(path + ".new", path)
        sminos.forget_caches()

    def test_app_process_end_does_not_end_a_session_or_wake_it_for_mail(self):
        sid, proc = self.maws()
        peer, _ = self.opened(name="alpha", charge="")
        self.declare({sid: "stop"})
        self.end(proc)
        self.reconcile()
        self.assertTrue(self.is_member(sid))
        self.assertEqual(self.member(sid).state, "stopped")
        self.assertNotIn("released", self.row(sid))
        self.assertIn("stopped by its person", self.cli("list", "--stopped")[1])
        self.assertIn("stopped by its person", self.say("@bee anyone there?", sender=peer)[1])
        self.assertIn("stopped by its person", self.send(sid, "one more", peer)[1])
        self.tick()
        self.assertEqual(self.listing()["held"], [], "no signal to MAWS's automatic mail waker")
        self.assertEqual(len(self.owed_to(sid)), 2)
        self.assertEqual(sminos.state_wake(sid, "stopped"), ("held", "app-stop"))
        self.assertEqual(sminos.fate_module().of_outcome(sminos.hold_outcome(threads.hold_of(sid))), ("held", ""))
        self.reopen_maws(sid)
        self.tick()
        self.assertEqual(self.owed_to(sid), [])

    def test_app_restates_after_a_crash_without_reviving_an_old_policy(self):
        sid, proc = self.maws()
        self.end(proc)
        self.reconcile()
        self.assertFalse(self.is_member(sid))
        before, _ = records.set_policy(sid, lambda access, shares: ("private", []))
        self.declare({sid: "fault"})
        self.reconcile()
        self.assertTrue(self.is_member(sid))
        self.assertEqual(records.read(sid), before)
        self.assertIn("engine", self.cli("list", "--stopped")[1])
        self.declare({})
        self.reconcile()
        self.assertFalse(self.is_member(sid), "archive ends the membership")

    def test_app_hold_until_the_inbox_answers(self):
        sid, proc = self.maws()
        peer, _ = self.opened(name="alpha", charge="")
        self.declare({sid: "stop"})
        self.end(proc)
        self.reconcile()
        self.say("@bee a pending message", sender=peer)
        _, starting = self.live(sid=sid, name="bee", inbox=False)
        self.tick()
        self.assertEqual(len(self.owed_to(sid)), 1, "a pid is not an inbox")
        self.end(starting)
        self.reopen_maws(sid)
        self.tick()
        self.assertEqual(len(self.inbox(sid)), 1)
        self.assertEqual(self.owed_to(sid), [])

    def test_person_stop_overrides_an_old_release_even_for_mail(self):
        sid, peer = self.released()
        self.declare({sid: "stop"})
        self.assertIn("stopped by its person", self.say("@bee are you there", sender=peer)[1])
        self.tick()
        self.assertEqual(self.listing()["held"], [])
        self.assertNotIn("released", self.row(sid))

    def test_app_statement_is_not_for_another_project_or_lane(self):
        sid, proc = self.maws()
        self.end(proc)
        self.reconcile()
        self.declare({sid: "ended"})
        self.assertFalse(release.app_hold(sid, self.project_of(self.repo("elsewhere"))))
        records.set_controller(sid, "A")
        self.reconcile()
        self.assertFalse(self.is_member(sid))

    def test_released_it_stays_a_member_stopped_and_released(self):
        sid, _ = self.released()
        self.assertTrue(self.is_member(sid), "not retired")
        self.assertEqual(self.member(sid).state, "stopped")
        row = self.row(sid)
        self.assertEqual((row["state"], row.get("released")), ("stopped", True))
        other = self.row(self.member_sid("alpha"))
        self.assertNotIn("released", other, "absent, never false, on every other row")
        code, out = self.cli("who", "--thread", sid)
        self.assertEqual(code, 0, out)
        got = json.loads(out)
        self.assertEqual((got["state"], got.get("released"), got["ended"]), ("stopped", True, False))
        code, out = self.cli("list", "--stopped")
        self.assertIn("released for memory", out)

    def member_sid(self, alias):
        return next(m.session for m in sminos.view_of(self.p).members if m.alias == alias)

    def test_without_the_mark_it_is_retired_and_a_message_refused_as_before(self):
        sid, proc = self.maws()
        self.end(proc)
        self.reconcile()
        e = threads.in_effect(self.own(sid))
        self.assertEqual((e["kind"], e["reason"]), ("retired", "ended"))
        code, out = self.say("@bee are you there")
        self.assertEqual(code, 4, out)
        self.assertIn("session ended", out)
        self.assertEqual(self.listing()["held"], [])

    def test_a_release_after_its_retirement_makes_it_a_member_again(self):
        sid, proc = self.maws()
        self.end(proc)
        self.reconcile()
        self.assertFalse(self.is_member(sid))
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.reconcile()
        self.assertTrue(self.is_member(sid))
        self.assertEqual(self.member(sid).state, "stopped")

    def test_release_is_refused_inside_a_session_and_for_lane_a(self):
        sid, _ = self.opened(name="alpha")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": sid}):
            code, out = self.cli("release", sid)
        self.assertEqual(code, 1, out)
        code, out = self.cli("release", sid)
        self.assertEqual(code, 1, "a lane A session is refused, not unknown: sminos wakes it itself, so MAWS must "
                         "keep its process (MAWS#1099)\n" + out)
        self.assertIn("lane A", out)
        self.assertIsNone(records.released(records.read(sid)))

    # ------------------------------------------------------------ the hold

    def test_say_and_send_are_held_held_lane_exit_0_nothing_pushed(self):
        sid, peer = self.released()
        code, out = self.say("@bee are you there", sender=peer)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^bee: %s$" % re.escape(LANE_LINE))
        code, out = self.send(sid, "a send", peer)
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"(?m)^recorded [^ ]+:\d+ for bee: %s$" % re.escape(LANE_LINE))
        for _ in range(sminos.DELIVERY_ATTEMPTS + 2):
            self.tick()
        self.assertEqual(len(self.owed_to(sid)), 2, "both owed")
        self.assertEqual(set(self.attempts(sid).values()) - {0}, set(), "no attempt counted")
        self.assertEqual(threads.hold_of(sid), "lane")
        record = sminos.delivered_load(self.p, sid)
        tid = threads.stamp(sid)   # a thread's hold is marked for it; a session that is no thread's, never
        self.assertEqual([set((w.get("held") or {}).values()) for w in record.values()],
                         [{tid} if tid else set()] * len(record))

    def test_say_exit_held_exits_3_for_each_say_of_a_writer(self):
        sid, peer = self.released()
        for text in ("@bee are you there", "@bee and this"):
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": peer}):
                code, out = self.cli("say", "--exit-held", text)
            self.assertEqual(code, sminos.EXIT_HELD, out)
            self.assertRegex(out, r"(?m)^bee: %s$" % re.escape(LANE_LINE))

    def test_in_the_window_before_its_reconciliation_it_is_held_not_recorded(self):
        sid, proc = self.maws()
        peer, _ = self.opened(name="alpha", charge="")
        self.cli("release", sid)
        self.end(proc)   # no reconciliation yet: still `joined`
        e = sminos.log_append(self.p, sminos.writer_id(peer), "say",
                              **{"from": "alpha", "to": [{"session": sid, "alias": "bee"}], "text": "window"})
        info = sminos._projection(sminos.log_read(self.p))
        m = sminos._member(sid, info[sid], None, None, True, False, info)
        got = sminos.deliver_next(self.p, m)
        self.assertEqual([(x["seq"], str(o)) for x, o in got["outcomes"]], [(e["seq"], "held:lane")])
        self.assertEqual(len(self.owed_to(sid)), 1)

    def test_removed_wait_flag_does_not_queue_a_message(self):
        sid, _ = self.released()
        code, out = self.cli("send", "--session", sid, "--wait", "--", sid, "wait for me")
        self.assertEqual(code, 2, out)
        self.assertIn("--wait", out)
        self.assertEqual(self.owed_to(sid), [])

    # ------------------------------------------------------------ the listing

    def test_the_listing_and_its_file_change_with_each_hold_and_carry_no_text(self):
        sid, peer = self.released()
        self.tick()
        self.assertIn(self.held_file(), (None, {"v": 1, "held": []}))
        self.say("@bee secret words one", sender=peer)
        self.tick()
        first = self.held_file()
        self.assertEqual(len(first["held"]), 1)
        x = first["held"][0]
        self.assertEqual(set(x), {"session", "project", "key", "kind", "owed"})
        self.assertEqual((x["session"], x["project"], x["kind"]), (sid, self.p.id, "say"))
        self.send(sid, "secret words two", peer)
        self.tick()
        second = self.held_file()
        self.assertEqual([y["kind"] for y in second["held"]], ["say", "send"])
        self.assertEqual(self.listing(), second, "the verb and the file say the same")
        with open(os.path.join(TYPES, "schema", "held.schema.json")) as f:
            schema = json.load(f)
        self.assertEqual(sheet_schema.errors(schema, second), [], "the published shape (types/released/)")
        for name in ("held.json", "empty.json"):
            with open(os.path.join(TYPES, "examples", name)) as f:
                self.assertEqual(sheet_schema.errors(schema, json.load(f)), [], name)
        with open(release.held_path()) as f:
            self.assertNotIn("secret words", f.read())
        code, out = self.cli("owed", "--lane", "--json")
        self.assertNotIn("secret words", out)

    def test_with_nothing_released_a_pass_reads_no_log_for_it(self):
        self.opened(name="alpha")
        self.tick()
        view = sminos.view_of(self.p, titles=False)
        with mock.patch.object(sminos, "addressees", side_effect=AssertionError("read")), \
                mock.patch.object(sminos, "delivered_load", side_effect=AssertionError("read")):
            release.project_pass(self.p, view)
        self.assertIsNone(self.held_file(), "no file is written for an empty listing")

    # ------------------------------------------------------------ delivered once

    def held_two(self):
        sid, peer = self.released()
        self.say("@bee one", sender=peer)
        self.send(sid, "two", peer)
        self.tick()
        return sid

    def test_maws_reopens_it_and_each_is_delivered_once(self):
        sid = self.held_two()
        self.reopen_maws(sid)
        self.tick()
        self.tick()
        got = self.inbox(sid)
        self.assertEqual(len(got), 2, got)
        self.assertIn("one", got[0])
        self.assertIn("two", got[1])
        self.assertEqual(self.owed_to(sid), [])
        self.assertIsNone(records.released(records.read(sid)), "the mark ended with its start")
        self.assertEqual(self.listing()["held"], [])
        self.tick()
        self.assertEqual(self.held_file()["held"], [])

    def test_a_terminal_resume_reopens_it_and_each_is_delivered_once(self):
        sid = self.held_two()
        self.reopen_terminal(sid)
        self.reconcile()
        self.tick()
        self.tick()
        self.assertEqual(len(self.inbox(sid)), 2)
        self.assertEqual(self.owed_to(sid), [])
        self.assertNotIn("released", records.read(sid), "the daemon ends the mark once it answers, in either lane")

    def test_a_process_whose_inbox_does_not_answer_yet_is_still_held(self):
        sid = self.held_two()
        _, proc = self.live(sid=sid, name="bee", started=ms_ago(0))   # running, no inbox yet
        self.hook(sid)
        for _ in range(3):
            self.tick()
        self.assertEqual(len(self.owed_to(sid)), 2, "nothing settled `recorded` while it starts")
        self.assertTrue(records.released(records.read(sid)), "the mark stands until it answers")
        self.end(proc)
        self.reopen_maws(sid)
        self.tick()
        self.tick()
        self.assertEqual(len(self.inbox(sid)), 2)
        self.assertEqual(self.owed_to(sid), [])

    def test_both_reopen_it_one_after_the_other_and_nothing_is_delivered_twice(self):
        for first in ("maws", "terminal"):
            with self.subTest(first=first):
                self.fresh()
                release._STATE.clear()
                sid = self.held_two()
                proc = (self.reopen_maws if first == "maws" else self.reopen_terminal)(sid)
                self.tick()
                self.tick()
                self.assertEqual(len(self.inbox(sid)), 2)
                self.end(proc)
                (self.reopen_terminal if first == "maws" else self.reopen_maws)(sid)
                self.tick()
                self.tick()
                self.assertEqual(len(self.inbox(sid)), 2, "nothing more on the second opening")

    # ------------------------------------------------------------ only MAWS ends it

    def test_retire_and_remove_refuse_it(self):
        sid, _ = self.released()
        for verb in ("retire", "remove"):
            code, out = self.cli(verb, sid)
            self.assertEqual(code, 1, out)
            self.assertIn(sminos.RETIRE_LANE_B % sid, out)
        self.assertTrue(self.is_member(sid))

    def test_release_end_retires_it_and_settles_what_was_held(self):
        sid, peer = self.released()
        self.say("@bee one", sender=peer)
        code, out = self.cli("release", sid, "--end")
        self.assertEqual(code, 0, out)
        e = threads.in_effect(self.own(sid))
        self.assertEqual((e["kind"], e["reason"]), ("retired", "ended"))
        self.assertEqual(self.owed_to(sid), [])
        self.assertEqual(sminos._owed(sminos.log_read(self.p, to_session=sid), sid,
                                      sminos.delivered_load(self.p, sid)), [], "settled, recorded")
        code, out = self.say("@bee later", sender=peer)
        self.assertEqual(code, 4, out)

    def test_a_terminal_start_held_through_its_lane_flip(self):
        sid = self.held_two()
        _, proc = self.live(sid=sid, name="bee", started=ms_ago(0))   # running, no inbox yet
        records.set_controller(sid, "A")   # the terminal's bridge says lane A before the inbox answers
        for _ in range(2):
            self.tick()
        self.assertEqual(len(self.owed_to(sid)), 2, "still held")
        self.end(proc)
        self.reopen_terminal(sid)
        self.reconcile()
        self.tick()
        self.tick()
        self.assertEqual(len(self.inbox(sid)), 2)
        self.assertEqual(self.owed_to(sid), [])

    def test_a_terminal_start_that_ends_before_it_answers_leaves_a_thread_woken_as_any(self):
        sid = self.held_two()
        _, proc = self.live(sid=sid, name="bee", started=ms_ago(0))
        records.set_controller(sid, "A")
        self.tick()
        self.end(proc)   # it exits before its inbox ever answered
        self.reconcile()
        self.assertIsNotNone(threads.current_record(sid), "lane A: a thread now")
        self.assertNotEqual(threads.hold_of(sid), "lane", "a stopped lane A thread is held as any thread")
        self.assertEqual(len(self.owed_to(sid)), 2, "nothing settled")

    def test_the_mark_stays_until_what_was_held_is_delivered(self):
        sid = self.held_two()
        self.reopen_maws(sid)
        with mock.patch.object(self.daemon, "deliver_owed", return_value=(0, [])):
            self.tick()   # a pass that pushed nothing (skipped, or waiting for a verdict)
        self.assertTrue(records.released(records.read(sid)), "kept while something held is owed")
        self.tick()
        self.assertEqual(len(self.inbox(sid)), 2)
        self.tick()
        self.assertIsNone(records.released(records.read(sid)))

    def test_a_starting_process_is_listed_and_its_end_settles_nothing(self):
        sid = self.held_two()
        _, proc = self.live(sid=sid, name="bee", started=ms_ago(0))   # MAWS launched it: no inbox yet
        self.tick()
        self.assertEqual(len(self.held_file()["held"]), 2, "listed while it starts")
        code, out = self.cli("release", sid, "--end")
        self.assertEqual(code, 0, out)
        self.assertIn("nothing was settled", out)
        self.assertEqual(len(self.owed_to(sid)), 2)

    def test_release_end_of_an_unmarked_session_changes_nothing(self):
        sid, proc = self.opened(name="gamma")
        peer, _ = self.opened(name="alpha", charge="")
        self.end(proc)
        self.reconcile()
        self.say("@gamma held for a thread", sender=peer)
        code, out = self.cli("release", sid, "--end")
        self.assertEqual(code, 0, out)
        self.assertIn("no release to end", out)
        self.assertEqual(len(self.owed_to(sid)), 1, "its held message stays owed")

    def test_release_end_that_cannot_settle_keeps_the_mark_for_a_retry(self):
        sid, peer = self.released()
        self.say("@bee one", sender=peer)
        outcomes = sminos.sibling_module("sminos_outcomes")
        with mock.patch.object(outcomes, "settle_ended", return_value=False):
            code, out = self.cli("release", sid, "--end")
        self.assertEqual(code, 1, out)
        self.assertTrue(records.released(records.read(sid)), "kept")
        self.assertTrue(self.is_member(sid))
        code, out = self.cli("release", sid, "--end")
        self.assertEqual(code, 0, out)
        self.assertFalse(self.is_member(sid))
        self.assertEqual(self.owed_to(sid), [])

    def test_the_backstop_ends_it_after_thirty_days_released(self):
        sid, peer = self.released()
        self.say("@bee one", sender=peer)
        with mock.patch.dict(os.environ, {"SMINOS_RELEASE_END_AFTER": str(30 * 86400)}):
            self.tick()
            self.assertTrue(self.is_member(sid), "not before")
            records.set_released(sid, True, at=ago(30 * 86400 + 60))
            self.tick()
            self.reconcile()
        self.assertFalse(self.is_member(sid))
        self.assertIsNone(records.released(records.read(sid)))
        self.assertEqual(sminos._owed(sminos.log_read(self.p, to_session=sid), sid,
                                      sminos.delivered_load(self.p, sid)), [])

    def test_the_daemon_ends_the_mark_once_a_later_process_answers(self):
        sid, _ = self.released()
        self.live(sid=sid, name="bee", inbox=True, started=ms_ago(0))   # no hook ran
        self.tick()
        self.assertIsNone(records.released(records.read(sid)))

    def test_a_release_made_while_its_process_runs_is_kept(self):
        sid, proc = self.maws()
        self.cli("release", sid)
        self.tick()   # the process started before the mark: MAWS is about to stop it
        self.assertTrue(records.released(records.read(sid)))


class ReleasedThread(Released):
    """A terminal session MAWS opened (a lane A thread turned lane B), released."""

    def maws(self, name="bee", sid=None, inbox=False, started=None):
        sid, proc = self.opened(name=name, sid=sid, inbox=inbox, charge="")
        records.set_controller(sid, "B")
        self.reconcile()
        return sid, proc

    def test_released_it_stays_a_member_stopped_and_released(self):
        sid, _ = self.released()
        t = threads.thread_of(sid)
        self.assertFalse(threads.record_ended(t), "row 13 left it: its thread has not ended")
        self.assertEqual(self.member(sid).state, "stopped")
        self.assertEqual(self.row(sid).get("released"), True)

    def test_without_the_mark_it_is_retired_and_a_message_refused_as_before(self):
        sid, proc = self.maws()
        self.end(proc)
        self.reconcile()
        self.assertTrue(threads.record_ended(threads.thread_of(sid)), "row 13: its thread ended")
        code, out = self.say("@bee are you there")
        self.assertEqual(code, 4, out)

    def test_a_release_after_its_retirement_makes_it_a_member_again(self):
        sid, proc = self.maws()
        self.end(proc)
        self.reconcile()
        code, out = self.cli("release", sid)
        self.assertEqual(code, 4, out)
        self.assertIn("thread has ended", out)

    def test_release_is_refused_inside_a_session_and_for_lane_a(self):
        pass   # the base class's case

    def test_no_three_day_end_for_an_app_session(self):
        sid, proc = self.maws()
        self.declare({sid: "stop"})
        self.end(proc)
        self.reconcile()
        self.beyond_expiry(sid)

    def test_no_three_day_end_for_a_released_thread(self):
        sid, _ = self.released()
        self.beyond_expiry(sid)

    def beyond_expiry(self, sid):
        tid = threads.thread_of(sid)["thread"]
        env = {"SMINOS_THREAD_END_AFTER": "3600", "SMINOS_THREAD_END_EVERY": "600"}
        with mock.patch.dict(os.environ, env), mock.patch.object(sminos, "agents_json", return_value=[]):
            self.daemon._ENDING[0] = 0.0
            self.daemon.sweep_threads()
            self.daemon.sweep_threads()
            self.assertTrue(threads.update(tid, {"stopped": ago(3 * 86400), "swept": ago(3 * 86400)}))
            self.daemon._ENDING[0] = 0.0
            self.daemon.sweep_threads()
            if self.daemon._CENSUS is not None:
                self.daemon._CENSUS.wait(30)
                self.daemon._CENSUS = None
                self.daemon.sweep_threads()
        self.assertFalse(threads.record_ended(threads.get(tid)), "no three-day end")
        self.assertTrue(self.is_member(sid))


if __name__ == "__main__":
    unittest.main()
