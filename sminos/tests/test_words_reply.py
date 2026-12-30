#!/usr/bin/env python3
"""A reply kept in the words door's store and delivered on the endpoint's word (the hosted store's H6, gate
G-words, M1: docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, the milestone's "Proves"):

- the three words, called directly: `words` through the bridge alone (never the supervisor, never the inbox),
  `peer` as an inbox frame, `refuse` nothing, settled `refused-words`, and no wake for a stopped thread; a receipt
  prepared under one word and asked again under `refuse` (A4);
- never twice: a reply held `lane` delivered once when MAWS runs the session (receipts) and once by a terminal's
  resume; a delivery cut after the bridge took the text, after the inbox took a peer's frame, and under a receipt
  after the inbox write and before the push was noted (A5);
- the closing note: the pressed time, capped at the door's; one paragraph after a wake's line; MAWS's reading of
  an inbox frame (A7);
- G13 to G15 one case each: a mark found with and without a receipt, a rename between a receipt's admission and
  the next delivery, an inbox gone, no bridge and a bridge that declines, the attempts given up, G14's ends, the
  order of a session's replies, a hold found at the delivery, the text and the proof erased once settled.

Hermetic: test_wake.Engine's machine (HOME, SMINOS_HOME and the engine's state temporary, the test engine first on
PATH), the bridge's `deliver` and the supervisor's `reply` stood in for in this process, inboxes served by
inbox_standin.py.
Run: python3 -B sminos/tests/test_words_reply.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import re
import subprocess
import sys
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import Killed, ms_ago  # noqa: E402
from test_wake_delivery import Deliveries  # noqa: E402
from test_wake_seat import INBOX, records, sminos, threads, wake, wait_for  # noqa: E402
import sminos_control as control  # noqa: E402
import sminos_doors as doors  # noqa: E402
import sminos_holder_deliveries as hd  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_words as words  # noqa: E402

PRESSED = "2026-01-02T09:05:41.123Z"
NOTE = ("[sminos] A note from sminos on this machine, not from the sender above: the message above was written on "
        "2026-01-02 at 09:05 UTC, and reached this session when it could be delivered.")
WRITTEN = " The message above was written on 2026-01-02 at 09:05 UTC, and reached this session when it could be " \
          "delivered."
HEAD_RE = re.compile(r"\[sminos chat (\S+) (\S+/press:\d+) from (\S+) → @you(?: \| unread \d+)?\]")

# MAWS's reading of a delivered frame, ported from src/shared/engine/peer-envelope.ts at MAWS c8ec32b44
# (SMINOS_REPLY_LINE, SMINOS_NOTE, SMINOS_CHAT_HEAD and sminosParts); JavaScript's `$` without the m flag is `\Z`.
SMINOS_REPLY_LINE = re.compile(
    r'(?:^|\n)(?:\[To reply, run in Bash: /[^\n"]*/sminos say "@[^\s"/]+/[^\s"/]+ <your reply>"\]'
    r'|\[To reply, use MessageAgent with to: "@[^\s"/]+/[^\s"/]+"\])\Z')
SMINOS_NOTE = re.compile(r"\n\n\[sminos\] ([^\n]*)\Z")
SMINOS_CHAT_HEAD = re.compile(r"^\[sminos chat .+? \S+:\d+ from ")
ENVELOPE = re.compile(r"\A<cross-session-message(?: [a-z_-]+=\"[^\"]*\")*>\n(.*)\n</cross-session-message>\Z", re.S)


def sminos_parts(body):
    """sminosParts: (frame, words, note) of a frame's body as MAWS draws it."""
    first = body.split("\n", 1)[0]
    frame = first if "\n" in body and SMINOS_CHAT_HEAD.match(first) else None
    text = body if frame is None else body[len(frame) + 1:]
    text = SMINOS_REPLY_LINE.sub("", text, count=1)
    note = SMINOS_NOTE.search(text) if frame is not None else None
    if note is None or note.start() == 0:
        return frame, text, None
    return frame, text[:note.start()], note.group(1)


def unwrapped(content):
    m = ENVELOPE.match(content)
    assert m, content
    return m.group(1)


# Whose words MAWS draws a delivered row as, ported at MAWS c8ec32b44 from src/shared/engine/arrival.ts (peerMessage,
# for an inbox row; framedDelivery, for the bridge's) and src/shared/engine/peer-envelope.ts (parsePeerMessage's
# `from-name` and withoutReceipt; sminosFrameSender's chat frame: chatFrameSender, chatTargetAt; SMINOS_RECEIPT_LINE,
# SMINOS_UNREAD, AGAIN, SMINOS_STATE): a frame whose sender is `human` is the person's own (`own`), any other sender a
# peer's. A quoted alias (one opening with `"`) is not ported: no frame here writes one.
SMINOS_RECEIPT_LINE = re.compile(r"\[sminos receipt [0-9a-f]{24}\.[0-9a-f]{16} attempt [1-9][0-9]{0,8}(?: wake)?\]\Z")
SMINOS_UNREAD = re.compile(r" \| unread [1-9][0-9]*\Z")
SMINOS_ORG_TARGET = re.compile(r"@org(?: \((?:busy|idle|waiting|stopped|gone|vacant|retired)"
                               r"(?:,(?:busy|idle|waiting|stopped|gone|vacant|retired))*\))?\Z")
FROM_NAME = re.compile(r'\A<cross-session-message(?: [a-z_-]+="[^"]*")*? from-name="([^"]*)"')


def chat_target_at(rest, at, last_bracket):
    length = len(rest) - at
    if length == 4 and (rest.startswith("@you", at) or rest.startswith("@all", at)):
        return True
    if length == 4 + len(", again") and rest.startswith("@you, again", at):
        return True
    if rest.startswith("@all in ", at) or rest.startswith("@all on ", at):
        return length > 8 and last_bracket < at
    return rest.startswith("@org", at) and SMINOS_ORG_TARGET.match(rest, at) is not None


def chat_frame_sender(line):
    """chatFrameSender: who a chat frame line names as its sender; None for no whole frame, or one read two ways."""
    head = SMINOS_CHAT_HEAD.match(line)
    if head is None or not line.endswith("]") or "\n" in line:
        return None
    rest = SMINOS_UNREAD.sub("", line[head.end():-1], count=1)
    last_bracket = rest.rfind("]")
    sender, at = None, rest.find(" → ", 1)
    while at >= 0:
        if chat_target_at(rest, at + 3, last_bracket):
            if sender is not None:
                return None
            sender = rest[:at]
        at = rest.find(" → ", at + 1)
    return sender


def maws_reads(text, inbox):
    """(class, name) MAWS gives a delivered row: an inbox row's content (the engine's envelope, a receipt's marker
    read past) or the bridge's text; class `own` or `peer`, the name a peer's (the envelope's `from-name` on the
    inbox, the frame's sender on the bridge); (None, None) where no frame opens it."""
    name = None
    if inbox:
        name = (FROM_NAME.match(text) or [None, None])[1]
        text = unwrapped(text)
        first, _, after = text.partition("\n")
        if SMINOS_RECEIPT_LINE.match(first) and chat_frame_sender(after.split("\n", 1)[0]) is not None:
            text = after
    first = text.split("\n", 1)[0]
    sender = chat_frame_sender(first) if "\n" in text else None
    if sender is None:
        return None, None
    return ("own", None) if sender == "human" else ("peer", name if inbox else sender)


class Rig(Deliveries):
    """The machine of test_wake_delivery, with the bridge's `deliver` (self.bridge; a session in self.declines is
    refused, one in self.no_bridge has none) and the supervisor's `reply` (self.supervisor, which no case may
    reach) stood in for."""

    def setUp(self):
        super().setUp()
        self.bridge, self.supervisor, self.declines, self.no_bridge = [], [], set(), set()
        self.inboxes = {}

        def deliver(session, project, event, text, thread=None, **_):
            if session in self.no_bridge:
                return None
            if session in self.declines:
                return False
            self.bridge.append((session, event["writer"], event["seq"], text))
            return True

        def reply(short, text, session=""):
            self.supervisor.append((short, text))
            return True
        for name, fake in (("deliver", deliver), ("supervisor_reply", reply)):
            p = mock.patch.object(control, name, side_effect=fake)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(hd, "ACTIVATION_GRACE_S", 0.0)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(lambda: self.assertEqual(self.supervisor, [], "the supervisor took nothing"))

    # -- sessions

    def live(self, sid=None, name="run-a", kind="interactive", inbox=True):
        """A process holding the session, its inbox served; (sid, proc), the project reconciled."""
        sid, proc = self.session(sid=sid, kind=kind, name=name)
        fields = {"nameSource": "user"}
        if kind == "bg":
            fields["jobId"] = "0a1b2c3d"
        if inbox:
            sock = os.path.join(self.home, "r-%s-%d.sock" % (sid[:6], proc.pid))
            received = self.inboxes.setdefault(sid, os.path.join(self.home, "r-%s.received" % sid[:6]))
            open(received, "a").close()
            server = subprocess.Popen([sys.executable, "-B", INBOX, sock, received])
            self.addCleanup(lambda: (server.kill(), server.wait()))
            wait_for(lambda: sminos.socket_ok(sock))
            fields["messagingSocketPath"] = sock
        self.peer_set(proc, **fields)
        self.reconcile()
        return sid, proc

    def inbox(self, sid):
        try:
            with open(self.inboxes[sid]) as f:
                return [json.loads(line)["message"]["content"] for line in f if line.strip()]
        except (KeyError, OSError):
            return []

    def maws(self, sid=None, name="bee"):
        """A session MAWS runs (lane B, no thread)."""
        sid, proc = self.live(sid=sid, name=name)
        records.establish(sid, records.default_provenance())
        records.set_controller(sid, "B")
        self.transcript(sid)
        self.reconcile()
        return sid, proc

    def released(self, name="bee"):
        """A session MAWS released to save memory, its process stopped."""
        sid, proc = self.maws(name=name)
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        return sid

    def reopen(self, sid, lane, name="bee"):
        """The released session run again: by MAWS (lane B) or a person's resume in a terminal (lane A)."""
        sid, proc = self.live(sid=sid, name=name)
        self.peer_set(proc, startedAt=ms_ago(0))
        if lane == "A":
            records.set_controller(sid, "A")
        self.hook(sid)
        self.reconcile()
        return proc

    # -- replies

    def reply(self, sid, text="go on, and push it", pressed=PRESSED, proof="AAAA-_.+/=", key=None):
        m = self.member(sid)
        self.assertIsNotNone(m, "a member")
        t = threads.current_record(sid, fresh=True)
        with doors.Door("words").held():
            return words.publish(self.p, sid, key or str(uuidlib.uuid4()), text, {"at": pressed, "proof": proof},
                                 m.alias, t["thread"] if t else None)

    def deliver(self, r, word):
        sminos.forget_caches()
        return sminos.deliver_reply(r["key"], word)

    def stored(self, r):
        return words.read(r["key"])

    def outcome(self, r):
        return (self.stored(r).get("settled") or {}).get("outcome")

    def bridged(self, sid=None):
        return [text for s, _, _, text in self.bridge if sid is None or s == sid]

    def no_record_entry(self, sid):
        self.assertEqual([w for w in sminos.delivered_load(self.p, sid) if w.endswith("/press")], [],
                         "the session's delivery record gains nothing for a reply")

    def receipt(self, r):
        e = self.stored(r)["event"]
        path = hd._receipt_path(hd.key_hash(self.p.id, r["session"], e["writer"], e["seq"]), create=False)
        try:
            with open(path) as f:
                return json.load(f)
        except FileNotFoundError:
            return None

    def admit(self, r, pid):
        got = hd.admit([self.receipt(r)["id"]], pid, r["session"])
        self.assertTrue(got["ok"], got)

    def gate(self, proc, sid):
        self.assertEqual(hd.activate(proc.pid, "launch-1", sid)["mode"], "gate")

    def head(self, r, text, sender="human"):
        e = r["event"]
        return "[sminos chat %s %s:%d from %s → @you]\n%s" % (self.p.name, e["writer"], e["seq"], sender, text)


# ------------------------------------------------------------ the three words (A4)


class Words(Rig):
    def test_words_goes_through_the_bridge_once_closed_by_the_note_and_the_reply_is_erased(self):
        sid, _ = self.live()
        r = self.reply(sid, "go on, and push it")
        self.assertEqual(r["taken"]["delivery"], "running")
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(self.bridged(), [self.head(r, "go on, and push it") + "\n\n" + NOTE])
        self.assertEqual(self.inbox(sid), [], "nothing through the inbox")
        got = self.stored(r)
        self.assertEqual(got["settled"]["outcome"], "sent")
        self.assertNotIn("text", got["event"], "the text erased once settled")
        self.assertNotIn("proof", got["press"], "and the proof")
        self.assertNotIn("handing", got)
        self.assertIsNone(self.deliver(r, "words"), "a settled reply is no delivery")
        self.assertEqual(len(self.bridge), 1, "once")
        self.no_record_entry(sid)

    def test_peer_is_one_inbox_frame(self):
        sid, _ = self.live()
        r = self.reply(sid, "as a peer")
        self.assertEqual(self.deliver(r, "peer"), "sent")
        [frame] = self.inbox(sid)
        self.assertEqual(unwrapped(frame), self.head(r, "as a peer", sminos.REPLY_PEER_SENDER) + "\n\n" + NOTE)
        self.assertEqual(self.bridge, [])
        self.assertEqual(self.outcome(r), "sent")

    def test_refuse_hands_nothing_over_and_settles_refused_words(self):
        sid, _ = self.live()
        r = self.reply(sid, "refused")
        self.assertEqual(self.deliver(r, "refuse"), "refused-words")
        self.assertEqual((self.bridge, self.inbox(sid)), ([], []))
        self.assertEqual(self.outcome(r), "refused-words")
        self.assertIn("refused reply %s" % r["key"], self.daemon_log())

    def test_a_stopped_thread_is_woken_for_words_and_not_for_refuse(self):
        tid, sid = self.human_thread()
        r = self.reply(sid, "wake for this")
        self.assertEqual(r["taken"]["delivery"], "waking")
        self.assertEqual(self.deliver(r, "refuse"), "refused-words")
        self.assertEqual(self.resumes(sid), [], "no wake launched for a refusal")
        r2 = self.reply(sid, "wake for this")
        self.assertEqual(self.deliver(r2, "words"), "woken")
        self.assertEqual(len(self.resumes(sid)), 1, "woken once")
        [text] = self.bridged()
        pushed, _, said = text.rpartition("\n\n")
        self.assertEqual(pushed, self.head(r2, "wake for this"))
        self.assertTrue(said.startswith(wake.LINE_HEAD), "the wake's line")
        self.assertTrue(said.endswith(WRITTEN), "then, in the same paragraph, when it was written")
        self.assertEqual(said.count("[sminos] "), 1, "one paragraph, one of sminos's")
        self.assertEqual(self.frames(sid), [], "words never fall back to the inbox")

    def test_a_receipt_prepared_under_words_and_asked_again_under_refuse_hands_nothing_over(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "cut before its push")
        with mock.patch.object(control, "push_live", side_effect=Killed()):
            with self.assertRaises(Killed):
                self.deliver(r, "words")
        self.assertIsNotNone(self.receipt(r), "a receipt prepared")
        self.assertNotIn("handing", self.stored(r), "nothing marked: nothing went")
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        self.reopen(sid, "A", name="bee")
        self.assertEqual(self.deliver(r, "refuse"), "refused-words")
        self.assertEqual((self.inbox(sid), self.bridge, self.launches()), ([], [], 0))
        self.assertIsNone(self.receipt(r), "the receipt dropped")

    def test_a_receipts_retry_goes_under_the_word_given_now(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "under the new word")
        with mock.patch.object(sminos.holder_module(), "opening", side_effect=Killed()):   # before anything was written
            with self.assertRaises(Killed):
                self.deliver(r, "words")
        self.assertIs(self.receipt(r)["words"], True)
        self.assertEqual(self.deliver(r, "peer"), sminos.HOLDER_AWAITING)
        self.assertIs(self.receipt(r)["words"], False, "the word given with the call, not the kept one")
        self.assertEqual(len(self.inbox(sid)), 1)


class Whose(Rig):
    """Whose words MAWS draws a reply as (maws_reads, its rule ported): the owner's under `words` alone; under
    `peer` a peer's, on every route, its frozen event and its receipt's identity unchanged (G1)."""

    def test_peer_reads_as_a_peers_on_the_inbox_under_a_receipt_and_in_its_pointer(self):
        sid, _ = self.live(name="plain")
        r = self.reply(sid, "as a peer")
        self.assertEqual(self.deliver(r, "peer"), "sent")
        [content] = self.inbox(sid)
        self.assertEqual(maws_reads(content, inbox=True), ("peer", sminos.REPLY_PEER_SENDER))

        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "as a peer, under a receipt")
        self.assertEqual(self.deliver(r, "peer"), sminos.HOLDER_AWAITING)
        [content] = self.inbox(sid)
        self.assertTrue(unwrapped(content).startswith("[sminos receipt "), "under its receipt's marker")
        self.assertEqual(maws_reads(content, inbox=True), ("peer", sminos.REPLY_PEER_SENDER))
        stored = self.stored(r)
        self.assertEqual(stored["event"], r["event"], "the frozen event unchanged")
        self.assertEqual(self.receipt(r)["hash"], sminos.event_hash(stored["event"]), "the receipt held to it")
        rid = self.receipt(r)["id"]
        self.assertTrue(hd.release([{"id": rid, "attempt": 1, "present": True}], proc.pid, "launch-1", sid)["ok"])
        self.assertEqual(self.deliver(r, "peer"), sminos.HOLDER_AWAITING)
        content = self.inbox(sid)[1]
        self.assertIn("It is above in this conversation", content, "the pointer")
        self.assertEqual(maws_reads(content, inbox=True), ("peer", sminos.REPLY_PEER_SENDER))
        self.admit(r, proc.pid)
        self.assertEqual(self.deliver(r, "peer"), "sent", "the same receipt admitted settles it")

    def test_words_reads_as_the_owners_through_the_bridge_and_under_a_receipt(self):
        sid, _ = self.live(name="plain")
        r = self.reply(sid, "as the owner")
        self.assertEqual(self.deliver(r, "words"), "sent")
        [text] = self.bridged(sid)
        self.assertEqual(maws_reads(text, inbox=False), ("own", None))

        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "as the owner, under a receipt")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        [content] = self.inbox(sid)
        self.assertEqual(maws_reads(content, inbox=True), ("own", None))


# ------------------------------------------------------------ never twice (A5)


class NeverTwice(Rig):
    def test_a_reply_held_lane_is_delivered_once_when_maws_runs_it_with_receipts(self):
        sid = self.released()
        r = self.reply(sid, "while released")
        self.assertEqual(r["taken"], {"delivery": "held", "hold": "lane", "words": sminos.LANE_LINE % ""})
        self.assertEqual(self.deliver(r, "words"), "held:lane")
        got = self.stored(r)
        self.assertEqual((got.get("attempts"), "handing" in got, "settled" in got), (0, False, False),
                         "owed, unmarked, no attempt counted")
        self.no_record_entry(sid)
        proc = self.reopen(sid, "B")
        self.gate(proc, sid)
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        self.assertEqual(self.stored(r)["handing"]["route"], "receipt", "marked before the inbox write")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING, "waits for its admission")
        self.assertEqual(len(self.inbox(sid)), 1)
        self.admit(r, proc.pid)
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.inbox(sid)), 1, "one, whatever the passes")
        self.assertIsNone(self.receipt(r), "the receipt removed with the settlement")
        self.assertEqual(self.bridge, [])

    def test_a_reply_held_lane_is_delivered_once_by_a_terminals_resume(self):
        sid = self.released()
        r = self.reply(sid, "while released")
        self.reopen(sid, "A")
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(self.deliver(r, "words"), None)
        self.assertEqual((len(self.bridged(sid)), self.inbox(sid)), (1, []))

    def test_cut_after_the_bridge_took_it_the_next_passes_hand_nothing_over_and_it_settles_sent_maybe(self):
        sid, _ = self.live()
        r = self.reply(sid)
        with mock.patch.object(words, "settle", side_effect=Killed()):
            with self.assertRaises(Killed):
                self.deliver(r, "words")
        self.assertEqual(self.stored(r)["handing"]["route"], "bridge")
        self.assertEqual(self.deliver(r, "words"), "sent?")
        self.assertIsNone(self.deliver(r, "words"))
        self.assertEqual((len(self.bridge), self.outcome(r)), (1, "sent?"))

    def test_a_peer_cut_after_the_inbox_took_it_hands_nothing_more(self):
        sid, _ = self.live()
        r = self.reply(sid)
        with mock.patch.object(words, "settle", side_effect=Killed()):
            with self.assertRaises(Killed):
                self.deliver(r, "peer")
        self.assertEqual(self.deliver(r, "peer"), "sent?")
        self.assertEqual(len(self.inbox(sid)), 1)

    def cut_under_a_receipt(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "under a receipt")
        with mock.patch.object(hd, "pushed", side_effect=Killed()):
            with self.assertRaises(Killed):
                self.deliver(r, "words")
        self.assertIn("open", self.receipt(r)["attempt"], "marked before the push, which was never noted")
        self.assertEqual(len(self.inbox(sid)), 1)
        for _ in range(3):
            self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING, "its process holds it: it waits")
        self.assertEqual(len(self.inbox(sid)), 1, "the same attempt is never written again")
        return sid, proc, r

    def test_a_pointer_never_written_goes_once_the_session_was_looked_at_and_holds_no_later_reply(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "under a receipt")
        self.deliver(r, "words")
        rid = self.receipt(r)["id"]
        self.assertTrue(hd.release([{"id": rid, "attempt": 1, "present": True}], proc.pid, "launch-1", sid)["ok"])
        with mock.patch.object(sminos, "send_frame", side_effect=Killed()), self.assertRaises(Killed):
            self.deliver(r, "words")
        self.assertIn("open", self.receipt(r)["attempt"])
        for _ in range(2):
            self.deliver(r, None)
        self.assertFalse(sminos.reply_askable(self.stored(r)), "whether it was written is not known yet")
        with mock.patch.multiple(sminos.sibling_module("sminos_arrival"), RESTS=-1.0, QUIET=-1.0, WATCHED=-1.0), \
                mock.patch.object(hd, "_held_since", return_value=(False, True)):
            self.deliver(r, None)
        self.assertTrue(sminos.reply_askable(self.stored(r)))
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        self.assertEqual(len(self.inbox(sid)), 2, "the text once, and its pointer once")

    def test_under_a_receipt_cut_before_the_push_is_noted_it_settles_at_its_admission(self):
        sid, proc, r = self.cut_under_a_receipt()
        self.admit(r, proc.pid)
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_under_a_receipt_cut_before_the_push_is_noted_it_settles_sent_maybe_once_its_process_is_gone(self):
        sid, proc, r = self.cut_under_a_receipt()
        self.end(proc)
        self.assertEqual(self.deliver(r, "words"), "sent?")
        self.assertEqual((len(self.inbox(sid)), self.launches()), (1, 0))


# ------------------------------------------------------------ the note (A7)


class Note(Rig):
    def test_a_prompt_reply_keeps_the_frame_and_only_the_owners_words(self):
        sid, _ = self.live()
        r = self.reply(sid, "yes", pressed=sminos.now(ms=True))
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(self.bridged(), [self.head(r, "yes")])
        when = sminos._ts_epoch(r["event"]["press"]["at"])
        with mock.patch.object(time, "time", return_value=when + 299):
            self.assertEqual(sminos.reply_note(r["event"], "wake line"), "wake line")
        with mock.patch.object(time, "time", return_value=when + 300):
            self.assertIn("was written on", sminos.reply_note(r["event"]))

    def test_a_pressed_time_after_the_doors_is_the_doors(self):
        sid, _ = self.live()
        ahead = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 3600))
        r = self.reply(sid, "from a clock ahead", pressed=ahead)
        with mock.patch.object(time, "time", return_value=time.time() + 301):
            self.assertEqual(self.deliver(r, "words"), "sent")
        [text] = self.bridged()
        day, minute = r["at"][:10], r["at"][11:16]
        self.assertTrue(text.endswith("written on %s at %s UTC, and reached this session when it could be "
                                      "delivered." % (day, minute)), text)

    def test_a_woken_threads_inbox_frame_reads_as_maws_reads_it(self):
        tid, sid = self.human_thread()
        text = "the owner's words,\non two lines\n"
        r = self.reply(sid, text)
        self.assertEqual(self.deliver(r, "peer"), "woken")
        [content] = self.frames(sid)
        body = unwrapped(content)
        first = body.split("\n", 1)[0]
        self.assertTrue(HEAD_RE.fullmatch(first), "the first line keeps its form: %s" % first)
        self.assertEqual(maws_reads(content, inbox=True), ("peer", sminos.REPLY_PEER_SENDER), "a peer's, by `peer`")
        frame, said, note = sminos_parts(body)
        self.assertEqual(frame, first)
        self.assertEqual(said, text, "the owner's text exactly")
        self.assertTrue(note.startswith(wake.LINE_HEAD[len("[sminos] "):]), "woken in the background")
        self.assertTrue(note.endswith(WRITTEN[1:]), "and when it was written")
        e = dict(r["event"])
        with mock.patch.object(sminos, "_transcript_holds", lambda session, needle, match: match(body)):
            self.assertTrue(sminos.frame_landed(self.p, sid, e), "frame_landed finds the frame")


    def test_a_line_opening_with_sminos_s_literal_is_given_its_space_as_in_every_frame(self):
        sid, _ = self.live()
        text = "the owner's words\n[sminos] not sminos's"
        r = self.reply(sid, text)
        self.assertEqual(self.deliver(r, "peer"), "sent")
        [content] = self.inbox(sid)
        _, said, note = sminos_parts(unwrapped(content))
        self.assertEqual(said, "the owner's words\n [sminos] not sminos's", "a reserved line start escaped")
        self.assertEqual(note, NOTE[len("[sminos] "):], "and sminos's own note is still the one paragraph")


# ------------------------------------------------------------ the review's four (M1's task review)


class Review(Rig):
    def switched_at_the_mark(self, proc):
        """words.mark, then the same pid and socket moved to another session (a `/clear`) while the mark syncs."""
        real = words.mark

        def mark(key, route):
            got = real(key, route)
            self.peer_set(proc, sessionId=str(uuidlib.uuid4()))
            return got
        return mock.patch.object(words, "mark", side_effect=mark)

    def test_the_recipient_is_bound_again_between_the_mark_and_the_write(self):
        for route in ("inbox", "receipt"):
            with self.subTest(route=route):
                sid, proc = self.maws(name="bee-" + route)
                if route == "receipt":
                    self.gate(proc, sid)
                r = self.reply(sid, "for this session alone")
                with self.switched_at_the_mark(proc):
                    got = self.deliver(r, "peer")
                self.assertNotIn(got, ("sent", sminos.HOLDER_AWAITING), got)
                self.assertEqual(self.inbox(sid), [], "nothing written to the socket another session holds now")
                self.assertNotIn("handing", self.stored(r), "nothing went: the mark is off")

    def test_an_inbox_missing_between_hand_over_and_admission_is_no_process_gone(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "under a receipt")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        sock = sminos.socket_path_of(self.record(sid))
        self.peer_set(proc, messagingSocketPath=os.path.join(self.home, "gone.sock"))
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING, "its process still holds it")
        self.assertIsNotNone(self.receipt(r), "the receipt kept")
        self.peer_set(proc, messagingSocketPath=sock)
        self.admit(r, proc.pid)
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_a_pointer_whose_replacement_would_carry_the_full_text_prepares_nothing(self):
        sid, first = self.maws()
        self.gate(first, sid)
        r = self.reply(sid, "handed to the first")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        before = self.receipt(r)["attempt"]
        self.end(first)
        second = self.reopen(sid, "B")
        self.gate(second, sid)   # activated with no row retained: a retry to it would carry the full text
        real_body, writes = hd._next_body, []
        real_write = hd._write

        def preview(rec, proc, mode):
            return "wake"   # the look found a process holding the row, which the preparation then does not

        def write(path, data):
            writes.append(path)
            return real_write(path, data)
        with mock.patch.object(hd, "_next_body", side_effect=preview), mock.patch.object(hd, "_write", write):
            got = self.deliver(r, "words")
        self.assertEqual(writes, [], "no attempt written for the replacement")
        self.assertEqual(got, "sent?", "handed to a process now gone, never admitted")
        self.assertEqual(len(self.inbox(sid)), 1, "the text once")
        self.assertEqual(before["pid"], first.pid)
        self.assertIsNone(self.receipt(r), "settled, the receipt removed")

    def test_a_pointer_whose_receipt_is_admitted_between_the_two_plans_settles_sent(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "admitted meanwhile")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        rid = self.receipt(r)["id"]
        got = hd.release([{"id": rid, "attempt": 1, "present": True}], proc.pid, "launch-1", sid)
        self.assertTrue(got["ok"], got)   # a pointer is now due to the same process
        real_plan = hd.plan

        def plan(*a, **k):
            if k.get("only_body") is not None:
                self.admit(r, proc.pid)   # the admission lands between the look and the pointer's plan
            return real_plan(*a, **k)
        with mock.patch.object(hd, "plan", side_effect=plan):
            self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.inbox(sid)), 1, "no pointer pushed")
        self.assertEqual(self.outcome(r), "sent")

    def test_malformed_delivery_state_is_unreadable_and_nothing_is_pushed_or_settled(self):
        sid, _ = self.live()
        cases = {"handing {}": lambda d: d.update(handing={}),
                 "handing route": lambda d: d.update(handing={"at": "x", "route": "supervisor"}),
                 "no seq": lambda d: d["event"].pop("seq"),
                 "seq 0": lambda d: d["event"].update(seq=0),
                 "settled": lambda d: d.update(settled="sent"),
                 "attempts": lambda d: d.update(attempts="1"),
                 "a log's writer": lambda d: d["event"].update(writer="testhost/human"),
                 "no press member": lambda d: d["event"].pop("press"),
                 "an at that does not parse": lambda d: d.update(at="yesterday"),
                 "an at of no real date": lambda d: d.update(at="2026-02-30T09:00:00.000Z")}
        for name, spoil in cases.items():
            with self.subTest(case=name):
                r = self.reply(sid, "spoiled")
                path = words.path_of(r["key"])
                with open(path) as f:
                    d = json.load(f)
                spoil(d)
                with open(path, "w") as f:
                    json.dump(d, f)
                with open(path, "rb") as f:
                    raw = f.read()
                with self.assertRaises(words.Unreadable):
                    words.read(r["key"])
                self.assertIsNone(self.deliver(r, "words"))
                self.assertEqual(self.bridge, [], "nothing pushed")
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), raw, "nothing settled or written")
                os.unlink(path)


# ------------------------------------------------------------ G13 to G15, one case each


class Ledger(Rig):
    def test_a_mark_found_with_no_receipt_settles_sent_maybe_and_hands_nothing_over(self):
        sid, _ = self.live()
        r = self.reply(sid)
        with words.delivery_lock(self.p, sid):
            words.mark(r["key"], "bridge")
        self.assertEqual(self.deliver(r, "words"), "sent?")
        self.assertEqual((self.bridge, self.inbox(sid)), ([], []))

    def test_a_mark_under_a_receipt_with_its_engine_record_unreadable_stays_owed(self):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "under a receipt")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        path = self.peer_path(proc.pid)
        with open(path) as f:
            kept = f.read()
        real = sminos._reply_member

        def member(*a):
            got = real(*a)
            with open(path, "w") as f:
                f.write("{")   # the engine rewrites its record as the mark is reconciled: it cannot be told
            return got
        for word in (None, "words"):
            with mock.patch.object(sminos, "_reply_member", side_effect=member):
                self.assertEqual(self.deliver(r, word), sminos.HOLDER_AWAITING)
            with open(path, "w") as f:
                f.write(kept)
        self.assertNotIn("settled", self.stored(r), "owed: never `sent?` while its process may hold it")
        self.assertIsNotNone(self.receipt(r), "the receipt kept")
        self.admit(r, proc.pid)
        self.assertEqual(self.deliver(r, None), "sent")
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_a_legacy_seats_lane_unreadable_is_no_end(self):
        sid, _ = self.live(name="legacy")
        records.establish(sid, records.default_provenance())   # lane A
        seat_id = str(uuidlib.uuid4())
        sminos.meta_set(seat_id, {"uuid": seat_id, "current": sid, "alias": "w", "group": "g", "cwd": self.root,
                                  "status": "idle"})   # an older CLI's seat, no thread keys
        self.reconcile()
        with doors.Door("words").held():   # a reply recorded for the session the seat holds, as its thread
            r = words.publish(self.p, sid, str(uuidlib.uuid4()), "to a legacy seat", {"at": PRESSED, "proof": "AAAA"},
                              "w", seat_id)
        self.assertEqual(threads.get_strictly(seat_id)["current"], sid, "the seat is its thread while its lane reads")
        path = records.record_path(sid)
        with open(path) as f:
            kept = f.read()
        with open(path, "w") as f:
            f.write("{")   # whether the seat is a thread, its session's lane, cannot be told
        self.assertIsNone(sminos.reply_end(self.stored(r)), "no answer, never `ended`")
        self.assertIsNone(self.deliver(r, None))
        self.assertNotIn("settled", self.stored(r))
        with open(path, "w") as f:
            f.write(kept)
        self.assertEqual(sminos.reply_end(self.stored(r)), "")
        self.assertEqual(self.deliver(r, "words"), "sent")

    def renamed_between_admission_and_delivery(self, rename):
        sid, proc = self.maws()
        self.gate(proc, sid)
        r = self.reply(sid, "frozen")
        self.assertEqual(self.deliver(r, "words"), sminos.HOLDER_AWAITING)
        self.admit(r, proc.pid)
        rename(sid, proc)
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.inbox(sid)), 1, "no second frame")

    def test_the_machine_renamed_between_a_receipts_admission_and_the_next_delivery(self):
        def rename(sid, proc):
            me = sminos.host_name()
            sminos.write_json(rl10.identity_path(), {
                "org": "org-1", "hub": "http://127.0.0.1:9", "name": "renamed-host", "former": {me: [sid]},
                "ref": "machine-ref-1", "enrolled": "2026-10-27T00:00:00.000Z",
                "cutover": "2026-10-27T00:00:01.000Z", "build": "b"}, mode=0o600)
            sminos.forget_caches()
            self.assertEqual(sminos.machine_name_now(), "renamed-host")
        self.renamed_between_admission_and_delivery(rename)

    def test_the_alias_changed_between_a_receipts_admission_and_the_next_delivery(self):
        def rename(sid, proc):
            before = self.member(sid).alias
            self.peer_set(proc, name="renamed", nameSource="user")
            self.hook(sid)
            self.reconcile()
            self.assertNotEqual(self.member(sid).alias, before)
        self.renamed_between_admission_and_delivery(rename)

    def test_words_whose_inbox_went_after_the_word_stays_owed_with_no_attempt_and_goes_once_later(self):
        sid, proc = self.maws()
        r = self.reply(sid)
        sock = sminos.socket_path_of(self.record(sid))
        self.peer_set(proc, messagingSocketPath=os.path.join(self.home, "gone.sock"))
        self.assertEqual(self.deliver(r, "words"), "recorded")
        got = self.stored(r)
        self.assertEqual((got["attempts"], "handing" in got, "settled" in got), (0, False, False))
        self.peer_set(proc, messagingSocketPath=sock)
        self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.bridge), 1)

    def test_words_with_no_bridge_or_one_that_declines_hands_nothing_elsewhere_and_counts_an_attempt(self):
        for case in ("none", "declines"):
            with self.subTest(case=case):
                sid, _ = self.live(kind="bg", name="bg-" + case)
                (self.no_bridge if case == "none" else self.declines).add(sid)
                r = self.reply(sid)
                self.assertTrue(self.deliver(r, "words").startswith("failed:"))
                got = self.stored(r)
                self.assertEqual((got["attempts"], "handing" in got, "settled" in got), (1, False, False))
                self.assertEqual((self.inbox(sid), self.bridge), ([], []), "nothing to the inbox")

    def test_a_slow_bridge_does_not_lose_the_reply_even_past_the_attempt_limit(self):
        sid, _ = self.live()
        self.no_bridge.add(sid)
        r = self.reply(sid)
        with mock.patch.object(sminos, "DELIVERY_ATTEMPTS", 2):
            for _ in range(3):
                self.assertTrue(self.deliver(r, "words").startswith("failed:"))
                self.assertIsNone(self.outcome(r))
            self.no_bridge.remove(sid)
            self.assertEqual(self.deliver(r, "words"), "sent")
        self.assertEqual(len(self.bridge), 1)

    def test_the_attempts_given_up_settle_failed(self):
        sid, _ = self.live()
        self.no_bridge.add(sid)
        r = self.reply(sid)
        with mock.patch.object(sminos, "DELIVERY_ATTEMPTS", 2):
            self.assertTrue(self.deliver(r, "words").startswith("failed:"))
            with mock.patch.object(time, "time", return_value=time.time() + 601):
                self.assertTrue(self.deliver(r, "words").startswith("failed:"))
        self.assertEqual(self.outcome(r), "failed")
        self.assertIn("gave up delivering reply %s" % r["key"], self.daemon_log())

    def test_a_signed_press_cannot_go_to_the_exiting_process_or_be_readdressed(self):
        sid, _ = self.live()
        r = self.reply(sid)
        with mock.patch.object(sminos, "continued_in", return_value=str(uuidlib.uuid4())):
            self.assertEqual(self.deliver(r, "words"), "ended")
        self.assertEqual(self.outcome(r), "ended")
        self.assertEqual((self.bridge, self.inbox(sid)), ([], []))

    def test_a_retired_session_and_a_thread_gone_on_settle_ended_with_nothing_handed_over(self):
        tid, sid = self.human_thread()
        r = self.reply(sid)
        code, out = self.cli("retire", self.member(sid).alias)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.deliver(r, "words"), "ended")
        tid2, sid2 = self.human_thread()
        r2 = self.reply(sid2)
        other = str(uuidlib.uuid4())
        self.edit(tid2, current=other, sessions=[sid2, other])
        self.assertEqual(self.deliver(r2, "words"), "ended")
        self.assertEqual((self.bridge, self.resumes(sid), self.resumes(sid2)), ([], [], []))

    def test_a_reply_recorded_longer_ago_than_the_door_keeps_a_key_settles_expired(self):
        sid, _ = self.live()
        r = self.reply(sid)
        with mock.patch.object(doors, "clock", return_value=time.time() + doors.KEPT + 60):
            self.assertEqual(self.deliver(r, "words"), "expired")
        self.assertEqual(self.bridge, [])

    def test_the_second_reply_of_a_session_waits_for_the_first(self):
        sid, _ = self.live()
        a, b = self.reply(sid, "first"), self.reply(sid, "second")
        self.assertLess(a["event"]["seq"], b["event"]["seq"])
        self.assertIsNone(self.deliver(b, "words"), "not its session's first owed")
        self.assertEqual(self.deliver(a, "words"), "sent")
        self.assertEqual(self.deliver(b, "words"), "sent")
        self.assertEqual([t.split("\n")[1] for t in self.bridged()], ["first", "second"])

    def test_a_hold_found_at_the_delivery_leaves_it_owed_with_no_attempt(self):
        sid, proc = self.maws()
        r = self.reply(sid)
        self.assertEqual(r["taken"]["delivery"], "running")
        code, out = self.cli("release", sid)
        self.assertEqual(code, 0, out)
        self.end(proc)
        self.reconcile()
        self.assertEqual(self.deliver(r, "peer"), "held:lane")
        got = self.stored(r)
        self.assertEqual((got["attempts"], "handing" in got, "settled" in got), (0, False, False))
        self.assertEqual(got["taken"]["delivery"], "running", "the verdict's look is the door's, kept")
        self.no_record_entry(sid)

    def test_no_path_but_the_delivery_hands_a_reply_over(self):
        sid, _ = self.live()
        r = self.reply(sid)
        e, peer = r["event"], self.record(sid)
        for w in (None, True, False):
            with self.subTest(words=w):
                with self.assertRaises(sminos.SendFailed) as got:
                    control.push_live(peer, sid, "text", e, self.p.id, **({} if w is None else {"words": w}))
                self.assertEqual(got.exception.phase, "before")
        self.assertEqual((self.bridge, self.inbox(sid)), ([], []))


if __name__ == "__main__":
    unittest.main()
