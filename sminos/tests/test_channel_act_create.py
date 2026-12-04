#!/usr/bin/env python3
"""`sminos channel act`'s create through every interruption (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §5, K9, K10; M3's "Proves", create).

- Cut after it brought a memberless channel back and placed its member: one channel and one request.
- Cut between the registration and the request, the first member's reach then changed (its session private, with
  its audience unknown, and with an audience known that gives another stream): the second delivery writes no
  request under either stream, answers `refused`, and the channel stands with no member.
- Key A cut after its intent and before its registration, key B then creating the same name whole, A delivered
  again: A is `refused`, one channel answers to the name, and `channel show <name>` is not ambiguous.
- A terminal's `channel create` of the name while the door's create holds the creation lock waits for it, and is
  refused once it has it, writing nothing.
- A name a project or another channel answers to: refused in `channel create`'s words, nothing registered.
- No answer (K10): a second delivery with the intent's channel's registration there and unreadable leaves the key
  begun and the file as it was; a first delivery with another log's registration unreadable leaves the key as it
  was and registers nothing.
- M2's settled-since case for a create's first member: cut after a `pending` it never kept, its request then
  carried, it answers what the statement says and appends nothing. (Its expired case, the request aged past its
  lifetime between the deliveries, is test_channel_act.py's A3.)
- The branch review's (K10): a registration lost after the first member's request is no answer, the request not
  written again; an unreadable seat that is its local project's only registration, and a state root that cannot
  be listed, hide no name and no member; an unreadable kept welcome is no answer, one without `channels` a kept
  refusal.

Hermetic: channel_act_rig.Door.
Run: python3 -B sminos/tests/test_channel_act_create.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import glob
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from channel_act_rig import DESK, Door, Killed, channels, door, doors, same_but_words, sminos, threads  # noqa: E402
from test_channels_store import LOBBY  # noqa: E402
from test_channels_requests import audience, records  # noqa: E402


class Create(Door):
    def requests_in(self, channel):
        sminos.forget_caches()
        return [e for e in sminos.log_read(channel) if e["kind"] == "channel-request"]

    def logs(self):
        """Every log file here, with its bytes."""
        out = {}
        for path in glob.glob(os.path.join(sminos.projects_root(), "*", "log", "*.jsonl")):
            with open(path, "rb") as f:
                out[path] = f.read()
        return out

    def test_a_create_that_brought_a_memberless_channel_back_cut_after_its_member_makes_one_of_each(self):
        tid, sid, _ = self.placed_thread()
        line = self.create("desk", tid)
        held = self.cut(line)
        self.assertEqual((held["verdict"], held["channel"]), ("applied", DESK), "brought back under its id")
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertTrue(same_but_words(v, held), (v, held))
        self.assertEqual([p.id for p in self.named("desk")], [DESK])
        self.assertEqual([e["id"] for e in self.requests_in(self.chan(DESK))], [held["request"]])
        self.assertEqual(self.held(tid), [DESK])

    def test_a_first_member_whose_reach_changed_between_the_deliveries_gets_no_request(self):
        for known in (False, True):
            with self.subTest(audience_known=known):
                tid, sid, _ = self.placed_thread()
                name = "launch-%d" % known
                line = self.create(name, tid)
                with mock.patch.object(channels, "place", side_effect=Killed), self.assertRaises(Killed):
                    self.act(line)
                intent = self.ledger()["keys"][line["key"]]["intent"]
                self.record(sid, access="private")
                if known:   # private with its audience known: the choice at the append gives another stream
                    d = audience._held_for_write()
                    d["sessions"][sid] = {"owners": ["member-1"], "members": ["member-1", "member-2"],
                                          "policyRev": int(records.read(sid).get("policyRev") or 0)}
                    audience._write_audiences(d)
                sminos.forget_caches()
                logs = self.logs()
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                self.assertIn("its reach changed as the channel was made", v["words"])
                [made] = self.named(name)
                self.assertEqual(made.id, intent["channel"], "it stands")
                self.assertEqual(self.requests_in(made), [], "no request under either stream")
                self.assertEqual(self.logs(), logs, "nothing written in any log")
                self.assertFalse(glob.glob(os.path.join(made.home, "log", "*")), "no stream file either")
                self.assertEqual(self.held(tid), [])
                self.record(sid, access="listed")

    def test_a_key_cut_before_its_registration_is_refused_once_another_key_made_the_name(self):
        tid, _, _ = self.placed_thread()
        other, _, _ = self.placed_thread()
        a, b = self.create("launch", tid), self.create("launch", other)
        with mock.patch.object(channels, "register", side_effect=Killed), self.assertRaises(Killed):
            self.act(a)
        self.assertIn("intent", self.ledger()["keys"][a["key"]])
        self.assertEqual(self.named("launch"), [], "not registered")
        code, [vb], err = self.act(b)
        self.assertEqual((code, vb["verdict"]), (0, "applied"), err)
        code, [va], err = self.act(a)
        self.assertEqual((code, va["verdict"]), (0, "refused"), err)
        self.assertIn("already answers to that name", va["words"])
        self.assertEqual([p.id for p in self.named("launch")], [vb["channel"]], "one channel answers to the name")
        code, out = self.cli("channel", "show", "launch")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.held(tid), [])

    def test_a_terminals_create_waits_for_the_doors_creation_lock_and_is_refused(self):
        tid, _, _ = self.placed_thread()
        other, _, _ = self.placed_thread()
        waiting, done, outcome = threading.Event(), [], []
        real_flock, real_register, real_die = sminos.flock_until, channels.register, sminos.die
        terminal, said = [], []

        def die(msg, code=sminos.EXIT_USAGE):   # the terminal's refusal kept, not written where the door's goes
            if threading.current_thread() in terminal:
                said.append(msg)
                raise SystemExit(code)
            real_die(msg, code)

        def flock_until(f, deadline, exclusive=True):
            if threading.current_thread() in terminal and f.name.endswith("channel-create.lock"):
                waiting.set()
            return real_flock(f, deadline, exclusive)

        def at_the_terminal():
            try:
                channels._create("launch", other, "")
                outcome.append(0)
            except SystemExit as e:
                outcome.append(e.code)
            finally:
                done.append(True)

        def register(*a, **k):   # the door's create holds the creation lock here
            t = threading.Thread(target=at_the_terminal)
            terminal.append(t)
            t.start()
            self.assertTrue(waiting.wait(30), "the terminal's create reached the creation lock")
            got = real_register(*a, **k)
            self.assertFalse(done, "it waits while the door holds the lock")
            return got
        with mock.patch.object(sminos, "flock_until", flock_until), mock.patch.object(channels, "register", register), \
                mock.patch.object(sminos, "die", die):
            code, [v], err = self.act(self.create("launch", tid))
            terminal[0].join(30)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual(outcome, [1], "refused once it had the lock")
        self.assertEqual(len(said), 1)
        self.assertIn("cannot create channel launch: launch#%s (channel) already answers" % v["channel"][:8], said[0])
        self.assertEqual([p.id for p in self.named("launch")], [v["channel"]])
        self.assertEqual(self.held(other), [], "no member of the door's channel by the terminal")

    def test_a_name_a_project_or_a_channel_with_a_member_answers_to_is_refused_in_create_words(self):
        tid, sid, _ = self.placed_thread()
        member, msid, _ = self.placed_thread()
        self.placed(member, msid, DESK)
        for name in ("app", "desk"):
            with self.subTest(name):
                before = sorted(p.id for p in sminos.known_logs())
                code, [v], err = self.act(self.create(name, tid))
                self.assertEqual((code, v["verdict"]), (0, "refused"), err)
                code, out = self.cli("channel", "create", name, tid)
                self.assertEqual(code, 1, out)
                self.assertIn("sminos: " + v["words"] + "\n", out, "channel create's words")
                self.assertIn("already answers to that name", v["words"])
                sminos.forget_caches()
                self.assertEqual(sorted(p.id for p in sminos.known_logs()), before, "nothing registered")
        self.assertEqual(self.held(tid), [])

    def test_a_second_delivery_over_its_channels_unreadable_registration_leaves_the_key_begun(self):
        tid, _, _ = self.placed_thread()
        line = self.create("launch", tid)
        with mock.patch.object(channels, "place", side_effect=Killed), self.assertRaises(Killed):
            self.act(line)
        cid = self.ledger()["keys"][line["key"]]["intent"]["channel"]
        reg = os.path.join(sminos.projects_root(), cid, "project.json")
        with open(reg, "rb") as f:
            good = f.read()
        with self.unreadable(reg):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertIn("left as it was", err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        with open(reg, "rb") as f:
            self.assertEqual(f.read(), good, "the registration as it was")
        self.assertEqual(self.held(tid), [])
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"], v["channel"]), (0, "applied", cid), err)

    def test_a_first_delivery_with_another_logs_registration_unreadable_registers_nothing(self):
        tid, _, _ = self.placed_thread()
        line = self.create("launch", tid)
        with self.unreadable(os.path.join(sminos.projects_root(), LOBBY, "project.json")):
            code, verdicts, err = self.act(line)
            self.assertEqual((code, verdicts), (1, []), err)
            self.assertEqual(self.named("launch"), [], "nothing registered")
        self.assertFalse(os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"],
                         "the key is left absent")

    def test_a_create_cut_after_a_pending_it_never_kept_then_carried_answers_the_statement(self):
        tid, sid, _ = self.placed_thread()
        line = self.create("launch", tid)
        with mock.patch.object(channels, "carry_due", return_value=[]):
            held = self.cut(line)
        self.assertEqual(held["verdict"], "pending")
        self.carry(held["channel"])
        before = self.logs()
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual((v["verdict"], v["channel"], v["request"], v["words"]),
                         ("applied", held["channel"], held["request"], "in launch"))
        self.assertEqual(self.logs(), before, "nothing appended")


    # ------------------------------------------------------------ the task review's findings (fix round 1)

    def hidden_member(self):
        """A member of desk whose live record is there, unreadable, and in no cache: (thread, record path)."""
        tid, sid, _ = self.placed_thread()
        self.placed(tid, sid, DESK)
        path = threads._human_path(tid)
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o600)
        threads._FILES.pop(path, None)
        channels._HELD.clear()
        sminos.forget_caches()
        return tid, path

    def test_a_member_behind_an_unreadable_record_at_the_plan_is_no_answer(self):
        tid, _, _ = self.placed_thread()
        member, path = self.hidden_member()
        line = self.create("desk", tid)
        code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"],
                         "the key is left absent")
        self.assertEqual(self.held(tid), [], "no second member")

    def test_a_member_behind_an_unreadable_record_under_the_creation_lock_is_no_answer(self):
        tid, _, _ = self.placed_thread()
        line = self.create("desk", tid)
        real, hidden = channels.create_apply, []

        def member_meanwhile(*a, **k):   # after the plan proved desk empty, before the lock is taken
            hidden.append(self.hidden_member())
            return real(*a, **k)
        with mock.patch.object(channels, "create_apply", member_meanwhile):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        self.assertEqual(self.held(tid), [], "no second member")
        os.chmod(hidden[0][1], 0o600)
        sminos.forget_caches()
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("already answers to that name", v["words"])


    # ------------------------------------------------------------ the branch review's findings

    def absent(self, line):
        return not (os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"])

    def test_a_create_whose_registration_is_gone_after_its_request_is_no_answer(self):
        """Cut after its first member's request, the registration then removed and nothing else: the request
        stands under the intent's channel id, so the create is not written again (K10: an incomplete
        registration is no answer)."""
        tid, _, _ = self.placed_thread()
        line = self.create("launch", tid)
        held = self.cut(line)
        cid, rid = held["channel"], held["request"]
        reg = os.path.join(sminos.projects_root(), cid, "project.json")
        with open(reg, "rb") as f:
            good = f.read()
        os.unlink(reg)
        sminos.forget_caches()
        code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(os.path.exists(reg), "not registered again")
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        with open(reg, "wb") as f:
            f.write(good)
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertTrue(same_but_words(v, held), (v, held))
        self.assertEqual([e["id"] for e in self.requests_in(self.chan(cid))], [rid], "one request")

    def test_a_seat_that_cannot_be_read_hides_no_name_from_create(self):
        """A seat with no cwd is its group's local project's only registration: unreadable, it is no proof that
        no log answers to that name."""
        tid, _, _ = self.placed_thread()
        path = sminos.meta_path("0f0f0f0f-0000-4000-8000-000000000001")
        sminos.write_json(path, {"alias": "x", "group": "scratch", "current": ""})
        sminos.forget_caches()
        self.assertIn("local-scratch", [p.id for p in self.named("scratch")])
        line = self.create("scratch", tid)
        os.chmod(path, 0)
        try:
            code, verdicts, err = self.act(line)
        finally:
            os.chmod(path, 0o600)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertTrue(self.absent(line), "the key is left absent")
        self.assertEqual([p.id for p in self.named("scratch")], ["local-scratch"], "no channel of that name")

    def test_a_seats_member_hidden_by_a_root_that_cannot_be_listed_is_no_answer(self):
        """The state root traversable and not listable: a glob of it finds no seat, so a seat's membership of
        desk would be missed and desk taken for memberless."""
        stid, ssid, _ = self.seat("w")
        self.placed(stid, ssid, DESK)
        tid, _, _ = self.placed_thread()
        line = self.create("desk", tid)
        home = os.environ["SMINOS_HOME"]
        os.chmod(home, 0o300)
        sminos.forget_caches()
        try:   # the plan called as serve calls it: a CLI call lists the root first, in its migration
            with self.assertRaises(doors.Unanswered):
                door.plan(line)
        finally:
            os.chmod(home, 0o700)
        self.assertEqual(self.held(tid), [], "no second first member")

    def test_a_kept_welcome_that_cannot_be_read_is_no_answer_and_one_without_channels_is_refused(self):
        tid, _, _ = self.placed_thread()
        path = audience.audiences_path()
        line = self.create("launch", tid)
        with self.unreadable(path):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertTrue(self.absent(line), "the key is left absent")
        audience.keep_capabilities([])
        line = self.create("launch", tid)
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"], v["words"]), (0, "refused", channels.CAPABILITY_REFUSAL), err)
        self.assertEqual(self.ledger()["keys"][line["key"]]["verdict"], v, "kept")


if __name__ == "__main__":
    unittest.main()
