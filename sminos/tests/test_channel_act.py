#!/usr/bin/env python3
"""`sminos channel act`, the door of the owner's channel acts (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1 to §4, K1 to K10; M2's "Proves").

- Acceptance (A1, A3, A5 for what M2 serves): a session refused before standard input is read, nothing written;
  `add`, `remove`, `pin` and `unpin` each applied once under its key, the same line again answering the first
  verdict and writing nothing; an `add` cut after its effect and before its verdict is kept, delivered again,
  making one request and one statement and answering `applied` with the same channel and request, the ledger
  holding the intent on disk before the request's first write; the same with the request aged past its lifetime
  between the deliveries.
- Cuts (each a patch that raises where the process would have died): `remove`, `pin` and `unpin` cut after their
  effect make one; an act cut after its intent and before its effect makes it on the second delivery; an `add`
  kept `pending` and then carried answers `pending` again; one cut after a `pending` it never kept, then carried,
  answers what the statement says and appends nothing; one cut after its append and before its carrying answers
  `pending` and carries nothing; a queued request released into the log between the lookup's read of the log and
  of the queue is found by the second read; a `pin` cut after its event, then unpinned by someone else, its
  machine dropped from the directory and the capability gone, answers `applied` and leaves the unpin in force; an `add` whose thread ended
  between the deliveries answers `applied`, an older copy's `joined` with no thread stamp included (the statement
  found as the thread's own event).
- No answer (K10): a receipt, a project's log file, a project's registration (unreadable, or naming no project)
  or a thread's record (one that does not parse, or whose mode was cleared after a cached read) that is there and
  cannot be read where the answer may lie; a seat record that is no mapping blocks only a negative, a statement
  found elsewhere still answering leaves the key begun, exit 1, nothing appended and no `pending` printed; `channel show` over
  the same files still prints what it reads; a channel whose registration is there and cannot be read is not
  refused as unknown, its key left absent.
- The rest of §2: a thread on another machine answers `pending` with the id of the one request, which `channel show
  --json` lists with `mine` true; a key sent with another line is `key-reused` and the ledger's bytes do not
  change; `create` and `retire` refused and kept nowhere until M3; a call with a malformed line applies none; a
  ledger that cannot be read, or of `v` 2, exits 1; a busy lock exits 75. Standard output holds verdict lines
  alone, and every verdict validates against the published set's schema.

The ledger's own table is test_doors.py's; the set's, test_channel_act_contract.py's.
Hermetic: test_channels_roster.Pooled (test_threads.Machine, cut over to an endpoint that is never run, its kept
welcome listing `channels`, an org directory of five machines).
Run: python3 -B sminos/tests/test_channel_act.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import fcntl
import glob
import io
import json
import os
import sys
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_channels_roster import DESK, Pooled, channels, sminos, threads  # noqa: E402
from test_threads import Killed  # noqa: E402
import sheet_schema  # noqa: E402
import sminos_channel_act as door  # noqa: E402
import sminos_doors as doors  # noqa: E402

with open(os.path.join(os.path.dirname(HERE), "types", "channel-act", "schema", "verdict.schema.json")) as _f:
    VERDICT = json.load(_f)


class Stdin:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def isatty(self):
        return False


class Unread:
    """A standard input that fails the test if it is read."""

    @property
    def buffer(self):
        raise AssertionError("standard input was read")

    def isatty(self):
        return False


class Door(Pooled):
    """Pooled, with the door run in this process as the person at the machine."""

    def key(self):
        return str(uuidlib.uuid4())

    def add(self, tid, op="add", key=None):
        return {"v": 1, "key": key or self.key(), "act": op, "channel": DESK, "thread": tid}

    def pin(self, machine, op="pin", key=None):
        return {"v": 1, "key": key or self.key(), "act": op, "channel": DESK, "machine": machine}

    def act(self, *lines, stdin=None, session=None):
        """The door, one call: (exit, [verdict], standard error). Every standard output line is a verdict, and each
        validates against the published schema."""
        data = "".join(json.dumps(x) + "\n" for x in lines).encode()
        out, err = io.StringIO(), io.StringIO()
        env = {"CLAUDE_CODE_SESSION_ID": session} if session else {}
        here = os.getcwd()
        os.chdir(self.root)
        try:
            with mock.patch.dict(os.environ, env), mock.patch.object(sys, "stdin", stdin or Stdin(data)), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                try:
                    sminos.main(["channel", "act"])
                    code = 0
                except SystemExit as e:
                    code = e.code or 0
        finally:
            os.chdir(here)
            sminos.forget_caches()
        verdicts = [json.loads(x) for x in out.getvalue().splitlines()]
        for v in verdicts:
            self.assertEqual(sheet_schema.errors(VERDICT, v), [], v)
            self.assertEqual(list(v), [k for k in door.ORDER if k in v], "the door's order")
        return code, verdicts, err.getvalue()

    def cut(self, *lines):
        """The door run until it would keep its first applied verdict, where it dies: the verdict it had in hand."""
        held = []

        def keep(self_, key, verdict, *a):
            held.append(verdict)
            raise Killed()
        with mock.patch.object(doors.Door, "keep", keep), self.assertRaises(Killed):
            self.act(*lines)
        sminos.forget_caches()
        return held[0]

    def ledger_path(self):
        return os.path.join(os.environ["SMINOS_HOME"], "doors", "channel-act", "ledger.json")

    def ledger(self):
        with open(self.ledger_path()) as f:
            return json.load(f)

    def disk(self):
        """What an act may write: every log, queue and receipt file of every log here, the thread records and the
        door's ledger, each with its bytes. A file a test made unreadable (mode 0) cannot be written either, and is
        left out."""
        home, out = os.environ["SMINOS_HOME"], {}
        for pattern in ("projects/*/log/*.jsonl", "projects/*/queued/*.jsonl", "projects/*/receipts/*.jsonl",
                        "threads/*.json", "threads/ended/*.json", "doors/channel-act/ledger.json"):
            for path in glob.glob(os.path.join(home, pattern)):
                try:
                    with open(path, "rb") as f:
                        out[path] = f.read()
                except PermissionError:
                    pass
        return out

    def requests(self, rid):
        """The requests of that id in the channel's log and in this machine's queue."""
        sminos.forget_caches()
        return [r for r in channels.requests_of(self.chan(DESK))[1] if r["id"] == rid]

    def statements(self, sid, rid):
        return [s for s in self.own(sid) if s["kind"] == "channels" and (s.get("answers") or {}).get("id") == rid]

    def placed_thread(self):
        """A live thread of this machine, not in the channel: (thread, session, process)."""
        return self.human()

    @contextlib.contextmanager
    def unreadable(self, path, mode_while=0):
        mode = os.stat(path).st_mode & 0o777
        os.chmod(path, mode_while)
        try:
            yield
        finally:
            os.chmod(path, mode)


def same_but_words(a, b):
    return {k: v for k, v in a.items() if k != "words"} == {k: v for k, v in b.items() if k != "words"}


# ------------------------------------------------------------ the acceptance, for M2's acts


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
        for name, line in (("add", self.add(tid)), ("remove", self.add(tid, "remove")),
                           ("pin", self.pin("beta")), ("unpin", self.pin("beta", "unpin"))):
            with self.subTest(name):
                code, first, err = self.act(line)
                self.assertEqual(code, 0, err)
                self.assertEqual(first[0]["verdict"], "applied", first)
                self.assertEqual(first[0]["channel"], DESK)
                before = self.disk()
                code, again, _ = self.act(line)
                self.assertEqual((code, again), (0, first))
                self.assertEqual(self.disk(), before, "the second run writes nothing")
        adds = [e for e in sminos.log_read(self.chan(DESK)) if e["kind"] == "channel-request"]
        self.assertEqual([e["op"] for e in adds], ["add", "remove"], "one request each")
        self.assertEqual([e["op"] for e in self.envs()], ["add", "remove"], "one pin event each")
        self.assertEqual(self.held(tid), [])

    def envs(self):
        sminos.forget_caches()
        return [e for e in sminos.log_read(self.chan(DESK)) if e["kind"] == "channel-env"]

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
                before = len(Acceptance.envs(self))
                code, [v], _ = self.act(line)
                self.assertEqual((code, v), (0, held))
                self.assertEqual(len(Acceptance.envs(self)), before, "no second event")
        self.assertEqual([e["op"] for e in Acceptance.envs(self)], ["add", "remove"])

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
        self.assertEqual(len(Acceptance.envs(self)), 1)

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
        real, released = sminos.queued_operators, []

        def queue_read(project, paths=None):
            if paths is not None and not released:   # the lookup's read of the queue: the release lands first
                released.append(sminos.release_queued(project, sminos.writer_id()))
            return real(project, paths)
        with mock.patch.object(sminos, "queued_operators", queue_read):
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

    def test_create_and_retire_are_refused_and_kept_nowhere_until_m3(self):
        tid, sid, _ = self.placed_thread()
        lines = [{"v": 1, "key": self.key(), "act": "create", "name": "launch", "thread": tid},
                 {"v": 1, "key": self.key(), "act": "retire", "thread": tid, "session": sid}]
        code, verdicts, _ = self.act(*lines)
        self.assertEqual((code, [v["verdict"] for v in verdicts]), (0, ["refused", "refused"]))
        self.assertFalse(os.path.exists(self.ledger_path()), "no key kept")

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
