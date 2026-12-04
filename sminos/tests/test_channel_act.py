#!/usr/bin/env python3
"""`sminos channel act`, the door of the owner's channel acts (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1 to §4, K1 to K11): its acceptance, and the
contract of its verdicts and exits.

- Acceptance (A1, A3, A4, A5; A2 and A6 are test_channels_roster.py's and test_channels_lead.py's): a session
  refused before standard input is read, nothing written; each of the six acts (the retire's thread a stopped
  one) applied once under its key, the same line again answering the first verdict and writing nothing; an `add`
  and a `create` each cut after their effect and before the verdict is kept (a create also between its
  registration and its first member's request), delivered again, making one effect (one channel of the name, one
  request of the intent's id, one statement) and answering `applied` with the same channel and request, the
  ledger holding the intent on disk before the effect's first write; the same with the request aged past its
  lifetime between the deliveries; a retire of a thread that owns a devcloud host refused in the words `sminos
  retire` says, the thread not ended.
- The rest of §2: a thread on another machine answers `pending` with the id of the one request, which `channel show
  --json` lists with `mine` true; refusals kept in sminos's words; a key sent with another line is `key-reused` and
  the ledger's bytes do not change; a call with a malformed line applies none; a ledger that cannot be read, or of
  `v` 2, exits 1; a busy lock exits 75. Standard output holds verdict lines alone, and every verdict validates
  against the published set's schema (channel_act_rig.Door.act).

M2's acts cut and unanswered are test_channel_act_recovery.py's; create's and retire's cuts,
test_channel_act_create.py's and test_channel_act_retire.py's; the ledger's own table, test_doors.py's; the set's,
test_channel_act_contract.py's.
Hermetic: channel_act_rig.Door (test_channels_roster.Pooled: test_threads.Machine, cut over to an endpoint that is
never run, its kept welcome listing `channels`, an org directory of five machines), devcloud's stand-in.
Run: python3 -B sminos/tests/test_channel_act.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import fcntl
import json
import os
import sys
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from channel_act_rig import (DESK, Door, Killed, Stdin, Unread, channels, door, doors, same_but_words,  # noqa: E402
                             sminos, threads)


# ------------------------------------------------------------ the acceptance


class Acceptance(Door):
    def test_a5_a_session_is_refused_before_its_input_is_read_and_nothing_is_written(self):
        before = self.disk()
        code, verdicts, err = self.act(stdin=Unread(), session=self.key())
        self.assertEqual((code, verdicts), (3, []))
        self.assertIn(door.IN_SESSION, err)
        self.assertEqual(self.disk(), before)
        self.assertFalse(os.path.exists(os.path.dirname(self.ledger_path())))

    def test_a1_each_act_is_applied_once_and_the_same_line_again_answers_the_first_verdict(self):
        tid, sid, _ = self.placed_thread()
        first_member, member_sid, _ = self.placed_thread()
        gone, gone_sid = self.stopped()
        verdicts = {}
        for name, line in (("add", self.add(tid)), ("remove", self.add(tid, "remove")),
                           ("pin", self.pin("beta")), ("unpin", self.pin("beta", "unpin")),
                           ("create", self.create("launch", first_member)), ("retire", self.retire(gone, gone_sid))):
            with self.subTest(name):
                code, first, err = self.act(line)
                self.assertEqual(code, 0, err)
                self.assertEqual(first[0]["verdict"], "applied", first)
                if name in ("add", "remove", "pin", "unpin"):
                    self.assertEqual(first[0]["channel"], DESK)
                before = self.disk()
                code, again, _ = self.act(line)
                self.assertEqual((code, again), (0, first))
                self.assertEqual(self.disk(), before, "the second run writes nothing")
                verdicts[name] = first[0]
        adds = [e for e in sminos.log_read(self.chan(DESK)) if e["kind"] == "channel-request"]
        self.assertEqual([e["op"] for e in adds], ["add", "remove"], "one request each")
        self.assertEqual([e["op"] for e in self.envs()], ["add", "remove"], "one pin event each")
        self.assertEqual(self.held(tid), [])
        [launch] = self.named("launch")
        self.assertEqual(verdicts["create"]["channel"], launch.id)
        self.assertEqual([r["id"] for r in sminos.log_read(launch) if r["kind"] == "channel-request"],
                         [verdicts["create"]["request"]], "one request in the new channel")
        self.assertEqual(self.held(first_member), [launch.id])
        self.assertNotIn("channel", verdicts["retire"])
        self.assertTrue(threads.record_ended(threads.get(gone)))
        self.assertEqual(len(self.retireds(gone_sid)), 1, "one end")

    def test_a3_an_add_cut_after_its_effect_makes_one_effect_and_answers_as_the_first_time(self):
        for aged in (False, True):
            with self.subTest(aged=aged):
                tid, sid, _ = self.placed_thread()
                line = self.add(tid)
                seen, real = [], sminos.log_append

                def append(*a, **k):
                    with open(self.ledger_path()) as f:
                        seen.append(json.load(f)["keys"][line["key"]])
                    return real(*a, **k)
                with mock.patch.object(sminos, "log_append", append):
                    held = self.cut(line)
                self.assertEqual(seen[0].get("intent", {}).keys(), {"request"}, "the intent on disk first")
                self.assertNotIn("verdict", seen[0])
                rid = seen[0]["intent"]["request"]
                self.assertEqual((held["verdict"], held["request"]), ("applied", rid))
                self.assertEqual(self.ledger()["keys"][line["key"]]["intent"], {"request": rid}, "durably kept")
                env = {"SMINOS_CHANNEL_REQUEST_TTL": "0.001"} if aged else {}
                with mock.patch.dict(os.environ, env):
                    code, [v], err = self.act(line)
                self.assertEqual(code, 0, err)
                self.assertTrue(same_but_words(v, held), (v, held))
                self.assertEqual(len(self.requests(rid)), 1, "one request of the intent's id")
                self.assertEqual(len(self.statements(sid, rid)), 1, "one statement")
                self.assertEqual(self.held(tid), [DESK])

    def assert_one_creation(self, name, tid, sid, v):
        """One channel answers to the name, the verdict's; one request of the verdict's id in it; one statement."""
        [made] = self.named(name)
        self.assertEqual((v["verdict"], v["channel"]), ("applied", made.id))
        sminos.forget_caches()
        self.assertEqual([e["id"] for e in sminos.log_read(made) if e["kind"] == "channel-request"], [v["request"]])
        self.assertEqual(len([s for s in self.own(sid) if s["kind"] == "channels"
                              and (s.get("answers") or {}).get("id") == v["request"]]), 1, "one statement")
        self.assertEqual(self.held(tid), [made.id])

    def test_a3_a_create_cut_after_its_effect_makes_one_effect_and_answers_as_the_first_time(self):
        for aged in (False, True):
            with self.subTest(aged=aged):
                name = "launch-%d" % aged
                tid, sid, _ = self.placed_thread()
                line = self.create(name, tid)
                seen, real = [], sminos.register_if_absent

                def register(*a, **k):   # the registration is the create's first write
                    with open(self.ledger_path()) as f:
                        seen.append(json.load(f)["keys"][line["key"]])
                    return real(*a, **k)
                with mock.patch.object(sminos, "register_if_absent", register):
                    held = self.cut(line)
                self.assertEqual(seen[0].get("intent", {}).keys(), {"channel", "request", "writer", "audience"},
                                 "the intent on disk first")
                self.assertNotIn("verdict", seen[0])
                intent = seen[0]["intent"]
                self.assertEqual((held["verdict"], held["channel"], held["request"]),
                                 ("applied", intent["channel"], intent["request"]))
                self.assertEqual(self.ledger()["keys"][line["key"]]["intent"], intent, "durably kept")
                env = {"SMINOS_CHANNEL_REQUEST_TTL": "0.001"} if aged else {}
                with mock.patch.dict(os.environ, env):
                    code, [v], err = self.act(line)
                self.assertEqual(code, 0, err)
                self.assertTrue(same_but_words(v, held), (v, held))
                self.assert_one_creation(name, tid, sid, v)

    def test_a3_a_create_cut_between_its_registration_and_its_request_makes_one_of_each(self):
        tid, sid, _ = self.placed_thread()
        line = self.create("launch", tid)
        with mock.patch.object(channels, "place", side_effect=Killed), self.assertRaises(Killed):
            self.act(line)
        intent = self.ledger()["keys"][line["key"]]["intent"]
        self.assertEqual([p.id for p in self.named("launch")], [intent["channel"]], "registered, with no member")
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual((v["channel"], v["request"]), (intent["channel"], intent["request"]))
        self.assert_one_creation("launch", tid, sid, v)

    def test_a4_a_retire_of_a_thread_that_owns_a_devcloud_host_is_refused_in_sminos_words(self):
        tid, sid = self.stopped()
        with open(os.path.join(os.environ["HOME"], "devcloud-standin.json"), "w") as f:
            json.dump({"hosts": [{"name": "dc-a-0001", "account": "main", "provider": "hetzner",
                                  "creator": "@" + sid[:8]}]}, f)
        code, [v], err = self.act(self.retire(tid, sid))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("it owns hosts that still exist: dc-a-0001 (hetzner, account main)", v["words"])
        code, out = self.cli("retire", self.member(sid).alias)
        self.assertEqual(code, 1, out)
        self.assertIn("sminos: " + v["words"] + "\n", out, "the words sminos retire says")
        self.assertFalse(threads.record_ended(threads.get(tid)))
        self.assertEqual(self.retireds(sid), [])


# ------------------------------------------------------------ the rest of §2


class Answers(Door):
    def test_a_thread_on_another_machine_answers_pending_with_its_one_request(self):
        far_t, far_s, _ = self.far("faraway", chans=())
        code, [v], err = self.act(self.add(far_t))
        self.assertEqual((code, v["verdict"], v["channel"]), (0, "pending", DESK), err)
        self.assertEqual(v["words"], "asked; pending on beta: its machine carries it out when its daemon reads "
                                     "the request")
        [r] = [e for e in sminos.log_read(self.chan(DESK)) if e["kind"] == "channel-request"]
        self.assertEqual((r["id"], r["thread"], r["writer"]), (v["request"], far_t, sminos.writer_id()))
        code, out = self.cli("channel", "show", "desk", "--json")
        [shown] = [x for x in json.loads(out)["requests"] if x["id"] == v["request"]]
        self.assertTrue(shown["mine"])

    def test_refusals_are_kept_in_sminos_words(self):
        tid, sid, proc = self.placed_thread()
        nobody = str(uuidlib.uuid4())
        self.ended_by_its_process(sid, proc)
        cases = {
            "no thread": (self.add(nobody), door.NO_THREAD % nobody),
            "an ended thread": (self.add(tid), "refused: it has ended: nothing was written"),
            "a machine not listed": (self.pin("zeta"), "no machine zeta is listed in the org's directory: "
                                                       "nothing was written"),
            "an unknown channel": ({**self.pin("beta"), "channel": "5c2a9e10-7b3d-8f41-9a6c-00000000ffff"},
                                   door.NO_CHANNEL % "5c2a9e10-7b3d-8f41-9a6c-00000000ffff"),
        }
        for why, (line, words) in cases.items():
            with self.subTest(why):
                code, [v], _ = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "refused"))
                self.assertIn(words, v["words"])
                self.assertNotIn("sminos: ", v["words"])
                self.assertEqual(self.ledger()["keys"][line["key"]]["verdict"], v, "kept")
        from test_channels_requests import audience
        audience.keep_capabilities([])
        sminos.forget_caches()
        code, [v], _ = self.act(self.pin("beta"))
        self.assertEqual((v["verdict"], v["words"]), ("refused", channels.CAPABILITY_REFUSAL))

    def test_a_key_sent_with_another_line_is_key_reused_and_the_ledger_does_not_change(self):
        first = self.pin("beta")
        self.act(first)
        with open(self.ledger_path(), "rb") as f:
            before = f.read()
        code, [v], _ = self.act(self.pin("gamma", key=first["key"]))
        self.assertEqual((code, v["verdict"], v["reason"]), (0, "refused", "key-reused"))
        with open(self.ledger_path(), "rb") as f:
            self.assertEqual(f.read(), before)

    def test_one_malformed_line_applies_none(self):
        good = self.pin("beta")
        data = (json.dumps(good) + "\n" + json.dumps({**good, "key": self.key(), "v": True}) + "\n").encode()
        before = self.disk()
        code, verdicts, err = self.act(stdin=Stdin(data))
        self.assertEqual((code, verdicts), (2, []), err)
        self.assertEqual(self.disk(), before)

    def test_a_ledger_that_cannot_be_read_or_is_newer_and_a_busy_lock_apply_nothing(self):
        self.act(self.pin("beta"))
        for why, data in (("no ledger", b"{"), ("v 2", b'{"v": 2, "door": "channel-act", "keys": {}}')):
            with self.subTest(why):
                with open(self.ledger_path(), "wb") as f:
                    f.write(data)
                before = self.disk()
                code, verdicts, err = self.act(self.pin("gamma"))
                self.assertEqual((code, verdicts), (1, []), err)
                self.assertEqual(self.disk(), before)
        os.unlink(self.ledger_path())
        with open(os.path.join(os.path.dirname(self.ledger_path()), ".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with mock.patch.object(doors, "LOCK_WAIT", 0.1):
                code, verdicts, err = self.act(self.pin("gamma"))
        self.assertEqual((code, verdicts), (75, []), err)


if __name__ == "__main__":
    unittest.main()
