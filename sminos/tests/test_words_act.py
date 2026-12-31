#!/usr/bin/env python3
"""`sminos words act`, the door of the owner's replies (the hosted store's H6, gate G-words:
docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, §1, §2, G6 to G9, G12, M3's "Proves").

- Acceptance, A1 to A9 through the door: a key applied once, through a cut after the reply's write (its own
  temporary file synced, renamed, its directory synced, all before the verdict is kept) and between its rename and
  its directory's sync (A1); remembered past 30 days (A2); `running`, `waking`, `held` and why, and the kept `held`
  after the reply was delivered (A3); A4 and A5 (M2's asks, test_words_asks.Pass and .Once, every reply recorded by
  the door, A5's cases each ending in their lines sent again) and A7 (test_words_reply.Note, its word taken through
  the endpoint's ask); A6 in AcceptanceOlderCopy (test_words_asks.NoOlderCopy, likewise, and a reply that waits for
  a word on a machine whose cutover was undone); a session refused before its input is read (A8); nothing said as
  arrived, and the door's first verdict again (A9). A replay is answered from the ledger before the root's
  migration.
- Beyond it (Interruptions, Refusals, Moves): every cut of the apply, a number never used twice, a reply published
  late numbered above one published meanwhile, an unreadable or foreign reply file or a malformed `taken` no
  answer, the same press with another proof and the same key with another text, the intent checked again under the
  delivery lock, a reserved thread no current one, G7's refusals as kept verdicts (another machine's session from
  one strict read that writes nothing), a record or an engine record that cannot be read no answer, a moved
  session taken for its destination and a move after the intent refused, nothing in any log.

Every verdict the door prints validates against the published set's schema, in the door's order, and standard
output holds verdict lines alone (ThroughTheDoor.act); every `press?` the uplink sends validates against its
schema (ThroughTheDoor.ask).
Hermetic: test_words_asks.Asks (test_words_reply.Rig's machine, cut over, a Link whose lane keeps what it is sent),
the door run in this process as the person at the machine.
Run: python3 -B sminos/tests/test_words_act.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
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

from channel_act_rig import Stdin, Unread  # noqa: E402
from test_threads import Killed  # noqa: E402
from test_words_asks import Asks, daemon, doors, sminos, words  # noqa: E402
from test_words_reply import PRESSED  # noqa: E402
import sheet_schema  # noqa: E402
import sminos_records as records  # noqa: E402
import sminos_words_act as door  # noqa: E402
import test_words_asks as asks_suite  # noqa: E402 — its classes by attribute, so this module's loader runs them once
import test_words_reply as reply_suite  # noqa: E402
import fed_link  # noqa: E402 — a Link on the projection (a standalone feed)

_SCHEMAS = os.path.join(os.path.dirname(HERE), "types", "words", "schema")
with open(os.path.join(_SCHEMAS, "verdict.schema.json")) as _f:
    VERDICT = json.load(_f)
with open(os.path.join(_SCHEMAS, "ask.schema.json")) as _f:
    ASK = json.load(_f)


class ThroughTheDoor:
    """Every reply recorded by `sminos words act`, run in this process as the person at the machine (a mixin over
    test_words_reply.Rig and its subclasses: their reply() goes through the door)."""

    def key(self):
        return str(uuidlib.uuid4())

    def line(self, sid, text="go on, and push it", pressed=PRESSED, proof="AAAA-_.+/=", key=None):
        return {"v": 1, "key": key or self.key(), "act": "reply", "session": sid, "text": text,
                "press": {"at": pressed, "proof": proof}}

    def act(self, *lines, stdin=None, session=None):
        """The door, one call: (exit, [verdict], standard error). Every standard output line is a verdict, and each
        validates against the published schema, its keys in the door's order."""
        data = "".join(json.dumps(x) + "\n" for x in lines).encode()
        out, err = io.StringIO(), io.StringIO()
        env = {"CLAUDE_CODE_SESSION_ID": session} if session else {}
        here = os.getcwd()
        os.chdir(self.root)
        try:
            with mock.patch.dict(os.environ, env), mock.patch.object(sys, "stdin", stdin or Stdin(data)), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                if not session:
                    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
                try:
                    sminos.main(["words", "act"])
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

    def ask(self, link):
        """Asks.ask, each `press?` the uplink sends validated against the published set's schema."""
        frames = super().ask(link)
        for f in frames:
            self.assertEqual(sheet_schema.errors(ASK, f), [], f)
        return frames

    def reply(self, sid, text="go on, and push it", pressed=PRESSED, proof="AAAA-_.+/=", key=None):
        line = self.line(sid, text, pressed, proof, key)
        code, verdicts, err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual(verdicts[0]["verdict"], "applied", verdicts)
        self.sent_lines.append((line, verdicts[0]))
        return words.read(line["key"])

    @property
    def sent_lines(self):
        """[(line, its first verdict)] of every reply() of this case."""
        return self.__dict__.setdefault("_sent_lines", [])

    def ledger_path(self):
        return os.path.join(sminos.root(), "doors", "words", "ledger.json")

    def ledger(self):
        with open(self.ledger_path()) as f:
            return json.load(f)

    def entry(self, key):
        return self.ledger()["keys"].get(key)

    def disk(self):
        """What a door call may write: the store, the door's ledger, every project's log, queue and outcomes."""
        home, out = sminos.root(), {}
        for pattern in ("doors/words/replies/*", "doors/words/ledger.json", "projects/*/log/*.jsonl",
                        "projects/*/queued/*.jsonl", "projects/*/outcomes.jsonl"):
            for path in glob.glob(os.path.join(home, pattern)):
                if os.path.isfile(path):
                    with open(path, "rb") as f:
                        out[path] = f.read()
        return out

    def logs(self):
        return {p: b for p, b in self.disk().items() if "/projects/" in p}

    def files(self):
        try:
            return sorted(n for n in os.listdir(words.replies_dir()) if n.endswith(".json"))
        except FileNotFoundError:
            return []

    def counter(self):
        with open(os.path.join(words.replies_dir(), words.COUNTER)) as f:
            return json.load(f)["next"]

    def cut_at_keep(self, line):
        """The door run until it would keep its first verdict, where it dies: the verdict it had in hand."""
        held = []

        def keep(self_, key, verdict, *a):
            held.append(verdict)
            raise Killed()
        with mock.patch.object(doors.Door, "keep", keep), self.assertRaises(Killed):
            self.act(line)
        sminos.forget_caches()
        return held[0]

    def cut_before_publish(self, line):
        with mock.patch.object(words, "publish", side_effect=Killed()), self.assertRaises(Killed):
            self.act(line)
        sminos.forget_caches()
        self.assertNotIn("verdict", self.entry(line["key"]), "begun")
        self.assertEqual(self.files(), [], "nothing written")


class DoorRig(ThroughTheDoor, Asks):
    """The door on a machine cut over to its endpoint's stand-in, with a Link (test_words_asks.Asks)."""

    def lane_b(self, name="lane-b"):
        """A session MAWS runs from its start: lane B, no thread record, its process running."""
        sid, proc = self.session(name=name)
        records.establish(sid, records.default_provenance())
        records.set_controller(sid, "B")
        self.peer_set(proc, nameSource="user")
        self.reconcile()
        self.assertIsNone(sminos.threads_module().thread_of(sid))
        return sid, proc


class AppReplies(DoorRig):
    def declare(self, sid, reason, project=None):
        path = os.path.join(os.path.dirname(asks_suite.rl10.path()), "app-sessions.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        row = {"app": "app", "project": project or self.p.id, "reason": reason}
        sminos.write_json(path, {"version": 1, "sessions": {sid: row}})

    def test_stopped_app_gets_a_reply_only_on_reopen_and_the_endpoints_word(self):
        sid, proc = self.lane_b()
        self.declare(sid, "stop")
        self.end(proc)
        self.reconcile()
        r = self.reply(sid)
        self.assertEqual(r["taken"]["hold"], "app-stop")
        self.assertIn("stopped by its person", r["taken"]["words"])
        self.assertNotIn("memory", r["taken"]["words"])
        self.passed()
        self.assertIsNone(self.outcome(r))
        self.assertEqual(self.ask(self.link()), [])
        self.assertEqual(self.resumes(sid), [])
        self.reopen(sid, "B")
        link = self.link()
        [ask] = self.ask(link)
        self.assertEqual(self.bridged(sid), [])
        self.answer(link, ask, "words")
        self.assertEqual(self.outcome(r), "sent")
        self.assertEqual(len(self.bridged(sid)), 1)

    def test_person_stop_is_not_a_release_even_with_an_old_mark(self):
        sid = self.released()
        self.declare(sid, "stop")
        r = self.reply(sid)
        self.assertEqual(r["taken"]["hold"], "app-stop")
        self.assertNotIn("memory", r["taken"]["words"])

    def test_rejoined_app_is_not_the_automatically_ended_thread(self):
        sid, proc = self.live()
        self.close(sid, proc)
        self.reconcile()
        self.assertTrue(sminos.threads_module().record_ended(sminos.threads_module().thread_of(sid)))
        self.declare(sid, "fault")
        self.reconcile()
        self.assertTrue(self.is_member(sid))
        before, _ = records.set_policy(sid, lambda access, shares: ("private", []))
        r = self.reply(sid)
        self.assertEqual(r["taken"]["hold"], "app-fault")
        self.assertIsNone(r["thread"])
        self.assertEqual(sminos.reply_end(r), "")
        self.assertEqual(records.read(sid), before)

    def test_the_declaration_must_still_be_for_the_joined_project_under_the_lock(self):
        sid, proc = self.lane_b()
        self.declare(sid, "ended")
        self.end(proc)
        self.reconcile()
        r = self.reply(sid)
        self.assertEqual(r["taken"]["hold"], "app")
        real = words.delivery_lock

        def lock(project, session):
            self.declare(sid, "ended", "other")
            return real(project, session)
        line = self.line(sid)
        with mock.patch.object(words, "delivery_lock", lock):
            code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIsNone(words.read(line["key"]))

    def test_a_declaration_does_not_undo_a_retirement(self):
        sid, _ = self.live()
        code, out = self.cli("retire", self.member(sid).alias)
        self.assertEqual(code, 0, out)
        records.set_controller(sid, "B")
        self.declare(sid, "stop")
        code, [v], err = self.act(self.line(sid))
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(self.files(), [])


# ------------------------------------------------------------ the acceptance


class Acceptance(DoorRig, asks_suite.Pass, asks_suite.Once, reply_suite.Note):
    """A1 to A3, A8 and A9 here; A4, A5 and A7 the inherited cases (M2's Pass and Once, M1's Note), each reply
    recorded by the door, M1's deliveries taken through the endpoint's ask (deliver), and A5's cases each ending in
    the same lines sent to the door again (replayed); A6 in AcceptanceOlderCopy."""

    def deliver(self, r, word):
        """M1's direct call taken through the endpoint here (A7): the reply asked about on a link whose welcome lists
        `press`, `word` the answer; what the delivery the answer called returned."""
        link = self.link()
        [ask] = [f for f in self.ask(link) if f["reply"]["key"] == r["key"]]
        got, real = [], sminos.deliver_reply

        def spied(*a, **k):
            got.append(real(*a, **k))
            return got[-1]
        with mock.patch.object(sminos, "deliver_reply", spied):
            self.answer(link, ask, word)
        self.assertEqual(len(got), 1, "the answer carried out once")
        return got[0]

    def replayed(self):
        """A5's last clause: each line the case sent, sent to the door again, answers its kept verdict and writes,
        asks and hands over nothing."""
        self.assertTrue(self.sent_lines)
        before, bridged = self.disk(), len(self.bridge)
        inboxes = {sid: len(self.inbox(sid)) for sid in self.inboxes}
        code, verdicts, err = self.act(*[line for line, _ in self.sent_lines])
        self.assertEqual((code, verdicts), (0, [v for _, v in self.sent_lines]), err)
        self.assertEqual(self.disk(), before, "nothing written")
        keys = {line["key"] for line, _ in self.sent_lines}
        self.assertEqual([f for f in self.ask(self.link()) if f["reply"]["key"] in keys], [], "nothing asked")
        self.assertEqual((len(self.bridge), {sid: len(self.inbox(sid)) for sid in self.inboxes}),
                         (bridged, inboxes), "nothing handed over")

    def test_a_held_session_is_asked_nothing_and_is_asked_when_its_hold_ends(self):
        super().test_a_held_session_is_asked_nothing_and_is_asked_when_its_hold_ends()
        self.replayed()

    def test_held_lane_then_a_terminals_resume_delivers_once(self):
        super().test_held_lane_then_a_terminals_resume_delivers_once()
        self.replayed()

    def test_cut_after_the_bridge_took_it_nothing_more_goes_and_it_settles_sent_maybe(self):
        super().test_cut_after_the_bridge_took_it_nothing_more_goes_and_it_settles_sent_maybe()
        self.replayed()

    def test_cut_under_a_receipt_it_settles_at_its_admission(self):
        super().test_cut_under_a_receipt_it_settles_at_its_admission()
        self.replayed()

    def test_cut_under_a_receipt_it_settles_sent_maybe_once_its_process_is_gone(self):
        super().test_cut_under_a_receipt_it_settles_sent_maybe_once_its_process_is_gone()
        self.replayed()

    def test_a1_the_same_line_twice_answers_once_and_the_second_run_writes_nothing(self):
        sid, _ = self.live()
        line = self.line(sid)
        code, first, err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual(first, [{"v": 1, "key": line["key"], "act": "reply", "verdict": "applied",
                                  "delivery": "running", "words": words.RUNNING_WORDS}])
        before = self.disk()
        code, again, _ = self.act(line)
        self.assertEqual((code, again), (0, first))
        self.assertEqual(self.disk(), before, "the store's and the ledger's bytes")
        self.assertEqual(self.files(), ["%s.json" % line["key"]], "one reply")

    def test_a1_cut_after_the_reply_is_written_it_is_durable_before_the_verdict_is_kept_and_answers_the_same(self):
        sid, _ = self.live()
        line = self.line(sid)
        events, held = [], []
        real_fsync, real_replace, real_sync = os.fsync, os.replace, words._sync_dir

        def fsync(fd):   # by the inode synced: a rename keeps it, so the reply's temporary file is told apart
            events.append(("fsync", os.fstat(fd).st_ino))
            return real_fsync(fd)

        def replace(src, dst):
            events.append(("rename", os.stat(src).st_ino, dst))
            return real_replace(src, dst)

        def sync_dir(d):
            events.append(("sync", d))
            return real_sync(d)

        def keep(self_, key, verdict, *a):
            events.append(("keep",))
            held.append(verdict)
            raise Killed()
        with mock.patch.object(os, "fsync", fsync), mock.patch.object(os, "replace", replace), \
                mock.patch.object(words, "_sync_dir", sync_dir), mock.patch.object(doors.Door, "keep", keep), \
                self.assertRaises(Killed):
            self.act(line)
        path = words.path_of(line["key"])
        [(at, ino)] = [(i, e[1]) for i, e in enumerate(events) if e[0] == "rename" and e[2] == path]
        self.assertIn(("fsync", ino), events[:at], "the reply's own temporary file synced before its rename")
        self.assertEqual(os.stat(path).st_ino, ino)
        self.assertEqual(events[at + 1], ("sync", words.replies_dir()), "then its directory synced")
        self.assertLess(at + 1, events.index(("keep",)), "before the ledger's write that keeps the verdict")
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual(v, held[0], "the verdict the cut call had in hand, whole")
        self.assertEqual(self.files(), ["%s.json" % line["key"]], "one reply")
        self.assertEqual(self.counter(), 2, "one number taken")
        self.assertEqual(self.entry(line["key"])["verdict"], v)

    def test_a1_cut_between_the_rename_and_the_directorys_sync_syncs_it_before_the_verdict(self):
        sid, _ = self.live()
        line = self.line(sid)
        path, real_sync, real_print = words.path_of(line["key"]), words._sync_dir, doors._print

        def cut(d):
            if os.path.exists(path):
                raise Killed()
            return real_sync(d)
        with mock.patch.object(words, "_sync_dir", cut), self.assertRaises(Killed):
            self.act(line)
        self.assertTrue(os.path.exists(path))
        with mock.patch.object(words, "_sync_dir", side_effect=OSError("the disk")):
            code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), "the sync failing: no answer")
        self.assertIn("no answer", err)
        self.assertNotIn("verdict", self.entry(line["key"]), "the key stays begun")
        events = []
        with mock.patch.object(words, "_sync_dir", side_effect=lambda d: (events.append(("sync", d)),
                                                                          real_sync(d))), \
                mock.patch.object(doors, "_print", side_effect=lambda *a: (events.append(("print",)),
                                                                          real_print(*a))):
            code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual(events, [("sync", words.replies_dir()), ("print",)], "synced before it is printed")
        self.assertEqual(self.files(), ["%s.json" % line["key"]])

    def test_a2_the_key_is_remembered_longer_than_thirty_days(self):
        sid, _ = self.live()
        line = self.line(sid)
        code, first, _ = self.act(line)
        kept, store = self.entry(line["key"]), {p: b for p, b in self.disk().items() if "/replies/" in p}
        with mock.patch.object(doors, "clock", return_value=time.time() + 31 * 86400):
            code, again, err = self.act(line)
        self.assertEqual((code, again), (0, first), err)
        self.assertEqual(self.entry(line["key"]), kept, "the key's entry as it was")
        self.assertEqual({p: b for p, b in self.disk().items() if "/replies/" in p}, store, "nothing written")

    def test_a3_running_waking_held_and_why(self):
        running, _ = self.live()
        _, stopped = self.human_thread()
        released = self.released()
        cases = {running: ("running", None, words.RUNNING_WORDS), stopped: ("waking", None, words.WAKING_WORDS),
                 released: ("held", "lane", sminos.LANE_LINE % "")}
        for sid, (delivery, hold, said) in cases.items():
            with self.subTest(delivery):
                code, [v], err = self.act(self.line(sid))
                self.assertEqual(code, 0, err)
                self.assertEqual((v["verdict"], v["delivery"], v.get("hold"), v["words"]),
                                 ("applied", delivery, hold, said))
        tid, gone = self.human_thread()
        t = sminos.threads_module().get(tid)
        self.edit(tid, launch={**t["launch"], "cwd": os.path.join(self.home, "gone")})
        code, [v], err = self.act(self.line(gone))
        self.assertEqual((code, v["delivery"], v["hold"]), (0, "held", "cwd"), err)
        self.assertEqual(v["words"], sminos.held_line("cwd", session=gone, ending="else it is not delivered"),
                         "held_line's words, closing as a reply's: it is in no log")

    def test_a3_cut_after_the_write_for_a_released_session_answers_held_after_its_delivery(self):
        sid = self.released()
        line = self.line(sid, "while released")
        held = self.cut_at_keep(line)
        self.assertEqual((held["delivery"], held["hold"]), ("held", "lane"))
        r = words.read(line["key"])
        proc = self.reopen(sid, "B")
        self.gate(proc, sid)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.admit(r, proc.pid)
        self.passed()
        self.assertEqual(self.outcome(r), "sent")
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual(v, held, "held, lane: how it stood when it was recorded")
        self.assertEqual(len(self.inbox(sid)), 1)

    def test_a5_the_same_line_after_a_delivery_writes_asks_and_hands_over_nothing(self):
        sid, _ = self.live()
        line = self.line(sid)
        code, first, _ = self.act(line)
        link = self.link()
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.assertEqual(self.outcome(words.read(line["key"])), "sent")
        before = self.disk()
        code, again, _ = self.act(line)
        self.assertEqual((code, again), (0, first))
        self.assertEqual(self.disk(), before)
        self.assertEqual(self.ask(link), [], "nothing asked")
        self.assertEqual(len(self.bridge), 1, "nothing handed over again")

    def test_a_replay_is_answered_from_the_ledger_whatever_else_of_the_root_is_broken(self):
        sid, _ = self.live()
        line = self.line(sid)
        code, first, _ = self.act(line)
        broken = os.path.join(sminos.root(), "broken-seat.json")   # a seat record that is JSON and no object
        with open(broken, "w") as f:
            f.write("[]")
        self.addCleanup(os.unlink, broken)
        code, again, err = self.act(line)
        self.assertEqual((code, again), (0, first), err)

    def test_a8_a_session_is_refused_before_its_input_is_read_and_nothing_is_written(self):
        before = self.disk()
        code, verdicts, err = self.act(stdin=Unread(), session=self.key())
        self.assertEqual((code, verdicts), (3, []))
        self.assertIn(door.IN_SESSION, err)
        self.assertEqual(self.disk(), before)
        self.assertFalse(os.path.exists(os.path.join(sminos.root(), "doors", "words")))

    def keeping(self, link):
        """Every frame the link's lane is sent, kept beside what ask() takes."""
        sent, real = [], link.session_lane.send

        def send(frames, then=None):
            sent.extend(frames)
            return real(frames, then)
        link.session_lane.send = send
        return sent

    def test_a9_nothing_sminos_says_reads_as_arrived(self):
        bridge = sminos.sibling_module("sminos_bridge")
        outcomes = sminos.sibling_module("sminos_outcomes")
        for case in ("no bridge", "a late refusal"):
            with self.subTest(case):
                sid, _ = self.live(name="run-%d" % len(case))
                if case == "no bridge":
                    self.no_bridge.add(sid)
                line = self.line(sid, case)
                code, [v], _ = self.act(line)
                kept = self.entry(line["key"])["verdict"]
                link = self.link()
                sent = self.keeping(link)
                [ask] = [f for f in self.ask(link) if f["reply"]["key"] == line["key"]]
                self.answer(link, ask, "words")
                r = words.read(line["key"])
                if case == "no bridge":
                    self.assertEqual((r["attempts"], "settled" in r), (1, False), "owed, an attempt counted")
                else:
                    self.assertEqual(self.outcome(r), "sent")
                    e = r["event"]
                    os.makedirs(bridge.bridge_dir(), exist_ok=True)
                    with open(bridge.kept_path(sid), "w") as f:
                        json.dump({"override": None, "delivered": {}, "refused": [
                            {"key": {"project": self.p.id, "writer": e["writer"], "seq": e["seq"]},
                             "reason": "the prompt queue was cleared"}]}, f)
                    sminos.forget_caches()
                    self.assertTrue(self.p.hub, "a hub project: its refusals are reported")
                    outcomes.report_refused(self.p, sminos.view_of(self.p, titles=False))
                self.passed()
                daemon.tick(self.p)
                link.expire_asks(time.monotonic())
                sminos.forget_caches()
                link.ask_presses(fed_link.members(link))
                self.assertEqual(self.entry(line["key"])["verdict"], kept, "the door's verdict as it was")
                self.assertEqual(kept, v)
                self.assertEqual(glob.glob(os.path.join(sminos.root(), "projects", "*", "outcomes.jsonl")), [],
                                 "no outcome recorded for the hub")
                about = [f for f in sent if line["key"] in json.dumps(f) or "/press" in json.dumps(f)]
                self.assertEqual({f["t"] for f in about}, {"press?"}, "nothing but press? for the reply")
                before = self.disk()
                code, again, err = self.act(line)
                self.assertEqual((code, again), (0, [v]), err)
                self.assertEqual(self.disk(), before, "the door again: its first verdict, nothing written")


class AcceptanceOlderCopy(ThroughTheDoor, asks_suite.NoOlderCopy):
    """A6, every reply recorded by the door: no copy of before this version, and no machine without an endpoint's
    word, delivers it."""

    def test_a6_without_an_endpoint_a_deliverable_reply_waits_for_a_word(self):
        os.unlink(asks_suite.rl10.identity_path())   # the cutover undone, before the session: its project stays
        sminos.forget_caches()
        self.p = self.project_of(self.root)
        sid, _ = self.live()
        r = self.reply(sid, "waits for a word")
        self.older("daemon", "tick")
        for _ in range(2):
            code, out = self.cli("daemon", "tick")
            self.assertEqual(code, 0, out)
            self.passed()
        self.assertEqual((self.inbox(sid), self.bridge), ([], []), "nothing handed over")
        got = self.stored(r)
        self.assertEqual(("settled" in got, "handing" in got, got["attempts"]), (False, False, 0), "still owed")
        self.assertEqual(sminos.reply_end(got), "", "its session still a member, its reply not ended")
        self.assertEqual(sminos.deliver_reply(r["key"], "words"), "sent", "deliverable: a word was all it lacked")


class Moves(ThroughTheDoor, reply_suite.Rig):
    """A session that moved to another project (its destination's `joined` before its source's retirement), on a
    machine not cut over, where a checkout is a project of its own."""

    def moved(self, sid):
        """The session moved as a reconciliation moves it: its destination joined first, then the source's
        `retired` (moved) written, which is then its newest membership event. The destination."""
        other = self.project_of(self.repo("other"))
        sminos.write_override(sid, other.id)
        sminos.forget_caches()
        self.reconcile(other)
        self.reconcile()
        source = sminos.threads_module().in_effect(self.own(sid))
        self.assertEqual((source["kind"], source.get("reason"), source.get("project")), ("retired", "moved", other.id))
        joined = sminos.threads_module().in_effect(self.own(sid, other))
        self.assertLessEqual(joined["ts"], source["ts"], "the destination's joined first")
        return other

    def test_a_moved_session_is_taken_for_its_destination_and_delivered(self):
        sid, _ = self.live()
        other = self.moved(sid)
        r = self.reply(sid, "after the move")
        self.assertEqual(r["project"], other.id)
        self.assertEqual(sminos.reply_end(r), "", "not ended: a member of its destination")
        self.assertEqual(sminos.deliver_reply(r["key"], "words"), "sent")
        self.assertEqual(len(self.bridged(sid)), 1)

    def test_cut_after_the_intent_a_move_is_refused_and_nothing_is_written(self):
        sid, _ = self.live()
        line = self.line(sid)
        self.cut_before_publish(line)
        self.assertEqual(self.entry(line["key"])["intent"]["project"], self.p.id)
        self.moved(sid)
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("is no longer where this reply was taken for it", v["words"])
        self.assertEqual(self.files(), [])


# ------------------------------------------------------------ interruptions (K1, K9, G6)


class Interruptions(DoorRig):
    def test_cut_after_the_intent_and_before_the_write_the_second_delivery_writes_once(self):
        sid, _ = self.live()
        line = self.line(sid)
        self.cut_before_publish(line)
        self.assertEqual(self.entry(line["key"])["intent"], {"project": self.p.id, "session": sid, "thread":
                                                             self.entry(line["key"])["intent"]["thread"]})
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        self.assertEqual(self.files(), ["%s.json" % line["key"]])
        self.assertEqual(words.read(line["key"])["event"]["seq"], 1)

    def test_cut_after_the_counters_write_the_number_is_not_used_again(self):
        sid, _ = self.live()
        line = self.line(sid)
        path, real = words.path_of(line["key"]), words._durable

        def durable(p, data):
            if p == path:
                raise Killed()
            return real(p, data)
        with mock.patch.object(words, "_durable", durable), self.assertRaises(Killed):
            self.act(line)
        self.assertEqual((self.files(), self.counter()), ([], 2), "1 taken, nothing written")
        code, [v], err = self.act(line)
        self.assertEqual(code, 0, err)
        self.assertEqual(words.read(line["key"])["event"]["seq"], 2)

    def test_a_reply_published_late_is_numbered_above_one_published_meanwhile_and_handed_over_once(self):
        sid, _ = self.live()
        a, b = self.line(sid, "the first pressed"), self.line(sid, "the second pressed")
        self.cut_before_publish(a)
        link = self.link()
        rb = self.reply(sid, b["text"], key=b["key"])
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.assertEqual(self.outcome(rb), "sent")
        code, [v], err = self.act(a)
        self.assertEqual((code, v["verdict"]), (0, "applied"), err)
        ra = words.read(a["key"])
        self.assertGreater(ra["event"]["seq"], rb["event"]["seq"], "numbered when published")
        [ask] = self.ask(link)
        self.answer(link, ask, "words")
        self.assertEqual(self.outcome(ra), "sent")
        texts = [t for t in self.bridged(sid)]
        self.assertEqual([sum(x in t for t in texts) for x in (a["text"], b["text"])], [1, 1], "each once")

    def test_a_reply_file_unreadable_or_of_another_key_is_no_answer(self):
        sid, _ = self.live()
        other = self.reply(sid, "another")
        for case in ("unreadable", "another key"):
            with self.subTest(case):
                line = self.line(sid)
                self.cut_at_keep(line)
                path = words.path_of(line["key"])
                with open(path, "w") as f:
                    if case == "unreadable":
                        f.write("{")
                    else:
                        json.dump(other, f)
                code, verdicts, err = self.act(line)
                self.assertEqual((code, verdicts), (1, []), err)
                self.assertNotIn("verdict", self.entry(line["key"]), "the key left begun")

    def test_the_same_press_with_another_proof_answers_the_kept_verdict_and_another_text_is_key_reused(self):
        sid, _ = self.live()
        line = self.line(sid)
        code, first, _ = self.act(line)
        with open(self.ledger_path(), "rb") as f:
            before = f.read()
        code, again, _ = self.act({**line, "press": {"at": line["press"]["at"], "proof": "QUFBQQ"}})
        self.assertEqual((code, again), (0, first), "the press as signed: its first answer")
        code, [v], _ = self.act({**line, "text": "other words"})
        self.assertEqual((code, v["verdict"], v["reason"]), (0, "refused", "key-reused"))
        with open(self.ledger_path(), "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(self.files(), ["%s.json" % line["key"]])

    def test_cut_after_the_intent_the_thread_then_gone_on_is_refused_and_nothing_is_written(self):
        tid, sid = self.human_thread()
        line = self.line(sid)
        self.cut_before_publish(line)
        later = str(uuidlib.uuid4())
        self.edit(tid, current=later, sessions=[sid, later])
        before = self.disk()
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("its thread has gone on in another session", v["words"])
        self.assertEqual(self.files(), [])
        self.assertEqual(self.logs(), {p: b for p, b in before.items() if "/projects/" in p})

    def test_a_begun_keys_reply_whose_taken_is_malformed_is_no_answer(self):
        sid, _ = self.live()
        for case, change in (("words null", {"words": None}), ("a hold with running", {"hold": "lane"}),
                             ("held with no hold", {"delivery": "held"}),
                             ("held, a hold that is a list", {"delivery": "held", "hold": []})):
            with self.subTest(case):
                line = self.line(sid)
                self.cut_at_keep(line)
                path = words.path_of(line["key"])
                with open(path) as f:
                    r = json.load(f)
                r["taken"].update(change)
                with open(path, "w") as f:
                    json.dump(r, f)
                with self.assertRaises(words.Unreadable, msg="no reply, as every reader takes it (the daemon's pass)"):
                    words.read(line["key"])
                code, verdicts, err = self.act(line)
                self.assertEqual((code, verdicts), (1, []), err)
                self.assertNotIn("verdict", self.entry(line["key"]), "the key left begun")

    def test_a_thread_gone_on_while_the_delivery_lock_is_awaited_is_refused_and_nothing_is_written(self):
        tid, sid = self.human_thread()
        line, later = self.line(sid), str(uuidlib.uuid4())
        real = words.delivery_lock

        def lock(project, session):   # the thread goes on between the door's look and its hold of the lock
            self.edit(tid, current=later, sessions=[sid, later])
            return real(project, session)
        with mock.patch.object(words, "delivery_lock", lock):
            code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertIn("its thread has gone on in another session", v["words"])
        self.assertEqual((self.files(), os.path.exists(os.path.join(words.replies_dir(), words.COUNTER))),
                         ([], False), "nothing written, no number taken")

    def test_a_thread_an_absorption_reserves_gives_no_answer_until_it_is_released(self):
        tid, sid = self.human_thread()
        threads = sminos.threads_module()
        self.edit(tid, pending={"op": threads.RESERVED, "id": "a" * 32, "at": "2026-12-04T09:00:00.000Z"})
        self.assertIsNone(threads.current_record(sid, fresh=True), "not current, as the threads' reader has it")
        line = self.line(sid)
        code, verdicts, err = self.act(line)
        self.assertEqual((code, verdicts), (1, []), "a decision under way: no answer, never a refusal")
        self.assertNotIn(line["key"], self.ledger()["keys"] if os.path.exists(self.ledger_path()) else {})
        self.assertEqual(self.files(), [])
        with open(self.record_file(tid)) as f:   # the finisher releases the orphan mark
            on_disk = json.load(f)
        on_disk.pop("pending", None)
        with open(self.record_file(tid), "w") as f:
            json.dump(on_disk, f)
        sminos.forget_caches()
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"], v["delivery"]), (0, "applied", "waking"), "released: the same key applies")

    def test_a_lookup_a_live_record_answers_reads_nothing_of_the_archive(self):
        tid, sid = self.human_thread()
        threads = sminos.threads_module()
        with mock.patch.object(threads, "_aside_holding", side_effect=AssertionError("the archive read")):
            self.assertEqual(threads.thread_of(sid)["thread"], tid)

    def test_a_lane_b_session_whose_engine_record_cannot_be_read_gives_no_answer_until_it_reads(self):
        sid, proc = self.lane_b()
        path = self.peer_path(proc.pid)
        mode = os.stat(path).st_mode & 0o777
        line = self.line(sid)
        os.chmod(path, 0)
        try:
            code, verdicts, err = self.act(line)
        finally:
            os.chmod(path, mode)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertNotIn(line["key"], self.ledger()["keys"] if os.path.exists(self.ledger_path()) else {})
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"], v["delivery"]), (0, "applied", "running"), err)

    def test_a_session_whose_record_cannot_be_read_gives_no_answer_until_it_reads(self):
        sid, _ = self.maws()
        path = records.record_path(sid)
        mode = os.stat(path).st_mode & 0o777
        line = self.line(sid)
        os.chmod(path, 0)
        try:
            code, verdicts, err = self.act(line)
        finally:
            os.chmod(path, mode)
        self.assertEqual((code, verdicts), (1, []), err)
        self.assertIsNone(self.entry(line["key"]) if os.path.exists(self.ledger_path()) else None, "the key absent")
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"], v["delivery"]), (0, "applied", "running"), err)
        self.assertEqual(self.files(), ["%s.json" % line["key"]])


# ------------------------------------------------------------ G7's refusals


class Refusals(DoorRig):
    def refused(self, line):
        before = self.disk()
        code, [v], err = self.act(line)
        self.assertEqual((code, v["verdict"]), (0, "refused"), err)
        self.assertEqual(self.entry(line["key"])["verdict"], v, "kept")
        self.assertNotIn("intent", self.entry(line["key"]))
        self.assertEqual(self.files(), [], "no reply written")
        self.assertEqual(self.logs(), {p: b for p, b in before.items() if "/projects/" in p}, "no log written")
        return v["words"]

    def test_a_session_its_thread_has_left_is_refused_and_nothing_is_written_for_the_one_it_holds_now(self):
        tid, sid = self.human_thread()
        now, _ = self.live(name="run-b")
        self.edit(tid, current=now, sessions=[sid, now])
        said = self.refused(self.line(sid))
        self.assertTrue(said.endswith("its thread has gone on in another session: reply again from the page, which "
                                      "shows the one it holds now; nothing was written"), said)
        self.assertEqual(words.listing(), [], "nothing for the session the thread holds now")

    def test_g7_refusals_in_sminos_words(self):
        unknown = str(uuidlib.uuid4())
        self.assertEqual(self.refused(self.line(unknown)), door.NO_SESSION % unknown)
        sid, _ = self.live()
        code, out = self.cli("retire", self.member(sid).alias)
        self.assertEqual(code, 0, out)
        self.assertIn("has ended", self.refused(self.line(sid)))
        lane_b, proc = self.lane_b()
        self.end(proc)   # its process gone, no release, its membership not yet ended by a pass
        said = self.refused(self.line(lane_b))
        self.assertIn("is no thread of this machine, runs no process and is not released", said)

    def far(self, readable=True):
        """A session of machine `beta` whose `joined` only this project's log holds (as a carried log would):
        (its id, the file)."""
        sid = str(uuidlib.uuid4())
        path = os.path.join(self.p.home, "log", "beta.%s.jsonl" % sid)
        with open(path, "w") as f:
            f.write(json.dumps({"ts": "2026-12-04T09:00:00.000Z", "writer": "beta/" + sid, "seq": 1,
                                "kind": "joined", "session": sid, "alias": "far", "machine": "beta"}) + "\n")
        return sid, path

    def test_another_machines_session_is_told_from_one_strict_read_that_writes_nothing(self):
        sid, path = self.far()
        os.chmod(path, 0)
        try:
            with mock.patch.object(sminos, "view_of", side_effect=AssertionError("a view read, which reconciles")), \
                    mock.patch.object(sminos, "reconcile", side_effect=AssertionError("a reconciliation")):
                line = self.line(sid)
                code, verdicts, err = self.act(line)
                self.assertEqual((code, verdicts), (1, []), "the log that holds it does not read: no answer")
                os.chmod(path, 0o600)
                self.assertEqual(self.refused(line), door.ELSEWHERE % ("far#" + sid[:8], "beta"))
                unknown = str(uuidlib.uuid4())
                self.assertEqual(self.refused(self.line(unknown)), door.NO_SESSION % unknown)
        finally:
            os.chmod(path, 0o600)

    def test_no_log_gains_an_event_and_stdout_holds_verdicts_alone(self):
        sid, _ = self.live()
        before = self.logs()
        good, bad = self.line(sid), self.line(str(uuidlib.uuid4()))
        code, verdicts, err = self.act(good, bad)
        self.assertEqual((code, [v["verdict"] for v in verdicts]), (0, ["applied", "refused"]), err)
        self.assertEqual(self.logs(), before)


if __name__ == "__main__":
    unittest.main()
