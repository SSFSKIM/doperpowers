#!/usr/bin/env python3
"""What became of a notice (child B10 of docs/doperpowers/specs/2026-11-27-task-board-design.md; its execution
document docs/doperpowers/plans/2026-12-06-task-board-b10-delivered.md, M1's Proves, §53), against the test engine:

- the sending's event: board_notice's two values as before, board_notice_event's third; the sent record's `event`,
  a stream's suffix kept, none where the event had no sequence, none on a `none` or a `tell`, the record otherwise
  as it was;
- the readers' `delivery`, row by row of §53's table, a receipt winning over the sending's answer;
- owed, then delivered by the daemon's pass with the receipt's time, the store byte for byte what it was;
- a reader with the delivery lock and the store's lock both held;
- what the delivery record proves believed first (a retired session's settlement, a revocation's mark across a
  gap), and `owed` only where this machine can judge it, asked of the sending's own project and session;
- a receipts file that does not read;
- `sminos task show`'s lines, the readers' `set` and `delivery`, `waiting`'s rows as they were;
- the receipt written after the settlement, never before;
- an older sminos (the set's version 9, taken from git) over a store whose sendings name events, and delivering one;
- nothing else moved: each act's text, verdict and store against the older module's, `event` apart.
The receipt at each place a notice leaves the debt is test_notice.py's (Receipts).

Hermetic: test_wake.Engine (HOME, SMINOS_HOME and the engine's state temporary, the engine first on PATH and
checked to be), through test_tasks_telling.Board.
Run: python3 -B sminos/tests/test_task_delivery.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_tasks_telling import SCRIPTS, Board, sminos, tasks  # noqa: E402
import sheet_schema  # noqa: E402

SET = os.path.join(os.path.dirname(HERE), "types", "tasks")
HUMAN = "testhost/human"
NO_OUTCOME = {"delivered": 0, "pending": 1, "outcomes": []}   # a delivery that gave nothing for the event
OLD_SMINOS = "3cc2887b5"   # main where this child merges: its tasks' module implements the set's version 9


def schema(name):
    with open(os.path.join(SET, "schema", name + ".schema.json")) as f:
        return json.load(f)


class Delivery(Board):
    def read(self, tid="t1", n=0):
        """The outcome as `show --json` gives it."""
        return json.loads(self.ok("show", tid, "--json"))["task"]["outcomes"][n]

    def shown_line(self, tid="t1"):
        return next(x.strip() for x in self.ok("show", tid).splitlines() if x.strip().startswith("a notice to "))

    def head(self, tid="t1", n=0):
        """What `show` prints of the sending before what became of it."""
        send = self.outcome(tid, n)["send"]
        return "a notice to [%s] %s: " % (send["session"][:8],
                                          "for the live alone" if send["liveOnly"] else "that may wake")

    def owed_comment(self, sid=None, text="which one?", tid="t1"):
        """A comment on `tid` whose notice sminos answered `owed`: the sender's own pass stood in to give nothing."""
        if sid is None:
            sid, _, _ = self.asked()
        with mock.patch.object(sminos, "deliver_next", return_value=NO_OUTCOME):
            self.act("comment", tid, text)
        return sid

    def set_send(self, tid="t1", n=0, **fields):
        st = self.store()
        st["tasks"][tid]["outcomes"][n]["send"].update(fields)
        tasks._replace(st)

    def remote(self):
        """A session whose row in the project is another machine's."""
        sid = str(uuidlib.uuid4())
        w = "elsewhere/%s" % sid
        sminos.log_append(self.p, w, "joined", session=sid, alias="far", name_source="user", machine="elsewhere",
                          cwd="/w", worktree="", role="", seat="", by="", session_kind="interactive",
                          thread=str(uuidlib.uuid4()))
        sminos.forget_caches()
        return sid

    def record_path(self, sid):
        return os.path.join(self.p.home, "delivered", sid + ".json")

    def write(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data if isinstance(data, bytes) else json.dumps(data).encode())
        sminos.forget_caches()


# ------------------------------------------------------------ the sending's event (T1)


class TheEvent(Delivery):
    def test_board_notice_answers_two_values_and_board_notice_event_three(self):
        sid, _, _ = self.live()
        got = sminos.board_notice(sid, self.p.id, "two values", True)
        self.assertEqual(got, ("sent", "sent"))
        how, answer, event = sminos.board_notice_event(sid, self.p.id, "three values", True)
        [e] = [x for x in self.notices() if x["text"] == "three values"]
        self.assertEqual((how, answer, event), ("sent", "sent", {"writer": e["writer"], "seq": e["seq"]}))
        self.assertEqual(sminos.board_notice_event(sid, str(uuidlib.uuid4()), "nowhere", True),
                         ("none", "not-addressable", None))

    def test_a_sent_notice_records_its_event_and_the_record_is_otherwise_as_it_was(self):
        self.asked()
        self.act("done", "t1@1")
        [e] = self.notices()
        sent = self.outcome("t1")["send"]
        self.assertEqual(set(sent), {"state", "how", "at", "session", "agent", "liveOnly", "project", "answer",
                                     "event"}, "the record as it was, and `event`")
        self.assertEqual((sent["answer"], sent["event"]), ("sent", {"writer": e["writer"], "seq": e["seq"]}))

    def test_an_owed_notices_event_is_recorded(self):
        self.owed_comment()
        [e] = self.notices()
        send = self.outcome()["send"]
        self.assertEqual((send["answer"], send["event"]), ("owed", {"writer": e["writer"], "seq": e["seq"]}))

    def test_a_streams_suffix_is_kept(self):
        sid, _, _ = self.asked()
        real = sminos.log_append

        def suffixed(project, writer, kind, **fields):
            got = real(project, writer, kind, **fields)
            return dict(got, writer=got["writer"] + "~0123456789abcdef") if fields.get("notice") else got
        with mock.patch.object(sminos, "log_append", side_effect=suffixed), \
                mock.patch.object(sminos, "deliver_next", return_value=NO_OUTCOME):
            self.act("comment", "t1", "on a stream")
        self.assertEqual(self.outcome()["send"]["event"]["writer"], HUMAN + "~0123456789abcdef")

    def test_an_event_with_no_sequence_yet_records_none_and_reads_as_today(self):
        sid, _, _ = self.asked()
        real = sminos.log_append

        def waiting(project, writer, kind, **fields):
            got = real(project, writer, kind, **fields)
            return dict(got, seq=None) if fields.get("notice") else got
        with mock.patch.object(sminos, "log_append", side_effect=waiting):
            self.act("comment", "t1", "waits for its head")
        send = self.outcome()["send"]
        self.assertEqual(send["answer"], "owed")
        self.assertNotIn("event", send)
        self.assertIsNone(self.read()["delivery"])
        self.assertEqual(self.shown_line(), self.head() + "owed")

    def test_a_none_records_no_event(self):
        sid, _ = self.session()
        self.assign(sid)
        self.act("done", "t1")
        send = self.outcome()["send"]
        self.assertEqual(send["state"], "none")
        self.assertNotIn("event", send)
        self.assertIsNone(self.read()["delivery"])

    def test_a_tell_records_no_event_and_has_no_delivery(self):
        sid, _, _ = self.asked(agent=True)
        standin = self.bridge(sid, results={"tell": {"sent": True}})
        self.act("done", "t1")
        self.assertTrue(self.told(standin))
        send = self.outcome()["send"]
        self.assertEqual((send["how"], send["answer"]), ("tell", "queued"))
        self.assertNotIn("event", send)
        self.assertIsNone(self.read()["delivery"], "a tell's record: nothing later confirms it (T7)")


# ------------------------------------------------------------ the rule, row by row (§53, T4 to T7)


SESSION = "5eed0000-0000-4000-8000-0000000000a1"
PROJECT = "1c0de000-0000-5000-8000-0000000000aa"
EVENT = {"writer": HUMAN, "seq": 412}


def sending(**more):
    return {"send": dict({"state": "sent", "how": "notice", "at": "2026-12-06T14:00:00.000Z", "session": SESSION,
                          "agent": None, "liveOnly": True, "project": PROJECT, "answer": "owed", "event": EVENT},
                         **more)}


class Rule(unittest.TestCase):
    def judged(self, o, receipts=None, debt=None):
        asked = []

        def got_receipts(project, session):
            asked.append(("receipts", project, session))
            return receipts or {}

        def got_debt(project, session, writer, seq, memo=None):
            asked.append(("debt", project, session, writer, seq))
            return debt
        with mock.patch.object(sminos, "notice_receipts", side_effect=got_receipts), \
                mock.patch.object(sminos, "notice_debt", side_effect=got_debt):
            return tasks.delivery_of(o), asked

    def receipt(self, outcome, at="2026-12-06T14:02:00.000Z"):
        return {HUMAN: {"412": {"outcome": outcome, "at": at}}}

    def test_each_row(self):
        at = "2026-12-06T14:02:00.000Z"
        rows = [
            ("no send", {"send": None}, None, None, None),
            ("due", {"send": {"state": "due", "since": at}}, None, None, None),
            ("none", {"send": {"state": "none", "at": at, "why": "log-refused"}}, None, None, None),
            ("tell", sending(how="tell", answer="queued"), self.receipt("sent"), "settled", None),
            ("receipt sent", sending(), self.receipt("sent"), None, {"state": "delivered", "at": at, "answer": "sent"}),
            ("receipt sent?", sending(), self.receipt("sent?"), None,
             {"state": "delivered", "at": at, "answer": "sent?"}),
            ("receipt woken", sending(), self.receipt("woken"), None, {"state": "woken", "at": at, "answer": "woken"}),
            ("receipt woken?", sending(), self.receipt("woken?"), None,
             {"state": "woken", "at": at, "answer": "woken?"}),
            ("receipt recorded", sending(), self.receipt("recorded"), None,
             {"state": "not-delivered", "at": at, "answer": "recorded"}),
            ("receipt refused", sending(), self.receipt("refused-revoked"), None,
             {"state": "not-delivered", "at": at, "answer": "refused-revoked"}),
            ("answer sent", sending(answer="sent"), None, "owed",
             {"state": "delivered", "at": "2026-12-06T14:00:00.000Z", "answer": "sent"}),
            ("answer woken?", sending(answer="woken?"), None, None,
             {"state": "woken", "at": "2026-12-06T14:00:00.000Z", "answer": "woken?"}),
            ("answer sent, no event", sending(answer="sent", event=None), None, None,
             {"state": "delivered", "at": "2026-12-06T14:00:00.000Z", "answer": "sent"}),
            ("owed, no event", sending(event=None), None, "owed", None),
            ("owed, an event that does not read", sending(event={"writer": HUMAN, "seq": 0}), None, "owed", None),
            ("owed, a writer that is no string", sending(event={"writer": 7, "seq": 3}), None, "owed", None),
            ("settled, no receipt", sending(), None, "settled", {"state": "unknown", "at": None, "answer": None}),
            ("not settled", sending(), None, "owed", {"state": "owed", "at": None, "answer": "owed"}),
            ("held, not settled", sending(answer="held:mode"), None, "owed",
             {"state": "owed", "at": None, "answer": "held:mode"}),
            ("not judged", sending(), None, None, None),
        ]
        for what, o, receipts, debt, want in rows:
            with self.subTest(what):
                if what == "owed, no event":
                    o["send"].pop("event")
                got, _ = self.judged(o, receipts, debt)
                self.assertEqual(got, want)

    def test_a_receipt_wins_over_the_sendings_answer(self):
        got, _ = self.judged(sending(answer="owed"), self.receipt("sent"), "owed")
        self.assertEqual(got["state"], "delivered")
        got, _ = self.judged(sending(answer="sent"), self.receipt("recorded"), None)
        self.assertEqual(got["state"], "not-delivered")

    def test_what_is_asked_is_the_sendings_own_project_and_session(self):
        _, asked = self.judged(sending(), None, "owed")
        self.assertEqual(asked, [("receipts", PROJECT, SESSION), ("debt", PROJECT, SESSION, HUMAN, 412)])

    def test_one_memo_asks_each_sessions_receipts_once(self):
        memo = {}
        with mock.patch.object(sminos, "notice_receipts", return_value={}) as r, \
                mock.patch.object(sminos, "notice_debt", return_value="owed"):
            for n in range(3):
                tasks.delivery_of(sending(event={"writer": HUMAN, "seq": 412 + n}), memo)
            tasks.delivery_of(sending(session="5eed0000-0000-4000-8000-0000000000a2"), memo)
        self.assertEqual(r.call_count, 2)


# ------------------------------------------------------------ owed, then delivered (C.c)


class OwedThenDelivered(Delivery):
    def test_the_daemons_pass_delivers_it_and_the_store_is_byte_for_byte_what_it_was(self):
        sid, _, received = self.asked()
        self.owed_comment(sid)
        self.assertEqual(self.outcome()["send"]["answer"], "owed")
        self.assertEqual(self.read()["delivery"], {"state": "owed", "at": None, "answer": "owed"})
        self.assertEqual(self.shown_line(), self.head() + "owed")
        with open(tasks.state_path(), "rb") as f:
            before = f.read()
        self.assertEqual(self.received(received), [])
        self.tick()
        self.assertEqual(len(self.received(received)), 1, "the daemon pushed it")
        with open(tasks.state_path(), "rb") as f:
            self.assertEqual(f.read(), before, "nothing of a delivery writes the store; its seq unmoved")
        [e] = self.notices()
        r = sminos.notice_receipts(self.p.id, sid)[e["writer"]][str(e["seq"])]
        self.assertEqual(self.read()["delivery"], {"state": "delivered", "at": r["at"], "answer": "sent"})
        self.assertEqual(self.shown_line(), self.head() + "delivered %s" % tasks.local_time(r["at"]))

    def test_a_reader_takes_no_lock(self):
        sid, _, _ = self.asked()
        self.owed_comment(sid)
        held = []
        for path in (os.path.join(self.p.home, "delivered", sid + ".lock"), os.path.join(tasks.tasks_dir(), ".lock")):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            f = open(path, "a")
            fcntl.flock(f, fcntl.LOCK_EX)
            held.append(f)
        try:
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
            got = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, "sminos.py"), "task", "show", "t1",
                                  "--json"], capture_output=True, text=True, env=env, timeout=20)
        finally:
            for f in held:
                f.close()
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(json.loads(got.stdout)["task"]["outcomes"][0]["delivery"]["state"], "owed")


# ------------------------------------------------------------ what the record proves, and who can judge (T4)


class Judged(Delivery):
    def test_a_notice_settled_at_a_retirement_by_an_older_module_reads_unknown_once_the_row_is_gone(self):
        sid, proc, _ = self.asked()
        self.owed_comment(sid)
        [e] = self.notices()
        with sminos.flocked(sminos.project_path(self.p, "delivered", sid + ".lock")):
            sminos.delivered_settle(self.p, sid, e["writer"], e["seq"])   # as an older module settles: no receipt
        self.end(proc)
        sminos.lifecycle(self.p, sid, "retired", by="", reason="ended")
        sminos.forget_caches()
        self.assertIsNone(sminos.member_row(self.p, sid), "its row gone")
        self.assertEqual(self.read()["delivery"], {"state": "unknown", "at": None, "answer": None})
        self.assertEqual(self.shown_line(), self.head() + "no longer owed; what became of it was not kept")

    def test_a_revocations_mark_across_a_gap_reads_unknown_before_it_closes_and_after(self):
        sid, _, _ = self.asked()
        with mock.patch.object(sminos, "deliver_next", return_value=NO_OUTCOME):
            ahead = sminos.board_notice_event(sid, self.p.id, "an earlier one, still owed", True)[2]
        self.owed_comment(sid)
        e = self.outcome()["send"]["event"]
        self.assertEqual(e["seq"], ahead["seq"] + 1)
        self.write(self.record_path(sid), {e["writer"]: {"settled": ahead["seq"] - 1, "pending": None, "attempts": 0,
                                                         "revoked": [e["seq"]]}})
        self.assertEqual(self.read()["delivery"]["state"], "unknown", "the mark, an older module's: no receipt")
        self.write(self.record_path(sid), {e["writer"]: {"settled": e["seq"], "pending": None, "attempts": 0}})
        self.assertEqual(self.read()["delivery"]["state"], "unknown")

    def test_one_reader_reads_a_sessions_record_and_row_once_for_all_its_notices(self):
        sid, _, _ = self.asked("needed")
        for n in range(3):
            self.owed_comment(sid, text="the %d" % n)
        seqs = {o["send"]["event"]["seq"] for o in self.store()["tasks"]["t1"]["outcomes"]}
        self.assertEqual(len(seqs), 3, "three events of one session")
        reads, rows, inside = [], [], []
        real_json, real_row, real_debt = sminos.json_at, sminos.member_row, sminos.notice_debt

        def json_at(path):
            if path.endswith(os.path.join("delivered", sid + ".json")):
                reads.append(path)
            return real_json(path)

        def member_row(p, session):
            if inside:
                rows.append(session)   # the debt's own reads of the row, not the target's
            return real_row(p, session)

        def notice_debt(*a, **k):
            inside.append(True)
            try:
                return real_debt(*a, **k)
            finally:
                inside.pop()
        with mock.patch.object(sminos, "json_at", side_effect=json_at), \
                mock.patch.object(sminos, "member_row", side_effect=member_row), \
                mock.patch.object(sminos, "notice_debt", side_effect=notice_debt) as asked:
            got = json.loads(self.ok("show", "t1", "--json"))["task"]["outcomes"]
        self.assertEqual([o["delivery"]["state"] for o in got], ["owed"] * 3)
        self.assertEqual(asked.call_count, 3, "asked of each event")
        self.assertEqual((len(reads), rows), (1, [sid]), "the record and the row read once")

    def test_a_session_of_this_machine_with_no_record_yet_reads_owed(self):
        sid, _, _ = self.asked()
        self.owed_comment(sid)
        self.assertFalse(os.path.exists(self.record_path(sid)))
        self.assertEqual(self.read()["delivery"]["state"], "owed")

    def test_where_this_machine_cannot_judge_it_is_null_and_show_prints_the_answer(self):
        sid, _, _ = self.asked()
        self.owed_comment(sid)
        far = self.remote()
        cases = [("a row of another machine", lambda: self.set_send(session=far)),
                 ("a project this machine does not know", lambda: self.set_send(project=str(uuidlib.uuid4()))),
                 ("a record that is no JSON", lambda: self.write(self.record_path(sid), b"{not json")),
                 ("a record whose numbers do not read",
                  lambda: self.write(self.record_path(sid), {HUMAN: {"settled": "many", "pending": None}})),
                 ("a record that is JSON null", lambda: self.write(self.record_path(sid), b"null")),
                 ("a record that is a JSON list", lambda: self.write(self.record_path(sid), b"[]"))]
        st = self.store()
        for what, make in cases:
            with self.subTest(what):
                tasks._replace(st)
                if os.path.exists(self.record_path(sid)):
                    os.unlink(self.record_path(sid))
                make()
                self.assertIsNone(self.read()["delivery"])
                self.assertEqual(self.shown_line(), self.head() + "owed", "as today: its answer")

    def test_what_is_asked_is_the_sendings_own_session_with_the_target_moved_to_a_successor(self):
        s1, proc, _ = self.asked()
        self.owed_comment(s1)
        e = self.outcome()["send"]["event"]
        self.end(proc)
        s2, _, _ = self.live(name="term-b")
        st = self.store()
        st["successors"][s1] = {"session": s2, "thread": None, "at": tasks.stamp(time.time() - 5)}
        tasks._replace(st)
        self.write(os.path.join(self.p.home, "delivered", s2 + ".notices.json"),
                   {"v": 1, "notices": {e["writer"]: {str(e["seq"]): {"outcome": "sent", "at": tasks.stamp(0)}}}})
        got = json.loads(self.ok("show", "t1", "--json"))["task"]
        self.assertEqual(got["target"]["session"], s2)
        self.assertEqual(got["outcomes"][0]["delivery"]["state"], "owed", "the sending's own session: s1's debt")

    def test_a_receipts_file_that_does_not_read_is_no_receipt(self):
        sid, _, _ = self.asked()
        self.owed_comment(sid)
        for held in (b"\x00\xff no json", b"[]", b'{"v": 2, "notices": {}}',
                     b'{"v": 1, "notices": {"testhost/human": {"1": {"outcome": 3, "at": null}}}}'):
            with self.subTest(held=held):
                self.write(os.path.join(self.p.home, "delivered", sid + ".notices.json"), held)
                self.assertEqual(self.read()["delivery"]["state"], "owed")
                self.ok("show", "t1")
                self.ok("list", "--json")


# ------------------------------------------------------------ show and the readers (C.d, §53)


class Readers(Delivery):
    def test_show_prints_each_of_the_lines(self):
        sid, _, _ = self.asked()
        self.owed_comment(sid)
        e = self.outcome()["send"]["event"]
        at = "2026-12-06T14:02:00.000Z"
        when = tasks.local_time(at)
        head = self.head()
        rows = [({"outcome": "sent", "at": at}, None, "delivered %s" % when),
                ({"outcome": "woken", "at": at}, None, "woken %s" % when),
                ({"outcome": "sent?", "at": at}, None, "delivered %s (sent?)" % when),
                ({"outcome": "woken?", "at": at}, None, "woken %s (woken?)" % when),
                (None, "owed", "owed"),
                ({"outcome": "recorded", "at": at}, None, "not delivered (recorded) %s" % when),
                (None, "settled", "no longer owed; what became of it was not kept"),
                (None, None, "owed")]
        for receipt, debt, want in rows:
            with self.subTest(want=want):
                got = {e["writer"]: {str(e["seq"]): receipt}} if receipt else {}
                with mock.patch.object(sminos, "notice_receipts", return_value=got), \
                        mock.patch.object(sminos, "notice_debt", return_value=debt):
                    self.assertEqual(self.shown_line(), head + want)

    def test_every_reader_prints_the_set_and_delivery_on_every_outcome_and_waiting_as_it_was(self):
        sid, _, _ = self.asked()
        self.assign(sid, "needed")
        self.assign(sid, "needed")
        self.owed_comment(sid)
        self.act("done", "t1@1")
        self.act("decline", "t2", "--reason", "not mine")
        self.owed_comment(sid, tid="t3")
        for argv, sch in ((["list", "--json"], "list"), (["list", "--closed", "--json"], "list"),
                          (["list", "--all", "--json"], "list"), (["show", "t1", "--json"], "show"),
                          (["show", "t2", "--json"], "show")):
            with self.subTest(argv=argv):
                got = json.loads(self.ok(*argv))
                self.assertEqual(got["set"], tasks.SET)
                self.assertEqual(sheet_schema.errors(schema(sch), got), [])
                rows = got["tasks"] if "tasks" in got else [got["task"]]
                outs = [o for t in rows for o in t["outcomes"]]
                self.assertTrue(outs)
                for o in outs:
                    self.assertIn("delivery", o)
        self.assertGreaterEqual(tasks.SET, 10, "delivery is given from the set's version 10")
        t1 = json.loads(self.ok("show", "t1", "--json"))["task"]["outcomes"]
        self.assertEqual([o["delivery"]["state"] for o in t1], ["delivered", "delivered"],
                         "the owed comment's notice went with the done's sending, its receipt kept")
        self.assertEqual(self.read("t3")["delivery"]["state"], "owed")
        t2 = json.loads(self.ok("show", "t2", "--json"))["task"]["outcomes"]
        self.assertIsNone(t2[0]["delivery"], "a decline that sent nothing")
        waiting = json.loads(self.ok("waiting", "--json"))
        self.assertEqual(sheet_schema.errors(schema("waiting"), waiting), [])
        for r in waiting["waiting"]:
            self.assertNotIn("delivery", r, "waiting's rows carry none (T8)")


# ------------------------------------------------------------ an older sminos (C.e) and the order of the write (T3)


def old_sminos(case):
    """The path of OLD_SMINOS's scripts directory, taken from git into a temporary directory; the test skipped where
    this checkout does not hold that commit (a shallow clone)."""
    repo = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if repo.returncode or subprocess.run(["git", "-C", HERE, "cat-file", "-e", OLD_SMINOS + "^{commit}"],
                                         capture_output=True).returncode:
        case.skipTest("the set-9 sminos is taken from commit %s, which this checkout's history does not hold (a "
                      "shallow clone): fetch it to run this proof" % OLD_SMINOS)
    out = tempfile.mkdtemp(prefix="sminos-set9-")
    case.addCleanup(shutil.rmtree, out, True)
    scripts = "sminos/skills/sminos/scripts"
    archive = subprocess.run(["git", "-C", repo.stdout.strip(), "archive", OLD_SMINOS, scripts], capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    with open(os.path.join(out, scripts, "sminos_tasks.py")) as f:
        case.assertIn("\nSET = 9 ", f.read(), "the sminos of the set's version 9")
    return os.path.join(out, scripts)


OLD_PASS = r"""
import sys
sys.path.insert(0, sys.argv[1])
import sminos
sminos.forget_caches()
p = sminos.known_project(sys.argv[2])
m = next(m for m in sminos.view_of(p).members if m.session == sys.argv[3])
got = sminos.deliver_next(p, m)
print([o for _, o in got["outcomes"]])
"""


class Older(Delivery):
    def run_old(self, old, *argv):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        return subprocess.run([sys.executable, "-B", os.path.join(old, "sminos.py"), "task", *argv],
                              capture_output=True, text=True, env=env, timeout=60)

    def old_pass(self, old, sid):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        got = subprocess.run([sys.executable, "-B", "-c", OLD_PASS, old, self.p.id, sid], capture_output=True,
                             text=True, env=env, timeout=60)
        self.assertEqual(got.returncode, 0, got.stderr)
        sminos.forget_caches()
        return got.stdout.strip()

    def test_an_older_sminos_reads_a_store_whose_sendings_name_events_and_its_delivery_reads_unknown_here(self):
        old = old_sminos(self)
        sid, _, received = self.asked()
        self.act("done", "t1@1")
        self.assign(sid)
        self.owed_comment(sid, tid="t2")
        self.assertIn("event", self.outcome("t1")["send"])
        for argv in (["show", "t1"], ["show", "t2"], ["list", "--json"], ["list", "--all", "--json"],
                     ["show", "t2", "--json"]):
            with self.subTest(argv=argv):
                got = self.run_old(old, *argv)
                self.assertEqual((got.returncode, got.stderr), (0, ""))
        listed = json.loads(self.run_old(old, "list", "--all", "--json").stdout)
        old_schema = subprocess.run(["git", "-C", HERE, "show", "%s:sminos/types/tasks/schema/list.schema.json"
                                     % OLD_SMINOS], capture_output=True, text=True, check=True)
        self.assertEqual(sheet_schema.errors(json.loads(old_schema.stdout), listed), [])
        before = len(self.received(received))
        self.assertEqual(self.old_pass(old, sid), "['sent']")
        self.assertEqual(len(self.received(received)), before + 1)
        self.assertEqual(self.read("t2")["delivery"], {"state": "unknown", "at": None, "answer": None})
        self.assertEqual(self.shown_line("t2"), self.head("t2") + "no longer owed; what became of it was not kept")

    def test_a_settlement_that_fails_writes_no_receipt_and_an_older_pass_later_reads_unknown_never_not_delivered(self):
        old = old_sminos(self)
        _, sid = self.human_thread()
        sid, proc, received = self.live(sid=sid)
        self.assign(sid, "needed")
        self.owed_comment(sid)
        self.end(proc)

        def failing(project, session, record):
            raise OSError("the delivery record cannot be written")
        with mock.patch.object(sminos, "_delivered_write", side_effect=failing):
            with self.assertRaises(OSError):
                sminos.deliver_next(self.p, self.member(sid), due=True)   # judged `recorded`: for the live alone
        self.assertEqual(sminos.notice_receipts(self.p.id, sid), {}, "no receipt for a settlement that failed")
        self.assertEqual(self.read()["delivery"]["state"], "owed")
        sid, proc, received = self.live(sid=sid)
        self.assertEqual(self.old_pass(old, sid), "['sent']")
        self.assertEqual(len(self.received(received)), 1, "the older module pushed it")
        self.assertEqual(self.read()["delivery"]["state"], "unknown")


# ------------------------------------------------------------ nothing else moved (C.f)


PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
import sminos
tasks = sminos.sibling_module("sminos_tasks")
sent = []
def notice(session, project, text, live_only):
    sent.append([session, project, text, live_only])
    return "sent", "sent"
sminos.board_notice = notice
sminos.board_notice_event = lambda *a: notice(*a) + ({"writer": "testhost/human", "seq": 7},)
target = json.loads(sys.argv[2])
tasks.target_of = lambda store, task, memo=None: dict(target)
tasks.ended_project = lambda target, task: target["project"]
tasks.clock = lambda: 1764000000.0
try:
    sminos.main(json.loads(sys.argv[3]))
except SystemExit as e:
    print("exit %s" % e.code)
sys.stdout.flush()
print(json.dumps(sent))
"""


class NothingElse(Delivery):
    """Each act over the same store, through the older module and this one, with sminos's sending and the target
    stood in alike: the same output (verdicts, `told`), the same notices' texts, the same store but for `event`."""

    def test_each_acts_text_verdict_and_store_are_the_older_modules_event_apart(self):
        old = old_sminos(self)
        asker, other = str(uuidlib.uuid4()), str(uuidlib.uuid4())
        for _ in range(6):
            self.assign(asker)
        self.act("done", "t5@1")
        with open(tasks.state_path()) as f:
            store = json.load(f)
        target = {"session": asker, "thread": None, "project": self.p.id, "state": "running", "runner": "terminal",
                  "wake": None, "why": "", "via": "self"}

        def line(act, tid, **f):
            return {"v": 1, "key": str(uuidlib.UUID(int=len(tid) + hash(act) % 1000)), "act": act, "task": tid, **f}
        acts = [("a done", None, ["task", "act"],
                 json.dumps(line("done", "t1", revision=1, text="logged in", wake=None))),
                ("a decline", None, ["task", "act"],
                 json.dumps(line("decline", "t2", revision=1, text="not mine", wake=True))),
                ("a comment", None, ["task", "act"], json.dumps(line("comment", "t3", text="which one?", wake=None))),
                ("a deferral", None, ["task", "act"],
                 json.dumps(line("defer", "t4", revision=1, text="after the release", until="2099-12-10", wake=None))),
                ("another session's done", other, ["task", "done", "t6", "--note", "ran it"], ""),
                ("another session's reopen", other, ["task", "reopen", "t5", "--comment", "it did not run"], "")]
        for what, session, argv, stdin in acts:
            with self.subTest(what):
                got = []
                for scripts in (old, SCRIPTS):
                    home = tempfile.mkdtemp(dir=self.home)
                    shutil.copytree(sminos.root(), os.path.join(home, "s"), symlinks=True,
                                    ignore=shutil.ignore_patterns("*.sock", "*.lock"))
                    with open(os.path.join(home, "s", "tasks", "state.json"), "w") as f:
                        json.dump(store, f)
                    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
                    env["SMINOS_HOME"] = os.path.join(home, "s")
                    if session:
                        env["CLAUDE_CODE_SESSION_ID"] = session
                    run = subprocess.run([sys.executable, "-B", "-c", PROBE, scripts, json.dumps(target),
                                          json.dumps(argv)], input=stdin, capture_output=True, text=True, env=env,
                                         timeout=60)
                    self.assertEqual(run.stderr, "")
                    with open(os.path.join(home, "s", "tasks", "state.json")) as f:
                        after = json.load(f)
                    for t in after["tasks"].values():
                        for o in t["outcomes"]:
                            if isinstance(o.get("send"), dict):
                                o["send"].pop("event", None)
                    got.append((run.stdout, after))
                self.assertEqual(got[1], got[0])
                self.assertIn("[tasks v", got[1][0], "a notice was sent")


if __name__ == "__main__":
    unittest.main(verbosity=1)
