#!/usr/bin/env python3
"""What the channel door's suites share (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md): Door, test_channels_roster.Pooled with the door
run in this process as the person at the machine, each verdict validated against the published set's schema; the
lines of each act; the cut (the door dying where it would keep its first verdict); the files an act may write.
No tests of its own. Its suites: test_channel_act.py (the acceptance and the verdicts' contract),
test_channel_act_recovery.py (M2's acts cut and unanswered), test_channel_act_create.py,
test_channel_act_retire.py and test_channel_act_bound.py (set 2's bound).
"""
import contextlib
import glob
import io
import json
import os
import sys
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_channels_roster import DESK, Pooled, channels, sminos, threads  # noqa: E402,F401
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

    def bound(self, tid):
        """The thread's session as a page draws it, read now: its record's current one, else its row's; a fresh id
        for an id that names no thread."""
        sminos.forget_caches()
        record = threads.get(tid)
        if record is not None:
            return record["current"]
        row = channels._row_of(tid, "")
        return row[1].session if row is not None else str(uuidlib.uuid4())

    def add(self, tid, op="add", key=None, session=None):
        return {"v": 1, "key": key or self.key(), "act": op, "channel": DESK, "thread": tid,
                "session": session or self.bound(tid)}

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
        """What an act may write: every log, queue and receipt file of every log here, the registrations, the
        thread records (a seat's at the root) and the door's ledger, each with its bytes. A file a test made
        unreadable (mode 0) cannot be written either, and is left out."""
        home, out = os.environ["SMINOS_HOME"], {}
        for pattern in ("projects/*/log/*.jsonl", "projects/*/queued/*.jsonl", "projects/*/receipts/*.jsonl",
                        "projects/*/project.json", "threads/*.json", "threads/ended/*.json", "*.json",
                        "doors/channel-act/ledger.json"):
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

    def envs(self):
        sminos.forget_caches()
        return [e for e in sminos.log_read(self.chan(DESK)) if e["kind"] == "channel-env"]

    def create(self, name, tid, key=None, session=None):
        return {"v": 1, "key": key or self.key(), "act": "create", "name": name, "thread": tid,
                "session": session or self.bound(tid)}

    def retire(self, tid, sid, key=None):
        return {"v": 1, "key": key or self.key(), "act": "retire", "thread": tid, "session": sid}

    def stopped(self):
        """A thread its human opened whose process has ended, still a member, its record not ended (K11's: no
        process runs it): (thread, session)."""
        tid, sid, proc = self.human()
        self.end(proc)
        self.reconcile()
        self.assertFalse(threads.record_ended(threads.get(tid)))
        return tid, sid

    def stopped_seat(self, alias="w"):
        """A seat whose session's process has ended: (thread id, session)."""
        tid, sid, proc = self.seat(alias)
        self.end(proc)
        self.reconcile()
        self.assertFalse(threads.record_ended(threads.get(tid)))
        return tid, sid

    def named(self, name):
        """The logs known here that answer to the name."""
        sminos.forget_caches()
        return [p for p in sminos.known_logs() if p.name == name]

    def retireds(self, sid, p=None):
        """The session's `retired` events in the project's log."""
        sminos.forget_caches()
        return [e for e in self.own(sid, p) if e["kind"] == "retired"]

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
