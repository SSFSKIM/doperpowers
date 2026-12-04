#!/usr/bin/env python3
"""`sminos channel act`'s add, remove, pin and unpin through every interruption, and where the door gives no answer
(FV3's execution document, docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, K9 and K10; M2's
"Proves").

- Cuts (each a patch that raises where the process would have died): `remove`, `pin` and `unpin` cut after their
  effect make one; an act cut after its intent and before its effect makes it on the second delivery; an `add`
  kept `pending` and then carried answers `pending` again; one cut after a `pending` it never kept, then carried,
  answers what the statement says and appends nothing; one cut after its append and before its carrying answers
  `pending` and carries nothing; a queued request released into the log between the lookup's read of the log and
  of the queue is found by the second read; a `pin` cut after its event, then unpinned by someone else, its
  machine dropped from the directory and the capability gone, answers `applied` and leaves the unpin in force; an
  `add` whose thread ended between the deliveries answers `applied`, an older copy's `joined` with no thread stamp
  included (the statement found as the thread's own event).
- No answer (K10): a receipt, a project's log file, a project's registration (unreadable, or naming no project)
  or a thread's record (one that does not parse, or whose mode was cleared after a cached read) that is there and
  cannot be read where the answer may lie; a seat record that is no mapping blocks only a negative, a statement
  found elsewhere still answering; each leaves the key begun, exit 1, nothing appended and no `pending` printed;
  `channel show` over the same files still prints what it reads; a channel whose registration is there and cannot
  be read is not refused as unknown, its key left absent.
- The branch review's (K10): a queued request is found when the machine's identity cannot be read (its host name
  not its enrolled name); an org directory, or a kept welcome, there and unreadable is no answer, where one that
  reads and lacks the machine, or `channels`, is a kept refusal.

The acceptance is test_channel_act.py's; create's and retire's cuts are test_channel_act_create.py's and
test_channel_act_retire.py's.
Hermetic: channel_act_rig.Door.
Run: python3 -B sminos/tests/test_channel_act_recovery.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import sys
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from channel_act_rig import DESK, Door, Killed, channels, door, same_but_words, sminos, threads  # noqa: E402


# ------------------------------------------------------------ the cuts


class Cuts(Door):
    def test_remove_pin_and_unpin_cut_after_their_effect_make_one_effect(self):
        tid, sid, _ = self.placed_thread()
        self.placed(tid, sid, DESK)
        line = self.add(tid, "remove")
        held = self.cut(line)
        code, [v], _ = self.act(line)
        self.assertEqual((code, v), (0, held))
        self.assertEqual(len(self.requests(held["request"])), 1)
        self.assertEqual(self.held(tid), [])
        for op in ("pin", "unpin"):
            with self.subTest(op):
                line = self.pin("gamma", op)
                held = self.cut(line)
                before = len(self.envs())
                code, [v], _ = self.act(line)
                self.assertEqual((code, v), (0, held))
                self.assertEqual(len(self.envs()), before, "no second event")
        self.assertEqual([e["op"] for e in self.envs()], ["add", "remove"])

    def test_an_act_cut_after_its_intent_and_before_its_effect_makes_it_on_the_second_delivery(self):
        tid, sid, _ = self.placed_thread()
        for name, line, where in (("add", self.add(tid), "place"), ("pin", self.pin("beta"), "env")):
            with self.subTest(name):
                with mock.patch.object(channels, where, side_effect=Killed), self.assertRaises(Killed):
                    self.act(line)
                entry = self.ledger()["keys"][line["key"]]
                self.assertNotIn("verdict", entry)
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual(self.held(tid), [DESK])
        self.assertEqual(len([e for e in sminos.log_read(self.chan(DESK)) if e["kind"] == "channel-request"]), 1)
        self.assertEqual(len(self.envs()), 1)

    def test_an_add_kept_pending_and_then_carried_answers_pending_again(self):
        tid, sid, _ = self.placed_thread()
        line = self.add(tid)
        with mock.patch.object(channels, "carry_due", return_value=[]):   # its machine has not carried it yet
            code, first, _ = self.act(line)
        self.assertEqual((code, first[0]["verdict"]), (0, "pending"))
        self.carry(DESK)
        self.assertEqual(self.held(tid), [DESK], "carried by the machine's pass")
        code, again, _ = self.act(line)
        self.assertEqual((code, again), (0, first), "a kept verdict never changes")

    def test_an_add_cut_after_a_pending_it_never_kept_then_carried_answers_the_statement(self):
        tid, sid, _ = self.placed_thread()
        line = self.add(tid)
        with mock.patch.object(channels, "carry_due", return_value=[]):
            held = self.cut(line)
        self.assertEqual(held["verdict"], "pending")
        self.carry(DESK)
        before = self.disk()
        code, [v], _ = self.act(line)
        self.assertEqual((v["verdict"], v["request"], v["words"]), ("applied", held["request"], "in desk"))
        self.assertEqual({p: b for p, b in self.disk().items() if "/log/" in p},
                         {p: b for p, b in before.items() if "/log/" in p}, "nothing appended")

    def test_an_add_cut_after_its_append_and_before_its_carrying_answers_pending_and_carries_nothing(self):
        tid, sid, _ = self.placed_thread()
        line = self.add(tid)
        with mock.patch.object(channels, "carry_due", side_effect=Killed), self.assertRaises(Killed):
            self.act(line)
        rid = self.ledger()["keys"][line["key"]]["intent"]["request"]
        code, [v], _ = self.act(line)
        self.assertEqual((code, v["verdict"], v["request"]), (0, "pending", rid))
        self.assertEqual((self.statements(sid, rid), self.held(tid)), ([], []), "the door carried nothing")

    def test_a_queued_request_released_between_the_two_reads_is_found_by_the_second(self):
        tid, sid, _ = self.placed_thread()
        self.head_wait()
        line = self.add(tid)
        with mock.patch.object(channels, "carry_due", side_effect=Killed), self.assertRaises(Killed):
            self.act(line)
        rid = self.ledger()["keys"][line["key"]]["intent"]["request"]
        self.assertEqual([r["seq"] for r in self.requests(rid)], [None], "queued")
        real, real_files, released, c, logs_read = sminos.queued_events, channels._read_files, [], self.chan(DESK), []

        def files_read(paths, unread):
            logs_read.append(paths)
            return real_files(paths, unread)

        def queue_read(path):
            if logs_read and not released:   # the lookup's read of the queue, after its read of the log
                released.append(None)
                released[0] = sminos.release_queued(c, sminos.writer_id())
            return real(path)
        with mock.patch.object(sminos, "queued_events", queue_read), \
                mock.patch.object(channels, "_read_files", files_read):
            code, [v], err = self.act(line)
        self.assertTrue(released and released[0], "the release ran inside the lookup")
        self.assertEqual((code, v["verdict"], v["request"]), (0, "pending", rid), err)
        self.assertEqual([type(r["seq"]) for r in self.requests(rid)], [int], "one request stands, in the log")

    def head_wait(self):
        from test_channels_requests import rl10
        ident = rl10.cutover()
        sminos.mark_enrolled(ident["name"], ident["enrolled"])
        sminos.forget_caches()
        self.assertTrue(sminos.waits_for_head(self.chan(DESK), sminos.writer_id()))

    def test_a_pin_cut_after_its_event_then_undone_by_someone_else_answers_applied_and_leaves_the_unpin(self):
        line = self.pin("beta")
        held = self.cut(line)
        time.sleep(0.002)   # the merged log's order is by time: the unpin after the pin, never in its millisecond
        sminos.log_append(self.chan(DESK), "gamma/human", "channel-env", op="remove", machine="beta",
                          id=uuidlib.uuid4().hex)
        self.org(sminos.host_name(), "gamma")   # beta has left the directory
        from test_channels_requests import audience
        audience.keep_capabilities([])          # and the endpoint no longer serves channels
        sminos.forget_caches()
        before = self.disk()
        code, [v], _ = self.act(line)
        self.assertEqual((code, v), (0, held))
        self.assertEqual({p: b for p, b in self.disk().items() if "/log/" in p},
                         {p: b for p, b in before.items() if "/log/" in p}, "nothing appended")
        self.assertNotIn("beta", [m for m, *_ in self.pool()], "the unpin stays in force")

    def test_an_add_whose_thread_ended_between_the_deliveries_answers_applied(self):
        tid, sid, proc = self.placed_thread()
        line = self.add(tid)
        held = self.cut(line)
        self.ended_by_its_process(sid, proc)
        self.assertTrue(threads.record_ended(threads.get(tid)))
        code, [v], _ = self.act(line)
        self.assertEqual(code, 0)
        self.assertTrue(same_but_words(v, held), (v, held))

    def test_an_add_whose_thread_ended_with_an_unstamped_joined_answers_applied_from_its_own_events(self):
        """The statement is found as the thread's own event (its record's sessions, this machine's writer), as
        `channel add` finds it (_answer_of_record), where no stamped `joined` or visible row says whose it is."""
        tid, sid, proc = self.placed_thread()
        line = self.add(tid)
        held = self.cut(line)
        self.ended_by_its_process(sid, proc)
        path = sminos.writer_path(self.p, sminos.writer_id(sid))
        with open(path) as f:
            events = [json.loads(x) for x in f if x.strip()]
        with open(path, "w") as f:   # an older copy's `joined`, with no thread stamp
            f.write("".join(json.dumps({k: v for k, v in e.items() if not (e["kind"] == "joined" and k == "thread")})
                            + "\n" for e in events))
        sminos.forget_caches()
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertTrue(same_but_words(v, held), (v, held))


# ------------------------------------------------------------ no answer (K10)


class NoAnswer(Door):
    def begun_after(self, carried=True):
        """An add whose key is begun, its request appended (and carried, or not): (line, thread, session, rid)."""
        tid, sid, _ = self.placed_thread()
        line = self.add(tid)
        if carried:
            self.cut(line)
        else:
            with mock.patch.object(channels, "carry_due", side_effect=Killed), self.assertRaises(Killed):
                self.act(line)
        return line, tid, sid, self.ledger()["keys"][line["key"]]["intent"]["request"]

    def assert_unanswered(self, line, before):
        code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), "no pending printed, nothing at all")
        self.assertIn("left as it was", err)
        self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        after = {p: b for p, b in self.disk().items() if "/log/" in p}
        self.assertEqual(after, {p: before.get(p) for p in after}, "nothing appended (the unreadable file aside)")

    def assert_shown(self, rid):
        code, out = self.cli("channel", "show", "desk", "--json")
        self.assertEqual(code, 0, out)
        shown, _ = json.JSONDecoder().raw_decode(out)   # a warning about the unreadable file may follow it
        self.assertIn(rid, [r["id"] for r in shown["requests"]], "show prints what it could read")

    def test_a_request_whose_receipt_cannot_be_read_leaves_the_key_begun(self):
        line, _, _, rid = self.begun_after()
        before = self.disk()
        # Write-only: a second request's own append could still write its receipt, so only the lookup's read stops it.
        with self.unreadable(sminos.receipt_path(self.chan(DESK), sminos.writer_id()), 0o200):
            self.assert_unanswered(line, before)
            self.assert_shown(rid)

    def test_a_request_whose_statement_may_lie_in_an_unreadable_file_leaves_the_key_begun(self):
        line, tid, sid, rid = self.begun_after()
        before = self.disk()
        with self.unreadable(sminos.writer_path(self.p, sminos.writer_id(sid))):
            self.assert_unanswered(line, before)
            self.assert_shown(rid)

    def test_a_request_whose_threads_project_registration_cannot_be_read_leaves_the_key_begun(self):
        """Not carried yet: no statement, and the log one would be in is the thread's project's, which
        known_projects leaves out for a registration it cannot read."""
        line, tid, sid, rid = self.begun_after(carried=False)
        before = self.disk()
        with self.unreadable(os.path.join(self.p.home, "project.json")):
            self.assert_unanswered(line, before)

    def test_a_request_whose_threads_record_cannot_be_read_leaves_the_key_begun(self):
        line, tid, sid, rid = self.begun_after(carried=False)
        path = threads._human_path(tid)
        with open(path, "rb") as f:
            good = f.read()
        before = self.disk()
        with open(path, "w") as f:
            f.write("{")
        try:
            self.assert_unanswered(line, {p: b for p, b in before.items() if p != path})
            self.assert_shown(rid)
        finally:
            with open(path, "wb") as f:
                f.write(good)

    def test_a_registration_that_reads_but_names_no_project_forbids_a_negative(self):
        """The statement's project's registration replaced with `{}`: it parses, and names no log."""
        line, _, _, _ = self.begun_after()
        reg = os.path.join(self.p.home, "project.json")
        with open(reg, "rb") as f:
            good = f.read()
        before = self.disk()
        with open(reg, "w") as f:
            f.write("{}")
        try:
            self.assert_unanswered(line, before)
        finally:
            with open(reg, "wb") as f:
                f.write(good)

    def test_a_threads_record_whose_mode_was_cleared_after_a_cached_read_is_no_answer(self):
        line, tid, _, _ = self.begun_after(carried=False)
        self.assertIsNotNone(threads.get(tid))   # its record cached in this process, by its stat
        before = self.disk()
        with self.unreadable(threads._human_path(tid)):
            sminos.forget_caches()
            self.assert_unanswered(line, before)

    def test_the_lookup_reads_the_log_from_disk_never_a_cache_that_outlived_its_readability(self):
        far_t, far_s, _ = self.far("faraway", chans=())
        theirs = self.remote(DESK, "add", far_s, far_t)
        c = self.chan(DESK)
        channels.requests_of(c)   # the log's files cached, by their stat
        path = sminos.writer_path(c, theirs["writer"])
        with self.unreadable(path):
            sminos.forget_caches()
            with self.assertRaises(sminos.PositionsUnread):
                channels.find_request(c, uuidlib.uuid4().hex)

    def test_a_seat_record_that_is_no_mapping_blocks_only_a_negative(self):
        """An add applied to a seat, cut before its verdict is kept, the seat's record then replaced by `[]`: the
        statement found in the log still answers. The door's apply is called as serve calls it: a CLI call would
        stop first in the migration, which takes every seat record for a mapping (as it did before this branch)."""
        tid, sid, _ = self.seat("w")
        line = self.add(tid)
        held = self.cut(line)
        self.assertEqual(held["verdict"], "applied")
        intent = self.ledger()["keys"][line["key"]]["intent"]
        with open(sminos.meta_path(tid), "w") as f:
            f.write("[]")
        sminos.forget_caches()
        with self.assertRaises(sminos.PositionsUnread):
            threads.get_strictly(tid)
        got = door.apply(line, intent, True)
        self.assertTrue(same_but_words({**{k: held[k] for k in ("v", "key", "act")}, **got}, held), (got, held))

    def test_a_channel_whose_registration_cannot_be_read_is_not_refused_as_unknown(self):
        tid, _, _ = self.placed_thread()
        line = self.add(tid)
        reg = os.path.join(sminos.projects_root(), DESK, "project.json")
        with self.unreadable(reg):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertFalse(os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"],
                         "the key is left absent")
        code, [v], _ = self.act(line)
        self.assertEqual(v["verdict"], "applied", "decided afresh once it reads")



# ------------------------------------------------------------ the branch review's findings


class Review(Door):
    def absent(self, line):
        return not (os.path.exists(self.ledger_path()) and line["key"] in self.ledger()["keys"])

    def test_a_queued_request_is_found_when_the_machines_identity_cannot_be_read(self):
        """A remove queued behind its writer's head and cut before its verdict is kept; the identity file then
        unreadable on a machine whose host name is not its enrolled name: the lookup finds the queued request in
        the queue's files whatever the identity says, and no second request is written under its id."""
        tid, sid, _ = self.placed_thread()
        self.placed(tid, sid, DESK)
        Cuts.head_wait(self)
        line = self.add(tid, "remove")
        held = self.cut(line)
        rid = held["request"]
        self.assertEqual([r["seq"] for r in self.requests(rid)], [None], "queued")
        from test_channels_requests import rl10
        with self.unreadable(rl10.identity_path()), mock.patch.dict(os.environ, {"DAEMON_HOST": "otherhost"}):
            sminos.forget_caches()
            code, verdicts, err = self.act(line)
        sminos.forget_caches()
        self.assertEqual(len(self.requests(rid)), 1, "no second request of the id")
        self.assertEqual([p for p in self.disk() if "otherhost" in p], [], "nothing written under the host name")
        self.assertEqual(code, 0, err)
        self.assertTrue(same_but_words(verdicts[0], held), (verdicts, held))

    def test_an_org_directory_that_cannot_be_read_is_no_answer_for_a_pin(self):
        """Unreadable, or no directory's shape: no proof that the machine is not listed (K10). One that reads and
        lacks the machine is a kept refusal."""
        path = os.path.join(os.environ["SMINOS_HOME"], "daemon", "org.json")
        with open(path, "rb") as f:
            good = f.read()
        for how in ("unreadable", "malformed"):
            with self.subTest(how):
                line, before = self.pin("beta"), self.envs()
                if how == "unreadable":
                    os.chmod(path, 0)
                else:
                    with open(path, "w") as f:
                        f.write("[]")
                try:
                    code, verdicts, err = self.act(line)
                finally:
                    os.chmod(path, 0o600)
                    with open(path, "wb") as f:
                        f.write(good)
                self.assertEqual((code, verdicts), (1, []), err)
                self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
                self.assertEqual(self.envs(), before, "nothing written")
                sminos.forget_caches()
                code, [v], err = self.act(line)
                self.assertEqual((code, v["verdict"]), (0, "applied"), err)
                self.act(self.pin("beta", "unpin"))
        line = self.pin("zeta")
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("no machine zeta is listed", v["words"])

    def test_a_kept_welcome_that_cannot_be_read_is_no_answer_for_a_request_or_a_pin(self):
        from test_channels_requests import audience
        tid, sid, _ = self.placed_thread()
        for line in (self.add(tid), self.pin("beta")):
            with self.subTest(line["act"]):
                with self.unreadable(audience.audiences_path()):
                    code, verdicts, err = self.act(line)
                self.assertEqual((code, verdicts), (1, []), err)
                self.assertNotIn("verdict", self.ledger()["keys"][line["key"]], "the key stays begun")
        self.assertEqual((self.held(tid), self.envs()), ([], []), "nothing written")
        audience.keep_capabilities([])
        line = self.add(tid)
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"], v["words"]), (0, "refused", channels.CAPABILITY_REFUSAL), err)


if __name__ == "__main__":
    unittest.main()
