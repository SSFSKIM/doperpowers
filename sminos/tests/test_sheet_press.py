#!/usr/bin/env python3
"""The question sheet takes a press (C10; docs/doperpowers/plans/2026-12-03-question-sheet-c10-press.md, M1's Proves):
what the published fixtures and the step's vectors do not already hold.

- The door: a press's call goes to press.jsonl alone and today's to inbox.jsonl alone; each refusal of §W2, a mixed
  call and a record that holds nothing (J14) exit 2 with nothing appended; the picks are checked only against the
  question a bound meets (J9, L19); exits 3, 5, 6 and 75 answer a press's call as any, 5 and 6 before J14's rule.
- What `put` prints for a press's lines (J15): the record's verdict, laterVerdicts' first, beside a bridge that says
  another or nothing, and where the record is removed, made again at its path, or cannot be told while the bridge is
  asked; a call of today's prints the bridge's.
- The reader (J16): the two tails as one snapshot; four rounds that keep moving end in exit 75; a record with no press
  file is read with no second look. probe and `show --keys` count and answer a press's key.
- `sminos sheet version` in both forms, ahead of the migration and its lock.
- The digest against the published vectors; the envelope's pressed time; a press's Send delivered together.
- J14 over every fixture and vector: a record that held something holds something after a step, and the only record a
  step deletes held nothing.
- A move (L18, §W10's row 11): the adopting start killed at each point, with a press's line waiting in the record it
  adopts: the next start completes it and the line is applied once.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine).
Run: python3 -B sminos/tests/test_sheet_press.py   (ends `test_sheet_press: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import datetime
import fcntl
import glob
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import test_sheet_moved as moved  # noqa: E402 — the module, so none of its cases runs here
from test_sheet_log import entry  # noqa: E402
import sheet_schema  # noqa: E402

sminos = moved.sminos
sheet = moved.sheet
step_module = moved.step_module
PLUGIN = os.path.dirname(HERE)
CLI = os.path.join(PLUGIN, "skills", "sminos", "scripts", "sminos")
SET = os.path.join(PLUGIN, "types", "sheet")
VECTORS = os.path.join(HERE, "sheet-vectors")
PRESSED = "2026-11-24T08:00:00.000Z"
UTC = datetime.timezone.utc


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def bound(q, **shown):
    """The bound of a press shown `q` with `shown`'s changes (none: the question as it stands)."""
    s = dict(q, **shown)
    return {"id": q["id"], "revision": s["revision"], "digest": sheet.question_digest(s)}


def press(key, kind, b=None, **f):
    """A press's line as a caller hands it to the door: no `at`."""
    line = dict({"v": 1, "key": key, "kind": kind}, **f)
    line.update(by="desk", press={"at": PRESSED})
    if b is not None:
        line["bound"] = b
    return line


def lines_of(*lines):
    return "".join(json.dumps(x) + "\n" for x in lines)


class Press(moved.Moved):
    def door(self, *argv, stdin=""):
        """The command in this process: (exit, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        sminos.forget_caches()
        with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin.encode()))), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                sminos.main(list(argv))
                code = 0
            except SystemExit as e:
                code = e.code or 0
        sminos.forget_caches()
        return code, out.getvalue(), err.getvalue()

    def put_lines(self, sid, *lines, flags=("--no-wait",)):
        return self.door("sheet", "put", "--session", sid, *flags, stdin=lines_of(*lines))

    def sheet_of(self, *entries):
        """A started session asking `entries` in one call: (session, its questions as the record holds them)."""
        sid = str(uuid.uuid4())
        self.start(sid)
        self.ask(sid, "toolu_p1", list(entries))
        return sid, self.state(sid)["questions"]

    def file_of(self, sid, name):
        return os.path.join(sheet.record_dir(sid), name)

    def bytes_of(self, sid, name):
        try:
            with open(self.file_of(sid, name), "rb") as f:
                return f.read()
        except FileNotFoundError:
            return None

    def drain(self, sid, keys=()):
        return self.step(sid, {"event": "drain", "keys": list(keys)})

    def keyed(self, sid, *keys):
        code, out, err = self.door("sheet", "show", "--session", sid, "--json", "--keys", ",".join(keys))
        self.assertEqual(code, 0, err)
        return {s["key"]: s for s in json.loads(out)["sent"]}


# ------------------------------------------------------------------ the door


class TheDoor(Press):
    def test_a_press_goes_to_the_press_file_and_a_line_of_todays_to_the_inbox(self):
        sid, (q1, q2) = self.sheet_of(entry("Ship?"), entry("Merge?"))
        inbox = self.bytes_of(sid, "inbox.jsonl")
        code, out, err = self.put_lines(sid, press("desk-door0001", "dismiss", bound(q1), id="q1",
                                                   keys=["desk-door0009"]),
                                        press("desk-door0002", "answer", bound(q2), id="q2", revision=1,
                                              picks=["Yes"], text="and soon"),
                                        press("desk-door0003", "retract", target="desk-door0008"))
        self.assertEqual(code, 0, err)
        self.assertEqual([r["state"] for r in json.loads(out)["results"]], ["queued"] * 3)
        self.assertEqual(self.bytes_of(sid, "inbox.jsonl"), inbox, "nothing in the inbox")
        got = [json.loads(x) for x in self.bytes_of(sid, sheet.PRESS).splitlines()]
        self.assertEqual([x["key"] for x in got], ["desk-door0001", "desk-door0002", "desk-door0003"])
        self.assertEqual(len({x["batch"] for x in got}), 1, "one batch")
        self.assertEqual(got[0]["keys"], ["desk-door0009"], "an optional field of today's is written as given")
        schema_ = load(os.path.join(SET, "schema", "press-line.schema.json"))
        for x in got:
            self.assertEqual(sheet_schema.errors(schema_, x), [], "the published schema takes what the door wrote")
            self.assertRegex(x["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$", "the door's own time")
            self.assertEqual(x["press"], {"at": PRESSED}, "beside the pressed time")
            self.assertEqual(list(x)[-2:], ["press", "at"] if x["kind"] == "retract" else ["bound", "at"])
        pressed = self.bytes_of(sid, sheet.PRESS)
        code, _, err = self.put_lines(sid, {"v": 1, "key": "cli-door0003", "kind": "dismiss", "id": "q1", "by": "cli"})
        self.assertEqual(code, 0, err)
        self.assertEqual(self.bytes_of(sid, sheet.PRESS), pressed, "a line of today's: nothing in the press file")
        self.assertIn(b"cli-door0003", self.bytes_of(sid, "inbox.jsonl"))

    def test_a_record_that_holds_a_press_has_a_nonce_or_takes_none(self):
        """The nonce is minted before a press's line is written: a put mints it; where minting fails, or the nonce
        cannot be read, the call is refused, exit 1, nothing in press.jsonl, and a retry once it can is taken."""
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        nonce = self.file_of(sid, sheet.INCARNATION)
        self.assertFalse(os.path.exists(nonce), "none yet")
        real = sheet.record_identity

        def cannot_mint(rec, mint=False):
            if mint:
                raise OSError(28, "No space left on device")
            return real(rec, mint)
        line = press("desk-nonc0001", "dismiss", bound(q1), id="q1")
        with mock.patch.object(sheet, "record_identity", side_effect=cannot_mint):
            code, out, err = self.put_lines(sid, line)
        self.assertEqual((code, out), (1, ""), err)
        self.assertIn("nothing appended", err)
        self.assertIsNone(self.bytes_of(sid, sheet.PRESS), "nothing in press.jsonl")
        with open(nonce, "w") as f:
            f.write("not a nonce\n")
        code, out, err = self.put_lines(sid, line)
        self.assertEqual((code, out), (1, ""), err)
        self.assertIsNone(self.bytes_of(sid, sheet.PRESS), "a nonce it cannot read: nothing either")
        os.unlink(nonce)
        code, out, err = self.put_lines(sid, line)
        self.assertEqual((code, json.loads(out)["results"][0]["state"]), (0, "queued"), err)
        self.assertEqual(sheet.record_identity(sheet.record_dir(sid))[2], self.bytes_of(sid, sheet.INCARNATION)
                         .decode().strip(), "minted, and the line written beside it")
        self.assertIn(b"desk-nonc0001", self.bytes_of(sid, sheet.PRESS))

    def test_a_record_that_holds_nothing_takes_no_press(self):
        """J14: no question, no pending outcome, nothing closed: a press's call, a retract among them, is exit 2 with
        no press file made; a call of today's there is appended as today."""
        sid = str(uuid.uuid4())
        self.start(sid)
        q = {"id": "q1", "revision": 1, "asker": "main", "question": "Ship?", "options": [], "multiSelect": False,
             "references": [], "askedAt": "2026-11-24T09:00:00.000Z", "callId": "toolu_x"}
        for lines in ([press("desk-none0001", "dismiss", bound(q), id="q1")],
                      [press("desk-none0002", "retract", target="desk-none0001")]):
            with self.subTest(kind=lines[0]["kind"]):
                code, out, err = self.put_lines(sid, *lines)
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn("nothing appended", err)
                self.assertIsNone(self.bytes_of(sid, sheet.PRESS), "no press file made")
        code, _, err = self.put_lines(sid, {"v": 1, "key": "cli-none0003", "kind": "dismiss", "id": "q1", "by": "cli"})
        self.assertEqual(code, 0, err)
        self.assertIn(b"cli-none0003", self.bytes_of(sid, "inbox.jsonl"))

    def test_a_pick_is_checked_only_against_the_question_its_bound_meets(self):
        """J9, L19: q1 offers B and C under its id and revision, where the press was shown A and C: its answer picking
        A is taken, reads queued and then stale; the same line inside a Send of three, whose other two are applied; a
        pick that is no label under a bound that meets the question is exit 2, nothing of the Send appended; a line
        that names `at` is exit 2."""
        sid, (q1, q2, q3) = self.sheet_of(entry("Which?", ("B", "C")), entry("Ship?"), entry("Name?", ("X", "Y")))
        shown_a = bound(q1, options=[{"label": "A"}, {"label": "C"}])
        code, out, err = self.put_lines(sid, press("desk-l19p0001", "answer", shown_a, id="q1", revision=1,
                                                   picks=["A"]))
        self.assertEqual((code, json.loads(out)["results"][0]["state"]), (0, "queued"), err)
        self.drain(sid)
        self.assertEqual(self.keyed(sid, "desk-l19p0001")["desk-l19p0001"]["verdict"], "stale")
        send = [press("desk-l19p0002", "answer", shown_a, id="q1", revision=1, picks=["A"]),
                press("desk-l19p0003", "answer", bound(q2), id="q2", revision=1, picks=["Yes"]),
                press("desk-l19p0004", "dismiss", bound(q3), id="q3")]
        code, out, err = self.put_lines(sid, *send)
        self.assertEqual((code, [r["state"] for r in json.loads(out)["results"]]), (0, ["queued"] * 3), err)
        self.drain(sid)
        got = self.keyed(sid, "desk-l19p0002", "desk-l19p0003", "desk-l19p0004")
        self.assertEqual([got[x["key"]]["verdict"] for x in send], ["stale", "applied", "applied"])
        self.assertEqual(got["desk-l19p0002"]["current"], 1, "the same revision: only the digest differed")
        before = self.bytes_of(sid, sheet.PRESS)
        q1 = self.state(sid)["questions"][0]
        for why, lines in (
                ("a pick no label of the question its bound meets",
                 [press("desk-l19p0005", "dismiss", bound(q1), id="q1"),
                  press("desk-l19p0006", "answer", bound(q1), id="q1", revision=1, picks=["Z"])]),
                ("two picks on a single-select question",
                 [press("desk-l19p0007", "answer", bound(q1), id="q1", revision=1, picks=["B", "C"])]),
                ("a press's line that names at",
                 [dict(press("desk-l19p0008", "dismiss", bound(q1), id="q1"), at="2026-11-24T09:59:00.000Z")])):
            with self.subTest(why):
                code, out, err = self.put_lines(sid, *lines)
                self.assertEqual((code, out), (2, ""), err)
                self.assertEqual(self.bytes_of(sid, sheet.PRESS), before, "nothing of the Send appended")

    def test_the_exits_of_today_answer_a_press(self):
        """Exits 3, 5, 6 and 75 answer a press's call as any call; 5 and 6 come before J14's rule."""
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        line = press("desk-exit0001", "dismiss", bound(q1), id="q1")
        code, _, err = self.put_lines(str(uuid.uuid4()), line)
        self.assertEqual(code, 3, err)
        empty = str(uuid.uuid4())
        self.start(empty)
        path = self.file_of(empty, "state.json")
        st = load(path)
        code, out, err = self.put_lines(empty, line, flags=("--keeper", empty, "--keeper-gen", "3", "--no-wait"))
        self.assertEqual((code, json.loads(out)["keeperGen"]), (6, 0), err)
        with open(path, "w") as f:
            json.dump(dict(st, fallback={"successor": sid, "at": "2026-11-24T09:00:00.000Z", "why": "today"}), f)
        code, out, err = self.put_lines(empty, line)
        self.assertEqual((code, json.loads(out)["fallback"]["successor"]), (5, sid), err)
        self.assertIsNone(self.bytes_of(empty, sheet.PRESS))
        fd = os.open(sheet.lock_path(sid), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with mock.patch.object(sheet, "LOCK_WAIT_S", 0.2):
                code, _, err = self.put_lines(sid, line)
        finally:
            os.close(fd)
        self.assertEqual(code, 75, err)
        self.assertIsNone(self.bytes_of(sid, sheet.PRESS))

    def test_a_press_naming_an_upload_is_held_to_the_uploads_checks(self):
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        code, _, err = self.put_lines(sid, press("desk-upld0001", "answer", bound(q1), id="q1", revision=1,
                                                 text="see", images=["uploads/missing.png"]))
        self.assertEqual(code, 2, err)
        self.assertIn("uploads/missing.png is not a file in the record", err)
        os.makedirs(self.file_of(sid, "uploads"))
        with open(self.file_of(sid, "uploads/sketch.png"), "wb") as f:
            f.write(b"x")
        code, _, err = self.put_lines(sid, press("desk-upld0002", "answer", bound(q1), id="q1", revision=1,
                                                 text="see", images=["uploads/sketch.png"]))
        self.assertEqual(code, 0, err)


# ------------------------------------------------------------------ what `put` prints for a press (J15)


class WhatPutPrints(Press):
    def stale_key(self):
        """A record whose key K is a dismissal's `stale` in laterVerdicts: (session, q1, K)."""
        sid, (q1, q2) = self.sheet_of(entry("Ship?"), entry("Merge?"))
        k = "desk-j15d0001"
        self.put_lines(sid, press(k, "dismiss", bound(q1, question="Ship it?"), id="q1"))
        self.drain(sid)
        self.assertEqual(self.state(sid)["laterVerdicts"][k]["verdict"], "stale")
        return sid, q2, k

    def put_with(self, sid, nudged, *lines):
        """`put` beside a stand-in bridge: `nudged` is what the bridge's answer does and returns."""
        with mock.patch.object(sheet, "nudge", side_effect=nudged):
            code, out, err = self.put_lines(sid, *lines, flags=())
        self.assertEqual(code, 0, err)
        return {r["key"]: r for r in json.loads(out)["results"]}

    def test_the_record_answers_and_not_the_bridge(self):
        sid, q2, k = self.stale_key()
        new = press("desk-j15d0002", "dismiss", bound(q2), id="q2")
        again = press(k, "dismiss", bound(q2), id="q2")
        other = {k: {"verdict": "retracted", "kind": "retract", "at": "2026-11-24T10:00:00.000Z", "target": "x" * 8},
                 new["key"]: {"verdict": "applied", "kind": "dismiss", "at": "2026-11-24T10:00:00.000Z", "id": "q2"}}
        for says in (other, {}):
            with self.subTest(bridge=bool(says)):
                got = self.put_with(sid, lambda session, keys: says, again, dict(new, key=new["key"] + str(len(says))))
                self.assertEqual((got[k]["state"], got[k]["kind"]), ("stale", "dismiss"), "laterVerdicts', at once")
                self.assertEqual(got[new["key"] + str(len(says))]["state"], "queued")
        code, out, err = self.put_lines(sid, again)
        self.assertEqual(json.loads(out)["results"][0]["state"], "stale", "--no-wait: the record's too")

    def test_a_verdict_committed_while_the_bridge_is_asked_is_printed(self):
        """The stand-in bridge runs a real drain of the record when it is asked, then answers another verdict or none:
        `put` prints what the drain committed, neither the append's `queued` nor the bridge's."""
        for says in ("another", "none"):
            with self.subTest(bridge=says):
                sid, (q1, q2) = self.sheet_of(entry("Ship?"), entry("Merge?"))
                fresh = "desk-j15n" + says[:4]
                stale = "desk-j15s" + says[:4]

                def nudged(session, keys):
                    self.drain(sid)
                    if says == "none":
                        return {}
                    return {k: {"verdict": "retracted", "kind": "retract", "at": "2026-11-24T10:00:00.000Z",
                                "target": "x" * 8} for k in keys}
                got = self.put_with(sid, nudged, press(fresh, "dismiss", bound(q2), id="q2"),
                                    press(stale, "dismiss", bound(q1, question="Ship it?"), id="q1"))
                self.assertEqual((got[fresh]["state"], got[fresh]["kind"], got[fresh]["id"]),
                                 ("applied", "dismiss", "q2"), "verdicts' new verdict")
                self.assertEqual((got[stale]["state"], got[stale]["current"]), ("stale", 1),
                                 "laterVerdicts' new verdict")
                self.assertEqual(self.state(sid)["verdicts"][fresh]["verdict"], "applied", "the record holds it")

    def test_a_key_both_maps_hold_answers_later_verdicts(self):
        sid, q2, k = self.stale_key()
        path = self.file_of(sid, "state.json")
        st = load(path)
        st["verdicts"][k] = {"verdict": "applied", "kind": "dismiss", "at": "2026-11-24T10:00:00.000Z", "id": "q1"}
        with open(path, "w") as f:
            json.dump(st, f)
        self.assertEqual(self.keyed(sid, k)[k]["verdict"], "stale", "show")
        code, out, _ = self.put_lines(sid, press(k, "dismiss", bound(q2), id="q2"))
        self.assertEqual(json.loads(out)["results"][0]["state"], "stale", "put")
        self.assertEqual(self.drain(sid, [k])["effects"]["verdicts"][k]["verdict"], "stale", "a step")

    def test_a_record_removed_or_made_again_or_not_told_while_the_bridge_is_asked(self):
        """What the door took under the append's lock: the verdict a key had then, or `queued`; never what a record
        made since at the path says, nor what one it cannot prove the same says."""
        def removed(rec):
            shutil.rmtree(rec)

        def made_again(rec):
            st = load(os.path.join(rec, "state.json"))
            shutil.rmtree(rec)
            os.makedirs(rec)
            for key in list(st["laterVerdicts"]) + [fresh]:
                st["verdicts"][key] = {"verdict": "applied", "kind": "dismiss", "at": "2026-11-24T10:00:00.000Z",
                                       "id": "q2"}
            st.pop("laterVerdicts")
            with open(os.path.join(rec, "state.json"), "w") as f:
                json.dump(st, f)

        def not_told(rec):
            with open(os.path.join(rec, sheet.INCARNATION), "w") as f:
                f.write("not a nonce\n")
            path = os.path.join(rec, "state.json")
            st = load(path)
            st["verdicts"][fresh] = {"verdict": "applied", "kind": "dismiss", "at": "2026-11-24T10:00:00.000Z",
                                     "id": "q2"}
            with open(path, "w") as f:
                json.dump(st, f)

        for what in (removed, made_again, not_told):
            with self.subTest(what.__name__):
                sid, q2, k = self.stale_key()
                fresh = "desk-j15f" + what.__name__[:4]
                rec = sheet.record_dir(sid)

                def nudged(session, keys):
                    what(rec)
                    return {}
                got = self.put_with(sid, nudged, press(k, "dismiss", bound(q2), id="q2"),
                                    press(fresh, "dismiss", bound(q2), id="q2"))
                self.assertEqual(got[k]["state"], "stale", "the verdict it had at the append")
                self.assertEqual(got[fresh]["state"], "queued", "nothing of a record it cannot prove the same")

    def test_a_call_of_todays_prints_the_bridges(self):
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        verdict = {"verdict": "applied", "kind": "dismiss", "at": "2026-11-24T10:00:00.000Z", "id": "q1"}
        got = self.put_with(sid, lambda session, keys: {"cli-today001": verdict},
                            {"v": 1, "key": "cli-today001", "kind": "dismiss", "id": "q1", "by": "cli"})
        self.assertEqual(got["cli-today001"], dict(verdict, key="cli-today001", state="applied"))


# ------------------------------------------------------------------ the reader (J16; §W6)


class TheReader(Press):
    def append(self, sid, name, line):
        with open(self.file_of(sid, name), "ab") as f:
            f.write((json.dumps(line) + "\n").encode())

    def test_the_two_tails_are_one_snapshot(self):
        """An append to the inbox and then to the press file between the reader's two tails: it reads again, and
        answers the record as it stood (both lines queued), never the press's line without the inbox's."""
        sid, (q1, q2) = self.sheet_of(entry("Ship?"), entry("Merge?"))
        self.put_lines(sid, press("desk-snap0000", "dismiss", bound(q2), id="q2"))
        real, reads = sheet._tail, []
        today = {"v": 1, "key": "cli-snap0001", "kind": "dismiss", "id": "q1", "by": "cli",
                 "at": "2026-11-24T09:59:00.000Z"}
        pressed = dict(press("desk-snap0002", "dismiss", bound(q1), id="q1"), at="2026-11-24T09:59:01.000Z")

        def tail(rec, offset, name="inbox.jsonl"):
            got = real(rec, offset, name)
            if name == "inbox.jsonl":
                reads.append(1)
                if len(reads) == 1:
                    self.append(sid, "inbox.jsonl", today)
                    self.append(sid, sheet.PRESS, pressed)
            return got
        with mock.patch.object(sheet, "_tail", side_effect=tail):
            got = sheet.model(sid, ["cli-snap0001", "desk-snap0002"])
        self.assertEqual(len(reads), 2, "read again")
        self.assertEqual([(s["key"], s["state"]) for s in got["sent"]],
                         [("cli-snap0001", "queued"), ("desk-snap0002", "queued")])

    def test_a_record_made_again_with_the_same_seq_and_size_is_another(self):
        """Between the reader's inbox tail and its press tail the record is replaced at its path by one whose state
        (its `seq` too) and inbox size are the old one's, its inbox line another key of the same length, and whose
        press file holds a line: the reader starts over and answers the new record whole, never the old inbox's line
        beside the new press file's."""
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        rec = sheet.record_dir(sid)
        old = {"v": 1, "key": "cli-old00001", "kind": "dismiss", "id": "q1", "by": "cli",
               "at": "2026-11-24T09:59:00.000Z"}
        self.append(sid, "inbox.jsonl", old)
        aside = rec + ".aside"
        real, reads = sheet._tail, []

        def tail(rec_, offset, name="inbox.jsonl"):
            got = real(rec_, offset, name)
            if name == "inbox.jsonl":
                reads.append(1)
                if len(reads) == 1:
                    os.rename(rec, aside)           # kept, so the new directory cannot take its inode
                    shutil.copytree(aside, rec)
                    with open(os.path.join(rec, "inbox.jsonl"), "rb") as f:
                        data = f.read()
                    with open(os.path.join(rec, "inbox.jsonl"), "wb") as f:
                        f.write(data.replace(b"cli-old00001", b"cli-new00001"))
                    self.append(sid, sheet.PRESS, dict(press("desk-new00002", "dismiss", bound(q1), id="q1"),
                                                       at="2026-11-24T09:59:01.000Z"))
            return got
        seq = self.state(sid)["seq"]
        with mock.patch.object(sheet, "_tail", side_effect=tail):
            got = sheet.model(sid, ["cli-old00001", "cli-new00001", "desk-new00002"])
        self.assertEqual((len(reads), got["seq"]), (2, seq), "read again; the same seq")
        self.assertEqual([(s["key"], s["state"]) for s in got["sent"]],
                         [("cli-new00001", "queued"), ("desk-new00002", "queued")])
        shutil.rmtree(aside)

    def test_a_record_that_keeps_moving_is_busy(self):
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        self.put_lines(sid, press("desk-busy0000", "dismiss", bound(q1), id="q1"))
        real, n = sheet._tail, [0]

        def tail(rec, offset, name="inbox.jsonl"):
            got = real(rec, offset, name)
            if name == "inbox.jsonl":
                n[0] += 1
                self.append(sid, "inbox.jsonl", {"v": 1, "key": "cli-busy%04d" % n[0], "kind": "dismiss", "id": "q1",
                                                 "by": "cli"})
            return got
        with mock.patch.object(sheet, "_tail", side_effect=tail):
            code, out, err = self.door("sheet", "show", "--session", sid, "--json", "--keys", "desk-busy0000")
        self.assertEqual((code, out, n[0]), (75, "", 4), err)

    def test_a_record_with_no_press_file_is_read_with_no_second_look(self):
        sid, _ = self.sheet_of(entry("Ship?"))
        with mock.patch.object(sheet, "_size", side_effect=AssertionError("a second look")):
            self.assertEqual(sheet.model(sid)["open"][0]["id"], "q1")

    def test_a_line_skipped_at_5c_holds_its_key_for_the_reader_as_for_the_step(self):
        """A planted press file: an answer under key K whose bound meets q1 and whose pick is no label, then a valid
        dismissal under K. The step takes K for the first line, skips it at 5c and sets the second aside; the reader
        shows neither queued, before the step and after it."""
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        k = "desk-dup50001"
        bad = dict(press(k, "answer", bound(q1), id="q1", revision=1, picks=["Maybe"]), at="2026-11-24T09:59:00.000Z")
        good = dict(press(k, "dismiss", bound(q1), id="q1"), at="2026-11-24T09:59:01.000Z")
        with open(self.file_of(sid, sheet.PRESS), "ab") as f:
            f.write(lines_of(bad, good).encode())

        def reads():
            m = sheet.model(sid)
            return sheet.probe(sid)["queued"], m["hidden"], [s["key"] for s in m["sent"]], self.keyed(sid, k)
        self.assertEqual(reads(), (0, [], [], {}), "before the step")
        out = self.drain(sid)
        self.assertEqual(out["effects"]["verdicts"], {})
        st = self.state(sid)
        self.assertEqual((st["press"]["skipped"], [q["id"] for q in st["questions"]]), (1, ["q1"]))
        self.assertNotIn(k, st["verdicts"])
        self.assertEqual(reads(), (0, [], [], {}), "after the step")

    def test_probe_and_the_keyed_form_answer_a_press(self):
        sid, (q1, q2) = self.sheet_of(entry("Ship?"), entry("Merge?"))
        self.put_lines(sid, press("desk-read0001", "answer", bound(q1), id="q1", revision=1, picks=["No"]),
                       press("desk-read0002", "dismiss", bound(q2, question="Merge it?"), id="q2"))
        self.assertEqual(sheet.probe(sid)["queued"], 2)
        m = sheet.model(sid)
        self.assertEqual(m["open"][0]["queued"]["press"], {"at": PRESSED})
        self.assertEqual(m["hidden"], [{"id": "q2", "key": "desk-read0002"}])
        self.assertEqual({k: s["state"] for k, s in self.keyed(sid, "desk-read0001", "desk-read0002").items()},
                         {"desk-read0001": "queued", "desk-read0002": "queued"})
        self.drain(sid)
        got = self.keyed(sid, "desk-read0001", "desk-read0002")
        self.assertEqual((got["desk-read0001"]["state"], got["desk-read0002"]["state"]), ("accepted", "stale"))
        self.assertEqual(sheet.model(sid, ["desk-read0001"])["pending"][0]["press"], {"at": PRESSED})
        self.assertEqual(sheet.probe(sid)["queued"], 0)


# ------------------------------------------------------------------ sminos sheet version (§W5)


class TheVersion(Press):
    def test_both_forms(self):
        code, out, err = self.door("sheet", "version")
        self.assertEqual((code, json.loads(out)), (0, load(os.path.join(SET, "examples", "door", "version.json"))))
        sid = str(uuid.uuid4())
        self.start(sid)
        receipt = os.path.join(sheet.staging_dir(sid), sheet.RECEIPT)

        def asked():
            code, out, err = self.door("sheet", "version", "--session", sid)
            self.assertEqual(code, 0, err)
            return json.loads(out)
        self.assertEqual(asked(), {"set": 4, "session": sid, "keeper": sid, "running": False, "startSet": 4})
        with open(receipt, "w") as f:
            json.dump({"started": 1, "fence": 1}, f)
        self.assertIsNone(asked()["startSet"], "a receipt that names no set")
        os.unlink(receipt)
        self.assertIsNone(asked()["startSet"], "no receipt")
        code, out, err = self.door("sheet", "version", "--session", str(uuid.uuid4()))
        self.assertEqual((code, out), (3, ""), err)
        self.assertIn("no sheet", err)
        code, out, _ = self.door("sheet", "version", "--session", "not-a-session")
        self.assertEqual((code, out), (2, ""))

    def test_running_says_whether_the_keepers_process_runs(self):
        sid, _ = self.opened()
        self.start(sid)
        code, out, err = self.door("sheet", "version", "--session", sid)
        self.assertEqual((code, json.loads(out)["running"]), (0, True), err)

    def test_both_forms_answer_under_the_migrations_lock_and_migrate_nothing(self):
        sid = str(uuid.uuid4())
        self.start(sid)
        home = os.environ["SMINOS_HOME"]
        os.chmod(home, 0o755)       # a root the migration would tighten to 0700
        lock = os.path.join(os.environ["HOME"], ".claude", ".agora-migrate.lock")
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        with open(lock, "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            for argv in (["sheet", "version"], ["sheet", "version", "--session", sid]):
                with self.subTest(argv=argv):
                    p = subprocess.run([CLI] + argv, capture_output=True, text=True, timeout=60, env=dict(os.environ))
                    self.assertEqual(p.returncode, 0, p.stderr)
                    self.assertEqual(json.loads(p.stdout)["set"], 4)
        self.assertEqual(os.stat(home).st_mode & 0o777, 0o755, "no migration ran")


# ------------------------------------------------------------------ the digest, the envelope, a Send


class TheDigest(unittest.TestCase):
    def test_every_vector(self):
        vectors = load(os.path.join(SET, "digest", "vectors.json"))
        self.assertEqual(len(vectors), 33)
        for v in vectors:
            with self.subTest(v["name"]):
                self.assertEqual(sheet.question_digest(v["question"]), v["digest"])
                if v["canonical"] is not None:
                    self.assertEqual(sheet._canonical(sheet.bound_value(v["question"])), v["canonical"])
        self.assertEqual([v["name"] for v in vectors if v["digest"] is None],
                         ["revision 2^53", "revision 1e21", "revision 1.5", "revision -1", "agent asker with no name"])
        lone = next(v for v in vectors if v["name"] == "lone surrogate")
        self.assertIn("\ud83d", lone["question"]["question"], "the file holds a lone surrogate, escaped")


class TheEnvelope(unittest.TestCase):
    OUT = {"key": "desk-env00001", "kind": "answer", "id": "q1", "revision": 1, "picks": ["A"], "text": "",
           "images": [], "at": "2026-11-23T09:00:00.000Z", "acrossStop": True,
           "question": {"asker": "main", "question": "Which?", "options": ["A"], "multiSelect": False,
                        "askedAt": "2026-11-20T10:00:00.000Z"}}

    def line(self, recipient="main", **f):
        return step_module.answer_line(dict(self.OUT, **f), recipient, set(), "/x", UTC, ())

    def test_answered_is_the_pressed_time_unless_it_is_after_the_doors(self):
        self.assertEqual(self.line(press={"at": "2026-11-21T08:00:00.000Z"}),
                         'q1 (asked 2026-11-20 10:00, answered 2026-11-21 08:00, while this session was stopped) '
                         '"Which?" → A.')
        self.assertIn("answered 2026-11-23 09:00", self.line(press={"at": "2026-11-23T09:30:00.000Z"}),
                      "a hub's clock ahead: the door's at")
        self.assertEqual(self.line(), 'q1 (asked 2026-11-20 10:00, answered 2026-11-23 09:00, while this session was '
                                      'stopped) "Which?" → A.', "no press: as today")
        self.assertEqual(self.line(acrossStop=False, press={"at": "2026-11-01T08:00:00.000Z"}), 'q1 "Which?" → A.',
                         "a drain's: no time, however long it waited")
        agent = {"asker": {"agentId": "a1b2c3", "name": "reviewer"}, "question": "Which?", "options": ["A"],
                 "multiSelect": False, "askedAt": "2026-11-20T10:00:00.000Z"}
        self.assertIn("answered 2026-11-21 08:00",
                      self.line({"agentId": "a1b2c3"}, question=agent, press={"at": "2026-11-21T08:00:00.000Z"}),
                      "a subagent's envelope too")

    def test_a_presss_send_of_three_is_delivered_together(self):
        v = load(os.path.join(VECTORS, "press-batch.json"))
        st = next(c for p, c in v["after"].items() if p.endswith("state.json"))
        e = step_module.envelope(st, "main", "/x", UTC)
        self.assertEqual((sorted(e["keys"]), e["more"]), (sorted(o["key"] for o in st["pending"]), False))
        self.assertEqual(len({o["batch"] for o in st["pending"]}), 1)


# ------------------------------------------------------------------ J14 over every record a step changes


class WhatAStepKeeps(unittest.TestCase):
    def sides(self):
        """(where, before, after): each fixture's and vector's records, {record path: state}."""
        for case in sorted(os.listdir(os.path.join(SET, "fixtures"))):
            sides = []
            for side in ("before", "after"):
                sides.append({os.path.relpath(p, os.path.join(SET, "fixtures", case, side)): load(p)
                              for p in glob.glob(os.path.join(SET, "fixtures", case, side, "sheet", "*",
                                                              "state.json"))})
            yield (case,) + tuple(sides)
        for name in sorted(os.listdir(VECTORS)):
            v = load(os.path.join(VECTORS, name))
            yield (name,) + tuple({p: c for p, c in v[side].items() if p.endswith("/state.json")}
                                  for side in ("before", "after"))

    def test_a_record_that_held_something_holds_something_after(self):
        seen = 0
        for where, before, after in self.sides():
            for path, st in before.items():
                with self.subTest(where=where, record=path):
                    if path not in after:
                        self.assertTrue(sheet.holds_nothing(st), "the only record a step deletes held nothing")
                    elif not sheet.holds_nothing(st):
                        seen += 1
                        self.assertFalse(sheet.holds_nothing(after[path]))
        self.assertGreater(seen, 80)


# ------------------------------------------------------------------ a move (L18; §W10's row 11)


class AMove(Press):
    def test_a_death_at_each_point_of_an_adoption_over_a_waiting_press(self):
        """X asked q1, moved to Y; a press's answer waits in X's press file. Y's adopting start killed after Y's own
        record is detached (at the pointer's replace), after the pointer (at the adopted state's write), and right
        after the adopted state's replace: each death is seen to happen, the durable state at it is checked, and the
        next start completes the adoption with the press's line applied once."""
        real_replace, real_write = os.replace, sheet._write_file
        for point in ("detached", "pointer", "replaced"):
            with self.subTest(point=point):
                self.fresh()
                x, _ = self.asked()
                q1 = self.state(x)["questions"][0]
                code, _, err = self.put_lines(x, press("desk-move0001", "answer", bound(q1), id="q1", revision=1,
                                                       picks=["Yes"]))
                self.assertEqual(code, 0, err)
                pressed = self.bytes_of(x, sheet.PRESS)
                y = self.move(x)
                self.start(y, source="fork")
                before = self.state(x)
                ptr = os.path.join(sheet.sheet_root(), ".keepers", y)
                fired = []

                def is_x(rec, rel):
                    return rel == "state.json" and os.path.realpath(rec) == os.path.realpath(sheet.record_dir(x))

                def dies_at_pointer(src, dst):
                    if dst == ptr:
                        fired.append(point)
                        raise OSError("killed")
                    return real_replace(src, dst)

                def dies_at_state(rec, rel, data):
                    if is_x(rec, rel):
                        fired.append(point)
                        raise OSError("killed")
                    return real_write(rec, rel, data)

                def dies_after_state(rec, rel, data):
                    real_write(rec, rel, data)
                    if is_x(rec, rel):
                        fired.append(point)
                        raise OSError("killed")

                patch = {"detached": mock.patch("os.replace", side_effect=dies_at_pointer),
                         "pointer": mock.patch.object(sheet, "_write_file", side_effect=dies_at_state),
                         "replaced": mock.patch.object(sheet, "_write_file", side_effect=dies_after_state)}[point]
                with patch, self.assertRaisesRegex(OSError, "killed"):
                    self.moved_start(y, nonce="n0001")
                self.assertEqual(fired, [point], "the death happened, once")
                self.assertFalse(os.path.exists(sheet.record_dir(y)), "Y's own record is detached")
                self.assertEqual(self.bytes_of(x, sheet.PRESS), pressed, "the press file as the door left it")
                if point == "detached":
                    self.assertIsNone(self.pointer(y), "no pointer")
                else:
                    self.assertEqual(self.pointer(y), x + "\n")
                if point == "replaced":
                    st = self.state(x)
                    self.assertEqual((st["keeper"], st["keeperGen"]), (y, 1))
                    self.assertEqual(st["verdicts"]["desk-move0001"]["verdict"], "applied")
                    self.assertEqual([o["key"] for o in st["pending"]], ["desk-move0001"])
                else:
                    self.assertEqual(self.state(x), before, "no adoption, the line unread")
                again = self.moved_start(y, nonce="n0001")
                self.assertTrue(again["ok"], again)
                st = self.state(x)
                self.assertEqual((st["keeper"], st["keeperGen"]), (y, 1))
                self.assertEqual(st["verdicts"]["desk-move0001"]["verdict"], "applied")
                self.assertEqual([o["key"] for o in st["pending"]], ["desk-move0001"], "applied once")
                self.assertEqual(st["pending"][0]["press"], {"at": PRESSED})
                self.assertEqual(st["press"]["offset"], len(pressed), "its cursor past the line")
                self.assertEqual(self.pointer(y), x + "\n")


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful()
    # A test is failed once however many of its subtests fail.
    failed = len({getattr(t, "test_case", t).id() for t, _ in result.failures + result.errors})
    print("test_sheet_press: %d %s" % (result.testsRun - failed - len(result.skipped),
                                       "passed" if ok else "passed, %d failed" % failed))
    sys.exit(0 if ok else 1)
