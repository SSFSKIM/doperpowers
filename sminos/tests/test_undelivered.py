#!/usr/bin/env python3
"""The listing of the person's own messages given up on (doperpowers#1050; sminos_undelivered; types/undelivered/).

- A `sminos send` of the person's that is given up, and one held for a session that ended, are listed by the `id:`
  the command printed, in the published shape and with no text; a delivered one and a session's own message never are.
- A reply of the words door, by its key: given up, ended, expired, refused; one that may have arrived never is.

Hermetic, as test_released.py and test_words_reply.py (their rigs).
Run: python3 -B sminos/tests/test_undelivered.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import test_released  # noqa: E402
import test_words_reply  # noqa: E402
import sheet_schema  # noqa: E402
import sminos_doors as doors  # noqa: E402
import sminos_words as words  # noqa: E402
from test_threads import sminos  # noqa: E402

TYPES = os.path.join(os.path.dirname(HERE), "types", "undelivered")
undelivered = sminos.sibling_module("sminos_undelivered")
SECRET = "the person's secret words"


def listed(case):
    """The file's entries, held to the published shape and to carrying no text; [] for no file."""
    try:
        with open(undelivered.path()) as f:
            text = f.read()
    except FileNotFoundError:
        return []
    with open(os.path.join(TYPES, "schema", "undelivered.schema.json")) as f:
        case.assertEqual(sheet_schema.errors(json.load(f), json.loads(text)), [])
    case.assertNotIn(SECRET, text)
    return json.loads(text)["undelivered"]


class Sent(test_released.Released):
    def human_send(self, sid):
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            code, out = self.cli("send", "--session", sid, "--", sid, SECRET)
        self.assertEqual(code, 0, out)
        return out.strip().splitlines()[-1].removeprefix("id: ")

    def passes(self, sid):
        for _ in range(3):
            sminos.deliver_next(self.p, self.member(sid))

    def test_one_given_up_is_listed_by_its_id_and_a_sessions_own_is_not(self):
        sid, _ = self.maws(inbox=True)
        peer, _ = self.opened(name="alpha", charge="")
        with mock.patch.object(sminos, "push_event", return_value="failed: its inbox is gone"), \
                mock.patch.object(sminos, "DELIVERY_ATTEMPTS", 2), mock.patch.object(sminos, "DELIVERY_WINDOW_S", 0):
            # recorded for a deliverer, as a send is on a machine whose endpoint decides its delivery
            sminos.record_message(self.p, sid, "bee", "human", None, SECRET, "0d693340", deliver=False)
            sminos.deliver_next(self.p, self.member(sid))
            self.assertEqual(listed(self), [], "still tried")
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": peer}):
                sminos.record_message(self.p, sid, "bee", "alpha", None, SECRET, "1e7a4451", deliver=False)
            self.passes(sid)
            self.assertEqual(sminos._owed(sminos.log_read(self.p), sid, sminos.delivered_load(self.p, sid)), [])
        got = listed(self)
        self.assertEqual([(x["id"], x["session"], x["outcome"], x["why"]) for x in got],
                         [("0d693340", sid, "failed", "its inbox is gone")])

    def test_one_held_for_a_session_that_ends_is_listed_and_none_before(self):
        sid, _ = self.released()
        msg_id = self.human_send(sid)
        self.tick()
        self.assertEqual(listed(self), [])
        code, out = self.cli("release", sid, "--end")
        self.assertEqual(code, 0, out)
        self.assertEqual([(x["id"], x["outcome"]) for x in listed(self)], [(msg_id, "ended")])

    def test_one_whose_session_was_gone_when_it_came_to_be_delivered_is_listed(self):
        sid, _ = self.maws(inbox=True)
        sminos.record_message(self.p, sid, "bee", "human", None, SECRET, "0d693340", deliver=False)
        with mock.patch.object(sminos, "push_event", return_value="recorded"):
            self.passes(sid)
        self.assertEqual([(x["id"], x["outcome"]) for x in listed(self)], [("0d693340", "ended")])

    def test_the_examples_hold_the_shape(self):
        with open(os.path.join(TYPES, "schema", "undelivered.schema.json")) as f:
            schema = json.load(f)
        with open(os.path.join(TYPES, "examples", "undelivered.json")) as f:
            self.assertEqual(sheet_schema.errors(schema, json.load(f)), [])


class Replied(test_words_reply.Rig):
    def test_what_never_arrived_is_listed_by_key_and_what_may_have_is_not(self):
        sid, _ = self.live()
        came = self.reply(sid, SECRET)
        self.assertEqual(self.deliver(came, "words"), "sent")
        maybe = self.reply(sid, SECRET)
        words.mark(maybe["key"], "receipt")   # handed over, and no word yet of its admission
        gone_on = mock.patch.object(sminos, "continued_in", return_value="0" * 8 + "-0000-4000-8000-" + "0" * 12)
        with gone_on:
            self.assertEqual(self.deliver(maybe, "words"), "ended")
        self.assertEqual(listed(self), [])

        refused = self.reply(sid, SECRET)
        self.deliver(refused, "refuse")
        given_up = self.reply(sid, SECRET)
        self.no_bridge.add(sid)
        with mock.patch.object(sminos, "DELIVERY_ATTEMPTS", 1), mock.patch.object(sminos, "DELIVERY_WINDOW_S", 0):
            self.assertTrue(self.deliver(given_up, "words").startswith("failed:"))
        late = self.reply(sid, SECRET)
        with mock.patch.object(doors, "clock", return_value=time.time() + doors.KEPT - 60):
            self.assertEqual(len(listed(self)), 2)
        ended = self.reply(sid, SECRET)
        with gone_on:
            self.deliver(late, "words")
            self.deliver(ended, "words")
        self.assertEqual([(x["key"], x["outcome"]) for x in listed(self)],
                         [(refused["key"], "refused"), (given_up["key"], "failed"), (late["key"], "ended"),
                          (ended["key"], "ended")])
        self.assertIn("bridge", listed(self)[1]["why"])

        with mock.patch.object(sminos, "flocked", side_effect=sminos.LockBusy("held by another writer")):
            undelivered.note(sid, "expired", key=came["key"])   # said in daemon.log; the settlement goes on
        self.assertEqual(len(listed(self)), 4)
        with mock.patch.object(doors, "clock", return_value=time.time() + doors.KEPT + 60):
            undelivered.note(sid, "expired", key=came["key"])
        self.assertEqual([x["outcome"] for x in listed(self)], ["expired"], "the days it is kept")


for borrowed in (test_released, test_words_reply):   # their own cases run in their own files
    for name in [n for n, x in list(vars(borrowed).items()) if isinstance(x, type) and issubclass(x, unittest.TestCase)]:
        globals().pop(name, None)
for name in [n for n in dir(test_released.Released) if n.startswith("test_")]:
    if name not in vars(Sent):
        setattr(Sent, name, None)

if __name__ == "__main__":
    unittest.main()
