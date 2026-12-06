#!/usr/bin/env python3
"""The question sheet takes a press (C10; docs/doperpowers/plans/2026-12-03-question-sheet-c10-press.md, M1's Proves):
what the published fixtures and the step's vectors do not already hold.

- The door: a press's call goes to press.jsonl alone and today's to inbox.jsonl alone; each refusal of §W2, a mixed
  call and a record that holds nothing (J14) exit 2 with nothing appended; the picks are checked only against the
  question a bound meets (J9, L19); exits 3, 5, 6 and 75 answer a press's call as any, 5 and 6 before J14's rule.
  `--storage` takes a press into the record of that directory, not the one its pointer names (#783).
- What `put` prints for a press's lines (J15): the record's verdict, laterVerdicts' first, beside a bridge that says
  another or nothing, and where the record is removed, made again at its path, or cannot be told while the bridge is
  asked; a call of today's prints the bridge's.
- The reader (J16): the two tails as one snapshot; four rounds that keep moving end in exit 75; a record with no press
  file is read with no second look. probe and `show --keys` count and answer a press's key.
- `sminos sheet version` in both forms, ahead of the migration and its lock, with `putStorage` beside the set's.
- The digest against the published vectors; the envelope's pressed time; a press's Send delivered together.
- J14 over every fixture and vector: a record that held something holds something after a step, and the only record a
  step deletes held nothing.
- A move (L18, §W10's row 11): the adopting start killed at each point, with a press's line waiting in the record it
  adopts: the next start completes it and the line is applied once.
- M2: Acceptance 22 as the plan's Concrete Steps write it, through the command alone; and §W10's rows that name the
  earlier copy (sminos 1.77.1 at 821f522b2, extracted by `git archive` and run through its own launcher): rows 1, 3,
  4, 5 (four cases), 7, 10, 13 and 14, and `startSet` as history both ways.

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine).
Run: python3 -B sminos/tests/test_sheet_press.py   (ends `test_sheet_press: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import atexit
import contextlib
import datetime
import fcntl
import glob
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import test_sheet_moved as moved  # noqa: E402 — the module, so none of its cases runs here
from test_sheet_log import entry  # noqa: E402
import sheet_schema  # noqa: E402
import bridge_standin  # noqa: E402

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

    def test_a_press_put_with_storage_goes_to_that_records_press_file(self):
        """The hosted store's call (#783, MAWS #1072): Y keeps X's record by its pointer and has a record of its own,
        each asking a q1. A press judged on Y's own (its bound, keeper and generation), put with --storage Y, goes to
        Y's press file and prints what Y's record holds; X's record gets no press file."""
        x, y, _ = self.adopted()
        (q1,) = self.own_record(y, entry("Own?"))
        line = press("desk-stor0001", "answer", bound(q1), id="q1", revision=1, picks=["Yes"])
        code, out, err = self.door("sheet", "put", "--storage", y, "--keeper", y, "--keeper-gen", "0", "--no-wait",
                                   stdin=lines_of(line))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), {"session": y, "results": [{"key": "desk-stor0001", "state": "queued"}]})
        self.assertEqual([json.loads(l_)["key"] for l_ in self.bytes_of(y, sheet.PRESS).splitlines()],
                         ["desk-stor0001"])
        self.assertIsNone(self.bytes_of(x, sheet.PRESS), "nothing in X's record")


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

    def test_a_fifo_in_a_record_blocks_no_reader_and_no_door(self):
        """Another process puts a FIFO where the inbox, the press file or `.incarnation` is. Nothing opens it and waits:
        `show` and `probe` read such a record as unreadable (a FIFO at `.incarnation` only makes its nonce unknown, so
        `show` still reads), and a press's `put`, which reads the nonce under the record's lock, refuses with nothing
        appended. Each command is its own process, killed if it waits."""
        for name in ("inbox.jsonl", sheet.PRESS, sheet.INCARNATION):
            with self.subTest(name=name):
                self.fresh()
                sid, (q1,) = self.sheet_of(entry("Ship?"))
                path = self.file_of(sid, name)
                if os.path.lexists(path):
                    os.unlink(path)
                os.mkfifo(path)
                show = command("sheet", "show", "--session", sid, "--json", timeout=20)
                probe = command("sheet", "probe", "--session", sid, timeout=20)
                put = command("sheet", "put", "--session", sid, "--no-wait", timeout=20,
                              stdin=lines_of(press("desk-fifo0001", "dismiss", bound(q1), id="q1")))
                self.assertEqual((put[0], put[1]), (1, ""), put[2])
                self.assertIn("nothing appended", put[2])
                self.assertTrue(stat.S_ISFIFO(os.lstat(path).st_mode), "the FIFO is left as it was")
                self.assertEqual(probe[0], 0, probe[2])
                if name == sheet.INCARNATION:
                    self.assertEqual(show[0], 0, show[2])
                    self.assertEqual(json.loads(show[1])["open"][0]["id"], "q1")
                    self.assertEqual(json.loads(probe[1])["open"], 1)
                    self.assertIn("identity could not be read", put[2])
                    self.assertIsNone(self.bytes_of(sid, sheet.PRESS))
                else:
                    self.assertEqual((show[0], show[1]), (1, ""), show[2])
                    self.assertIn("%s is not a file" % name, show[2])
                    self.assertEqual(json.loads(probe[1])["role"], "unknown")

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
        """The set's example whole, `putStorage` (#783) among it since version 5."""
        code, out, err = self.door("sheet", "version")
        self.assertEqual((code, json.loads(out)), (0, load(os.path.join(SET, "examples", "door", "version.json"))))
        sid = str(uuid.uuid4())
        self.start(sid)
        receipt = os.path.join(sheet.staging_dir(sid), sheet.RECEIPT)

        def asked():
            code, out, err = self.door("sheet", "version", "--session", sid)
            self.assertEqual(code, 0, err)
            return json.loads(out)
        self.assertEqual(asked(), {"set": sheet.SET, "putStorage": True, "session": sid, "keeper": sid,
                                   "running": False, "startSet": sheet.SET})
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
        code, out, err = self.door("sheet", "version", "--session", "")
        self.assertEqual((code, out), (2, ""), "an empty address names no session: " + err)

    def test_a_keeper_that_is_no_session_id_names_no_path(self):
        """A record's `keeper` is its own word: checked whole before it names a staging directory. One that is no
        session id reads as an unreadable record, exit 1, and nothing outside the sheet's directory is read."""
        sid = str(uuid.uuid4())
        self.start(sid)
        path = os.path.join(sheet.record_dir(sid), "state.json")
        st = load(path)
        outside = os.path.join(self.home, "outside")
        os.makedirs(outside)
        with open(os.path.join(outside, sheet.RECEIPT), "w") as f:
            json.dump({"started": 1, "fence": 1, "set": 99}, f)
        for keeper in (os.path.relpath(outside, sheet.staging_dir("x")), "../../outside", 7):
            with self.subTest(keeper=keeper):
                with open(path, "w") as f:
                    json.dump(dict(st, keeper=keeper), f)
                code, out, err = self.door("sheet", "version", "--session", sid)
                self.assertEqual((code, out), (1, ""), err)
                self.assertIn("keeper is no session id", err)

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
                    self.assertEqual(json.loads(p.stdout)["set"], sheet.SET)
        self.assertEqual(os.stat(home).st_mode & 0o777, 0o755, "no migration ran")


# ------------------------------------------------------------------ the digest, the envelope, a Send


class TheDigest(unittest.TestCase):
    def test_every_vector(self):
        vectors = load(os.path.join(SET, "digest", "vectors.json"))
        self.assertEqual(len(vectors), 39)     # version 5 added two (previewFormat, and without it); 6 one, videos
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


# ------------------------------------------------------------------ Acceptance 22, as written (M2; Concrete Steps)


def command(*argv, stdin="", cli=CLI, env=None, timeout=120):
    """One process of `sminos …` on this test's scratch home, in UTC: (exit, stdout, stderr). One still running at
    `timeout` seconds is killed and answers (None, "", why)."""
    try:
        p = subprocess.run([cli] + list(argv), input=stdin, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, TZ="UTC", **(env or {})))
    except subprocess.TimeoutExpired:
        return None, "", "still running after %d s: it waited on something" % timeout
    return p.returncode, p.stdout, p.stderr


class Acceptance22(Press):
    """The composite's Acceptance 22 through the command alone, `sminos sheet put` standing in for the machine that
    was handed a press, each step a process with its input on standard input (the plan's Concrete Steps 1 to 7). It
    prints what it saw, one line a step."""

    def cli_(self, *argv, stdin="", code=0):
        got, out, err = command("sheet", *argv, stdin=stdin)
        self.assertEqual(got, code, err)
        return out

    def step_(self, event):
        out = json.loads(self.cli_("step", "--session", self.sid, stdin=json.dumps(dict(event, runner="terminal"))))
        self.assertTrue(out["ok"], out)
        return out

    def put_(self, *lines):
        return [(r["key"], r["state"], r) for r in json.loads(self.cli_("put", "--session", self.sid,
                                                                         stdin=lines_of(*lines)))["results"]]

    def keys_(self, *keys):
        out = json.loads(self.cli_("show", "--session", self.sid, "--json", "--keys", ",".join(keys)))
        return {s["key"]: s for s in out["sent"]}, out["pending"]

    def show_(self):
        return json.loads(self.cli_("show", "--session", self.sid, "--json"))

    def open_(self, id_):
        return next(q for q in self.show_()["open"] if q["id"] == id_)

    def test_acceptance_22(self):
        seen = []
        self.sid = str(uuid.uuid4())
        two = [{"label": "Yes"}, {"label": "No"}]

        # 1. A start, then one call that asks q1 to q5, each with two options. No further step: the session is stopped.
        self.step_({"event": "start", "start": {"source": "startup"}})
        asked = self.step_({"event": "call", "call": {"callId": "toolu_acc1", "asker": "main", "entries": [
            {"question": w, "options": two} for w in ("Ship it?", "Merge it?", "Tag it?", "Name it v2?",
                                                      "Announce it?")]}})
        self.assertEqual([q["id"] for q in asked["view"]["open"]], ["q1", "q2", "q3", "q4", "q5"])
        shown = {q["id"]: q for q in self.state(self.sid)["questions"]}
        seen.append("1. asked q1 to q5 at revision 1; no step since")

        # 2. A press's Send of two lines, each bound to its question as it stands: queued; applied at the start.
        k1, k2 = "desk-acc20001", "desk-acc20002"
        answer1 = press(k1, "answer", bound(shown["q1"]), id="q1", revision=1, picks=["Yes"])
        got = self.put_(answer1, press(k2, "dismiss", bound(shown["q2"]), id="q2"))
        self.assertEqual([(k, s) for k, s, _ in got], [(k1, "queued"), (k2, "queued")])
        start = self.step_({"event": "start", "start": {"source": "resume"}})
        sent, pending = self.keys_(k1, k2)
        self.assertEqual((sent[k1]["state"], sent[k2]["state"]), ("accepted", "accepted"))
        self.assertEqual([(o["key"], o["press"]) for o in pending], [(k1, {"at": PRESSED}), (k2, {"at": PRESSED})])
        main = next(e["text"] for e in start["view"]["ready"] if e["recipient"] == "main")
        self.assertRegex(main, r'q1 \(asked \d{4}-\d\d-\d\d \d\d:\d\d, answered 2026-11-24 08:00, while this session '
                               r'was stopped\) "Ship it\?" → Yes\.')
        seen.append("2. put %s, %s: queued, queued; at the start: accepted, accepted; the envelope: answered "
                    "2026-11-24 08:00, the pressed time" % (k1, k2))

        def receipt(got):
            """A result of `put` as the verdict it prints: without its `key` and `state`."""
            return {f: v for f, v in got[2].items() if f not in ("key", "state")}

        def pressed_before(id_, key, line, verdict_in):
            """3 and 4: a press bound to what was shown before the rewrite: queued, then `stale` with nothing
            applied; put again: that same verdict at once, and the drain that reads it changes the cursor alone."""
            owed = len(self.state(self.sid)["log"]["owed"])
            self.assertEqual(self.put_(line)[0][:2], (key, "queued"))
            drained = self.step_({"event": "drain"})
            sent, _ = self.keys_(key)
            self.assertEqual((sent[key]["state"], sent[key]["current"]), ("stale", 2))
            self.assertEqual((self.open_(id_)["revision"], self.open_(id_)["question"]),
                             (2, shown[id_]["question"] + " Said again."))
            st = self.state(self.sid)
            self.assertEqual([o["key"] for o in st["pending"]], [k1, k2], "no outcome recorded")
            self.assertEqual(len(st["log"]["owed"]), owed, "what the log is owed did not grow")
            self.assertEqual(drained["effects"]["applied"], [])
            first = st[verdict_in][key]
            again = self.put_(line)[0]
            self.assertEqual((again[1], receipt(again)), ("stale", first), "at once, its first verdict whole")
            drained = self.step_({"event": "drain"})
            after = self.state(self.sid)
            self.assertEqual(after[verdict_in][key], first, "its first verdict, its at unchanged")
            self.assertEqual({f: v for f, v in after.items() if f not in ("seq", "press")},
                             {f: v for f, v in st.items() if f not in ("seq", "press")})
            self.assertEqual((after["press"]["skipped"], after["seq"] > st["seq"],
                              after["press"]["offset"] > st["press"]["offset"]),
                             (st["press"]["skipped"], True, True), "only the cursor and seq moved")
            self.assertEqual(drained["effects"]["applied"], [], "nothing applied, nothing delivered")

        # 3. One call that revises q3 and q4; then a dismissal bound to q3 at its first revision.
        self.step_({"event": "call", "call": {"callId": "toolu_acc_rev", "asker": "main", "entries": [
            {"id": i, "question": shown[i]["question"] + " Said again.", "options": two} for i in ("q3", "q4")]}})
        self.assertEqual([(q["id"], q["revision"]) for q in self.show_()["open"]],
                         [("q3", 2), ("q4", 2), ("q5", 1)], "q3 and q4 at revision 2, before either press")
        k3 = "desk-acc20003"
        pressed_before("q3", k3, press(k3, "dismiss", bound(shown["q3"]), id="q3"), "laterVerdicts")
        seen.append("3. one call revised q3 and q4; put %s bound to q3's revision 1: queued; drained: stale, current "
                    "2, q3 open at its new wording, nothing recorded" % k3)
        seen.append("4. put %s again: stale at once; drained: the record as it was but its cursor and seq" % k3)

        # 5. The same for an answer bound to q4 at its first revision; then a bound wrong in one part alone.
        k4 = "desk-acc20004"
        pressed_before("q4", k4, press(k4, "answer", bound(shown["q4"]), id="q4", revision=1,
                                               picks=["Yes"]), "verdicts")
        q5 = shown["q5"]
        other_revision = {"id": "q5", "revision": 2, "digest": sheet.question_digest(q5)}
        other_digest = bound(q5, question="Announce it today?")
        self.assertEqual(other_digest["revision"], 1)
        send = [press("desk-acc20005", "answer", other_revision, id="q5", revision=2, picks=["Yes"]),
                press("desk-acc20006", "dismiss", other_revision, id="q5"),
                press("desk-acc20007", "answer", other_digest, id="q5", revision=1, picks=["Yes"]),
                press("desk-acc20008", "dismiss", other_digest, id="q5")]
        self.assertEqual([s for _, s, _ in self.put_(*send)], ["queued"] * 4)
        self.step_({"event": "drain"})
        sent, _ = self.keys_(*[x["key"] for x in send])
        self.assertEqual([sent[x["key"]]["state"] for x in send], ["stale"] * 4)
        self.assertEqual(self.open_("q5")["revision"], 1, "q5 open")
        self.assertEqual([o["key"] for o in self.state(self.sid)["pending"]], [k1, k2], "pending did not grow")
        seen.append("5. the same for an answer (%s); four lines against q5, the right digest with revision 2 and "
                    "revision 1 with another digest: stale, stale, stale, stale" % k4)

        # 6. The answer of step 2 put again, its question closed by that very line; a press's retract of it.
        applied = self.state(self.sid)["verdicts"][k1]
        self.assertEqual(applied["verdict"], "applied")
        got = self.put_(answer1)[0]
        self.assertEqual((got[:2], receipt(got)), ((k1, "applied"), applied), "as first judged, whole")
        drained = self.step_({"event": "drain"})
        self.assertEqual(drained["effects"]["applied"], [])
        self.assertEqual(self.state(self.sid)["verdicts"][k1], applied, "the stored verdict, not judged again")
        self.assertEqual([o["key"] for o in self.state(self.sid)["pending"]].count(k1), 1, "not applied again")
        k9 = "desk-acc20009"
        self.put_(press(k9, "retract", target=k1))
        self.step_({"event": "drain"})
        self.assertEqual(self.keys_(k9)[0][k9]["state"], "too-late")
        seen.append("6. put %s again: applied, as first judged, nothing applied again; a press's retract of it: "
                    "too-late" % k1)

        # 7. The version, with no session, with this one, and with a session that has no sheet.
        self.assertEqual(json.loads(self.cli_("version")), {"set": sheet.SET, "putStorage": True})
        self.assertEqual(json.loads(self.cli_("version", "--session", self.sid)),
                         {"set": sheet.SET, "putStorage": True, "session": self.sid, "keeper": self.sid,
                          "running": False, "startSet": sheet.SET})
        self.cli_("version", "--session", str(uuid.uuid4()), code=3)
        seen.append("7. version: set %d; with the session: running false, startSet %d; a session with no sheet: exit 3"
                    % (sheet.SET, sheet.SET))
        print("\n".join("acceptance 22, " + s for s in seen))


# ------------------------------------------------------------------ the earlier copy beside this version (M2; §W10)


PIN = "821f522b2590fabb7eb13416ba26edc8ffef91ad"   # sminos 1.77.1: the door, step and reader before this child (J13)
_EARLIER = []


def earlier_copy():
    """The earlier copy's launcher: sminos at PIN, extracted by `git archive` as test-older-cli.sh's `pinned` does,
    fetched from origin by its id where the clone lacks it (the gates check out one commit, shallow)."""
    if _EARLIER:
        return _EARLIER[0]
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    if subprocess.run(["git", "-C", top, "cat-file", "-e", PIN + "^{commit}"], capture_output=True).returncode:
        subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", PIN], check=True)
    dest = tempfile.mkdtemp(prefix="earlier.")
    atexit.register(shutil.rmtree, dest, True)
    archive = subprocess.run(["git", "-C", top, "archive", PIN, "sminos"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
    version = load(os.path.join(dest, "sminos", ".claude-plugin", "plugin.json"))["version"]
    if version != "1.77.1":
        raise AssertionError("%s is sminos %s, not 1.77.1" % (PIN[:9], version))
    _EARLIER.append(os.path.join(dest, "sminos", "skills", "sminos", "scripts", "sminos"))
    return _EARLIER[0]


def today(key, kind, **f):
    """A line of today's, as `put` takes it from a surface."""
    return dict({"v": 1, "key": key, "kind": kind}, **f, by="cli")


class TheEarlierCopy(Press):
    """§W10's rows that name the earlier copy: sminos 1.77.1, run as a process through its own launcher on the scratch
    home this test made with this version; no function of it is imported. A press's line is never consumed by its
    step, and the record's members it does not know survive its replace."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.OLD = earlier_copy()

    def run_(self, cli, *argv, stdin="", code=0):
        got, out, err = command(*argv, stdin=stdin, cli=cli)
        self.forget()   # another process wrote the record, its pointers or the registry: nothing cached here holds
        self.assertEqual(got, code, "%s copy, %s: %s" % ("this" if cli == CLI else "the earlier", " ".join(argv[:2]),
                                                         err))
        return out

    def stepped(self, cli, sid, event):
        out = json.loads(self.run_(cli, "sheet", "step", "--session", sid,
                                   stdin=json.dumps(dict(event, runner="terminal"))))
        self.assertTrue(out["ok"], out)
        return out

    def put_by(self, cli, sid, *lines, wait=False):
        return json.loads(self.run_(cli, "sheet", "put", "--session", sid, *(() if wait else ("--no-wait",)),
                                    stdin=lines_of(*lines)))["results"]

    def start_set(self, sid):
        return json.loads(self.run_(CLI, "sheet", "version", "--session", sid))["startSet"]

    def seeded(self):
        """A stopped sheet this version stepped: a press's answer to q1 pending with its `press`, a press's dismissal
        of q2 shown in a wording never asked `stale` in laterVerdicts, q3 and q4 open. It is then started by this
        version, so the outcome is already as any start leaves one (owed across the stop, to the main conversation),
        and an earlier start has nothing of its own to change in it. (session, {id: question})."""
        sid, qs = self.sheet_of(entry("Ship?"), entry("Merge?"), entry("Tag?"), entry("Name?"))
        code, _, err = self.put_lines(sid, press("desk-seed0001", "answer", bound(qs[0]), id="q1", revision=1,
                                                 picks=["Yes"]),
                                      press("desk-seed0002", "dismiss", bound(qs[1], question="Merge it?"), id="q2"))
        self.assertEqual(code, 0, err)
        self.drain(sid)
        self.step(sid, {"event": "start", "start": {"source": "resume"}})
        st = self.state(sid)
        self.assertEqual(([o["key"] for o in st["pending"]], list(st["laterVerdicts"])),
                         (["desk-seed0001"], ["desk-seed0002"]))
        self.assertEqual((st["pending"][0]["press"], st["pending"][0]["acrossStop"]), ({"at": PRESSED}, True),
                         "the seeded outcome is a press's")
        return sid, {q["id"]: q for q in qs}

    def kept(self, sid):
        """What an earlier step must leave as it found it: `press`, `laterVerdicts`, every pending press's outcome
        whole (as written, in order) and the press file's bytes. Only an outcome that is not a press's, which the
        earlier step may rightly add, is left out."""
        st = self.state(sid)
        presses = [json.dumps(o) for o in st["pending"] if "press" in o]
        self.assertTrue(presses, "a press's outcome is there to keep")
        return (json.dumps(st.get("press")), json.dumps(st.get("laterVerdicts")), presses,
                self.bytes_of(sid, sheet.PRESS))

    def applied_once(self, sid, key, keeper=None):
        """`key` applied in `sid`'s record, one outcome; a drain by its keeper (`sid` unless named) applies it no
        more."""
        st = self.state(sid)
        self.assertEqual(st["verdicts"][key]["verdict"], "applied")
        self.assertEqual([o["key"] for o in st["pending"]].count(key), 1)
        self.drain(keeper or sid)
        self.assertEqual([o["key"] for o in self.state(sid)["pending"]].count(key), 1, "and not again")

    def test_row_1_an_earlier_door_takes_no_press_and_answers_version_with_its_usage_error(self):
        """Both forms of `version` exit 2 with nothing on standard output, also while another process holds the
        migration's lock; a press's line is exit 2 with neither file changed."""
        sid, (q1,) = self.sheet_of(entry("Ship?"))
        files = (self.bytes_of(sid, "inbox.jsonl"), self.bytes_of(sid, sheet.PRESS))
        lock = os.path.join(os.environ["HOME"], ".claude", ".agora-migrate.lock")
        os.makedirs(os.path.dirname(lock), exist_ok=True)
        with open(lock, "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            for argv in (["sheet", "version"], ["sheet", "version", "--session", sid]):
                with self.subTest(argv=argv):
                    got, out, err = command(*argv, cli=self.OLD)
                    self.assertEqual((got, out), (2, ""), err)
        got, out, err = command("sheet", "put", "--session", sid, "--no-wait", cli=self.OLD,
                                stdin=lines_of(press("desk-row10001", "dismiss", bound(q1), id="q1")))
        self.assertEqual((got, out), (2, ""), err)
        self.assertIn("nothing appended", err)
        self.assertEqual((self.bytes_of(sid, "inbox.jsonl"), self.bytes_of(sid, sheet.PRESS)), files)

    def test_row_3_this_door_beside_a_running_session_of_the_earlier_plugin(self):
        """The earlier copy started the session and asked; this door's press reads queued; the earlier drain consumes
        nothing of it, and still applies a line of today's; `version --session` says running and startSet null."""
        sid, _ = self.opened()
        self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "startup"}})
        self.stepped(self.OLD, sid, {"event": "call", "call": {"callId": "toolu_row3", "asker": "main", "entries": [
            {"question": "Ship?", "options": [{"label": "Yes"}, {"label": "No"}]},
            {"question": "Merge?", "options": [{"label": "Yes"}, {"label": "No"}]}]}})
        q1 = self.state(sid)["questions"][0]
        k = "desk-row30001"
        got = self.put_by(CLI, sid, press(k, "answer", bound(q1), id="q1", revision=1, picks=["Yes"]), wait=True)
        self.assertEqual(got, [{"key": k, "state": "queued"}])
        before, pressed = self.state(sid), self.bytes_of(sid, sheet.PRESS)
        self.stepped(self.OLD, sid, {"event": "drain", "keys": [k]})
        after = self.state(sid)
        self.assertNotIn(k, after["verdicts"])
        self.assertEqual(self.bytes_of(sid, sheet.PRESS), pressed)
        self.assertNotIn("press", after)
        self.assertEqual(after["inbox"], before["inbox"], "inbox.skipped as it was")
        version = json.loads(self.run_(CLI, "sheet", "version", "--session", sid))
        self.assertEqual((version["running"], version["startSet"]), (True, None))
        self.put_by(CLI, sid, today("cli-row30002", "dismiss", id="q2"))
        self.stepped(self.OLD, sid, {"event": "drain"})
        st = self.state(sid)
        self.assertEqual(st["verdicts"]["cli-row30002"]["verdict"], "applied", "a line of today's, as before")
        self.assertNotIn(k, st["verdicts"])
        self.assertEqual(self.bytes_of(sid, sheet.PRESS), pressed)

    def test_start_set_is_history_both_ways(self):
        a = str(uuid.uuid4())
        self.start(a)
        self.stepped(self.OLD, a, {"event": "drain"})
        self.assertEqual(self.start_set(a), sheet.SET, "this version's start, then the earlier copy's drains")
        b = str(uuid.uuid4())
        self.stepped(self.OLD, b, {"event": "start", "start": {"source": "startup"}})
        self.drain(b)
        self.assertIsNone(self.start_set(b), "the earlier copy's start, then this version's drains")

    def test_row_4_an_earlier_start_leaves_a_waiting_press_and_this_versions_applies_it_once(self):
        sid, (q1, _) = self.sheet_of(entry("Ship?"), entry("Merge?"))
        k = "desk-row40001"
        code, _, err = self.put_lines(sid, press(k, "answer", bound(q1), id="q1", revision=1, picks=["Yes"]))
        self.assertEqual(code, 0, err)
        before, pressed = self.state(sid), self.bytes_of(sid, sheet.PRESS)
        self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "resume"}})
        after = self.state(sid)
        self.assertEqual((k in after["verdicts"], "press" in after, after["inbox"]["skipped"]),
                         (False, False, before["inbox"]["skipped"]))
        self.assertEqual(self.bytes_of(sid, sheet.PRESS), pressed)
        self.step(sid, {"event": "start", "start": {"source": "resume"}})
        self.assertEqual(self.state(sid)["pending"][0]["press"], {"at": PRESSED})
        self.applied_once(sid, k)

    def test_row_5_a_rollback_between_two_starts(self):
        """This version, then the earlier copy, then this version, on a record that holds `press`, `laterVerdicts` and
        a pending press's outcome, which the earlier step's replaces keep as they were. Four cases, each ending with one
        verdict for the press's key and at most one outcome."""
        with self.subTest("applied once, by the later step of this version"):
            sid, qs = self.seeded()
            k = "desk-row50001"
            self.put_lines(sid, press(k, "answer", bound(qs["q3"]), id="q3", revision=1, picks=["Yes"]))
            held = self.kept(sid)
            self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "resume"}})
            self.assertEqual(self.kept(sid), held)
            self.assertNotIn(k, self.state(sid)["verdicts"])
            self.step(sid, {"event": "start", "start": {"source": "resume"}})
            self.applied_once(sid, k)

        with self.subTest("its question closed meanwhile by a line of today's: closed"):
            self.fresh()
            sid, qs = self.seeded()
            k = "desk-row50002"
            self.put_lines(sid, press(k, "answer", bound(qs["q3"]), id="q3", revision=1, picks=["Yes"]))
            held = self.kept(sid)
            self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "resume"}})
            self.put_by(self.OLD, sid, today("cli-row50002", "answer", id="q3", revision=1, picks=["No"]))
            self.stepped(self.OLD, sid, {"event": "drain"})
            self.assertEqual(self.kept(sid), held)
            self.assertEqual(self.state(sid)["verdicts"]["cli-row50002"]["verdict"], "applied")
            self.drain(sid)
            got = self.keyed(sid, k)[k]
            self.assertEqual((got["state"], got["how"]), ("closed", "answered"))
            self.assertNotIn(k, [o["key"] for o in self.state(sid)["pending"]])

        with self.subTest("a retract of today's naming its key met by the earlier step: retracted in advance"):
            self.fresh()
            sid, qs = self.seeded()
            k = "desk-row50003"
            self.put_lines(sid, press(k, "answer", bound(qs["q3"]), id="q3", revision=1, picks=["Yes"]))
            held = self.kept(sid)
            self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "resume"}})
            self.put_by(self.OLD, sid, today("cli-row50003", "retract", target=k))
            self.stepped(self.OLD, sid, {"event": "drain"})
            self.assertEqual(self.kept(sid), held)
            self.assertEqual(self.state(sid)["verdicts"][k]["kind"], "unseen")
            self.drain(sid)
            self.assertEqual(self.keyed(sid, k)[k]["state"], "retracted")
            st = self.state(sid)
            self.assertNotIn(k, [o["key"] for o in st["pending"]])
            self.assertIn("q3", [q["id"] for q in st["questions"]], "q3 still open")

        with self.subTest("a key stale in laterVerdicts, retracted by the earlier step, sent again: stale"):
            self.fresh()
            sid, qs = self.seeded()
            k = "desk-seed0002"
            held = self.kept(sid)
            self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "resume"}})
            self.put_by(self.OLD, sid, today("cli-row50004", "retract", target=k))
            self.stepped(self.OLD, sid, {"event": "drain"})
            self.assertEqual(self.kept(sid), held)
            st = self.state(sid)
            self.assertEqual((st["verdicts"][k]["verdict"], st["laterVerdicts"][k]["verdict"],
                              st["verdicts"]["cli-row50004"]["verdict"]), ("retracted", "stale", "retracted"),
                             "the key in both maps; the retract keeps the verdict it was given")
            retracted = {"verdict": "retracted", "kind": "unseen", "at": "2026-11-24T10:00:00.000Z",
                         "by": "cli-row50004"}
            bridge = bridge_standin.StandIn(CLI, sid, ops=["sheet"], env=dict(os.environ),
                                            results={"sheet": {"verdicts": {k: retracted}}})
            self.addCleanup(bridge.stop)
            again = press(k, "dismiss", bound(qs["q2"]), id="q2")
            self.assertEqual(self.put_by(CLI, sid, again, wait=True)[0]["state"], "stale", "before a step")
            self.assertTrue([c for c in bridge.commands if c.get("op") == "sheet"], "the bridge was asked")
            self.assertEqual(self.keyed(sid, k)[k]["state"], "stale")
            self.drain(sid)
            self.assertEqual(self.keyed(sid, k)[k]["state"], "stale", "after a step of this version")
            self.assertEqual(self.put_by(CLI, sid, again, wait=True)[0]["state"], "stale")
            self.assertEqual(self.state(sid)["laterVerdicts"][k], st["laterVerdicts"][k], "judged once")

    def test_a_line_of_todays_under_a_stale_dismissals_key_after_a_rollback(self):
        """A limit, pinned (TECH-DEBT): this version reads K, a press's dismissal of q2, `stale` into laterVerdicts.
        The earlier copy then takes a line of today's under the same K, which no honest caller sends: it reads
        `verdicts` alone, so it applies the line and dismisses q2. This version answers K's verdict from laterVerdicts
        (§W1) whatever was applied since: `show`, `--keys` and `probe` read the record, their output valid under the
        published show schema, and K reads `stale` everywhere, a resend through this door included."""
        sid, qs = self.seeded()
        k = "desk-seed0002"
        stale = self.state(sid)["laterVerdicts"][k]
        self.stepped(self.OLD, sid, {"event": "start", "start": {"source": "resume"}})
        self.put_by(self.OLD, sid, today(k, "dismiss", id="q2"))
        self.stepped(self.OLD, sid, {"event": "drain"})
        st = self.state(sid)
        self.assertEqual((st["verdicts"][k]["verdict"], st["laterVerdicts"][k], st["closed"]["q2"]["how"]),
                         ("applied", stale, "dismissed"), "the earlier step applied it; laterVerdicts kept")
        self.assertEqual([o["key"] for o in st["pending"]].count(k), 1)
        schema_ = load(os.path.join(SET, "schema", "show.schema.json"))

        def read():
            shown = json.loads(self.run_(CLI, "sheet", "show", "--session", sid, "--json"))
            keyed = json.loads(self.run_(CLI, "sheet", "show", "--session", sid, "--json", "--keys", k))
            for m in (shown, keyed):
                self.assertEqual(sheet_schema.errors(schema_, m), [])
            entry_ = next(x for x in keyed["sent"] if x["key"] == k)
            self.assertEqual(entry_, dict(stale, key=k, state="stale"))
            self.assertEqual(json.loads(self.run_(CLI, "sheet", "probe", "--session", sid))["role"], "keeper")
        read()
        self.assertEqual(self.put_by(CLI, sid, press(k, "dismiss", bound(qs["q2"]), id="q2"))[0]["state"], "stale")
        self.drain(sid)
        read()
        self.assertEqual(self.state(sid)["laterVerdicts"][k], stale, "judged once")

    def test_row_7_the_earlier_reader_computes_each_new_fixtures_earlier_model(self):
        # Version 4's cases: the earlier models of version 5's (C9's Track H) are a version-4 reader's, which
        # test_sheet_preview.py's earlier copy computes, and version 6's (C9's Track V) a version-5 reader's.
        cases = sorted(os.path.basename(os.path.dirname(p))
                       for p in glob.glob(os.path.join(SET, "fixtures", "*", "earlier.before.json")))
        cases = [c for c in cases if c not in ("html-preview", "mixed", "mixed-video", "video", "video-closed",
                                               "video-revised")]
        self.assertEqual(len(cases), 10)
        for case in cases:
            c = load(os.path.join(SET, "fixtures", case, "case.json"))
            for side in ("before", "after"):
                with self.subTest(case=case, side=side):
                    home = tempfile.mkdtemp(dir=self.home)
                    shutil.copytree(os.path.join(SET, "fixtures", case, side), home, dirs_exist_ok=True)
                    got, out, err = command("sheet", "show", "--session", c["session"], "--json", cli=self.OLD,
                                            env={"SMINOS_HOME": home})
                    self.assertEqual(got, 0, err)
                    self.assertEqual(json.loads(out),
                                     load(os.path.join(SET, "fixtures", case, "earlier.%s.json" % side)))

    def test_row_10_a_put_in_the_shape_maws_writes_today_beside_a_press(self):
        """On a record that holds a queued press's line and a pending press's outcome, MAWS's put of today (its
        line's members, `--keeper`, `--keeper-gen`, compact JSON) goes to the inbox and is applied as before."""
        sid, qs = self.seeded()
        self.put_lines(sid, press("desk-row10003", "answer", bound(qs["q3"]), id="q3", revision=1, picks=["Yes"]))
        pressed, inbox = self.bytes_of(sid, sheet.PRESS), self.bytes_of(sid, "inbox.jsonl") or b""
        line = {"v": 1, "key": "desk-row10004", "kind": "answer", "id": "q4", "revision": 1, "picks": ["Yes"],
                "by": "desk"}
        out = self.run_(CLI, "sheet", "put", "--session", sid, "--keeper", sid, "--keeper-gen", "0",
                        stdin=json.dumps(line, separators=(",", ":")) + "\n")
        self.assertEqual(json.loads(out), {"session": sid, "results": [{"key": "desk-row10004", "state": "queued"}]})
        self.assertEqual(self.bytes_of(sid, sheet.PRESS), pressed)
        added = self.bytes_of(sid, "inbox.jsonl")[len(inbox):].decode()
        self.assertEqual({f: v for f, v in json.loads(added).items() if f != "at"}, line)
        self.drain(sid)
        st = self.state(sid)
        self.assertEqual((st["verdicts"]["desk-row10004"]["verdict"], st["verdicts"]["desk-row10003"]["verdict"]),
                         ("applied", "applied"))
        self.assertNotIn("press", next(o for o in st["pending"] if o["key"] == "desk-row10004"))

    def test_row_13_an_earlier_adopter_leaves_the_press_file_of_the_record_it_adopts(self):
        """A staged move whose successor's start is the earlier copy's: this door takes no press for the successor's
        own record, which holds nothing; the earlier copy adopts; the press's line waiting in the adopted record is
        there byte for byte, and a step of this version applies it once."""
        x, _ = self.asked()
        q1 = self.state(x)["questions"][0]
        k = "desk-row13001"
        code, _, err = self.put_lines(x, press(k, "answer", bound(q1), id="q1", revision=1, picks=["Yes"]))
        self.assertEqual(code, 0, err)
        pressed = self.bytes_of(x, sheet.PRESS)
        y = self.move(x)
        self.start(y, source="fork")
        code, out, err = self.put_lines(y, press("desk-row13002", "dismiss", bound(q1), id="q1"))
        self.assertEqual((code, out), (2, ""), err)
        self.assertIsNone(self.bytes_of(y, sheet.PRESS))
        out = self.stepped(self.OLD, y, {"event": "start", "start": {"source": "fork", "move": True,
                                                                         "nonce": "n0013"}})
        self.assertEqual(out["effects"]["start"]["adopted"]["record"], x)
        self.assertFalse(os.path.exists(sheet.record_dir(y)), "Y's own record detached")
        st = self.state(x)
        self.assertEqual((st["keeper"], k in st["verdicts"], "press" in st), (y, False, False))
        self.assertEqual(self.bytes_of(x, sheet.PRESS), pressed)
        self.forget()
        self.drain(y)
        self.applied_once(x, k, keeper=y)

    def test_row_14_a_clear_takes_the_press_file_with_the_record(self):
        sid, proc = self.opened()
        self.start(sid)
        self.ask(sid, "toolu_c14", [entry("Ship?"), entry("Merge?")])
        q1, q2 = self.state(sid)["questions"]
        self.put_lines(sid, press("desk-row14001", "dismiss", bound(q1, question="Ship it?"), id="q1"))
        self.drain(sid)
        line = press("desk-row14002", "answer", bound(q2), id="q2", revision=1, picks=["Yes"])
        self.put_lines(sid, line)
        self.assertEqual((list(self.state(sid)["laterVerdicts"]), self.bytes_of(sid, sheet.PRESS).count(b"\n")),
                         (["desk-row14001"], 2))
        self.end(proc)
        witnessed = self.run_(CLI, "sheet", "witness", "--session", sid).strip()
        self.run_(CLI, "sheet", "remove", "--session", sid, "--cleared", "--witness", witnessed, "--clearing",
                  str(os.getpid()))
        self.assertFalse(os.path.exists(sheet.record_dir(sid)), "the record went with its press file")
        after = str(uuid.uuid4())
        self.start(after, source="clear")
        st = self.state(after)
        self.assertEqual(("press" in st, "laterVerdicts" in st, self.bytes_of(after, sheet.PRESS)),
                         (False, False, None))
        got, out, err = command("sheet", "put", "--session", sid, stdin=lines_of(line))
        self.assertEqual((got, out), (3, ""), err)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful()
    # A test is failed once however many of its subtests fail.
    failed = len({getattr(t, "test_case", t).id() for t, _ in result.failures + result.errors})
    print("test_sheet_press: %d %s" % (result.testsRun - failed - len(result.skipped),
                                       "passed" if ok else "passed, %d failed" % failed))
    sys.exit(0 if ok else 1)
