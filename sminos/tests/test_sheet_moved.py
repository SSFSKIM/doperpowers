#!/usr/bin/env python3
"""The question sheet follows a moved conversation (MAWS's docs/doperpowers/plans/2026-12-02-question-sheet-c8-moved-
conversation.md, M1's Proves; the composite's §3, "A conversation that moves").

- The row: moved_to reads the last continued-in row of a transcript, whatever follows it and however far back.
- What is due: adoption, or the fallback, asked or today, decided of the successor's own record.
- Adoption: the start that asks for a move; each wait; a death at each point; ordered again; twice at once.
- The door, the reader and the probe under every address: one record, the keeper's bridge told, exit 6, the plain
  print's three wordings, each role; and the door under `--storage`, the record of that directory alone (#783).
- The cleanup: the sweep, `remove` and a /clear judged on the keeper; the hook witnesses through the pointer.
- The projection: the storage session's src, the keeper's writer, nothing twice across the move.
- The daemon's file; the stand-in surface's marker.
- A chain, X to Y to Z, on transcripts the test writes (the engine has not been seen to make one, N1).

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine); a running session is a
`sleep` whose engine record the test writes, and a move is the row the test appends to the transcript.
Run: python3 -B sminos/tests/test_sheet_moved.py   (ends `test_sheet_moved: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import fcntl
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_threads import sminos  # noqa: E402
from test_sheet_log import Log, entry  # noqa: E402
import bridge_standin  # noqa: E402

sheet = sminos.sibling_module("sminos_sheet")
step_module = sminos.sibling_module("sminos_sheet_step")
PLUGIN = os.path.dirname(HERE)
CLI = os.path.join(PLUGIN, "skills", "sminos", "scripts", "sminos")
CLEARED_HOOK = os.path.join(PLUGIN, "hooks", "smns-cleared.sh")
SURFACE = os.path.join(HERE, "sheet_surface.py")


def row(sess, to, at="2026-12-02T10:00:00.000Z"):
    return json.dumps({"type": "continued-in", "timestamp": at, "sessionId": sess, "continuedInSessionId": to}) + "\n"


def turn(sess, text="work"):
    return json.dumps({"type": "user", "sessionId": sess, "message": {"role": "user", "content": text},
                       "uuid": str(uuid.uuid4())}) + "\n"


class Moved(Log):
    """A machine whose terminal sessions are moved by the row the test writes in the predecessor's transcript."""

    def tdir(self):
        return os.path.join(os.environ["HOME"], ".claude", "projects", "p-work")

    def cli(self, *argv, cwd=None, stdin=None):
        """Machine.cli, with standard input given."""
        if stdin is None:
            return super().cli(*argv, cwd=cwd)
        with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin.encode()))):
            return super().cli(*argv, cwd=cwd)

    def launched(self, sid):
        """The launch cache a session's hook writes, naming its transcript: what a removal's look at its absence
        rests on (sminos.transcript_confirmed_gone)."""
        path = sminos.launch_cache_path(sid)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            json.dump({"transcript": self.tpath(sid)}, f)

    def tpath(self, sid):
        return os.path.join(self.tdir(), sid + ".jsonl")

    def forget(self):
        sminos._TINDEX.at = None
        sminos._TINDEXES.clear()
        sminos.forget_caches()

    def write(self, sid, text):
        os.makedirs(self.tdir(), exist_ok=True)
        with open(self.tpath(sid), "a") as f:
            f.write(text)
        self.forget()

    def move(self, x, y=None):
        """X's transcript gains the row naming Y (a new session id unless given): ← or /background."""
        y = y or str(uuid.uuid4())
        self.write(x, row(x, y))
        return y

    def raw(self, sid, event):
        sminos.forget_caches()
        return sheet.run_step(sid, json.dumps(dict(event, runner="terminal")).encode())

    def moved_start(self, sid, source="fork", nonce=None, agents=None):
        s = {"source": source, "move": True}
        if nonce is not None:
            s["nonce"] = nonce
        e = {"event": "start", "start": s}
        if agents is not None:
            e["agents"] = agents
        return self.raw(sid, e)

    def asked(self, text="Ship the fix today?"):
        """X, running, with one question open on its sheet."""
        x, proc = self.opened()
        self.start(x)
        self.ask(x, "toolu_1", [entry(text)])
        return x, proc

    def adopted(self, end_x=True):
        """X asked, moved to Y, and Y adopted X's record. Returns x, y, X's process (ended unless `end_x`)."""
        x, proc = self.asked()
        if end_x:
            self.end(proc)
        y = self.move(x)
        out = self.moved_start(y)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["effects"]["start"]["adopted"]["record"], x, out)
        return x, y, proc

    def own_record(self, sid, *entries):
        """A record of `sid`'s own at its directory, beside the one its pointer names (doperpowers #783): a fresh
        session's, started (and asking `entries`) through the real step, then moved to `sid`'s directory with its
        `session` made `sid`. Returns its questions."""
        w = str(uuid.uuid4())
        self.start(w)
        if entries:
            self.ask(w, "toolu_own", list(entries))
        os.rename(sheet.record_dir(w), sheet.record_dir(sid))
        st = self.state(sid)
        st["session"] = sid
        with open(os.path.join(sheet.record_dir(sid), "state.json"), "w") as f:
            json.dump(st, f)
        return st["questions"]

    def pointer(self, sid):
        try:
            with open(os.path.join(sheet.sheet_root(), ".keepers", sid)) as f:
                return f.read()
        except FileNotFoundError:
            return None

    def inbox(self, sid):
        with open(os.path.join(sheet.record_dir(sid), "inbox.jsonl")) as f:
            return [json.loads(x) for x in f if x.strip()]

    def inbox_keys(self, sid):
        try:
            return [x["key"] for x in self.inbox(sid)]
        except FileNotFoundError:
            return []

    def entering(self, sid, act):
        """sheet.Lock entered for `sid`, the first time, runs `act` before it is taken: what another process does
        between a reader's look and its lock."""
        real, done = sheet.Lock.__enter__, []
        path = os.path.join(sheet.sheet_root(), sid + ".lock")

        def enter(lock):
            if lock.path == path and not done:
                done.append(1)
                act()
            return real(lock)
        return mock.patch.object(sheet.Lock, "__enter__", enter)

    def aged_pointer(self, sid, seconds=2 * 3600):
        t = time.time() - seconds
        os.utime(os.path.join(sheet.sheet_root(), ".keepers", sid), (t, t))

    def surface(self, name="standin", marker=True, pid=None):
        """A registration alive now, whose process is this one; with its marker (holding `pid`, its own by default)
        or without."""
        d = os.path.join(sheet.sheet_root(), "surfaces")
        os.makedirs(d, exist_ok=True)
        t = sminos.now(ms=True)
        with open(os.path.join(d, name + ".json"), "w") as f:
            json.dump({"v": 1, "name": name, "pid": os.getpid(), "url": "http://sheet.localhost:47590",
                       "reach": "local", "heartbeatAt": t}, f)
        path = os.path.join(d, name + ".keepers")
        if marker:
            with open(path, "w") as f:
                f.write("%d\n" % (pid or os.getpid()))
        elif os.path.exists(path):
            os.unlink(path)


# ------------------------------------------------------------------ the row (N2)


class TheRow(Moved):
    def test_the_last_row_wins_and_what_follows_it_changes_nothing(self):
        x, a, b = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        self.write(x, turn(x) + row(x, a))
        at = os.path.getsize(self.tpath(x))
        self.write(x, turn(x) + row(x, b) + turn(x, "resumed and worked in again") + turn(x))
        self.assertEqual(sheet.moved_to(self.tpath(x)), {"to": b, "at": at + len(turn(x).encode())})

    def test_rows_that_are_no_row(self):
        x, y = str(uuid.uuid4()), str(uuid.uuid4())
        for why, text in (
                ("another session's", row(str(uuid.uuid4()), y)),
                ("naming its own session", row(x, x)),
                ("naming no session", row(x, "not-a-session")),
                ("cut by the file's end", row(x, y).rstrip("\n")),
                ("not JSON", '{"type": "continued-in", "sessionId": "%s",\n' % x),
                ("another type", json.dumps({"type": "continued", "sessionId": x, "continuedInSessionId": y}) + "\n")):
            with self.subTest(why=why):
                path = self.tpath(x)
                if os.path.exists(path):
                    os.unlink(path)
                self.write(x, turn(x) + text)
                self.assertIsNone(sheet.moved_to(path))
        os.unlink(self.tpath(x))
        self.write(x, row(x, y) + row(x, x))
        self.assertEqual(sheet.moved_to(self.tpath(x))["to"], y, "an invalid row after a valid one is passed over")

    def test_a_row_five_mib_from_the_end_is_found(self):
        x, y = str(uuid.uuid4()), str(uuid.uuid4())
        self.write(x, turn(x) + row(x, y))
        at = os.path.getsize(self.tpath(x)) - len(row(x, y).encode())
        filler = turn(x, "x" * 1000)
        self.write(x, filler * (5 * 1024 * 1024 // len(filler) + 1))
        self.assertEqual(sheet.moved_to(self.tpath(x)), {"to": y, "at": at})

    def test_a_transcript_that_cannot_be_read_is_not_read_and_one_that_is_not_there_has_no_row(self):
        x, y = str(uuid.uuid4()), str(uuid.uuid4())
        self.assertIsNone(sheet.moved_to(self.tpath(x)))
        self.write(x, row(x, y))
        os.chmod(self.tpath(x), 0)
        self.addCleanup(os.chmod, self.tpath(x), 0o600)
        if os.geteuid() == 0:
            self.skipTest("root reads a file of mode 000")
        with self.assertRaises(OSError):
            sheet.moved_to(self.tpath(x))


# ------------------------------------------------------------------ what is due (N12)


class WhatIsDue(Moved):
    def due(self, y):
        sminos.forget_caches()
        m = sheet.probe(y, move=True)["move"]
        return m["due"], m.get("why")

    def test_each_case(self):
        x, _ = self.asked()
        y = self.move(x)
        self.assertEqual(self.due(y), ("adopt", None), "no record of its own")
        self.start(y, source="fork")
        self.assertEqual(self.due(y), ("adopt", None), "an empty record of its own")
        os.makedirs(os.path.join(sheet.sheet_root(), ".today"), exist_ok=True)
        open(os.path.join(sheet.sheet_root(), ".today", y), "w").close()
        self.assertEqual(self.due(y), ("fallback", "today"), "its start chose today's tool")
        self.ask(y, "toolu_y", [entry("Asked by Y?")])
        self.assertEqual(self.due(y), ("fallback", "asked"), "asked wins over today")
        os.unlink(os.path.join(sheet.sheet_root(), ".today", y))
        self.assertEqual(self.due(y), ("fallback", "asked"), "a question")

    def test_a_pending_outcome_or_a_closed_entry_is_asked(self):
        for how in ("pending", "closed"):
            with self.subTest(how=how):
                self.fresh()
                x, _ = self.asked()
                y = self.move(x)
                self.start(y, source="fork")
                self.ask(y, "toolu_y", [entry("Asked by Y?")])
                if how == "pending":
                    self.answer(y, "q1", ["Yes"])
                else:
                    self.ask(y, "toolu_w", withdraw=["q1"])
                self.step(y, {"event": "drain"})
                st = self.state(y)
                self.assertEqual((len(st["questions"]), bool(st["pending"]) or bool(st["closed"])), (0, True))
                self.assertEqual(self.due(y), ("fallback", "asked"))

    def test_a_staged_call_alone_and_an_unapplied_line_alone_are_neither(self):
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        stage = os.path.join(sheet.staging_dir(y), "toolu_staged")
        os.makedirs(stage)
        with open(os.path.join(stage, "call.json"), "w") as f:
            json.dump({"asker": "main", "entries": [], "withdraw": []}, f)
        self.put(y, {"kind": "dismiss", "id": "q7"})
        self.assertEqual(self.due(y), ("adopt", None))
        out = self.moved_start(y)
        self.assertEqual(out["effects"]["start"]["adopted"]["record"], x, "the start drained Y's own and forgot the "
                                                                          "call, then adopted")
        self.assertFalse(os.path.exists(sheet.record_dir(y)))
        self.assertFalse(os.path.exists(stage))


    def test_a_late_passs_start_adopts_or_does_nothing(self):
        """A late pass's start (`adoptOnly`, N11, N12) in a session already running, whose recheck under the locks
        finds a wait: no adoption and no start. Y's record and its staged call are as they were, the inbox drained as
        any drain, and the answer says what held it back. Without the member the same start is an ordinary one, which
        forgets the call; once the wait is gone, the late start adopts."""
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        stage = os.path.join(sheet.staging_dir(y), "toolu_staged")
        os.makedirs(stage)
        with open(os.path.join(stage, "call.json"), "w") as f:
            json.dump({"asker": "main", "entries": [], "withdraw": []}, f)
        self.surface(marker=False)
        before = self.state(y)
        late = {"event": "start", "start": {"source": "resume", "move": True, "adoptOnly": True, "nonce": "n-late1"}}
        out = self.raw(y, late)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["effects"]["held"], "waits: the surface standin does not read keepers")
        self.assertNotIn("start", out["effects"])
        self.assertEqual(self.state(y), before, "nothing reset")
        self.assertTrue(os.path.isdir(stage), "the staged call is kept")
        self.assertNotIn("keeper", self.state(x))
        self.assertIsNone(self.pointer(y))
        self.assertIn("adoptOnly", sheet._event_error(dict(late, start={"source": "resume", "adoptOnly": True})))
        out = self.raw(y, dict(late, start={"source": "resume", "move": True, "nonce": "n-late2"}))
        self.assertNotIn("held", out["effects"])
        self.assertFalse(os.path.exists(stage), "an ordinary start forgets the call")
        self.surface()
        out = self.raw(y, dict(late, start=dict(late["start"], nonce="n-late3")))
        self.assertEqual(out["effects"]["start"]["adopted"]["record"], x, out)

    def test_a_late_passs_start_killed_past_its_receipt_and_held_on_its_retry_starts_nothing(self):
        """The late start killed after its receipt, before its replace (Y's own record detached, the pointer written,
        X's record not kept by Y), ordered again under its nonce once a wait has appeared: the receipt is no replay
        the record confirms, so the start is held, and with Y's own record gone there is nothing to drain. No record
        is made for Y and the receipt stays; once nothing waits, the same start adopts."""
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        late = {"event": "start", "start": {"source": "resume", "move": True, "adoptOnly": True, "nonce": "n-late4"}}
        real_write = sheet._write_file

        def dies_at_state(rec, rel, data):
            if rel == "state.json" and os.path.realpath(rec) == os.path.realpath(sheet.record_dir(x)):
                raise OSError("killed")
            return real_write(rec, rel, data)

        with mock.patch.object(sheet, "_write_file", side_effect=dies_at_state):
            with self.assertRaises(OSError):
                self.raw(y, late)
        receipt = os.path.join(sheet.staging_dir(y), sheet.RECEIPT)
        with open(receipt) as f:
            self.assertEqual(json.load(f)["adopted"]["record"], x)
        before = self.state(x)
        self.assertNotIn("keeper", before)
        self.surface(marker=False)
        out = self.raw(y, late)
        self.assertEqual((out["ok"], out["code"]), (False, "no-record"), out)
        self.assertFalse(os.path.exists(os.path.join(sheet.record_dir(y), "state.json")), "no start made Y a record")
        self.assertEqual(self.state(x), before)
        with open(receipt) as f:
            self.assertEqual(json.load(f)["adopted"]["record"], x, "no start wrote another receipt")
        self.surface()
        out = self.raw(y, late)
        self.assertEqual(out["effects"]["start"]["adopted"], {"record": x, "from": x, "keeperGen": 1}, out)
        st = self.state(x)
        self.assertEqual((st["keeper"], st["keeperGen"]), (y, 1))
        # Its answer lost, ordered again while a wait is back: an adoption the record confirms replays, held or not.
        self.surface(marker=False)
        again = self.raw(y, late)
        self.assertEqual(again["effects"]["start"]["adopted"], out["effects"]["start"]["adopted"], again)
        self.assertNotIn("held", again["effects"])


# ------------------------------------------------------------------ adoption (N6, N8, N9, N12, N27)


class Adoption(Moved):
    def test_a_start_that_asks_adopts_and_the_predecessor_is_fenced(self):
        x, y, _ = self.adopted()
        st = self.state(x)
        self.assertEqual((st["session"], st["keeper"], st["keeperGen"], "formerKeepers" in st), (x, y, 1, False))
        self.assertEqual(self.pointer(y), x + "\n")
        self.assertFalse(os.path.exists(sheet.record_dir(y)), "no directory of Y's")
        for event in ({"event": "drain"}, {"event": "start", "start": {"source": "resume"}},
                      {"event": "landed", "keys": []}, {"event": "cleared", "keys": []}):
            out = self.raw(x, event)
            self.assertEqual((out["ok"], out["code"], out["keeper"], out["keeperGen"]), (False, "not-keeper", y, 1))
        self.assertEqual(self.state(x), st, "nothing written")
        with open(os.path.join(sheet.staging_dir(y), sheet.RECEIPT)) as f:
            r = json.load(f)
        self.assertEqual((r["fence"], r["adopted"]), (1, {"record": x, "from": x, "keeperGen": 1}))

    def test_the_adopters_context_lists_the_records_questions(self):
        x, _ = self.asked("Which branch?")
        y = self.move(x)
        out = self.moved_start(y)
        ctx = out["effects"]["context"]
        self.assertTrue(ctx.startswith("[sheet v1] Your question sheet, after this conversation moved to a new "
                                       "session.\n"), ctx)
        self.assertIn('Open: q1 (revision 1) — "Which branch?"', ctx)

    def assert_nothing_adopted(self, x, y, before):
        self.assertEqual(self.state(x), before)
        self.assertIsNone(self.pointer(y))

    def test_each_wait_holds_both_transitions_back(self):
        """N8, N9, N27: with an earlier module active on the record, an earlier daemon running, or a surface that
        does not read keepers alive, a start that asks adopts nothing and leaves no pointer, and the probe says why;
        once the condition is gone the next start adopts."""
        for why in ("module", "daemon", "no-marker", "marker-of-another"):
            with self.subTest(why=why):
                self.fresh()
                x, proc = self.asked()
                y = self.move(x)
                undo = self.hold(why, x, proc)
                before = self.state(x)
                sminos.forget_caches()
                m = sheet.probe(y, move=True)["move"]
                self.assertEqual(m["due"], "adopt")
                self.assertEqual(m["waits"], {"module": "an earlier module runs %s" % x[:8],
                                              "daemon": "an earlier sminos daemon runs"}.get(
                    why, "the surface standin does not read keepers"))
                out = self.moved_start(y)
                self.assertNotIn("adopted", out["effects"]["start"])
                self.assertEqual(self.state(x)["seq"], before["seq"])
                self.assertNotIn("keeper", self.state(x))
                self.assertIsNone(self.pointer(y))
                undo()
                out = self.moved_start(y)
                self.assertEqual(out["effects"]["start"]["adopted"]["record"], x, why)

    def hold(self, why, x, proc):
        if why == "module":
            path = os.path.join(sheet.staging_dir(x), sheet.RECEIPT)
            with open(path) as f:
                r = json.load(f)
            r.pop("fence")
            with open(path, "w") as f:
                json.dump(r, f)
            return lambda: self.end(proc)
        if why == "daemon":
            holder = self.daemon_holding()
            return lambda: self.write_daemon_file(holder.pid)
        self.surface(marker=why == "marker-of-another", pid=1)
        return lambda: self.surface()

    def daemon_holding(self):
        """A process holding the daemon's run lock as `daemon run` does, writing no file of its own: an earlier
        daemon."""
        path = os.path.join(os.environ["SMINOS_HOME"], "daemon", "run.lock")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", (
            "import fcntl, os, sys, time\n"
            "f = open(sys.argv[1], 'a+'); fcntl.flock(f, fcntl.LOCK_EX); f.seek(0); f.truncate()\n"
            "f.write('pid %d since now' % os.getpid()); f.flush(); print('held', flush=True); time.sleep(600)\n"),
            path], stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (holder.kill(), holder.wait(), holder.stdout.close()))
        self.assertEqual(holder.stdout.readline().strip(), "held")
        return holder

    def write_daemon_file(self, pid):
        with open(os.path.join(os.environ["SMINOS_HOME"], "daemon", "sheet.json"), "w") as f:
            json.dump({"pid": pid, "keepers": 1}, f)

    def test_the_daemons_file_naming_another_pid_still_waits(self):
        x, _ = self.asked()
        y = self.move(x)
        holder = self.daemon_holding()
        self.write_daemon_file(holder.pid + 100000)
        self.assertEqual(sheet.probe(y, move=True)["move"]["waits"], "an earlier sminos daemon runs")
        self.write_daemon_file(holder.pid)
        self.assertNotIn("waits", sheet.probe(y, move=True)["move"])

    def test_a_marker_of_a_dead_registration_and_a_stale_registration_wait_for_nothing(self):
        x, _ = self.asked()
        y = self.move(x)
        self.surface()
        d = os.path.join(sheet.sheet_root(), "surfaces")
        with open(os.path.join(d, "old.json"), "w") as f:     # a registration whose heartbeat stopped long ago
            json.dump({"v": 1, "name": "old", "pid": os.getpid(), "url": "http://x", "reach": "local",
                       "heartbeatAt": "2026-01-01T00:00:00.000Z"}, f)
        self.assertNotIn("waits", sheet.probe(y, move=True)["move"])

    def test_with_the_fallback_due_nothing_is_adopted(self):
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        self.ask(y, "toolu_y", [entry("Asked by Y first?")])
        before = self.state(x)
        out = self.moved_start(y)
        self.assertNotIn("adopted", out["effects"]["start"])
        self.assert_nothing_adopted(x, y, before)

    def test_a_death_at_each_point_leaves_no_adoption_or_a_whole_one(self):
        """The step killed after Y's own record is detached, after the pointer, and after the replace: the next start
        completes the adoption, or answers it again."""
        real_replace, real_write = os.replace, sheet._write_file
        for point in ("detached", "pointer", "replaced"):
            with self.subTest(point=point):
                self.fresh()
                x, _ = self.asked()
                y = self.move(x)
                self.start(y, source="fork")
                before = self.state(x)
                ptr = os.path.join(sheet.sheet_root(), ".keepers", y)

                def dies_at_pointer(src, dst):
                    if dst == ptr:
                        raise OSError("killed")
                    return real_replace(src, dst)

                def dies_at_state(rec, rel, data):
                    if rel == "state.json" and os.path.realpath(rec) == os.path.realpath(sheet.record_dir(x)):
                        raise OSError("killed")
                    return real_write(rec, rel, data)

                if point == "detached":
                    patch = mock.patch("os.replace", side_effect=dies_at_pointer)
                elif point == "pointer":
                    patch = mock.patch.object(sheet, "_write_file", side_effect=dies_at_state)
                else:
                    patch = contextlib.nullcontext()
                with patch:
                    try:
                        first = self.moved_start(y, nonce="n0001")
                    except OSError:
                        first = None
                if point == "replaced":
                    self.assertEqual(first["effects"]["start"]["adopted"]["record"], x)
                else:
                    self.assertEqual(self.state(x), before, "no adoption")
                self.assertFalse(os.path.exists(os.path.join(sheet.record_dir(y), "state.json")), "Y's own is gone")
                again = self.moved_start(y, nonce="n0001")
                self.assertTrue(again["ok"], again)
                self.assertEqual(again["effects"]["start"]["adopted"], {"record": x, "from": x, "keeperGen": 1})
                st = self.state(x)
                self.assertEqual((st["keeper"], st["keeperGen"]), (y, 1))
                self.assertEqual(self.pointer(y), x + "\n")

    def test_an_answer_queued_for_a_running_subagent_goes_to_it_at_the_adopting_start(self):
        """A subagent's question answered after X parked and before Y's first start drains it: the adopting start
        that carries the running agents gives the answer to the subagent directly (N7); one that carries none, to
        the main conversation."""
        for running in (["a1"], None):
            with self.subTest(running=running):
                self.fresh()
                x, proc = self.asked()
                self.ask(x, "toolu_a", [entry("Agent's question?")], asker={"agentId": "a1", "name": "reviewer"})
                self.end(proc)
                y = self.move(x)
                self.answer(x, "q2", ["Yes"])
                agents = None if running is None else {"running": running, "direct": True}
                out = self.moved_start(y, agents=agents)
                self.assertEqual(out["effects"]["start"]["adopted"]["record"], x, out)
                o = next(o for o in self.state(x)["pending"] if o["id"] == "q2")
                self.assertEqual((o["recipient"], o["taken"]),
                                 ({"agentId": "a1"}, True) if running else ("main", False))

    def test_ordered_again_after_a_subagents_answer_it_answers_the_adoption_and_resets_nothing(self):
        x, _ = self.asked()
        y = self.move(x)
        first = self.moved_start(y, nonce="n0002")
        self.ask(y, "toolu_a", [entry("Agent's question?")], asker={"agentId": "a1", "name": "reviewer"})
        self.answer(y, "q2", ["Yes"])
        self.step(y, {"event": "drain", "agents": {"running": ["a1"], "direct": True}})
        again = self.moved_start(y, nonce="n0002", agents={"running": ["a1"], "direct": True})
        self.assertEqual(again["effects"]["start"]["adopted"], first["effects"]["start"]["adopted"])
        o = next(o for o in self.state(x)["pending"] if o["id"] == "q2")
        self.assertEqual((o["recipient"], o["taken"], "seam" in o), ({"agentId": "a1"}, True, False))
        self.assertEqual(self.state(x)["keeperGen"], 1)

    def test_an_adopting_start_ordered_again_applies_none_of_its_acks_or_agents(self):
        """The start's reply lost after its replace, the module orders it again with the acks and the agents it
        holds now: the retry only drains. A subagent's answer stays the subagent's, the call stays staged."""
        x, _ = self.asked()
        y = self.move(x)
        self.moved_start(y, nonce="n0004", agents={"running": ["a1"], "direct": True})    # its reply dropped
        self.ask(y, "toolu_a", [entry("Agent's question?")], asker={"agentId": "a1", "name": "reviewer"})
        self.answer(y, "q2", ["Yes"])
        self.step(y, {"event": "drain", "agents": {"running": ["a1"], "direct": True}})
        calls = [c["callId"] for c in self.state(x)["calls"]]
        self.assertIn("toolu_a", calls)
        again = self.raw(y, {"event": "start", "start": {"source": "fork", "move": True, "nonce": "n0004"},
                             "agents": {"running": [], "direct": True}, "acked": ["toolu_a"]})
        self.assertEqual(again["effects"]["start"]["adopted"], {"record": x, "from": x, "keeperGen": 1}, again)
        o = next(o for o in self.state(x)["pending"] if o["id"] == "q2")
        self.assertEqual((o["recipient"], o["taken"], "seam" in o), ({"agentId": "a1"}, True, False))
        self.assertEqual([c["callId"] for c in self.state(x)["calls"]], calls, "no ack applied")

    def test_a_line_put_to_the_adopters_own_record_reads_its_verdict_after_the_adoption(self):
        """N12: the adopter's own record is drained before it is detached; what a line put to it came to goes with
        the session to the record it adopts."""
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        [k] = self.put(y, {"kind": "dismiss", "id": "q7"})
        out = self.raw(y, {"event": "start", "start": {"source": "fork", "move": True}, "keys": [k]})
        self.assertEqual(out["effects"]["start"]["adopted"]["record"], x, out)
        self.assertEqual(out["effects"]["verdicts"][k]["verdict"], "closed")
        code, shown = self.cli("sheet", "show", "--session", y, "--json", "--keys", k)
        self.assertEqual(code, 0, shown)
        self.assertEqual([(v["key"], v["state"]) for v in json.loads(shown)["sent"]], [(k, "closed")])

    def test_an_adoption_whose_row_is_superseded_while_it_waits_for_the_locks_makes_none(self):
        x, _ = self.asked()
        y = self.move(x)
        before = self.state(x)
        with self.entering(x, lambda: self.write(x, row(x, str(uuid.uuid4())))):
            out = self.moved_start(y)
        self.assertTrue(out["ok"], out)
        self.assertNotIn("adopted", out["effects"]["start"])
        self.assertEqual(self.state(x), before)
        self.assertIsNone(self.pointer(y))

    def test_ordered_twice_at_once_one_adopts_and_the_other_answers_the_same(self):
        x, _ = self.asked()
        y = self.move(x)
        outs = []
        threads = [threading.Thread(target=lambda: outs.append(sheet.run_step(y, json.dumps(
            {"event": "start", "runner": "terminal", "start": {"source": "fork", "move": True, "nonce": "n0003"}})
            .encode()))) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([o["effects"]["start"].get("adopted") for o in outs],
                         [{"record": x, "from": x, "keeperGen": 1}] * 2)
        self.assertEqual(self.state(x)["keeperGen"], 1)

    def test_a_fork_with_no_row_is_a_start_as_any(self):
        x, _ = self.asked()
        fork = str(uuid.uuid4())
        before = self.state(x)
        out = self.moved_start(fork)
        self.assertEqual(out["effects"]["start"]["empty"], "fork")
        self.assertNotIn("adopted", out["effects"]["start"])
        self.assertEqual(self.state(x), before, "the parent's record and keeper as they were")
        self.assertTrue(os.path.isfile(os.path.join(sheet.record_dir(fork), "state.json")))


# ------------------------------------------------------------------ the seam and a subagent (N7)


class TheSeam(Moved):
    def test_every_outcome_pending_at_the_change_is_held_for_the_main_conversation(self):
        x, proc = self.asked()
        self.ask(x, "toolu_a", [entry("Agent's question?")], asker={"agentId": "a1", "name": "reviewer"})
        self.answer(x, "q2", ["Yes"])
        self.step(x, {"event": "drain", "agents": {"running": ["a1"], "direct": True}})
        self.assertEqual(self.state(x)["pending"][0]["recipient"], {"agentId": "a1"})
        self.end(proc)
        y = self.move(x)
        out = self.moved_start(y, agents={"running": ["a1"], "direct": True})
        o = self.state(x)["pending"][0]
        self.assertEqual((o["recipient"], o["taken"], o["seam"]), ("main", False, 1), "never to the subagent again")
        self.assertEqual(out["view"]["ready"], [], "held: in no envelope")
        self.assertEqual(out["view"]["pending"][0]["held"], True)
        self.assertNotIn("mainAcceptedAt", out["view"])
        self.assertEqual(out["effects"]["seam"], {"transcript": self.tpath(x), "end": os.path.getsize(self.tpath(x))
                                                  - len(row(x, y).encode()), "keys": [o["key"]], "count": 1})
        # An answer accepted after the change goes to its subagent directly, and unmarked.
        self.ask(y, "toolu_b", [entry("Agent's next?")], asker={"agentId": "a1", "name": "reviewer"})
        self.answer(y, "q3", ["No"])
        out = self.step(y, {"event": "drain", "agents": {"running": ["a1"], "direct": True},
                            "record": x, "keeperGen": 1})
        later = next(o for o in self.state(x)["pending"] if o["id"] == "q3")
        self.assertEqual((later["recipient"], "seam" in later), ({"agentId": "a1"}, False))
        self.assertEqual([e["recipient"] for e in out["view"]["ready"]], [{"agentId": "a1"}])
        cleared = self.step(y, {"event": "cleared", "keys": [o["key"]], "record": x, "keeperGen": 1})
        self.assertNotIn("seam", cleared["effects"])
        self.assertEqual([e["keys"] for e in cleared["view"]["ready"] if e["recipient"] == "main"], [[o["key"]]])


    def test_the_seam_is_the_row_naming_the_keeper_whatever_row_comes_after_it(self):
        x, proc = self.asked()
        self.ask(x, "toolu_a", [entry("Agent's question?")], asker={"agentId": "a1", "name": "reviewer"})
        self.answer(x, "q2", ["Yes"])
        self.step(x, {"event": "drain", "agents": {"running": ["a1"], "direct": True}})
        self.end(proc)
        y = self.move(x)
        end = os.path.getsize(self.tpath(x)) - len(row(x, y).encode())
        self.moved_start(y, agents={"running": ["a1"], "direct": True})
        self.move(x)                       # X, resumed, moves again: a row naming another session after Y's
        seam = self.step(y, {"event": "drain", "record": x, "keeperGen": 1})["effects"]["seam"]
        self.assertEqual((seam["transcript"], seam["end"], seam["count"]), (self.tpath(x), end, 1))


# ------------------------------------------------------------------ the door, the reader, the probe (N15, N28)


class TheDoor(Moved):
    def test_a_put_under_each_address_lands_in_the_one_record_and_tells_the_keeper(self):
        x, y, _ = self.adopted()
        z = self.move(y)
        self.moved_start(z)
        st = self.state(x)
        self.assertEqual((st["keeper"], st["keeperGen"], st["formerKeepers"]), (z, 2, [y]))
        told = bridge_standin.StandIn(CLI, z, ops=["sheet"], env=dict(os.environ))
        self.addCleanup(told.stop)
        keys = []
        for n, who in enumerate((x, y, z)):
            line = {"v": 1, "key": "cli-move%04d" % n, "kind": "dismiss", "id": "q9", "by": "cli"}
            code, out = self.cli("sheet", "put", "--session", who, stdin=json.dumps(line) + "\n")
            self.assertEqual(code, 0, out)
            self.assertEqual(json.loads(out)["session"], who, "the session asked")
            keys.append(line["key"])
        self.assertEqual([x["key"] for x in self.inbox(x)], keys)
        self.assertEqual(len([c for c in told.commands if c.get("op") == "sheet"]), 3, "the keeper's bridge told")
        self.assertFalse(os.path.exists(sheet.record_dir(y)) or os.path.exists(sheet.record_dir(z)))

    def test_a_put_judged_for_the_keeper_before_the_change_is_refused_with_exit_6(self):
        x, y, _ = self.adopted()
        line = {"v": 1, "key": "cli-judged01", "kind": "dismiss", "id": "q1", "by": "cli"}
        was = self.inbox(x)
        code, out = self.cli("sheet", "put", "--session", y, "--keeper", x, "--keeper-gen", "0", "--no-wait",
                             stdin=json.dumps(line) + "\n")
        self.assertEqual(code, 6, out)
        self.assertEqual(json.loads(out.splitlines()[0]), {"session": y, "keeper": y, "keeperGen": 1})
        self.assertEqual(self.inbox(x), was, "nothing appended")
        code, out = self.cli("sheet", "put", "--session", y, "--keeper", y, "--keeper-gen", "1", "--no-wait",
                             stdin=json.dumps(line) + "\n")
        self.assertEqual(code, 0, out)
        code, out = self.cli("sheet", "put", "--session", x, "--no-wait",
                             stdin=json.dumps(dict(line, key="cli-judged02")) + "\n")
        self.assertEqual(code, 0, out)
        self.assertEqual([x_["key"] for x_ in self.inbox(x)][-2:], ["cli-judged01", "cli-judged02"])
        code, out = self.cli("sheet", "put", "--session", y, "--keeper", y, "--no-wait", stdin=json.dumps(line) + "\n")
        self.assertEqual(code, 2, out)

    def test_a_judged_put_an_adoption_overtakes_at_the_lock_is_refused_with_exit_6(self):
        x, proc = self.asked()
        self.end(proc)
        y = self.move(x)
        self.start(y, source="fork")
        line = {"v": 1, "key": "cli-overtaken1", "kind": "dismiss", "id": "q1", "by": "cli"}
        with self.entering(y, lambda: self.assertIn("adopted", self.moved_start(y)["effects"]["start"])):
            code, out = self.cli("sheet", "put", "--session", y, "--keeper", y, "--keeper-gen", "0", "--no-wait",
                                 stdin=json.dumps(line) + "\n")
        self.assertEqual(code, 6, out)
        self.assertEqual(json.loads(out.splitlines()[0]), {"session": y, "keeper": y, "keeperGen": 1})
        self.assertNotIn(line["key"], self.inbox_keys(x))

    def test_a_put_through_a_pointer_removed_at_the_lock_appends_nothing_to_the_record_made_after(self):
        x, y, _ = self.adopted()

        def removed_and_made_again():
            shutil.rmtree(sheet.record_dir(x))
            os.unlink(os.path.join(sheet.sheet_root(), ".keepers", y))
            self.start(x, source="resume")             # X resumed: a record of its own, made at the same path
        line = {"v": 1, "key": "cli-replaced01", "kind": "dismiss", "id": "q1", "by": "cli"}
        with self.entering(x, removed_and_made_again):
            code, out = self.cli("sheet", "put", "--session", y, "--no-wait", stdin=json.dumps(line) + "\n")
        self.assertEqual(code, sheet.EXIT_NO_SHEET, out)
        self.assertEqual(self.inbox_keys(x), [], "nothing in the record made after")

    def test_a_fifo_where_a_record_or_a_pointer_is_blocks_nothing(self):
        y, z = str(uuid.uuid4()), str(uuid.uuid4())
        fifos = [os.path.join(sheet.record_dir(y), "state.json"), os.path.join(sheet.sheet_root(), ".keepers", z)]
        for f in fifos:
            os.makedirs(os.path.dirname(f), exist_ok=True)
            os.mkfifo(f)
        line = {"v": 1, "key": "cli-fifo00001", "kind": "dismiss", "id": "q1", "by": "cli"}
        got = {}

        def read():
            got["put"] = self.cli("sheet", "put", "--session", y, "--no-wait", stdin=json.dumps(line) + "\n")
            got["z"] = sheet.resolve_record(z)
        t = threading.Thread(target=read, daemon=True)
        t.start()
        t.join(10)
        if t.is_alive():
            for f in fifos:                # a writer's open and close lets a blocked reader go, at its end
                try:
                    os.close(os.open(f, os.O_WRONLY | os.O_NONBLOCK))
                except OSError:
                    pass
            t.join(10)
            self.fail("a FIFO was opened and waited on")
        self.assertEqual(got["put"][0], 1, got)
        self.assertIn("state.json is not a file", got["put"][1])
        self.assertIsNone(got["z"], "a FIFO is no pointer")

    def test_a_session_with_any_role_does_not_answer_the_sheet(self):
        x, y, _ = self.adopted()
        for me in (x, y):
            with self.subTest(me=me), mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": me}):
                code, out = self.cli("sheet", "answer", "--session", x if me == y else y, "q1", "--text", "mine")
                self.assertEqual(code, 2, out)
                self.assertIn("own sheet", out)

    def test_an_adoption_after_the_first_look_is_judged_again_under_the_lock(self):
        """Y not yet on X's record at the command's first look, its keeper once the append has the lock: the command
        is Y's on its own sheet, and nothing is appended."""
        for verb, argv in (("answer", ["q1", "--text", "mine"]), ("dismiss", ["q1"]), ("retract", ["cli-00000001"])):
            with self.subTest(verb=verb):
                self.fresh()
                x, proc = self.asked()
                self.end(proc)
                y = self.move(x)
                before = self.inbox_keys(x)
                with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": y}), \
                        self.entering(x, lambda: self.assertIn("adopted", self.moved_start(y)["effects"]["start"])):
                    code, out = self.cli("sheet", verb, "--session", x, *argv)
                self.assertEqual(code, 2, out)
                self.assertIn("own sheet", out)
                self.assertEqual(self.state(x)["keeper"], y)
                self.assertEqual(self.inbox_keys(x), before, "nothing appended")

    def test_show_under_each_address_and_its_wordings(self):
        x, proc = self.asked()
        self.ask(x, "toolu_2", [entry("Second?")])
        self.answer(x, "q2", ["Yes"])
        self.step(x, {"event": "drain"})
        self.end(proc)
        y = self.move(x)
        self.moved_start(y)
        _, under_x = self.cli("sheet", "show", "--session", x, "--json")
        _, under_y = self.cli("sheet", "show", "--session", y, "--json")
        self.assertEqual(json.loads(under_x), json.loads(under_y))
        m = json.loads(under_y)
        self.assertEqual((m["session"], m["keeper"], m["keeperGen"]), (x, y, 1))
        self.assertEqual(m["pending"][0]["seam"], 1)
        _, plain_x = self.cli("sheet", "show", "--session", x)
        _, plain_y = self.cli("sheet", "show", "--session", y)
        self.assertIn("kept by %s" % y, plain_x)
        self.assertNotIn("kept by", plain_y)
        self.assertIn("accepted, delivery before the move not confirmed: q2", plain_y)
        st = self.state(x)
        st["pending"][0].pop("seam")
        st["pending"][0]["notDelivered"] = {"at": st["pending"][0]["acceptedAt"], "successor": y}
        with open(os.path.join(sheet.record_dir(x), "state.json"), "w") as f:
            json.dump(st, f)
        _, plain = self.cli("sheet", "show", "--session", x)
        self.assertIn("accepted, not delivered (the conversation moved on): q2", plain)
        self.assertNotIn("accepted, not yet delivered", plain)

    def test_a_prefix_resolves_over_the_pointers(self):
        x, y, _ = self.adopted()
        code, out = self.cli("sheet", "show", y[:8], "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["session"], x)

    # --storage (doperpowers #783, MAWS #1072): Y keeps X's record by its pointer and has a record of its own.

    def test_storage_writes_the_record_of_its_directory_and_session_the_one_its_session_has_a_role_on(self):
        x, y, _ = self.adopted()
        self.own_record(y)
        self.assertEqual(sheet.resolve_record(y)["storage"], x, "Y's pointer still names X's record")
        for n, (flag, who, into) in enumerate((("--session", y, x), ("--storage", y, y), ("--storage", x, x))):
            with self.subTest(flag=flag, who=who):
                line = {"v": 1, "key": "cli-storage%03d" % n, "kind": "dismiss", "id": "q1", "by": "cli"}
                before = {s: self.inbox_keys(s) for s in (x, y)}
                code, out = self.cli("sheet", "put", flag, who, "--no-wait", stdin=json.dumps(line) + "\n")
                self.assertEqual(code, 0, out)
                self.assertEqual(json.loads(out)["session"], who, "the session it was given")
                other = y if into == x else x
                self.assertEqual(self.inbox_keys(into), before[into] + [line["key"]])
                self.assertEqual(self.inbox_keys(other), before[other], "nothing in the other record")

    def test_storage_is_judged_by_its_own_records_keeper_and_generation(self):
        """X's record is kept by Y at generation 1, Y's own by Y at generation 0: --storage Y judged for X's pair is
        refused (exit 6, nothing appended) and judged for its own is appended; --session Y judged for X's, as before."""
        x, y, _ = self.adopted()
        self.own_record(y)
        self.assertEqual((self.state(x)["keeper"], self.state(x)["keeperGen"]), (y, 1))
        line = {"v": 1, "key": "cli-storjudg1", "kind": "dismiss", "id": "q1", "by": "cli"}
        before = {s: self.inbox_keys(s) for s in (x, y)}
        code, out = self.cli("sheet", "put", "--storage", y, "--keeper", y, "--keeper-gen", "1", "--no-wait",
                             stdin=json.dumps(line) + "\n")
        self.assertEqual(code, 6, out)
        self.assertEqual(json.loads(out.splitlines()[0]), {"session": y, "keeper": y, "keeperGen": 0})
        self.assertEqual({s: self.inbox_keys(s) for s in (x, y)}, before, "nothing appended")
        code, out = self.cli("sheet", "put", "--storage", y, "--keeper", y, "--keeper-gen", "0", "--no-wait",
                             stdin=json.dumps(line) + "\n")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.inbox_keys(y), before[y] + [line["key"]])
        code, out = self.cli("sheet", "put", "--session", y, "--keeper", y, "--keeper-gen", "1", "--no-wait",
                             stdin=json.dumps(dict(line, key="cli-storjudg2")) + "\n")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.inbox_keys(x), before[x] + ["cli-storjudg2"])

    def test_storage_where_its_directory_holds_no_record_is_no_sheet(self):
        """Y's pointer names X's record and Y has no directory: --storage Y follows no pointer, exit 3, as does a
        session with nothing at all."""
        x, y, _ = self.adopted()
        before = self.inbox_keys(x)
        for who in (y, str(uuid.uuid4())):
            with self.subTest(who=who):
                line = {"v": 1, "key": "cli-stornone", "kind": "dismiss", "id": "q1", "by": "cli"}
                code, out = self.cli("sheet", "put", "--storage", who, "--no-wait", stdin=json.dumps(line) + "\n")
                self.assertEqual(code, sheet.EXIT_NO_SHEET, out)
                self.assertIn("no sheet: %s has no question sheet" % who, out)
                self.assertFalse(os.path.exists(sheet.record_dir(who)), "no record made")
        self.assertEqual(self.inbox_keys(x), before, "nothing through the pointer")

    def test_storage_goes_alone(self):
        """With --session or a member beside it (given empty too), or naming no session id: a usage refusal, exit 2,
        nothing appended."""
        x, y, _ = self.adopted()
        self.own_record(y)
        line = {"v": 1, "key": "cli-storalone", "kind": "dismiss", "id": "q1", "by": "cli"}
        before = {s: self.inbox_keys(s) for s in (x, y)}
        for argv in (["--storage", y, "--session", y], ["--storage", y, "--session", x], [y[:8], "--storage", y],
                     ["--storage", y, "--session", ""], ["", "--storage", y], ["--storage", ""],
                     ["--storage", "not-a-session"]):
            with self.subTest(argv=argv):
                code, out = self.cli("sheet", "put", *argv, "--no-wait", stdin=json.dumps(line) + "\n")
                self.assertEqual(code, 2, out)
                self.assertEqual({s: self.inbox_keys(s) for s in (x, y)}, before, "nothing appended")

    def test_storage_wakes_only_a_bridge_that_drains_the_record_it_wrote(self):
        """X to Y to Z: Z keeps X's record, and Y's pointer still names it. Y has a record of its own, which Y keeps,
        but Y's bridge drains the record Y's address names, X's: --storage Y wakes no bridge and reads queued;
        --session Y and --storage X wake Z, whose address names X's record."""
        x, y, _ = self.adopted()
        z = self.move(y)
        self.moved_start(z)
        self.own_record(y)
        bridges = {s: bridge_standin.StandIn(CLI, s, ops=["sheet"], env=dict(os.environ)) for s in (y, z)}
        for b in bridges.values():
            self.addCleanup(b.stop)

        def told():
            return {s: len([c for c in b.commands if c.get("op") == "sheet"]) for s, b in bridges.items()}
        for n, (flag, who, woken) in enumerate((("--storage", y, {y: 0, z: 0}), ("--session", y, {y: 0, z: 1}),
                                                ("--storage", x, {y: 0, z: 2}))):
            line = {"v": 1, "key": "cli-stortold%d" % n, "kind": "dismiss", "id": "q1", "by": "cli"}
            code, out = self.cli("sheet", "put", flag, who, stdin=json.dumps(line) + "\n")
            self.assertEqual(code, 0, out)
            self.assertEqual(told(), woken, "%s %s" % (flag, who))
            if n == 0:
                self.assertEqual(json.loads(out)["results"], [{"key": line["key"], "state": "queued"}])
        self.assertEqual(self.inbox_keys(y), ["cli-stortold0"])
        self.assertEqual(self.inbox_keys(x)[-2:], ["cli-stortold1", "cli-stortold2"])

    def test_storage_answers_under_the_migrations_lock_and_migrates_nothing(self):
        """Read ahead of the migration, as --session is: the hosted store's put never waits on the registry's lock."""
        x, y, _ = self.adopted()
        self.own_record(y)
        home = os.environ["SMINOS_HOME"]
        os.chmod(home, 0o755)       # a root the migration would tighten to 0700
        lock = os.path.join(os.environ["HOME"], ".claude", ".agora-migrate.lock")
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        line = {"v": 1, "key": "cli-stormigr1", "kind": "dismiss", "id": "q1", "by": "cli"}
        with open(lock, "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            p = subprocess.run([CLI, "sheet", "put", "--storage", y, "--no-wait"], input=json.dumps(line) + "\n",
                               capture_output=True, text=True, timeout=60, env=dict(os.environ))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)["session"], y)
        self.assertEqual(self.inbox_keys(y), [line["key"]])
        self.assertEqual(os.stat(home).st_mode & 0o777, 0o755, "no migration ran")


class TheProbe(Moved):
    BEFORE = ["open", "pending", "queued", "record", "remotes", "surface", "surfaces"]

    def probe(self, sid, **k):
        sminos.forget_caches()
        return sheet.probe(sid, **k)

    def test_a_session_never_moved_reads_as_before(self):
        x, _ = self.asked()
        p = self.probe(x)
        self.assertEqual(sorted(set(p) - {"role", "storage", "facts"}), self.BEFORE)
        self.assertEqual((p["record"], p["open"], p["role"], p["storage"]), (True, 1, "keeper", x))
        self.assertEqual(self.probe(str(uuid.uuid4()))["record"], False)
        self.assertNotIn("role", self.probe(str(uuid.uuid4())))
        self.assertIsNone(self.probe(x, move=True)["move"], "no row names it")

    def test_each_role(self):
        x, y, _ = self.adopted()
        self.assertEqual({k: self.probe(y)[k] for k in ("role", "storage", "record", "open")},
                         {"role": "keeper", "storage": x, "record": True, "open": 1}, "the keeper by its pointer")
        p = self.probe(x)
        self.assertEqual({k: p.get(k) for k in ("role", "storage", "keeper", "record", "open")},
                         {"role": "predecessor", "storage": x, "keeper": y, "record": False, "open": 0},
                         "the storage session kept by another")
        z = self.move(y)
        self.moved_start(z)
        self.assertEqual({k: self.probe(y).get(k) for k in ("role", "keeper")}, {"role": "predecessor", "keeper": z},
                         "a former keeper")

    def test_a_keeper_whose_own_transcript_ends_in_a_row_is_a_predecessor(self):
        x, _ = self.asked()
        y = self.move(x)          # no one adopted: the record names no keeper, X keeps it
        p = self.probe(x)
        self.assertEqual({k: p.get(k) for k in ("role", "storage", "successor")},
                         {"role": "predecessor", "storage": x, "successor": y}, "it keeps its own")
        self.moved_start(y)
        w = self.move(y)
        p = self.probe(y)
        self.assertEqual({k: p.get(k) for k in ("role", "storage", "successor")},
                         {"role": "predecessor", "storage": x, "successor": w}, "it keeps another's")

    def test_a_record_that_fell_back(self):
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        self.ask(y, "toolu_y", [entry("Mine?")])
        m = self.probe(y, move=True)["move"]
        self.assertEqual((m["storage"], m["keeper"], m["due"], m["why"]), (x, x, "fallback", "asked"))
        self.assertEqual(m["seam"]["keys"], [])
        bound = {k: m["seam"][k] for k in sheet.BOUND}
        self.assertEqual(bound, {"record": x, "keeperGen": 0, "transcript": self.tpath(x),
                                 "end": os.path.getsize(self.tpath(x)) - len(row(x, y).encode())})
        event = dict(bound, event="fallback", readAt=m["seam"]["readAt"], searched=[], landed=[])
        before = self.state(x)
        for k, v in (("end", bound["end"] + 1), ("keeperGen", 1), ("record", str(uuid.uuid4())),
                     ("transcript", os.path.join(self.home, "other", x + ".jsonl"))):
            with self.subTest(drifted=k):
                out = self.raw(y, dict(event, **{k: v}))
                self.assertEqual((out["ok"], out["code"]), (False, "drifted"), out)
                self.assertEqual(self.state(x), before, "nothing written")
        out = self.raw(y, event)
        self.assertEqual(out, {"ok": True, "fallback": {"record": x, "why": "asked", "withdrew": ["q1"],
                                                        "notDelivered": []}})
        p = self.probe(x)
        self.assertEqual({k: p.get(k) for k in ("role", "storage", "successor")},
                         {"role": "predecessor", "storage": x, "successor": y})
        code, out = self.cli("sheet", "put", "--session", x, "--no-wait",
                             stdin=json.dumps({"v": 1, "key": "cli-late0001", "kind": "dismiss", "id": "q1",
                                               "by": "cli"}) + "\n")
        self.assertEqual(code, 5, out)
        code, out = self.cli("sheet", "put", "--session", x, "--keeper", x, "--keeper-gen", "1", "--no-wait",
                             stdin=json.dumps({"v": 1, "key": "cli-late0002", "kind": "dismiss", "id": "q1",
                                               "by": "cli"}) + "\n")
        self.assertEqual(code, 6, "judged for another generation: told so before that it fell back")

    def test_a_role_or_a_move_that_cannot_be_read_is_said_so(self):
        x, _ = self.asked()
        bad = os.path.join(self.home, "unreadable", x + ".jsonl")
        os.makedirs(bad)
        p = self.probe(x, transcript=bad)
        self.assertEqual(p["role"], "unknown", p)
        self.assertIn(bad, p["unknown"])
        self.assertEqual((p["record"], "successor" in p), (False, False), "no keeper's sheet, no predecessor's row")
        w = str(uuid.uuid4())
        os.makedirs(os.path.join(sheet.record_dir(w), "state.json"))
        p = self.probe(w)
        self.assertEqual((p["role"], p["storage"], p["record"]), ("unknown", w, False), p)
        self.assertIn("state.json", p["unknown"])
        y = str(uuid.uuid4())
        p = self.probe(y, move=True, transcript=os.path.join(self.home, "unreadable", y + ".jsonl"))
        self.assertIsNone(p["move"])
        self.assertIn("could not be read", p["moveUnread"])
        p = self.probe(y, move=True)
        self.assertIsNone(p["move"])
        self.assertIn("the record of %s could not be read" % w, p["moveUnread"], "W's record might have named it")
        shutil.rmtree(sheet.record_dir(w))
        self.assertNotIn("moveUnread", self.probe(y, move=True), "no row names it: no move, and nothing unread")

    def fell_back_due(self):
        """X asked, moved to Y, Y asked first: the fallback due, and the bound event the probe gives for it."""
        x, _ = self.asked()
        y = self.move(x)
        self.start(y, source="fork")
        self.ask(y, "toolu_y", [entry("Mine?")])
        seam = self.probe(y, move=True)["move"]["seam"]
        event = {k: seam[k] for k in sheet.BOUND}
        event.update(event="fallback", readAt=seam["readAt"], searched=[], landed=[])
        return x, y, event

    def test_a_fallback_whose_row_is_superseded_while_it_waits_for_the_lock_is_refused(self):
        x, y, event = self.fell_back_due()
        before = self.state(x)
        with self.entering(x, lambda: self.write(x, row(x, str(uuid.uuid4())))):
            out = self.raw(y, event)
        self.assertEqual((out["ok"], out["code"]), (False, "drifted"), out)
        self.assertEqual(self.state(x), before, "nothing withdrawn, nothing marked")

    def test_a_successors_own_record_that_cannot_be_read_makes_no_transition(self):
        x, y, event = self.fell_back_due()
        before = self.state(x)
        os.rename(os.path.join(sheet.record_dir(y), "state.json"), os.path.join(sheet.record_dir(y), "aside"))
        os.makedirs(os.path.join(sheet.record_dir(y), "state.json"))
        m = self.probe(y, move=True)["move"]
        self.assertEqual((m["storage"], m["due"], "seam" in m, "why" in m), (x, "unknown", False, False), m)
        self.assertIn("state.json", m["unknown"])
        out = self.raw(y, event)
        self.assertEqual((out["ok"], out["code"]), (False, "not-read"), out)
        self.moved_start(y)
        self.assertEqual(self.state(x), before, "neither fallen back nor adopted")
        self.assertIsNone(self.pointer(y))

    def test_a_probe_that_waits_finds_a_row_written_while_it_waits(self):
        x, _ = self.asked()
        y = str(uuid.uuid4())
        later = threading.Timer(0.3, lambda: self.write(x, row(x, y)))
        later.start()
        self.addCleanup(later.cancel)
        t = time.monotonic()
        m = self.probe(y, move=True, wait_ms=3000)["move"]
        self.assertEqual(m["storage"], x)
        self.assertLess(time.monotonic() - t, 2.5)
        t = time.monotonic()
        self.assertIsNone(self.probe(str(uuid.uuid4()), move=True, wait_ms=500)["move"])
        self.assertGreaterEqual(time.monotonic() - t, 0.45)

    def test_a_probe_that_waits_reads_a_keepers_transcript_again_only_for_what_was_added(self):
        """Within one probe's wait, a keeper's transcript unchanged since the last poll is not read again, and one
        that grew is read only from where it was cut; the row written meanwhile is found."""
        x, _ = self.asked()
        y = str(uuid.uuid4())
        self.write(x, "".join(turn(x, "work %d" % i) for i in range(2000)))
        path = os.path.realpath(self.tpath(x))
        size = os.path.getsize(path)
        got, polls = [], []
        real_open = open

        class Counted:
            def __init__(self, f):
                self.f = f

            def read(self, n=-1):
                b = self.f.read(n)
                got.append(len(b))
                return b

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return self.f.__exit__(*a)

            def __getattr__(self, name):
                return getattr(self.f, name)

        def counted(p, *a, **k):
            f = real_open(p, *a, **k)
            return Counted(f) if isinstance(p, str) and os.path.realpath(p) == path else f

        real_find = sheet.find_move

        def find(*a, **k):
            found = real_find(*a, **k)
            polls.append(sum(got))     # what was read of X's transcript once each poll is done
            if len(polls) == 3:
                self.write(x, row(x, y))
            return found

        with mock.patch.object(sheet, "open", side_effect=counted, create=True), \
                mock.patch.object(sheet, "find_move", side_effect=find):
            m = self.probe(y, move=True, wait_ms=60000)["move"]
        self.assertEqual(m["storage"], x)
        self.assertEqual(len(polls), 4, polls)
        self.assertGreaterEqual(polls[0], size, "the first poll reads it whole")
        self.assertEqual(polls[2] - polls[0], 0, "two polls of a transcript unchanged read nothing of it")
        self.assertLess(polls[3] - polls[2], size // 10, "the poll after the row reads what was added")

    def test_the_transcript_beside_bounds_where_it_looks(self):
        x, _ = self.asked()
        y = self.move(x)
        elsewhere = os.path.join(self.home, "other", y + ".jsonl")
        self.assertIsNone(self.probe(y, move=True, transcript=elsewhere)["move"], "no keeper's transcript beside it")
        self.assertEqual(self.probe(y, move=True, transcript=self.tpath(y))["move"]["storage"], x)


# ------------------------------------------------------------------ the cleanup (N16)


class TheCleanup(Moved):
    def aged(self, sid, seconds):
        t = time.time() - seconds
        os.utime(os.path.join(sheet.record_dir(sid), "state.json"), (t, t))

    def sweep(self):
        sminos.forget_caches()
        self.daemon.sweep_sheets()
        sminos.forget_caches()

    def gone(self, sid):
        os.unlink(self.tpath(sid))
        self.forget()

    def exists(self, sid):
        return os.path.isfile(os.path.join(sheet.record_dir(sid), "state.json"))

    def test_the_sweep_judges_the_keeper(self):
        x, y, _ = self.adopted()
        self.write(y, turn(y))
        self.launched(y)
        self.gone(x)
        self.aged(x, 2 * 3600)
        self.sweep()
        self.assertTrue(self.exists(x), "X gone, but Y's transcript stands")
        self.gone(y)
        self.aged(x, 2 * 3600)
        self.sweep()
        self.assertFalse(self.exists(x))
        self.assertIsNone(self.pointer(y), "its pointer with it")
        self.assertFalse(os.path.exists(sheet.staging_dir(y)) or os.path.exists(sheet.staging_dir(x)))

    def test_remove_naming_x_and_a_clear_in_a_resumed_x_leave_it_while_y_runs(self):
        x, y, _ = self.adopted()
        _, yproc = self.session(sid=y)
        self.write(y, turn(y))
        code, out = self.cli("sheet", "remove", "--session", x)
        self.assertEqual(code, 2, out)
        self.assertIn(y, out)
        self.assertTrue(self.exists(x))
        code, out = self.cli("sheet", "witness", "--session", x)
        self.assertEqual(code, sheet.EXIT_NO_SHEET, "X keeps nothing")
        self.end(yproc)
        code, out = self.cli("sheet", "remove", "--session", x)
        self.assertEqual(code, 0, out)
        self.assertFalse(self.exists(x))

    def clear_note(self, sid, pid):
        """smns-cleared.sh, run as the engine runs it at a /clear of `sid` in process `pid`."""
        payload = json.dumps({"session_id": sid, "reason": "clear", "hook_event_name": "SessionEnd"})
        subprocess.run(["bash", CLEARED_HOOK], input=payload, text=True, check=True,
                       env=dict(os.environ, CLAUDE_PID=str(pid)))

    def test_a_clears_note_binds_the_record_its_session_keeps(self):
        x, y, _ = self.adopted()
        self.clear_note(x, 4242001)        # a /clear in a resumed X: its note names X, who keeps nothing
        self.write(y, turn(y))
        self.sweep()
        self.assertTrue(self.exists(x), "a note naming X does not remove a record Y keeps")
        with open(os.path.join(os.environ["SMINOS_HOME"], "cleared", "4242001.sheet")) as f:
            witnessed = f.read().strip()
        self.assertEqual(sheet.parse_identity(witnessed)[:2], sheet.record_identity(sheet.record_dir(x))[:2])
        self.clear_note(y, 4242002)        # a /clear in Y: witnessed through its pointer
        with open(os.path.join(os.environ["SMINOS_HOME"], "cleared", "4242002.sheet")) as f:
            self.assertEqual(sheet.parse_identity(f.read().strip()), sheet.record_identity(sheet.record_dir(x)))
        t = time.time() - 120
        os.utime(self.tpath(y), (t, t))
        self.aged(x, 120)
        for n in ("4242001", "4242002"):
            p = os.path.join(os.environ["SMINOS_HOME"], "cleared", n + ".json")
            os.utime(p, (time.time(), time.time()))
        self.sweep()
        self.assertFalse(self.exists(x), "a note witnessed through Y's pointer does")
        self.assertIsNone(self.pointer(y))

    def test_a_clears_note_is_kept_while_the_record_it_may_name_cannot_be_read(self):
        """A /clear's note and its witness, whether the witness reads or not, stay while the record of its session
        cannot be read: its keeper not known is no confirmed mismatch."""
        for witness in ("read", "unread"):
            with self.subTest(witness=witness):
                self.fresh()
                x, proc = self.asked()
                self.end(proc)
                pid = "4242010"
                self.clear_note(x, int(pid))
                d = os.path.join(os.environ["SMINOS_HOME"], "cleared")
                note, seen = os.path.join(d, pid + ".json"), os.path.join(d, pid + ".sheet")
                if witness == "unread":
                    with open(seen, "w") as f:
                        f.write("not an identity\n")
                state = os.path.join(sheet.record_dir(x), "state.json")
                with open(state) as f:
                    body = f.read()
                with open(state, "w") as f:
                    f.write("{")               # its keeper not known
                self.daemon.sweep_cleared()
                self.assertTrue(os.path.exists(note) and os.path.exists(seen), "kept while not known")
                with open(state, "w") as f:
                    f.write(body)

    def test_a_clears_removal_in_y_closes_it_and_one_in_x_is_refused(self):
        x, proc = self.asked()
        self.project(x)                    # q1 in X's project, under X's writer, before the move
        self.end(proc)
        y = self.move(x)
        self.moved_start(y)
        code, w = self.cli("sheet", "witness", "--session", y)
        self.assertEqual(code, 0, w)
        code, out = self.cli("sheet", "remove", "--session", x, "--cleared", "--witness", w.strip(),
                             "--clearing", "4242003")
        self.assertEqual(code, 2, out)
        self.assertTrue(self.exists(x))
        code, out = self.cli("sheet", "remove", "--session", y, "--cleared", "--witness", w.strip(),
                             "--clearing", "4242003")
        self.assertEqual(code, 0, out)
        self.assertFalse(self.exists(x))
        self.assertEqual([a[2] for a in self.answers(x)], ["removed"],
                         "its open question closed, under the writer its question went under")

    def test_remove_through_a_record_that_cannot_be_read_is_refused(self):
        x, y, _ = self.adopted()
        with open(os.path.join(sheet.record_dir(x), "state.json"), "w") as f:
            f.write("{")                   # its keeper not known
        for who in (y, x):
            with self.subTest(who=who):
                code, out = self.cli("sheet", "remove", "--session", who)
                self.assertEqual(code, 1, out)
                self.assertIn("nothing removed", out)
                self.assertTrue(os.path.exists(os.path.join(sheet.record_dir(x), "state.json")))
                self.assertEqual(self.pointer(y), x + "\n")

    def test_a_stale_pointer_is_judged_again_under_its_writers_lock(self):
        """A pointer an hour old whose record does not name it (the start died between the pointer and its replace)
        is judged again under the lock its writer takes: the start completing its adoption meanwhile keeps it."""
        x, _ = self.asked()
        y = self.move(x)
        real = sheet._write_file

        def dies_at_state(rec, rel, data):
            if rel == "state.json" and os.path.realpath(rec) == os.path.realpath(sheet.record_dir(x)):
                raise OSError("killed")
            return real(rec, rel, data)
        with mock.patch.object(sheet, "_write_file", side_effect=dies_at_state):
            try:
                self.moved_start(y, nonce="n0005")
            except OSError:
                pass
        self.assertNotIn("keeper", self.state(x), "the replace never came")
        self.assertEqual(self.pointer(y), x + "\n")
        self.aged_pointer(y)

        def completed():
            self.assertIn("adopted", self.moved_start(y, nonce="n0005")["effects"]["start"])
            self.aged_pointer(y)
        with self.entering(y, completed):
            self.daemon._sweep_moved(sheet)
        self.assertEqual(self.pointer(y), x + "\n", "its record names it now")
        self.assertEqual(self.state(x)["keeper"], y)
        self.daemon._sweep_moved(sheet)
        self.assertEqual(self.pointer(y), x + "\n")

    def test_a_pointer_whose_record_cannot_be_read_is_kept_and_one_whose_record_is_gone_goes(self):
        w, t = str(uuid.uuid4()), str(uuid.uuid4())
        os.makedirs(os.path.join(sheet.record_dir(t), "state.json"))     # a record there, unreadable
        d = os.path.join(sheet.sheet_root(), ".keepers")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, w), "w") as f:
            f.write(t + "\n")
        self.aged_pointer(w)
        self.daemon._sweep_moved(sheet)
        self.assertEqual(self.pointer(w), t + "\n", "not known stale")
        shutil.rmtree(sheet.record_dir(t))
        self.daemon._sweep_moved(sheet)
        self.assertIsNone(self.pointer(w), "its record is gone")

    def test_the_today_evidence_goes_once_its_sessions_transcript_is_gone(self):
        y = str(uuid.uuid4())
        self.write(y, turn(y))
        d = os.path.join(sheet.sheet_root(), ".today")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, y), "w").close()
        self.sweep()
        self.assertTrue(os.path.exists(os.path.join(d, y)))
        self.launched(y)
        self.gone(y)
        self.sweep()
        self.assertFalse(os.path.exists(os.path.join(d, y)))


# ------------------------------------------------------------------ the projection (N17)


class TheProjection(Moved):
    def test_after_a_move_src_names_x_the_writer_is_y_and_nothing_is_written_twice(self):
        x, proc = self.asked("Before the move?")
        self.project(x)
        self.end(proc)
        y = self.move(x)
        self.moved_start(y)
        _, yproc = self.session(sid=y)
        self.write(y, turn(y))
        self.reconcile()
        self.ask(y, "toolu_y", [entry("After the move?")])
        self.answer(y, "q1", ["Yes"])
        self.step(y, {"event": "drain"})
        self.project(y)
        self.assertEqual([q[0] for q in self.questions(x)], [self.src(x, "q1")], "q1 under X's writer, once")
        self.assertEqual([q[0] for q in self.questions(y)], [self.src(x, "q2")], "q2 under Y's: src names X")
        self.assertEqual([a[0] for a in self.answers(x)], [self.src(x, "q1")],
                         "q1's closing where its question went: the asker's writer (append_host routes it there)")
        self.assertEqual(self.answers(y), [], "and not again under the keeper's")

    def test_a_projection_x_cut_after_its_append_is_finished_by_y_without_a_second_line(self):
        x, proc = self.asked("Cut?")
        with self.dies_after_its_append():
            try:
                self.project(x)
            except OSError:
                pass
        self.assertEqual(len(self.questions(x)), 1)
        self.assertEqual(len(self.state(x)["log"]["owed"]), 1, "still owed")
        self.end(proc)
        y = self.move(x)
        self.moved_start(y)
        self.project(y)
        self.assertEqual(self.state(x)["log"]["owed"], [])
        self.assertEqual(len(self.questions(x)) + len(self.questions(y)), 1, "one question event in all")

    def test_two_projections_held_before_their_appends_and_let_go_together_write_once(self):
        x, proc = self.asked("Together?")
        self.end(proc)
        y = self.move(x)
        self.moved_start(y)
        _, yproc = self.session(sid=y)     # the keeper is where q1, never placed yet, goes (N17)
        self.write(y, turn(y))
        self.reconcile()
        real, gate, seen = sminos.append_host, threading.Barrier(2, timeout=5), []

        def held(project, session, events):
            try:
                gate.wait(timeout=1)
            except threading.BrokenBarrierError:
                pass
            seen.append(session)
            return real(project, session, events)
        with mock.patch.object(sminos, "append_host", side_effect=held):
            ts = [threading.Thread(target=lambda s=s: self.safe_project(s)) for s in (x, y)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(len(self.questions(x)) + len(self.questions(y)), 1)

    def test_a_projection_paused_before_an_adoption_and_the_keepers_after_it_write_once(self):
        """X's projection stopped before it places q1; X moves, Y adopts and projects first. Under the projection's
        lock, taken before its snapshot, Y's waits; X's finds the keeper changed at the placement and begins again
        as Y's: one question event in all."""
        x, _ = self.asked("Paused?")
        real, paused, go = sminos.held_member, threading.Event(), threading.Event()

        def here(s):
            if not paused.is_set():
                paused.set()
                go.wait(20)
            return real(s)
        a = threading.Thread(target=lambda: self.safe_project(x, here=here))
        a.start()
        self.assertTrue(paused.wait(10))
        y = self.move(x)
        self.assertIn("adopted", self.moved_start(y)["effects"]["start"])
        _, yproc = self.session(sid=y)
        self.write(y, turn(y))
        self.reconcile()
        b = threading.Thread(target=lambda: self.safe_project(y))
        b.start()
        b.join(1.5)
        go.set()
        a.join(30)
        b.join(30)
        self.assertEqual(len(self.questions(x)) + len(self.questions(y)), 1, "one question event in all")
        self.assertEqual(self.state(x)["log"]["owed"], [])

    def test_a_stops_projection_begun_again_under_the_new_keeper_locates_it_without_the_hooks_hints(self):
        """X's Stop projects with X's transcript and directory; Y adopts before q1 is placed, so the projection
        begins again with Y the writer. Y, a member of another project, is located as Y: q1 goes there."""
        x, _ = self.asked("Where to?")
        other = self.repo("other")
        q = self.project_of(other)
        y = self.move(x)
        _, yproc = self.session(root=other, sid=y)
        self.moved_transcript(y, other)
        self.reconcile(q)
        self.assertEqual(sminos.held_member(y)[0].id, q.id, "Y is a member of the other project")
        real, adopted = sminos.held_member, []

        def located(s, *a, **k):
            if not adopted:
                adopted.append(None)
                adopted[0] = self.moved_start(y)        # Y adopts while X's projection is under way
            return real(s, *a, **k)
        with mock.patch.object(sminos, "held_member", side_effect=located):
            sminos.forget_caches()
            sminos.record_sheet(x, self.tpath(x), self.root)
        self.assertIn("adopted", adopted[0]["effects"]["start"])
        self.assertEqual(self.state(x)["log"]["projects"], {"q1": q.id})
        self.assertEqual([e[0] for e in self.questions(y, q)], [self.src(x, "q1")])
        self.assertEqual(self.questions(x), [])

    def safe_project(self, sid, here=None):
        try:
            sheet.project_log(sid, here=here)
        except (sheet.Busy, sheet.LogFailed):
            pass


# ------------------------------------------------------------------ a chain, staged (N1)


class AChain(Moved):
    def test_x_to_y_to_z_one_record_and_an_answer_under_each_address_reaches_z_once(self):
        x, y, _ = self.adopted()
        os.unlink(self.tpath(x))     # Z finds the move with X's transcript gone
        self.forget()
        z = self.move(y)
        out = self.moved_start(z)
        self.assertEqual(out["effects"]["start"]["adopted"], {"record": x, "from": y, "keeperGen": 2})
        self.assertEqual([self.pointer(s) for s in (y, z)], [x + "\n", x + "\n"])
        for n, who in enumerate((x, y, z)):
            self.ask(z, "toolu_c%d" % n, [entry("Via %d?" % n)])
            self.cli("sheet", "put", "--session", who, "--no-wait",
                     stdin=json.dumps({"v": 1, "key": "cli-chain%04d" % n, "kind": "answer", "id": "q%d" % (n + 2),
                                       "revision": 1, "picks": ["Yes"], "by": "cli"}) + "\n")
        for s in (x, y):
            self.assertEqual(self.raw(s, {"event": "drain"})["code"], "not-keeper")
        view = self.step(z, {"event": "drain", "record": x, "keeperGen": 2})["view"]
        keys = [k for e in view["ready"] for k in e["keys"]]
        self.assertEqual(sorted(k for k in keys if k.startswith("cli-chain")),
                         ["cli-chain0000", "cli-chain0001", "cli-chain0002"])
        self.assertEqual(self.probe_role(y), ("predecessor", z))

    def probe_role(self, sid):
        p = sheet.probe(sid)
        return p.get("role"), p.get("keeper")


# ------------------------------------------------------------------ the daemon's file (N9), the stand-in's marker (N27)


class TheDaemonsFile(Moved):
    def run_loop(self, restart):
        """cmd_run with its projection, loop, uplink, feed and executor stood in: the loop stops at its second
        batch (SIGTERM), or its code changes there and it restarts in place."""
        d = self.daemon
        seen, batches = {}, []
        path = os.path.join(os.environ["SMINOS_HOME"], "daemon", "sheet.json")

        class Loop:
            def __init__(self, *a, **k):
                pass

            def run(self, stop, between):
                while not stop:
                    batches.append(1)
                    if "during" not in seen:
                        seen["during"] = None
                        if os.path.exists(path):
                            with open(path) as f:
                                seen["during"] = json.load(f)
                    if len(batches) == 2 and not restart:
                        os.kill(os.getpid(), signal.SIGTERM)
                    if len(batches) == 2 and restart:
                        return True
                return False

        codes = iter([{"a": "1"}, {"a": "2"}, {"a": "2"}])

        def restarted():
            seen["at restart"] = os.path.exists(path)
            raise OSError("not here")

        class Stopping:
            def __init__(self, *a, **k):
                pass

            def start(self):
                pass

            def stop(self):
                return True

            def bind(self):
                return self

            def close(self):
                pass

        previous = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, previous)
        opened = []

        def kept_open(*a, **k):
            # the run lock a daemon holds for its life: closed here, where the loop returns into the test
            opened.append(open(*a, **k))
            return opened[-1]
        self.addCleanup(lambda: [f.close() for f in opened])
        # The file is cmd_run's, written before the loop and removed after it or before a restart in place.
        with mock.patch.object(d.sminos.sibling_module("sminos_loop"), "Loop", Loop), \
                mock.patch.object(d.sminos.sibling_module("sminos_feed"), "Server", Stopping), \
                mock.patch.object(d.sminos.sibling_module("sminos_executor"), "Supervisor", Stopping), \
                mock.patch.object(d, "start_projection", return_value=Stopping()), \
                mock.patch.object(d, "UplinkSupervisor", Stopping), \
                mock.patch.object(d, "own_code", side_effect=lambda: next(codes, {"a": "2"})), \
                mock.patch.object(d, "settle_code"), mock.patch.object(d, "restart_in_place", side_effect=restarted), \
                mock.patch.object(d, "open", side_effect=kept_open, create=True), \
                contextlib.redirect_stdout(io.StringIO()):
            d.cmd_run(mock.Mock(interval=0.01))
        seen["after"] = os.path.exists(path)
        return seen

    def test_written_at_the_loops_start_and_gone_at_a_clean_stop(self):
        seen = self.run_loop(restart=False)
        self.assertEqual(seen["during"], {"pid": os.getpid(), "keepers": 1})
        self.assertFalse(seen["after"])

    def test_gone_before_a_restart_in_place(self):
        seen = self.run_loop(restart=True)
        self.assertEqual(seen["during"], {"pid": os.getpid(), "keepers": 1})
        self.assertFalse(seen["at restart"])


class TheStandInsMarker(Moved):
    def test_written_with_its_registration_and_left_out_when_told(self):
        d = os.path.join(sheet.sheet_root(), "surfaces")
        subprocess.run([sys.executable, "-B", SURFACE, "--once"], check=True)
        with open(os.path.join(d, "standin.json")) as f:
            pid = json.load(f)["pid"]
        with open(os.path.join(d, "standin.keepers")) as f:
            self.assertEqual(f.read(), "%d\n" % pid)
        subprocess.run([sys.executable, "-B", SURFACE, "--once", "--name", "earlier", "--no-keepers"], check=True)
        self.assertTrue(os.path.exists(os.path.join(d, "earlier.json")))
        self.assertFalse(os.path.exists(os.path.join(d, "earlier.keepers")))


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful()
    # A test is failed once however many of its subtests fail.
    failed = len({getattr(t, "test_case", t).id() for t, _ in result.failures + result.errors})
    print("test_sheet_moved: %d %s" % (result.testsRun - failed - len(result.skipped),
                                       "passed" if ok else "passed, %d failed" % failed))
    sys.exit(0 if ok else 1)
