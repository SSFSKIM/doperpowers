#!/usr/bin/env python3
"""A reply asked about and delivered on the endpoint's word (the hosted store's H6, gate G-words, M2:
docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, the milestone's "Proves"):

- the uplink's press pass: `press?` with the reply's proof, after the session's member frame, one ask out a
  session, only on a link whose own welcome listed `press`; the answer carried out at once (A4 through the asks);
- never twice through the asks (A5): a reply held `lane` delivered once whether MAWS or a terminal runs the session
  again, a delivery cut after the bridge took it, and one cut under a receipt;
- no copy of before this version, and no machine without an endpoint's word, delivers a reply (A6);
- an unanswered ask counts nothing (G11); a held session is asked about nothing; an answer naming no verdict, or to
  an ask no longer held, delivers nothing; a receipt awaiting admission is not asked about;
- the daemon's reply pass: G14's ends, an admission, an inert receipt, a project gone, the files past KEPT, and a
  store that has not changed costing one stat;
- the listing of a released session (`sminos owed --lane --json`, held.json) carrying its replies (§5).

Hermetic: test_words_reply.Rig's machine, a Link whose lane keeps what it is sent, and for A6 the endpoint stand-in
with this tree's uplink in process and the uplink and the tick of the copy at 7eb69d504 as subprocesses.
Run: python3 -B sminos/tests/test_words_asks.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import Killed  # noqa: E402
from test_words_reply import Rig, sminos, words, hd, doors, wait_for, NOTE  # noqa: E402
import endpoint_standin  # noqa: E402
import sheet_schema  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_records as records  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_uplink as uplink  # noqa: E402
import fed_link  # noqa: E402 — a Link on the projection (a standalone feed)

release = sminos.release_module()
daemon = sminos.daemon_module()
BEFORE = "7eb69d5049ceed47c4be4e6ca02292b155a70c98"   # (whole: a fetch by a short name fails on a shallow CI clone) main when this gate began: the copy of sminos before the reply store (A6)
TYPES = os.path.join(os.path.dirname(HERE), "types", "released")


class Lane:
    """A Link's lane that keeps what it is sent, written as taken."""

    def __init__(self):
        self.sent = []

    def send(self, frames, then=None):
        self.sent += frames
        if then is not None:
            then()

    def take(self):
        out, self.sent = self.sent, []
        return out

    def posting(self):
        return False

    def queued(self):
        return 0

    def close(self):
        pass


class Asks(Rig):
    """A cut-over machine with one Link to its endpoint; the endpoint's answers are frames handed to it."""

    def setUp(self):
        super().setUp()
        release._STATE.clear()
        daemon._REPLIES.clear()
        words._SEEN.clear()
        self.cut_over()
        self.p = self.project_of(self.root)   # cut over, a checkout with no .smns is the machine's own project

    def cut_over(self):
        sminos.write_json(rl10.identity_path(), {
            "org": "org-1", "hub": "http://127.0.0.1:9", "name": sminos.host_name(), "former": {},
            "ref": "machine-ref-1", "enrolled": "2026-10-27T00:00:00.000Z", "cutover": "2026-10-27T00:00:01.000Z",
            "build": "b"}, mode=0o600)
        audience.keep_capabilities([])   # the capabilities its welcome kept: none, an endpoint before O18's
        sminos.forget_caches()

    def link(self, caps=("access", "reach", "press")):
        cred = {"org": "org-1", "hub": "http://127.0.0.1:9", "machine": sminos.host_name(), "key": None}
        link = fed_link.link(cred, {})
        self.addCleanup(link.close)
        link.generation = 1
        link.log_lane = link.session_lane = Lane()
        link.welcomed_rl10({"capabilities": list(caps)})
        return link

    def ask(self, link):
        """One words pass's press pass, as a react runs it: the members as the feed gives them (what the test
        reconciled, as daemon run does: the uplink reconciles nothing), the asks' expiry, then the presses. The
        `press?` frames it sent."""
        sminos.forget_caches()
        known = fed_link.members(link, reconcile=False)
        link.expire_asks(time.monotonic())
        link.ask_presses(known)
        return [f for f in link.session_lane.take() if f.get("t") == "press?"]

    def answer(self, link, ask, verdict):
        sminos.forget_caches()
        link.dispatch({"t": "press", "id": ask["id"], "verdict": verdict}, None)

    def passed(self):
        """The daemon's reply pass, due now."""
        sminos.forget_caches()
        daemon._REPLIES.clear()
        daemon.reply_pass()


# ------------------------------------------------------------ the asks (A4)


class Pass(Asks):
    def test_a_reply_is_asked_with_its_proof_after_its_member_and_words_hands_it_over_once(self):
        sid, _ = self.live()
        r = self.reply(sid, "go on", proof="Zm9vYmFy-_.+/=")
        link = self.link()
        sminos.forget_caches()
        known = fed_link.members(link, reconcile=False)
        link.ask_presses(known)
        sent = link.session_lane.take()
        [ask] = [f for f in sent if f.get("t") == "press?"]
        self.assertEqual(set(ask), {"t", "id", "project", "session", "reply"})
        self.assertEqual((ask["project"], ask["session"]), (self.p.id, sid))
        self.assertEqual(ask["reply"], {"key": r["key"], "text": "go on", "at": r["press"]["at"],
                                        "proof": "Zm9vYmFy-_.+/="}, "the proof the door was given, whole")
        members = [i for i, f in enumerate(sent) if f.get("t") == "member" and f.get("session") == sid]
        self.assertTrue(members and members[0] < sent.index(ask), "its session's member frame first")
        self.assertEqual(self.ask(link), [], "one ask out a session")
        self.answer(link, ask, "words")
        self.assertEqual(self.outcome(r), "sent")
        self.assertEqual(self.bridged(), [self.head(r, "go on") + "\n\n" + NOTE])
        self.assertEqual(self.ask(link), [], "a settled reply is asked about no more")
        self.assertEqual(len(self.bridge), 1)

    def test_peer_is_an_inbox_frame_and_refuse_wakes_nothing(self):
        sid, _ = self.live()
        r = self.reply(sid, "as a peer")
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "peer")
        self.assertEqual(len(self.inbox(sid)), 1)
        self.assertEqual((self.bridge, self.outcome(r)), ([], "sent"))
        tid, stopped = self.human_thread()
        r2 = self.reply(stopped, "refused")
        [ask] = self.ask(link)
        self.assertEqual(ask["session"], stopped, "a stopped thread is asked about: it is woken after the word")
        self.answer(link, ask, "refuse")
        self.assertEqual(self.outcome(r2), "refused-words")
        self.assertEqual((self.resumes(stopped), self.launches()), ([], 0), "no wake for a refusal")

    def test_a_held_session_is_asked_nothing_and_is_asked_when_its_hold_ends(self):
        sid = self.released()
        r = self.reply(sid, "while released", proof="cHJvb2Y")
        link = self.link()
        for _ in range(3):
            self.assertEqual(self.ask(link), [], "held: asked about nothing")
        proc = self.reopen(sid, "B")
        self.gate(proc, sid)
        [ask] = self.ask(link)
        self.assertEqual(ask["reply"]["proof"], "cHJvb2Y", "asked then, and not before, with the door's proof")
        self.answer(link, ask, "words")
        self.assertEqual(self.stored(r)["handing"]["route"], "receipt", "the owner's words under a receipt")
        self.assertEqual(len(self.inbox(sid)), 1)
        for _ in range(2):
            self.assertEqual(self.ask(link), [], "not asked about while its receipt awaits admission")
        self.passed()
        self.assertNotIn("settled", self.stored(r), "nor settled before it")
        self.admit(r, proc.pid)
        self.passed()
        self.assertEqual(self.outcome(r), "sent", "settled at its admission by the daemon's pass")
        self.assertIsNone(self.receipt(r))
        self.assertEqual((len(self.inbox(sid)), self.bridge), (1, []))

    def test_a_receipt_prepared_under_words_then_refused_after_a_terminals_resume_hands_nothing_over(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "cut before its push")
        link = self.link()
        [ask] = self.ask(link)
        with mock.patch.object(sminos.control_module(), "push_live", side_effect=Killed()):
            with self.assertRaises(Killed):
                link.on_press({"t": "press", "id": ask["id"], "verdict": "words"}, None)
        self.assertIsNotNone(self.receipt(r), "a receipt prepared, nothing pushed")
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        self.reopen(sid, "A")
        [again] = self.ask(link)
        self.assertNotEqual(again["id"], ask["id"], "asked again: a receipt is no word")
        self.answer(link, again, "refuse")
        self.assertEqual(self.outcome(r), "refused-words")
        self.assertEqual((self.inbox(sid), self.bridge, self.launches()), ([], [], 0), "nothing handed over, no wake")
        self.assertIsNone(self.receipt(r))


# ------------------------------------------------------------ never twice, through the asks (A5)


class Once(Asks):
    def test_held_lane_then_a_terminals_resume_delivers_once(self):
        sid = self.released()
        r = self.reply(sid)
        link = self.link()
        self.assertEqual(self.ask(link), [])
        self.reopen(sid, "A")
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.answer(link, ask, "words")   # the same answer again: no ask held
        for _ in range(3):
            self.assertEqual(self.ask(link), [])
            self.passed()
        self.assertEqual((len(self.bridged(sid)), self.inbox(sid), self.outcome(r)), (1, [], "sent"))

    def test_cut_after_the_bridge_took_it_nothing_more_goes_and_it_settles_sent_maybe(self):
        sid, _ = self.live()
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        with mock.patch.object(words, "settle", side_effect=Killed()):
            with self.assertRaises(Killed):
                link.on_press({"t": "press", "id": ask["id"], "verdict": "words"}, None)
        self.assertEqual(self.stored(r)["handing"]["route"], "bridge")
        self.assertEqual(self.ask(link), [], "a marked hand-over is asked about no more")
        self.passed()
        self.assertEqual(self.outcome(r), "sent?")
        self.assertEqual(self.ask(link), [])
        self.assertEqual((len(self.bridge), self.inbox(sid)), (1, []))

    def cut_under_a_receipt(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "under a receipt")
        link = self.link()
        [ask] = self.ask(link)
        with mock.patch.object(hd, "pushed", side_effect=Killed()):
            with self.assertRaises(Killed):
                link.on_press({"t": "press", "id": ask["id"], "verdict": "words"}, None)
        for _ in range(3):
            self.assertEqual(self.ask(link), [], "its text is with its process: nothing is asked")
            self.passed()
        self.assertEqual(len(self.inbox(sid)), 1, "one body")
        self.assertNotIn("settled", self.stored(r))
        return sid, proc, r, link

    def test_cut_under_a_receipt_it_settles_at_its_admission(self):
        sid, proc, r, link = self.cut_under_a_receipt()
        self.admit(r, proc.pid)
        self.passed()
        self.assertEqual(self.outcome(r), "sent")
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_cut_under_a_receipt_then_released_present_its_pointer_goes_on_a_fresh_word(self):
        sid, proc, r, link = self.cut_under_a_receipt()
        rid = self.receipt(r)["id"]
        got = hd.release([{"id": rid, "attempt": 1, "present": True}], proc.pid, "launch-1", sid)
        self.assertEqual(got["receipts"], {rid: "released"})
        self.passed()
        self.assertEqual(len(self.inbox(sid)), 1, "no pointer without a word")
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.assertEqual(len(self.inbox(sid)), 2)
        self.assertIn("It is above in this conversation", self.inbox(sid)[1], "the pointer, not the body again")
        self.assertNotIn("under a receipt", self.inbox(sid)[1])
        self.assertEqual(self.ask(link), [], "awaiting its admission")
        self.admit(r, proc.pid)
        self.passed()
        self.assertEqual(self.outcome(r), "sent")

    def test_cut_under_a_receipt_it_settles_sent_maybe_once_its_process_is_gone(self):
        sid, proc, r, link = self.cut_under_a_receipt()
        self.end(proc)
        self.assertEqual(self.ask(link), [])
        self.passed()
        self.assertEqual(self.outcome(r), "sent?")
        self.assertEqual((len(self.inbox(sid)), self.launches()), (1, 0))


# ------------------------------------------------------------ what an ask costs (G11) and what is no answer


class Answers(Asks):
    def test_an_answer_before_the_bridge_is_ready_does_not_spin_at_endpoint_speed(self):
        sid, _ = self.live()
        self.no_bridge.add(sid)
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.assertEqual(self.ask(link), [])
        self.assertIsNone(self.outcome(r))
        self.no_bridge.remove(sid)
        with mock.patch.object(time, "monotonic", return_value=time.monotonic() + 12):
            [again] = self.ask(link)
            self.answer(link, again, "words")
        self.assertEqual(self.outcome(r), "sent")

    def test_while_the_inbox_is_still_starting_a_reply_waits_without_spinning_or_counting(self):
        sid, proc = self.maws()
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        self.peer_set(proc, messagingSocketPath=os.path.join(self.home, "gone.sock"))
        self.answer(link, ask, "words")
        self.assertEqual(self.stored(r)["attempts"], 0)
        self.assertEqual(self.ask(link), [])

    def test_sixty_one_unanswered_asks_count_nothing(self):
        sid, _ = self.live()
        r = self.reply(sid)
        link = self.link()
        with mock.patch.object(uplink, "PRESS_WAIT", 0.0):
            ids = set()
            for _ in range(61):
                [ask] = self.ask(link)
                ids.add(ask["id"])
                time.sleep(0.001)
        self.assertEqual(len(ids), 61, "each asked again under a new id")
        got = self.stored(r)
        self.assertEqual((got["attempts"], "handing" in got, "settled" in got), (0, False, False))
        self.assertEqual(self.daemon_log().count("gave no answer on reply %s" % r["key"]), 1, "said once")
        self.assertEqual(self.bridge, [])

    def test_an_answer_naming_no_verdict_or_to_no_ask_held_delivers_nothing(self):
        sid, _ = self.live()
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "maybe")
        self.assertEqual(self.ask(link), [], "its ask still held: not asked again before its deadline")
        self.answer(link, dict(ask, id="0" * 24), "words")
        self.assertEqual((self.bridge, self.outcome(r)), ([], None))
        link.expire_asks(time.monotonic() + uplink.PRESS_WAIT + 1)
        self.answer(link, ask, "words")   # past its deadline: no ask held
        self.assertEqual((self.bridge, self.outcome(r)), ([], None))
        [again] = self.ask(link)
        self.answer(link, again, "words")
        self.assertEqual((len(self.bridge), self.outcome(r)), (1, "sent"))

    def test_an_answer_for_a_reply_no_longer_owed_delivers_nothing(self):
        sid, _ = self.live()
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        code, out = self.cli("retire", self.member(sid).alias)
        self.assertEqual(code, 0, out)
        self.passed()
        self.assertEqual(self.outcome(r), "ended")
        self.answer(link, ask, "words")
        self.assertEqual((self.bridge, self.inbox(sid)), ([], []))

    def test_a_failed_reply_settled_does_not_delay_the_next_reply_to_its_session(self):
        sid, _ = self.live()
        self.no_bridge.add(sid)
        first, second = self.reply(sid, "first"), self.reply(sid, "second")
        link = self.link()
        [ask] = self.ask(link)
        with mock.patch.object(sminos, "DELIVERY_ATTEMPTS", 1), mock.patch.object(sminos, "DELIVERY_WINDOW_S", 0):
            self.answer(link, ask, "words")
        self.assertEqual(self.outcome(first), "failed")
        [next_ask] = self.ask(link)
        self.assertEqual(next_ask["reply"]["key"], second["key"])
        self.assertEqual(self.ask(link), [], "one ask out for the session")

    def test_the_second_reply_is_asked_once_the_first_is_settled(self):
        sid, _ = self.live()
        a, b = self.reply(sid, "first"), self.reply(sid, "second")
        link = self.link()
        [ask] = self.ask(link)
        self.assertEqual(ask["reply"]["key"], a["key"])
        self.answer(link, ask, "words")
        [ask] = self.ask(link)
        self.assertEqual(ask["reply"]["key"], b["key"])

    def test_a_link_whose_welcome_lists_no_press_asks_nothing_and_says_so_once(self):
        sid, _ = self.live()
        r = self.reply(sid)
        audience.keep_capabilities(["access", "reach", "press"])   # an earlier link's, kept on disk
        link = self.link(caps=("access", "reach"))
        for _ in range(3):
            self.assertEqual(self.ask(link), [])
        self.assertEqual(self.daemon_log().count("does not list `press`"), 1)
        self.assertNotIn("settled", self.stored(r))


# ------------------------------------------------------------ the daemon's reply pass (G14, M1's leftovers)


class Settling(Asks):
    def test_a_reply_recorded_longer_ago_than_kept_settles_expired_and_its_file_goes_once_its_key_has(self):
        sid, _ = self.live()
        r = self.reply(sid)
        later = time.time() + doors.KEPT + 60
        with mock.patch.object(doors, "clock", return_value=later):
            with doors.Door("words").held() as door:   # its key there still (as if begun again since): pruned not
                door.keep(r["key"], {"verdict": "applied"}, "d" * 64)
            self.passed()
            self.assertEqual(self.outcome(r), "expired")
            self.assertTrue(os.path.exists(words.path_of(r["key"])), "kept while the ledger holds its key")
            with doors.Door("words").held() as door:
                del door.state["keys"][r["key"]]
                door._write()
            self.passed()
        self.assertFalse(os.path.exists(words.path_of(r["key"])), "gone once its key has left the ledger")
        self.assertEqual(self.bridge, [])

    def test_a_retired_session_and_a_thread_gone_on_settle_ended_by_the_pass(self):
        sid, _ = self.live()
        r = self.reply(sid)
        code, out = self.cli("retire", self.member(sid).alias)
        self.assertEqual(code, 0, out)
        self.passed()
        self.assertEqual(self.outcome(r), "ended")
        tid, sid2 = self.human_thread()
        r2 = self.reply(sid2)
        self.edit(tid, current="0" * 8 + sid2[8:], sessions=[sid2, "0" * 8 + sid2[8:]])
        self.passed()
        self.assertEqual(self.outcome(r2), "ended")
        self.assertEqual((self.bridge, self.resumes(sid2)), ([], []))

    def test_a_reply_whose_project_is_registered_no_more_settles_ended(self):
        sid, _ = self.live()
        r = self.reply(sid)
        shutil.rmtree(os.path.dirname(sminos.project_path(self.p, "project.json")))
        sminos.forget_caches()
        self.passed()
        self.assertEqual(self.outcome(r), "ended")
        self.assertIn("registered here no more", self.daemon_log())

    def test_an_inert_receipt_of_a_settled_reply_is_removed(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.admit(r, proc.pid)
        with mock.patch.object(hd, "settled"):   # a death between the settlement and the receipt's removal
            self.passed()
        self.assertEqual(self.outcome(r), "sent")
        self.assertIsNotNone(self.receipt(r))
        self.passed()
        self.assertIsNone(self.receipt(r))

    def test_a_store_that_has_not_changed_costs_one_stat_for_the_tick(self):
        sid = self.released()
        self.reply(sid)
        daemon.reply_pass(nudge=1)
        time.sleep(words.RACY + 0.1)
        daemon.reply_pass(nudge=1)   # the listing taken now is trusted from here on
        view = sminos.view_of(self.p)
        looks, real = [], words.seen

        def seen():
            looks.append(1)
            return real()
        with mock.patch.object(words, "seen", side_effect=seen), \
                mock.patch.object(words, "listing", side_effect=AssertionError("listed")), \
                mock.patch.object(words, "_snapshot", side_effect=AssertionError("derived again")), \
                mock.patch.object(daemon, "nudged_at", side_effect=AssertionError("a nudge looked at")), \
                mock.patch.object(sminos, "deliver_reply", side_effect=AssertionError("passed")):
            for _ in range(3):
                daemon.reply_pass(nudge=1)
                release.project_pass(self.p, view)   # the released session's listing: the pass's snapshot
        self.assertEqual(len(looks), 3, "one look at the store a tick, the release's listing none")
        self.assertEqual(len(release._state()["held"][self.p.id]), 1, "and the reply listed from it")

    def test_a_new_reply_is_seen_at_the_next_pass(self):
        sid, _ = self.live()
        before = words.seen()
        r = self.reply(sid)
        after = words.seen()
        self.assertEqual(([x["key"] for x in before.replies], [x["key"] for x in after.replies]), ([], [r["key"]]))
        self.assertNotEqual(before.generation, after.generation)
        self.assertEqual(after.firsts[(self.p.id, sid)]["key"], r["key"])


# ------------------------------------------------------------ the task review's seven (M2)


class Review(Asks):
    def test_a_retained_rows_pointer_is_owed_through_the_pass_and_goes_under_a_word(self):
        sid, first = self.maws()
        self.gate(first, sid)
        r = self.reply(sid, "handed to the first")
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        rid = self.receipt(r)["id"]
        self.end(first)
        second = self.reopen(sid, "B")
        self.assertEqual(hd.activate(second.pid, "launch-2", sid, retained=[rid])["mode"], "gate")
        self.passed()
        self.assertNotIn("settled", self.stored(r), "a pointer due is owed, not settled for want of a word")
        self.assertIsNotNone(self.receipt(r))
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        texts = self.inbox(sid)
        self.assertEqual(len(texts), 2)
        self.assertIn("It is above in this conversation", texts[1], "the pointer, not the text again")
        self.admit(r, second.pid)
        self.passed()
        self.assertEqual(self.outcome(r), "sent")

    def test_an_answer_dispatched_past_its_deadline_before_the_expiry_delivers_nothing(self):
        sid, _ = self.live()
        r = self.reply(sid)
        link = self.link()
        with mock.patch.object(uplink, "PRESS_WAIT", 0.0):
            [ask] = self.ask(link)
        time.sleep(0.01)
        self.answer(link, ask, "words")   # no expire_asks has run: the ask is still held as it lands
        self.assertEqual((self.bridge, self.outcome(r)), ([], None))
        [again] = self.ask(link)
        self.assertNotEqual(again["id"], ask["id"], "asked again, under a new id")
        self.answer(link, again, "words")
        self.assertEqual((len(self.bridge), self.outcome(r)), (1, "sent"))

    def test_refuse_of_a_due_pointer_settles_refused_words_and_asks_nothing_more(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "handed over, then released present")
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        got = hd.release([{"id": self.receipt(r)["id"], "attempt": 1, "present": True}], proc.pid, "launch-1", sid)
        self.assertTrue(got["ok"], got)
        [ask] = self.ask(link)
        self.answer(link, ask, "refuse")
        self.assertEqual(self.outcome(r), "refused-words")
        self.assertIsNone(self.receipt(r), "its receipt removed")
        self.assertEqual(self.ask(link), [], "nothing asked again")
        self.assertEqual(len(self.inbox(sid)), 1, "no pointer pushed")

    def test_a_member_frame_an_unreadable_record_withholds_asks_nothing(self):
        sid, _ = self.maws()
        r = self.reply(sid)
        path = records.record_path(sid)
        with open(path) as f:
            good = f.read()
        with open(path, "w") as f:
            f.write("{")
        link = self.link()
        for _ in range(2):
            self.assertEqual(self.ask(link), [], "no current member frame of it on the lane: nothing asked")
        with open(path, "w") as f:
            f.write(good)
        [ask] = self.ask(link)
        self.assertEqual(ask["reply"]["key"], r["key"])

    def test_a_reply_past_kept_is_not_asked_about(self):
        sid, _ = self.live()
        self.reply(sid)
        link = self.link()
        with mock.patch.object(doors, "clock", return_value=time.time() + doors.KEPT + 60):
            self.assertEqual(self.ask(link), [], "expired: the daemon's pass settles it, unasked")

    def test_an_unregistered_projects_settlement_waits_for_a_delivery_under_way(self):
        sid, _ = self.live()
        r = self.reply(sid)
        real, strict, worker = sminos.known_project, sminos.known_project_strictly, {}
        main = threading.current_thread()

        def absent_here(pid):   # the pass saw no registration; the delivery, on its own thread, sees it now
            return None if threading.current_thread() is main else real(pid)

        def registered_meanwhile(pid):
            if threading.current_thread() is not main:
                return strict(pid)
            # The absence was seen; a delivery that found the project starts now, and gets as far as it can.
            t = threading.Thread(target=lambda: worker.update(got=self.deliver(r, "words")))
            t.start()
            worker["t"] = t
            time.sleep(0.5)
            return None
        with mock.patch.object(sminos, "known_project", side_effect=absent_here), \
                mock.patch.object(sminos, "known_project_strictly", side_effect=registered_meanwhile):
            got = sminos.deliver_reply(r["key"], None)
            worker["t"].join(30)
        self.assertIn((len(self.bridge), self.outcome(r)), [(0, "ended"), (1, "sent")],
                      "a hand-over's settlement is never written over: %r, %r" % (got, worker.get("got")))

    def test_a_settlement_is_once(self):
        sid, _ = self.live()
        r = self.reply(sid)
        with words.delivery_lock(self.p, sid):
            words.settle(r["key"], "sent")
            with self.assertRaises(words.Settled):
                words.settle(r["key"], "ended")
        self.assertEqual(self.outcome(r), "sent")

    def test_a_store_that_does_not_read_stops_no_projects_delivery(self):
        sid, _ = self.live()
        self.reply(sid)
        d = words.replies_dir()
        shutil.rmtree(d)
        with open(d, "w") as f:
            f.write("not a directory")
        words._SEEN.clear()
        with self.assertRaises(words.Unreadable):
            words.seen()
        ticked = []
        with mock.patch.object(daemon, "tick", side_effect=lambda p, *a, **k: ticked.append(p.id) or {
                "integrated": False, "reconciled": 0, "published": 0, "delivered": 0, "pushed": False,
                "archived": False, "to": [], "error": ""}):
            daemon.tick_all(quiet=True)
            with mock.patch.object(daemon, "reply_pass", side_effect=RuntimeError("broken")):
                daemon.tick_all(quiet=True)
        self.assertEqual(ticked.count(self.p.id), 2, "the projects' turns ran both times")
        self.assertIn("the store cannot be read", self.daemon_log())
        self.assertIn("the pass failed", self.daemon_log())

    def test_a_failed_receipt_cleanup_is_tried_again_on_an_unchanged_store(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.admit(r, proc.pid)
        with mock.patch.object(hd, "settled"):   # a death between the settlement and the receipt's removal
            self.passed()
        self.assertEqual(self.outcome(r), "sent")
        daemon._REPLIES.clear()
        with mock.patch.object(hd, "settled", side_effect=OSError("disk")):
            daemon.reply_pass()
        self.assertIsNotNone(self.receipt(r))
        daemon.reply_pass()   # the store unchanged, the pass not due otherwise: the cleanup alone is tried again
        self.assertIsNone(self.receipt(r))


class ReReview(Asks):
    """The task review's second round (M2)."""

    def test_an_answer_for_a_key_published_again_delivers_nothing(self):
        sid, _ = self.live()
        r = self.reply(sid, "the first text")
        link = self.link()
        for verdict in ("refuse", "words"):
            with self.subTest(verdict=verdict):
                [ask] = self.ask(link)
                # While its ask is out, the reply expires, its file and its key are forgotten, and a reply is
                # published again under the same key: another event, another text.
                asked = words.read(ask["reply"]["key"])["event"]["seq"]
                os.unlink(words.path_of(ask["reply"]["key"]))
                again = self.reply(sid, "another text", key=ask["reply"]["key"])
                self.assertGreater(again["event"]["seq"], asked, "another event under the same key")
                self.answer(link, ask, verdict)
                got = self.stored(again)
                self.assertNotIn("settled", got, "the word was for the event asked about, not this one")
                self.assertEqual((self.bridge, self.inbox(sid)), ([], []))
        self.assertEqual(r["key"], again["key"])

    def test_a_store_that_fails_to_read_keeps_a_release_mark(self):
        sid = self.released()
        daemon.reply_pass(nudge=1)   # a snapshot taken while nothing is owed
        r = self.reply(sid)
        proc = self.reopen(sid, "B")
        self.gate(proc, sid)
        with open(words.path_of(r["key"]), "w") as f:
            f.write("{")
        daemon.reply_pass(nudge=1)   # this tick's read fails
        daemon.tick(self.p)
        self.assertIsNotNone(release.holding(sid), "a store that does not read proves nothing owed: the mark stays")

    def test_an_old_settled_file_goes_on_the_periodic_pass_of_an_unchanged_store(self):
        sid, _ = self.live()
        r = self.reply(sid)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.assertEqual(self.outcome(r), "sent")
        daemon._REPLIES.clear()
        daemon.reply_pass(nudge=1)   # the generation is passed and cleaned while the file is young
        time.sleep(words.RACY + 0.1)
        daemon.reply_pass(nudge=1)
        with mock.patch.object(doors, "clock", return_value=time.time() + doors.KEPT + 60):
            daemon._REPLIES[sminos.root()]["next"] = 0.0   # REPLY_PASS_EVERY gone by: only time has moved
            daemon.reply_pass(nudge=1)
        self.assertFalse(os.path.exists(words.path_of(r["key"])), "removed with no change to the store")

    def test_the_hold_is_read_last_before_the_ask_goes(self):
        sid, _ = self.live()
        self.reply(sid)
        link = self.link()
        real_end, real_hold, said = sminos.reply_end, sminos.hold_now, {}

        def end(r):
            said["looked"] = True   # the session is released while the ends are read
            return real_end(r)

        def hold(session):
            return "lane" if said.get("looked") else real_hold(session)
        with mock.patch.object(sminos, "reply_end", side_effect=end), \
                mock.patch.object(sminos, "hold_now", side_effect=hold):
            self.assertEqual(self.ask(link), [], "held by the time the frame would go: nothing asked")


# ------------------------------------------------------------ the listing of a released session (§5)


class Listing(Asks):
    def test_a_released_sessions_reply_is_listed_valid_and_leaves_when_settled(self):
        sid = self.released()
        r = self.reply(sid)
        e = r["event"]
        want = {"session": sid, "project": self.p.id, "key": "%s:%d" % (e["writer"], e["seq"]), "kind": "say",
                "owed": r["at"]}
        code, out = self.cli("owed", "--lane", "--json")
        self.assertEqual(code, 0, out)
        doc = json.loads(out)
        self.assertEqual(doc["held"], [want])
        self.assertNotIn(e["text"], out, "never the text")
        daemon.tick(self.p)
        with open(release.held_path()) as f:
            self.assertEqual(json.load(f), doc, "the daemon's file says the same")
        with open(os.path.join(TYPES, "schema", "held.schema.json")) as f:
            self.assertEqual(sheet_schema.errors(json.load(f), doc), [], "the published shape")
        with mock.patch.object(doors, "clock", return_value=time.time() + doors.KEPT + 60):
            self.passed()
        self.assertEqual(self.outcome(r), "expired")
        code, out = self.cli("owed", "--lane", "--json")
        self.assertEqual(json.loads(out)["held"], [])
        daemon.tick(self.p)
        with open(release.held_path()) as f:
            self.assertEqual(json.load(f)["held"], [])

    def test_the_release_mark_stays_while_a_reply_is_owed(self):
        sid = self.released()
        r = self.reply(sid)
        proc = self.reopen(sid, "B")
        self.gate(proc, sid)
        daemon.tick(self.p)
        self.assertIsNotNone(release.mark_of(sid) or release.holding(sid), "kept: a reply is owed to it")
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.admit(r, proc.pid)
        self.passed()
        self.assertEqual(self.outcome(r), "sent")
        daemon.tick(self.p)
        self.assertIsNone(release.holding(sid), "taken off once nothing is owed")

    def test_a_snapshot_taken_before_a_reply_was_published_never_takes_the_mark_off(self):
        sid = self.released()
        words.seen()   # the reply pass's look, which the tick's listing reads (sminos_words.last): nothing owed
        r = self.reply(sid)   # the door publishes after it
        proc = self.reopen(sid, "B")
        self.gate(proc, sid)
        daemon.tick(self.p)
        self.assertIsNotNone(release.holding(sid), "a reply is owed: decided on a fresh read, not the snapshot")
        self.end(proc)
        self.reconcile()
        self.passed()
        self.assertNotIn("settled", self.stored(r), "still owed to the released session, never `ended`")
        code, out = self.cli("owed", "--lane", "--json")
        self.assertEqual([x["owed"] for x in json.loads(out)["held"]], [r["at"]], "and listed for MAWS")


# ------------------------------------------------------------ no older copy, no machine without a word (A6)


def extracted(rev, dest):
    """The launcher of revision `rev`'s sminos, extracted under `dest` (test_channels_say.extracted's way)."""
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    if subprocess.run(["git", "-C", top, "cat-file", "-e", rev + "^{commit}"], capture_output=True).returncode:
        subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", rev], check=True)
    archive = subprocess.run(["git", "-C", top, "archive", rev, "sminos"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
    return os.path.join(dest, "sminos", "skills", "sminos", "scripts", "sminos")


class NoOlderCopy(Asks):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.tmp = tempfile.mkdtemp(prefix="smo.", dir="/tmp")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.before = extracted(BEFORE, cls.tmp)

    def setUp(self):
        super().setUp()
        data = tempfile.mkdtemp(prefix="smm.", dir="/tmp")   # short: the endpoint's socket path is bounded
        self.addCleanup(shutil.rmtree, data, True)
        p = mock.patch.dict(os.environ, {"MAWS_USER_DATA": data})
        p.start()
        self.addCleanup(p.stop)
        self.epdir = os.path.join(data, "mawsd", "endpoint")

    def endpoint(self, **fields):
        ep = endpoint_standin.Endpoint(self.epdir, **fields)
        ep.start()
        self.addCleanup(ep.stop)
        return ep

    def older(self, *argv, wait=None):
        """The copy before the store, as a subprocess on this machine's state: to its end, or (`wait`) until
        wait() holds, then stopped."""
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        proc = subprocess.Popen([self.before, *argv], env=env, cwd=self.root,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if wait is None:
            out, _ = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, out)
            return out
        try:
            self.assertTrue(wait_for(wait, timeout=60), "the older copy's uplink did its passes")
        finally:
            proc.terminate()
            proc.communicate(timeout=30)

    def test_the_copy_before_this_version_delivers_no_reply_cut_over_or_not(self):
        sid, _ = self.live()
        r = self.reply(sid, "for this version alone")
        ep = self.endpoint(verdict="words", capabilities=["access", "reach"])
        self.older("daemon", "tick")
        conns = ep.state()["conns"]
        self.older("daemon", "uplink",
                   wait=lambda: ep.state()["conns"] > conns and sid in ep.members and ep.restated_conns)
        time.sleep(1.0)
        self.assertEqual(ep.frames("press?"), [], "nothing asked about a reply")
        os.unlink(rl10.identity_path())   # the cutover undone, as sminos_rl10 undoes one
        sminos.forget_caches()
        self.older("daemon", "tick")
        self.assertEqual((self.inbox(sid), self.bridge), ([], []), "the receiver counts none")
        got = self.stored(r)
        self.assertEqual(("settled" in got, "handing" in got, got["attempts"]), (False, False, 0), "still owed")
        code, out = self.cli("daemon", "tick")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.inbox(sid), self.bridge), ([], []), "and this version's pass hands nothing over")
        # Undone, the checkout is no longer the machine's project: the session moved out of the project the reply
        # was recorded for, which ends it undelivered (G14).
        self.assertEqual(self.outcome(r), "ended")

    def test_a_link_whose_own_welcome_lists_no_press_sends_none_whatever_is_kept(self):
        sid, _ = self.live()
        r = self.reply(sid)
        ep = self.endpoint(capabilities=["access", "reach", "press"])
        halt, box = threading.Event(), {}
        thread = threading.Thread(target=lambda: box.update(kept=uplink.run_rl10(halt.is_set, halt)), daemon=True)
        thread.start()

        def stop():
            halt.set()
            for wake in list(uplink.WAKES):   # as what sets it in the product does: a quiet loop sleeps on
                wake()
            thread.join(30)
            if box.get("kept") is not None:
                box["kept"].close()
        self.addCleanup(stop)
        ep.wait(lambda f: f["t"] == "press?" and f["reply"]["key"] == r["key"])
        self.assertTrue(audience.kept_capability("press"), "kept on disk from the first welcome")
        ep.set(capabilities=["access", "reach"])
        with mock.patch.object(audience, "keep_capabilities", side_effect=OSError("disk full")):
            n = ep.state()["conns"]
            ep.drop()
            ep.wait_until(lambda: ep.state()["conns"] > n and ep.state()["connected"])
            now = ep.state()["current"]
            ep.wait_until(lambda: any(f.get("session") == sid for f in ep.frames("member", conn=now)))
            time.sleep(1.5)
        self.assertTrue(audience.kept_capability("press"), "the kept welcome still lists it")
        self.assertEqual(ep.frames("press?", conn=ep.state()["current"]), [], "no press? on the new link")
        self.assertEqual((self.inbox(sid), self.bridge), ([], []))


if __name__ == "__main__":
    unittest.main()
