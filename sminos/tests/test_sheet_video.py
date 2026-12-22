#!/usr/bin/env python3
"""A video on a question, the step's half (C9's Track V; docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md,
M3's Proves): what the published fixtures and the step's vectors, which give a video's bytes inline, do not hold.

- The copy, on real files (§S2): a recording of each type kept under its hash, with its type, its size and its time; a
  link on the path, the file a link, a directory, a device, a FIFO and a missing file refused, also when made so at
  the seam before the open; a file rewritten in place, or another put at the path, before the copy is copied as it then
  is; a file cut short or grown under the read refused, one rewritten in place under the read taken as read; bytes of
  a text, a PNG and an HEIC file under a video's name refused in Read's words; past 64 MiB refused with nothing read;
  an entry whose second recording is no video keeps neither; one recording named twice is one file.
- The bound (V7), lowered: refused before a byte is read, across two calls, a revise judged with what it drops, an
  orphan and a dead copy not counted, and a refused entry's copy counted against the entry after it (a stated limit).
- A call the record holds an outcome for opens no file (§S2), its source gone, changed, or the sheet full; a settle
  after a step that died before its replace forecloses it and its file goes; the same call again by hand runs anew.
- The reclaim (V8): an answer, a dismissal, a withdrawal and a revise each take a file no open question names, one two
  questions name stays, a step that changes nothing takes an orphan, a fallback empties videos/ and one that died
  before its reclaim is finished by the next step; the projection takes nothing; a body under refs/ that begins like a
  video stays.
- The record: a call with no record copies nothing; `videos` a link or a file is a record no step writes.
- `show`: a video's line in its place among the files; `--json` with `changed`; no byte of a recording printed.
- What the model is told (V13): every published record that holds a video composes the same context and envelope
  with its videos as without.
- The lock's hold (§S2): how long a door waits on a record while a step copies the most bytes and the most files one
  call can; two figures printed, nothing asserted of them.
- §S8's rows that name the earlier copy (sminos 1.93.0 at b29c30b5f, Track H's merge, extracted by `git archive` and
  run through its own launcher, M4), each on a copy of `mixed-video`: rows 12 and 13, row 15 through this version's
  door, and row 17, this version's first writer on the record row 13 left. Row 14 is the earlier module's, run by
  tests/mods/test-sheet-step.sh.

After every refusal no file under sheet/ holds the refused file's bytes (each is hashed) and no temporary file is
left anywhere under it (A8).

Hermetic: HOME and SMINOS_HOME are temporary, fresh for each test (test_threads.Machine).
Run: python3 -B sminos/tests/test_sheet_video.py   (ends `test_sheet_video: N passed`)
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import atexit
import base64
import contextlib
import copy
import datetime
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

import test_sheet_press as press_t  # noqa: E402 — the module, so none of its cases runs here
import test_sheet_preview as preview_t  # noqa: E402 — the same: the earlier copy's runner and a fixture placed
from test_sheet_log import entry  # noqa: E402

sminos = press_t.sminos
sheet = press_t.sheet
step_module = press_t.step_module
command = press_t.command
SET = press_t.SET
CLI = press_t.CLI
today = preview_t.today
UTC = datetime.timezone.utc
MiB = 2 ** 20

HEADS = {"mp4": b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2mp41",
         "mov": b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00qt  ",
         "webm": b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\x82\x84webm"}
TYPES = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
                    "0000000b4944415478da63f80f040009fb03fd68fa1ccc0000000049454e44ae426082")
HEIC = b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00mif1heic" + b"\x00" * 40
ENV = b"export API_TOKEN=sk-live-0123456789abcdef\n"
LINK = "it is not a regular file reached through no link"
PROTECTED = "it is in a folder macOS protects, which the sheet does not read from here; copy it into the project"
CHANGED = "the file changed while it was being read; call again"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def refusal(ext):
    """Read's own words for a file it refuses by its name (M0's findings, without the tool_use_error tags)."""
    return ("This tool cannot read binary files. The file appears to be a binary .%s file. Use a skill for this file "
            "type if one is available, or a shell command or script that can read the format." % ext)


def recording(ext="mp4", n=4096, salt=b"RECORDING"):
    """Bytes a video's by their signature, `salt` after the head so two recordings differ, padded to `n`."""
    head = HEADS[ext] + salt
    return head + b"\x07" * max(0, n - len(head))


def read(path):
    with open(path, "rb") as f:
        return f.read()


def vcap(path, ext="mp4"):
    """A video capture as the module stages it (§S1): the resolved path and Read's own refusal of it."""
    return {"ok": True, "kind": "video", "path": path, "readRefusal": refusal(ext)}


def tcap(text, path="/w/notes.txt"):
    """A text capture given inline."""
    n = len(text.split("\n"))
    return {"ok": True, "abs": path, "kind": "text", "content": text, "startLine": 1, "numLines": n, "totalLines": n,
            "size": len(text.encode()), "mtimeMs": 0}


def icap(data=PNG, path="/w/shot.png"):
    return {"ok": True, "abs": path, "kind": "image", "base64": base64.b64encode(data).decode(),
            "mediaType": "image/png", "size": len(data), "mtimeMs": 0}


def asking(question, *paths):
    return dict(entry(question), references=[{"path": p} for p in paths])


class Died(Exception):
    pass


class Video(press_t.Press):
    def setUp(self):
        super().setUp()
        self.work = os.path.realpath(os.path.join(self.home, "files"))
        os.makedirs(self.work)

    def file(self, name, data):
        p = os.path.join(self.work, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def call(self, sid, call_id, entries, ok=True):
        """`entries`, [(entry, [capture])], staged as the module stages a call, and its step: the answer."""
        base = os.path.join(sheet.staging_dir(sid), call_id)
        os.makedirs(base, exist_ok=True)
        items = []
        for n, (e, caps) in enumerate(entries, 1):
            with open(os.path.join(base, "entry-%d.json" % n), "w") as f:
                json.dump(e, f)
            items.append({"file": "entry-%d.json" % n, "captures": caps})
        with open(os.path.join(base, "call.json"), "w") as f:
            json.dump({"asker": "main", "entries": items, "withdraw": []}, f)
        out = self.raw(sid, {"event": "call", "call": {"callId": call_id}})
        if ok:
            self.assertTrue(out["ok"], out)
        return out

    def result(self, out):
        return out["effects"]["result"].split("\n")[:2]

    def started(self):
        sid = str(__import__("uuid").uuid4())
        self.start(sid)
        return sid

    def videos(self, sid):
        d = os.path.join(sheet.record_dir(sid), "videos")
        out = {}
        for n in (os.listdir(d) if os.path.isdir(d) else []):
            with open(os.path.join(d, n), "rb") as f:
                out[n] = f.read()
        return out

    def nothing_of(self, *refused):
        """A8: no file under sheet/ holds any of these bytes, each file there hashed, and no temporary file is left
        anywhere under it."""
        gone = {sha(x) for x in refused}
        for d, _, names in os.walk(sheet.sheet_root()):
            for n in names:
                p = os.path.join(d, n)
                self.assertFalse(n.startswith(".tmp-"), p)
                if os.path.islink(p) or not os.path.isfile(p):
                    continue
                with open(p, "rb") as f:
                    self.assertNotIn(sha(f.read()), gone, p)

    @contextlib.contextmanager
    def seams(self, act=None):
        """The copy's seams as they are passed (`act(point, count)` run at each), for the block."""
        seen = []

        def at(point):
            seen.append(point)
            if act is not None:
                act(point, seen.count(point))
        with mock.patch.object(sheet, "copy_seam", at):
            yield seen


# ------------------------------------------------------------------ the copy, on real files (§S2; A1, A4, A5, A6, A8)


class TheCopy(Video):
    def test_each_type_is_kept_whole_under_its_hash_with_its_type_size_and_time(self):
        sid = self.started()
        files = {ext: self.file("rec/demo.%s" % ext, recording(ext, 5000 + i, salt=ext.encode()))
                 for i, ext in enumerate(("mp4", "mov", "webm"))}
        out = self.call(sid, "toolu_v1", [
            (asking("Does the flow match?", "notes.txt", "demo.mp4", "demo.mov", "shot.png", "demo.webm"),
             [tcap("the flow\n"), vcap(files["mp4"]), vcap(files["mov"], "mov"), icap(), vcap(files["webm"], "webm")])])
        self.assertEqual(self.result(out)[0], "Added q1.")
        q = self.state(sid)["questions"][0]
        self.assertEqual([r["kind"] for r in q["references"]], ["text", "image"], "no video among the references")
        want = []
        for place, ext in ((2, "mp4"), (3, "mov"), (5, "webm")):
            data = read(files[ext])
            st = os.stat(files[ext])
            want.append({"place": place, "path": "demo.%s" % ext, "abs": files[ext], "sha256": sha(data),
                         "bytes": len(data), "kind": "video", "mediaType": TYPES[ext], "size": st.st_size,
                         "mtimeMs": st.st_mtime_ns // 1000000})
        self.assertEqual(q["videos"], want)
        held = self.videos(sid)
        self.assertEqual(held, {v["sha256"]: read(files[e]) for v, e in zip(want, ("mp4", "mov", "webm"))})
        d = os.path.join(sheet.record_dir(sid), "videos")
        self.assertEqual(oct(os.stat(d).st_mode & 0o777), oct(0o700))
        for n in held:
            self.assertEqual(oct(os.stat(os.path.join(d, n)).st_mode & 0o777), oct(0o600))
        self.assertFalse(os.path.exists(os.path.join(sheet.record_dir(sid), "refs", want[0]["sha256"])),
                         "a video's bytes are never under refs/")
        self.nothing_of()

    def test_what_is_not_a_regular_file_reached_through_no_link_is_refused(self):
        rec = recording()
        real = self.file("real/clip.mp4", rec)
        os.symlink(os.path.join(self.work, "real"), os.path.join(self.work, "via"))
        os.symlink(real, os.path.join(self.work, "lnk.mp4"))
        os.mkfifo(os.path.join(self.work, "fifo.mp4"))
        cases = {"a directory on the path is a link": os.path.join(self.work, "via", "clip.mp4"),
                 "the file is a link": os.path.join(self.work, "lnk.mp4"),
                 "a directory": os.path.join(self.work, "real"),
                 "a device": "/dev/null",
                 "a FIFO": os.path.join(self.work, "fifo.mp4"),
                 "a missing file": os.path.join(self.work, "none.mp4")}
        for why, path in cases.items():
            with self.subTest(why):
                sid = self.started()
                with self.seams() as seen:
                    out = self.call(sid, "toolu_l", [(asking("Clip?", "clip.mp4"), [vcap(path)]),
                                                     (entry("And this?"), [])])
                self.assertEqual(self.result(out), [
                    "Added q1 (entry 2).", "Not done: entry 1, the reference clip.mp4 could not be read: %s." % LINK])
                self.assertNotIn("before-read", seen)
                self.assertEqual(self.videos(sid), {})
                self.nothing_of(rec)

    def test_a_link_made_at_the_seam_before_the_open_is_refused(self):
        rec = recording()
        for why in ("a directory on the path", "the file itself"):
            with self.subTest(why):
                d = os.path.join(self.work, why.split()[1])
                path = self.file(os.path.join(d, "clip.mp4"), rec)

                def swap(point, n):
                    if point == "traversal" and n == 1:
                        if why == "the file itself":
                            os.rename(path, path + ".real")
                            os.symlink(path + ".real", path)
                        else:
                            os.rename(d, d + ".real")
                            os.symlink(d + ".real", d)
                sid = self.started()
                with self.seams(swap):
                    out = self.call(sid, "toolu_s", [(asking("Clip?", "clip.mp4"), [vcap(path)])])
                self.assertEqual(self.result(out), [
                    "Nothing done.", "Not done: entry 1, the reference clip.mp4 could not be read: %s." % LINK])
                self.nothing_of(rec)

    def test_an_ancestor_swapped_after_the_walk_passed_it_is_refused(self):
        """Each name is a link only when it is opened: a directory the walk already holds, renamed away and a link put
        in its place before the file is opened, is found when every name is looked at again, before a byte is read."""
        rec = recording(salt=b"SWAPPED")
        for k, (which, later) in enumerate((("a", 2), ("a", 3), ("b", 3))):
            with self.subTest(swapped=which, at_seam=later):
                base = os.path.join(self.work, "anc%d" % k)
                path = self.file(os.path.join(base, "a", "b", "clip.mp4"), rec)
                names = path[1:].split("/")
                at = len(names) - 3 + later     # the seam before b (2) or before the file (3); a is opened at 1
                moved = os.path.join(base, "a") if which == "a" else os.path.join(base, "a", "b")

                def swap(point, n):
                    if point == "traversal" and n == at:
                        os.rename(moved, moved + ".real")
                        os.symlink(moved + ".real", moved)
                sid = self.started()
                with self.seams(swap) as seen:
                    out = self.call(sid, "toolu_anc", [(asking("Clip?", "clip.mp4"), [vcap(path)])])
                self.assertEqual(seen.count("traversal"), len(names), "the walk went on through the held directory")
                self.assertEqual(self.result(out), [
                    "Nothing done.", "Not done: entry 1, the reference clip.mp4 could not be read: %s." % LINK])
                self.assertNotIn("before-read", seen)
                self.nothing_of(rec)

    def test_a_source_that_fails_to_read_refuses_its_capture_alone(self):
        data = recording(n=1000, salt=b"FAILS TO READ")
        path = self.file("clip.mp4", data)
        real, calls = sheet._source_read, []

        def failing(fd, n):
            calls.append(n)
            if len(calls) == 3:
                raise sheet._SourceFailed(OSError(5, "Input/output error"))
            return real(fd, n)
        sid = self.started()
        with mock.patch.object(sheet, "_source_read", failing), mock.patch.object(sheet, "COPY_CHUNK", 16):
            out = self.call(sid, "toolu_eio", [(asking("Clip?", "clip.mp4"), [vcap(path)]), (entry("Other?"), [])])
        self.assertEqual(self.result(out), [
            "Added q1 (entry 2).", "Not done: entry 1, the reference clip.mp4 could not be read: %s." % CHANGED])
        self.assertEqual(self.videos(sid), {})
        self.nothing_of(data)

    def test_a_read_error_of_the_source_is_the_captures(self):
        """The real os.read failing (EIO) reaches the capture as a refusal of its own, never the call's bad-event."""
        data = recording(n=1000, salt=b"EIO")
        path = self.file("clip.mp4", data)
        real = os.read

        def eio(fd, n):
            if n == 16 and eio.armed:
                raise OSError(5, "Input/output error")
            return real(fd, n)
        eio.armed = True
        sid = self.started()
        with mock.patch.object(sheet.os, "read", eio), mock.patch.object(sheet, "COPY_CHUNK", 16):
            out = self.call(sid, "toolu_eio2", [(asking("Clip?", "clip.mp4"), [vcap(path)]), (entry("Other?"), [])])
        self.assertEqual(self.result(out)[1],
                         "Not done: entry 1, the reference clip.mp4 could not be read: %s." % CHANGED)
        self.assertEqual(self.videos(sid), {})
        self.nothing_of(data)

    def test_cut_short_below_its_first_bytes_is_a_changed_file(self):
        data = recording(n=1000, salt=b"CUT BELOW THE HEAD")
        path = self.file("clip.mp4", data)

        def cut(point, n):
            if point == "before-read":
                os.truncate(path, 20)
        sid = self.started()
        with self.seams(cut):
            out = self.call(sid, "toolu_cut", [(asking("Clip?", "clip.mp4"), [vcap(path)]), (entry("Other?"), [])])
        self.assertEqual(self.result(out), [
            "Added q1 (entry 2).", "Not done: entry 1, the reference clip.mp4 could not be read: %s." % CHANGED])
        self.assertEqual(self.videos(sid), {})
        self.nothing_of(data)

    def test_a_path_the_module_did_not_resolve_is_no_capture(self):
        sid = self.started()
        before = self.state(sid)
        for path in ("files/clip.mp4", os.path.join(self.work, "..", "clip.mp4"), self.work + "//clip.mp4",
                     os.path.join(self.work, ".", "clip.mp4")):
            with self.subTest(path=path):
                out = self.call(sid, "toolu_p%d" % len(path), [(asking("Clip?", "clip.mp4"), [vcap(path)])], ok=False)
                self.assertEqual((out["ok"], out["code"]), (False, "bad-event"), out)
                self.assertEqual(self.state(sid), before)

    def test_a_file_changed_before_the_copy_is_copied_as_it_then_is(self):
        """A5, and §S2's "What the traversal does not tell": every decision is of a path."""
        for how in ("rewritten in place", "another file put at the path"):
            with self.subTest(how):
                path = self.file("clip.mp4", recording(salt=b"AS DECIDED"))
                later = recording(n=6000, salt=b"AS COPIED")

                def change(point, n):
                    if point == "traversal" and n == 1:
                        if how == "rewritten in place":
                            with open(path, "r+b") as f:
                                f.write(later)
                        else:
                            with open(path + ".new", "wb") as f:
                                f.write(later)
                            os.replace(path + ".new", path)
                sid = self.started()
                with self.seams(change):
                    self.call(sid, "toolu_c", [(asking("Clip?", "clip.mp4"), [vcap(path)])])
                self.assertEqual(list(self.videos(sid).values()), [later])
                self.assertEqual(self.state(sid)["questions"][0]["videos"][0]["sha256"], sha(later))

    def test_a_file_changed_under_the_read(self):
        """Cut short or grown under the read is refused; rewritten in place to its measured size, it is taken as read."""
        data = recording(n=1000, salt=b"UNDER THE READ")
        for how, kept in (("cut short", False), ("grown", False), ("rewritten in place", True)):
            with self.subTest(how):
                path = self.file("clip.mp4", data)

                def change(point, n):
                    if point == "reading" and n == 1:
                        if how == "cut short":
                            os.truncate(path, 100)
                        elif how == "grown":
                            with open(path, "ab") as f:
                                f.write(b"more")
                        else:
                            with open(path, "r+b") as f:
                                f.seek(500)
                                f.write(b"Z" * 100)
                sid = self.started()
                with self.seams(change), mock.patch.object(sheet, "COPY_CHUNK", 16):
                    out = self.call(sid, "toolu_r", [(asking("Clip?", "clip.mp4"), [vcap(path)]),
                                                     (entry("And this?"), [])])
                if kept:
                    self.assertEqual(self.result(out)[0], "Added q1, q2.")
                    self.assertEqual(list(self.videos(sid).values()), [read(path)], "the bytes as then read")
                else:
                    self.assertEqual(self.result(out), [
                        "Added q1 (entry 2).",
                        "Not done: entry 1, the reference clip.mp4 could not be read: %s." % CHANGED])
                    self.assertEqual(self.videos(sid), {})
                    self.nothing_of(data)

    def test_bytes_that_are_no_videos_are_refused_in_reads_words(self):
        for what, data in (("a text", ENV), ("a PNG", PNG), ("an HEIC file", HEIC), ("nothing", b"")):
            with self.subTest(what):
                path = self.file("demo.mp4", data)
                sid = self.started()
                out = self.call(sid, "toolu_b", [(asking("Clip?", "demo.mp4"), [vcap(path)]), (entry("Other?"), [])])
                self.assertEqual(self.result(out), [
                    "Added q1 (entry 2).",
                    "Not done: entry 1, the reference demo.mp4 could not be read: %s." % refusal("mp4")])
                self.assertEqual(self.videos(sid), {})
                if data:
                    self.nothing_of(data)

    def test_past_64_mib_is_refused_with_nothing_of_it_read(self):
        path = self.file("big.mp4", HEADS["mp4"])
        os.truncate(path, 64 * MiB + 1)
        sid = self.started()
        with self.seams() as seen:
            out = self.call(sid, "toolu_big", [(asking("Clip?", "big.mp4"), [vcap(path)])])
        self.assertEqual(self.result(out), [
            "Nothing done.",
            "Not done: entry 1, the reference big.mp4 could not be read: the video is 64 MB, past the 64 MB the sheet "
            "keeps for one."])
        self.assertNotIn("before-read", seen)
        self.assertEqual(self.videos(sid), {})

    def test_an_entry_whose_second_recording_is_no_video_keeps_neither(self):
        good, bad = recording(salt=b"GOOD"), ENV
        sid = self.started()
        out = self.call(sid, "toolu_two", [
            (asking("Clips?", "notes.txt", "good.mp4", "bad.mp4"),
             [tcap("notes\n"), vcap(self.file("good.mp4", good)), vcap(self.file("bad.mp4", bad))]),
            (entry("Other?"), [])])
        self.assertEqual(self.result(out), [
            "Added q1 (entry 2).",
            "Not done: entry 1, the reference bad.mp4 could not be read: %s." % refusal("mp4")])
        self.assertEqual(self.videos(sid), {})
        self.nothing_of(good, bad, b"notes\n")

    def test_a_video_takes_no_line_range(self):
        sid = self.started()
        rec = recording()
        e = dict(entry("Clip?"), references=[{"path": "clip.mp4", "lines": [1, 2]}])
        with self.seams() as seen:
            out = self.call(sid, "toolu_lines", [(e, [vcap(self.file("clip.mp4", rec))])])
        self.assertEqual(self.result(out)[1],
                         "Not done: entry 1, the reference clip.mp4 could not be read: a video takes no line range.")
        self.assertEqual(seen, [], "no file opened")
        self.nothing_of(rec)

    def test_a_call_given_inline_takes_a_videos_bytes_and_never_its_path(self):
        """A path is the module's, from its staging, under its decisions: given inline it is no call's shape, the
        whole call refused as any malformed capture is, and nothing of it opened."""
        rec = recording(salt=b"INLINE")
        sid = self.started()
        with self.seams() as seen:
            out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_inline", "asker": "main", "entries": [
                {"entry": asking("Clip?", "clip.mp4"), "captures": [vcap(self.file("clip.mp4", rec))]}]}})
        self.assertEqual((out["ok"], out["code"]), (False, "bad-event"), out)
        self.assertEqual(seen, [], "no file opened")
        self.assertEqual(self.state(sid)["questions"], [])
        self.nothing_of(rec)
        inline = {"ok": True, "kind": "video", "abs": "/w/clip.mp4", "base64": base64.b64encode(rec).decode(),
                  "size": len(rec), "mtimeMs": 0, "readRefusal": refusal("mp4")}
        out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_bytes", "asker": "main", "entries": [
            {"entry": asking("Clip?", "clip.mp4"), "captures": [inline]}]}})
        self.assertEqual(self.result(out)[0], "Added q1.")
        self.assertEqual(self.videos(sid), {sha(rec): rec})

    def test_a_file_in_a_folder_macos_protects_is_refused_before_anything_is_opened(self):
        """The process-local privacy test (sminos.read_refused) is asked of the path before the traversal; its own
        working directory inside the folder reads it. `changed` does not look at such a file either."""
        rec = recording(salt=b"DESKTOP")
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        os.makedirs(desk, exist_ok=True)
        path = os.path.join(desk, "clip.mp4")
        with open(path, "wb") as f:
            f.write(rec)
        sid = self.started()
        with mock.patch.object(sheet.S, "TCC", True), self.seams() as seen:
            out = self.call(sid, "toolu_desk", [(asking("Clip?", "clip.mp4"), [vcap(path)]), (entry("Other?"), [])])
        self.assertEqual(self.result(out), [
            "Added q1 (entry 2).", "Not done: entry 1, the reference clip.mp4 could not be read: %s." % PROTECTED])
        self.assertEqual(seen, [], "nothing of it opened")
        self.nothing_of(rec)
        here = os.getcwd()
        try:
            os.chdir(desk)
            with mock.patch.object(sheet.S, "TCC", True):
                out = self.call(sid, "toolu_inside", [(asking("Clip?", "clip.mp4"), [vcap(path)])])
        finally:
            os.chdir(here)
        self.assertEqual(self.result(out)[0], "Added q2.")
        kept = {"abs": path, "size": len(rec), "mtimeMs": os.stat(path).st_mtime_ns // 1000000}
        real = os.stat

        def watched(p, *a, **k):
            self.assertNotEqual(p, path, "a protected file looked at")
            return real(p, *a, **k)
        with mock.patch.object(sheet.S, "TCC", True), mock.patch.object(sheet.os, "stat", watched):
            self.assertFalse(sheet.changed(dict(kept, size=0)))
        with mock.patch.object(sheet.S, "TCC", False):
            self.assertTrue(sheet.changed(dict(kept, size=0)), "looked at where it may be")

    def test_a_refusal_given_is_its_clause_alone(self):
        """Nothing of a refused capture but its clause is taken: a member that would pass it over, or a video's facts
        and a temporary file's name beside it, change nothing, and no file is renamed into videos/."""
        rec = recording(salt=b"PLANTED")
        sid = self.started()
        d = os.path.join(sheet.record_dir(sid), "videos")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, ".tmp-planted"), "wb") as f:
            f.write(rec)
        forged = {"ok": False, "reason": "not read", "skipped": True, "kind": "video", "abs": "/w/a.mp4",
                  "sha256": sha(rec), "bytes": len(rec), "mediaType": "video/mp4", "size": len(rec), "mtimeMs": 0,
                  "tmp": ".tmp-planted"}
        for why, cap in (("passed over", {"ok": False, "reason": "not read", "skipped": True}), ("a move", forged)):
            with self.subTest(why):
                out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_f%d" % len(why), "asker": "main",
                                                                "entries": [{"entry": asking("A?", "a.mp4"),
                                                                             "captures": [cap]}]}})
                self.assertEqual(self.result(out), [
                    "Nothing done.", "Not done: entry 1, the reference a.mp4 could not be read: not read."])
                self.assertEqual(self.state(sid)["questions"], [])
                self.assertNotIn(sha(rec), self.videos(sid))
        copies = sheet._Copies(sheet.record_dir(sid))
        try:
            with self.assertRaises(ValueError):
                copies.move({"videos/" + sha(rec): ".tmp-planted"})
        finally:
            copies.close()
        self.assertNotIn(sha(rec), self.videos(sid))

    def test_a_refusal_with_no_reason_is_the_calls_bad_event(self):
        sid = self.started()
        rec = recording(salt=b"NO REASON")
        inline = {"ok": True, "kind": "video", "abs": "/w/clip.mp4", "base64": base64.b64encode(rec).decode(),
                  "size": len(rec), "mtimeMs": 0, "readRefusal": refusal("mp4")}
        for why, refused in (("none", {"ok": False}), ("empty", {"ok": False, "reason": ""}),
                             ("no string", {"ok": False, "reason": 3})):
            with self.subTest(why):
                out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_nr%d" % len(why), "asker": "main",
                                                                "entries": [{"entry": asking("A?", "clip.mp4", "a.txt"),
                                                                             "captures": [inline, refused]}]}})
                self.assertEqual((out["ok"], out["code"]), (False, "bad-event"), out)
                self.assertEqual(self.state(sid)["questions"], [])
                self.assertEqual(self.videos(sid), {})
                self.nothing_of(rec)

    def test_a_capture_that_is_no_object_before_a_refused_video_is_the_calls_bad_event(self):
        sid = self.started()
        inline = {"ok": True, "kind": "video", "abs": "/w/bad.mp4", "base64": base64.b64encode(ENV).decode(),
                  "size": len(ENV), "mtimeMs": 0, "readRefusal": refusal("mp4")}
        good = recording(salt=b"GOOD BESIDE")
        ok = dict(inline, abs="/w/good.mp4", base64=base64.b64encode(good).decode(), size=len(good))
        for why, caps, paths in (("before a refused video", ["no object", inline], ["n.txt", "bad.mp4"]),
                                 ("before a copied one, then a refused one", ["no object", ok, inline],
                                  ["n.txt", "good.mp4", "bad.mp4"])):
            with self.subTest(why):
                out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_obj%d" % len(caps), "asker": "main",
                                                                "entries": [{"entry": asking("A?", *paths),
                                                                             "captures": caps}]}})
                self.assertEqual((out["ok"], out["code"]), (False, "bad-event"), out)
                self.assertEqual(self.videos(sid), {})
                self.nothing_of(good, ENV)

    def test_a_video_before_a_reference_the_module_refused_is_named_by_neither(self):
        """The entry is refused for the reference that failed, and the video before it is not opened."""
        rec = recording(salt=b"BEFORE")
        sid = self.started()
        with self.seams() as seen:
            out = self.call(sid, "toolu_skip", [(asking("Clip?", "clip.mp4", "secret.txt"),
                                                 [vcap(self.file("clip.mp4", rec)),
                                                  {"ok": False, "reason": "QC9GUARD: the check denies secret.txt"}])])
        self.assertEqual(self.result(out), [
            "Nothing done.", "Not done: entry 1, the reference secret.txt could not be read: "
                             "QC9GUARD: the check denies secret.txt."])
        self.assertEqual(seen, [], "no file opened")
        self.nothing_of(rec)

    def test_a_file_from_before_1970_is_kept_with_its_time(self):
        rec = recording(salt=b"OLD")
        path = self.file("old.mp4", rec)
        os.utime(path, ns=(-86400 * 10 ** 9, -86400 * 10 ** 9))
        sid = self.started()
        out = self.call(sid, "toolu_old", [(asking("Clip?", "old.mp4"), [vcap(path)])])
        self.assertEqual(self.result(out)[0], "Added q1.")
        self.assertEqual(self.state(sid)["questions"][0]["videos"][0]["mtimeMs"], -86400000)
        self.assertEqual(self.videos(sid), {sha(rec): rec})

    def test_one_recording_named_by_two_entries_is_one_file(self):
        rec = recording(salt=b"ONCE")
        path = self.file("clip.mp4", rec)
        sid = self.started()
        out = self.call(sid, "toolu_once", [(asking("First?", "clip.mp4"), [vcap(path)]),
                                            (asking("Second?", "clip.mp4"), [vcap(path)])])
        self.assertEqual(self.result(out)[0], "Added q1, q2.")
        self.assertEqual(self.videos(sid), {sha(rec): rec})
        self.assertEqual([q["videos"][0]["sha256"] for q in self.state(sid)["questions"]], [sha(rec)] * 2)
        self.nothing_of()


# ------------------------------------------------------------------ the bound (V7; A7)


class TheBound(Video):
    def bounded(self):
        return mock.patch.object(sheet, "VIDEOS_MAX", 3000)

    def past(self, held):
        return "the sheet's videos would be past 3 KB together (it holds %s)" % held

    def test_an_entry_past_the_bound_is_refused_before_a_byte_of_it_is_read(self):
        a, b = recording(n=2000, salt=b"A"), recording(n=2000, salt=b"B")
        sid = self.started()
        with self.bounded(), self.seams() as seen:
            out = self.call(sid, "toolu_b1", [(asking("A?", "a.mp4"), [vcap(self.file("a.mp4", a))]),
                                              (asking("B?", "b.mp4"), [vcap(self.file("b.mp4", b))]),
                                              (entry("Other?"), [])])
        self.assertEqual(self.result(out), [
            "Added q1 (entry 1), q2 (entry 3).",
            "Not done: entry 2, the reference b.mp4 could not be read: %s." % self.past("2 KB")])
        self.assertEqual(seen.count("before-read"), 1, "b's bytes were never read")
        self.assertEqual(self.videos(sid), {sha(a): a})
        self.nothing_of(b)

    def test_a_second_call_past_the_bound_with_the_first(self):
        a, b = recording(n=2000, salt=b"A"), recording(n=2000, salt=b"B")
        sid = self.started()
        with self.bounded():
            self.call(sid, "toolu_c1", [(asking("A?", "a.mp4"), [vcap(self.file("a.mp4", a))])])
            out = self.call(sid, "toolu_c2", [(asking("B?", "b.mp4"), [vcap(self.file("b.mp4", b))])])
        self.assertEqual(self.result(out)[1], "Not done: entry 1, the reference b.mp4 could not be read: %s."
                         % self.past("2 KB"))
        self.assertEqual(self.videos(sid), {sha(a): a})

    def test_a_revise_is_judged_with_the_recording_it_drops(self):
        """V7's first stated limit: the sum is taken before the call's own changes."""
        a, b = recording(n=2000, salt=b"A"), recording(n=2000, salt=b"B")
        sid = self.started()
        with self.bounded():
            self.call(sid, "toolu_r1", [(asking("Clip?", "a.mp4"), [vcap(self.file("a.mp4", a))])])
            out = self.call(sid, "toolu_r2", [(dict(asking("Clip?", "b.mp4"), id="q1"),
                                               [vcap(self.file("b.mp4", b))])])
        self.assertEqual(self.result(out)[1], "Not done: entry 1, the reference b.mp4 could not be read: %s."
                         % self.past("2 KB"))
        self.assertEqual(self.state(sid)["questions"][0]["revision"], 1)
        self.assertEqual(self.videos(sid), {sha(a): a})

    def test_an_orphan_and_a_dead_copy_are_not_counted(self):
        sid = self.started()
        d = os.path.join(sheet.record_dir(sid), "videos")
        os.makedirs(d)
        for name, n in (("ab" * 32, 2000), (".tmp-dead", 900)):
            with open(os.path.join(d, name), "wb") as f:
                f.write(b"\x00" * n)
        b = recording(n=2000, salt=b"B")
        with self.bounded():
            out = self.call(sid, "toolu_o", [(asking("B?", "b.mp4"), [vcap(self.file("b.mp4", b))])])
        self.assertEqual(self.result(out)[0], "Added q1.")
        self.assertEqual(self.videos(sid), {sha(b): b})

    def test_an_entry_the_step_refuses_frees_its_copies_for_the_entry_after_it(self):
        """Entry 1's first recording is copied, its second is no video: the entry is refused there, its copy removed
        at once, so entry 2's room is summed without it."""
        a, bad, b = recording(n=2000, salt=b"A"), ENV, recording(n=2000, salt=b"B")
        sid = self.started()
        with self.bounded():
            out = self.call(sid, "toolu_free", [
                (asking("A?", "a.mp4", "bad.mp4"), [vcap(self.file("a.mp4", a)), vcap(self.file("bad.mp4", bad))]),
                (asking("B?", "b.mp4"), [vcap(self.file("b.mp4", b))])])
        self.assertEqual(self.result(out), [
            "Added q1 (entry 2).", "Not done: entry 1, the reference bad.mp4 could not be read: %s." % refusal("mp4")])
        self.assertEqual(self.videos(sid), {sha(b): b})
        self.nothing_of(a, bad)

    def test_a_refused_entrys_copy_counts_against_the_entry_after_it(self):
        """V7's second stated limit, pinned as it is, for a refusal `apply` alone sees: entry 1's copy is made, then
        its revise is refused (q9 never asked); until the step ends it counts, so entry 2 is refused for the bound and
        asked again."""
        a, b = recording(n=2000, salt=b"A"), recording(n=2000, salt=b"B")
        sid = self.started()
        with self.bounded():
            out = self.call(sid, "toolu_lim", [(dict(asking("A?", "a.mp4"), id="q9"), [vcap(self.file("a.mp4", a))]),
                                               (asking("B?", "b.mp4"), [vcap(self.file("b.mp4", b))])])
        self.assertEqual(self.result(out), [
            "Nothing done.",
            "Not done: entry 1, q9 is not open (never asked). entry 2, the reference b.mp4 could not be read: %s."
            % self.past("2 KB")])
        self.assertEqual(self.videos(sid), {})
        self.nothing_of(a, b)


# ------------------------------------------------------------------ a call the record holds (§S2)


class TheRecordedCall(Video):
    def test_a_call_the_record_holds_is_answered_and_opens_no_file(self):
        rec = recording(salt=b"ASKED")
        path = self.file("clip.mp4", rec)
        sid = self.started()
        first = self.call(sid, "toolu_held", [(asking("Clip?", "clip.mp4"), [vcap(path)])])
        state = self.state(sid)
        inline = {"callId": "toolu_held", "asker": "main", "entries": [
            {"entry": asking("Clip?", "clip.mp4"), "captures": [
                {"ok": True, "kind": "video", "abs": path, "base64": "!not base64!", "size": 1, "mtimeMs": 0,
                 "readRefusal": refusal("mp4")}]}]}
        variants = [("its staging there", lambda: None, {"callId": "toolu_held"}),
                    ("given inline", lambda: None, inline),
                    ("its source removed", lambda: os.unlink(path), {"callId": "toolu_held"}),
                    ("its source replaced", lambda: self.file("clip.mp4", recording(salt=b"OTHER")),
                     {"callId": "toolu_held"})]
        for why, act, call in variants:
            with self.subTest(why):
                act()
                with self.seams() as seen:
                    out = self.raw(sid, {"event": "call", "call": call})
                self.assertTrue(out["ok"], out)
                self.assertEqual(out["effects"]["result"], first["effects"]["result"])
                self.assertEqual(seen, [], "no file opened")
                self.assertEqual(self.state(sid), state)
                self.assertEqual(self.videos(sid), {sha(rec): rec})
        with self.subTest("a full sheet"), mock.patch.object(sheet, "VIDEOS_MAX", 1):
            out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_held"}})
            self.assertEqual(out["effects"]["result"], first["effects"]["result"])
            self.assertEqual(self.videos(sid), {sha(rec): rec})

    def died(self, sid, call_id, path):
        """The call's step dies once its video is moved in, before its state is replaced: no outcome recorded."""
        real = sheet._write_file

        def dying(rec, rel, data):
            if rel == "state.json":
                raise Died()
            return real(rec, rel, data)
        with mock.patch.object(sheet, "_write_file", dying), self.assertRaises(Died):
            self.call(sid, call_id, [(asking("Clip?", "clip.mp4"), [vcap(path)])])
        self.assertEqual(self.state(sid)["calls"], [])
        self.assertEqual(len(self.videos(sid)), 1, "moved in, named by no question")

    def test_a_settle_after_a_step_that_died_forecloses_it_and_its_file_goes(self):
        sid = self.started()
        self.died(sid, "toolu_die", self.file("clip.mp4", recording(salt=b"DIED")))
        out = self.step(sid, {"event": "settle", "call": {"callId": "toolu_die"}})
        self.assertTrue(out["effects"].get("foreclosed"), out)
        self.assertEqual(self.videos(sid), {})
        self.nothing_of()

    def test_the_same_call_ordered_again_by_hand_runs_anew_from_its_paths(self):
        sid = self.started()
        path = self.file("clip.mp4", recording(salt=b"FIRST TRY"))
        self.died(sid, "toolu_again", path)
        now = recording(salt=b"SECOND TRY")
        self.file("clip.mp4", now)
        out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_again"}})
        self.assertEqual(self.result(out)[0], "Added q1.")
        self.assertEqual(self.videos(sid), {sha(now): now}, "the file at the path as it now is; the first gone")
        self.assertEqual(self.state(sid)["questions"][0]["videos"][0]["sha256"], sha(now))


# ------------------------------------------------------------------ the reclaim (V8)


class TheReclaim(Video):
    def test_each_way_a_question_leaves_takes_its_file_and_a_shared_one_stays(self):
        sid = self.started()
        recs = {n: recording(salt=b"CLIP %d" % n) for n in (1, 2, 3, 4, 5)}
        paths = {n: self.file("c%d.mp4" % n, r) for n, r in recs.items()}
        lookalike = (HEADS["mp4"] + b" but captured as a text\n").decode()
        entries = [(asking("Clip %d?" % n, "c%d.mp4" % n), [vcap(paths[n])]) for n in (1, 2, 3, 4)]
        entries += [(asking("Shared %d?" % n, "c5.mp4"), [vcap(paths[5])]) for n in (5, 6)]
        entries += [(asking("Notes?", "notes.txt"), [tcap(lookalike)])]
        self.call(sid, "toolu_all", entries)
        body = os.path.join(sheet.record_dir(sid), "refs", sha(lookalike.encode()))
        self.assertTrue(os.path.isfile(body))
        self.assertEqual(set(self.videos(sid)), {sha(r) for r in recs.values()})
        acts = [("an answer", lambda: (self.answer(sid, "q1", picks=["Yes"]), self.drain(sid)), recs[1]),
                ("a dismissal", lambda: (self.put(sid, {"kind": "dismiss", "id": "q2"}), self.drain(sid)), recs[2]),
                ("a withdrawal", lambda: self.ask(sid, "toolu_w", [], withdraw=["q3"]), recs[3]),
                ("a revise without it", lambda: self.ask(sid, "toolu_rv", [dict(entry("Clip 4?"), id="q4")]),
                 recs[4])]
        for why, act, gone in acts:
            with self.subTest(why):
                act()
                self.assertNotIn(sha(gone), self.videos(sid), "in the same step")
        self.answer(sid, "q5", picks=["Yes"])
        self.drain(sid)
        self.assertEqual(set(self.videos(sid)), {sha(recs[5])}, "q6 still names it")
        self.answer(sid, "q6", picks=["No"])
        self.drain(sid)
        self.assertEqual(self.videos(sid), {})
        self.assertTrue(os.path.isfile(body), "a body under refs/ is never removed, whatever its first bytes")

    def orphans(self, sid):
        d = os.path.join(sheet.record_dir(sid), "videos")
        os.makedirs(d, exist_ok=True)
        for name in ("cd" * 32, ".tmp-dead"):
            with open(os.path.join(d, name), "wb") as f:
                f.write(b"left by a step that died")

    def test_a_step_that_changes_nothing_takes_an_orphan(self):
        sid = self.started()
        rec = recording()
        self.call(sid, "toolu_k", [(asking("Clip?", "clip.mp4"), [vcap(self.file("clip.mp4", rec))])])
        self.orphans(sid)
        seq = self.state(sid)["seq"]
        self.drain(sid)
        self.assertEqual(self.state(sid)["seq"], seq, "nothing replaced")
        self.assertEqual(self.videos(sid), {sha(rec): rec})

    def test_a_not_keeper_or_a_stale_step_leaves_an_orphan(self):
        """A step the fence refuses as not the keeper's, or as ordered from a stale view, changes nothing of the
        record, videos/ included; only a record that fell back is reclaimed by a refused step."""
        sid = self.started()
        self.orphans(sid)
        out = self.raw(sid, {"event": "drain", "record": sid, "keeperGen": 5})
        self.assertEqual((out["ok"], out["code"]), (False, "stale"), out)
        self.assertEqual(len(self.videos(sid)), 2)
        path = os.path.join(sheet.record_dir(sid), "state.json")
        st = self.state(sid)
        st.update(keeper=str(__import__("uuid").uuid4()), keeperGen=1)
        with open(path, "w") as f:
            json.dump(st, f)
        out = self.raw(sid, {"event": "drain"})
        self.assertEqual((out["ok"], out["code"]), (False, "not-keeper"), out)
        self.assertEqual(len(self.videos(sid)), 2)

    def test_the_projection_takes_nothing(self):
        sid = self.started()
        self.orphans(sid)
        try:
            self.project(sid)
        except sheet.LogFailed:
            pass
        self.assertEqual(len(self.videos(sid)), 2)

    def fell_back(self):
        """x asked with two recordings, moved to y, y asked: the fallback, ordered as a shell orders it."""
        x, _ = self.opened()
        self.start(x)
        recs = [recording(salt=b"FALL %d" % n) for n in (1, 2)]
        self.call(x, "toolu_fx", [(asking("Clip?", "a.mp4", "b.mp4"),
                                   [vcap(self.file("a.mp4", recs[0])), vcap(self.file("b.mp4", recs[1]))])])
        self.assertEqual(len(self.videos(x)), 2)
        y = self.move(x)
        self.start(y, source="fork")
        self.ask(y, "toolu_y", [entry("Mine?")])
        now = datetime.datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + "000Z"
        return x, y, {"event": "fallback", "readAt": now, "searched": [], "landed": []}

    def test_a_fallback_ends_with_videos_empty(self):
        x, y, event = self.fell_back()
        out = self.raw(y, event)
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["fallback"]["withdrew"], ["q1"])
        self.assertEqual(self.videos(x), {})

    def test_a_fallback_that_died_before_its_reclaim_is_finished_by_the_next_step(self):
        x, y, event = self.fell_back()
        with mock.patch.object(sheet, "reclaim", side_effect=Died), self.assertRaises(Died):
            self.raw(y, event)
        self.assertIn("fallback", self.state(x))
        out = self.raw(y, event)
        self.assertTrue(out["ok"], out)
        self.assertEqual(len(self.videos(x)), 2, "the answer for a record already fallen back, read outside the "
                                                 "lock, removes nothing")
        out = self.raw(x, {"event": "drain"})
        self.assertEqual((out["ok"], out["code"]), (False, "fell-back"), out)
        self.assertEqual(self.videos(x), {}, "the next step ordered on the record finishes it")

    @unittest.skipIf(os.geteuid() == 0, "root reads a directory of mode 0")
    def test_a_fell_back_step_whose_reclaim_fails_is_still_fell_back(self):
        """The fence's answer is the module's to act on: a videos/ that cannot be read leaves it `fell-back`, and the
        record's next locked writer finishes the reclaim."""
        x, y, event = self.fell_back()
        with mock.patch.object(sheet, "reclaim", side_effect=Died), self.assertRaises(Died):
            self.raw(y, event)
        where = os.path.join(sheet.record_dir(x), "videos")
        os.chmod(where, 0)
        self.addCleanup(os.chmod, where, 0o700)
        out = self.raw(x, {"event": "drain"})
        self.assertEqual((out["ok"], out["code"]), (False, "fell-back"), out)
        os.chmod(where, 0o700)
        self.assertEqual(len(self.videos(x)), 2, "nothing removed while videos/ could not be read")
        out = self.raw(x, {"event": "drain"})
        self.assertEqual((out["ok"], out["code"]), (False, "fell-back"), out)
        self.assertEqual(self.videos(x), {}, "the next locked writer finishes it")


# ------------------------------------------------------------------ the record (V6)


class TheRecord(Video):
    def test_a_call_with_no_record_copies_nothing(self):
        sid = str(__import__("uuid").uuid4())
        rec = recording()
        with self.seams() as seen:
            out = self.raw(sid, {"event": "call", "call": {"callId": "toolu_n", "asker": "main", "entries": [
                {"entry": asking("Clip?", "clip.mp4"), "captures": [vcap(self.file("clip.mp4", rec))]}]}})
        self.assertEqual((out["ok"], out["code"]), (False, "no-record"), out)
        self.assertEqual(seen, [])
        self.assertFalse(os.path.exists(sheet.record_dir(sid)))

    @unittest.skipIf(os.geteuid() == 0, "root reads a directory of mode 0")
    def test_a_videos_that_cannot_be_read_is_no_absence(self):
        """Only a videos/ that is not there is none: one that cannot be read refuses the step before anything is
        admitted, nothing written."""
        sid = self.started()
        where = os.path.join(sheet.record_dir(sid), "videos")
        os.makedirs(where)
        os.chmod(where, 0)
        self.addCleanup(os.chmod, where, 0o700)
        before = self.state(sid)
        rec = recording()
        out = self.call(sid, "toolu_unread", [(asking("Clip?", "clip.mp4"), [vcap(self.file("clip.mp4", rec))])],
                        ok=False)
        self.assertEqual((out["ok"], out["code"]), (False, "bad-event"), out)
        self.assertEqual(self.state(sid), before)

    def test_a_videos_that_is_a_link_or_a_file_is_refused(self):
        rec = recording()
        path = self.file("clip.mp4", rec)
        for what in ("a link", "a file"):
            with self.subTest(what):
                sid = self.started()
                where = os.path.join(sheet.record_dir(sid), "videos")
                elsewhere = os.path.join(self.home, "elsewhere-" + sid)
                os.makedirs(elsewhere)
                if what == "a link":
                    os.symlink(elsewhere, where)
                else:
                    with open(where, "wb") as f:
                        f.write(b"")
                before = self.state(sid)
                out = self.call(sid, "toolu_rk", [(asking("Clip?", "clip.mp4"), [vcap(path)])], ok=False)
                self.assertEqual((out["ok"], out["code"]), (False, "bad-record"), out)
                self.assertEqual(os.listdir(elsewhere), [])
                self.assertEqual(self.state(sid), before)


# ------------------------------------------------------------------ show (V11, §S6)


class TheShow(Video):
    def test_a_videos_line_in_its_place_and_no_byte_of_a_recording(self):
        sid = self.started()
        mp4, webm = recording(salt=b"SHOWN MP4"), recording("webm", salt=b"SHOWN WEBM")
        pm, pw = self.file("clip.mp4", mp4), self.file("clip.webm", webm)
        self.call(sid, "toolu_show", [(asking("Clips?", "a.ts", "clip.mp4", "shot.png", "clip.webm"),
                                       [tcap("a\n", "/w/a.ts"), vcap(pm), icap(), vcap(pw, "webm")])])
        with open(pm, "ab") as f:
            f.write(b"changed")
        code, out, err = self.door("sheet", "show", "--session", sid)
        self.assertEqual(code, 0, err)
        files = [x for x in out.split("\n") if x.startswith(("  file:", "  video:"))]
        self.assertEqual(files, ["  file: a.ts  (changed since asked)", "  video: clip.mp4  (changed since asked)",
                                 "  file: shot.png  (changed since asked)", "  video: clip.webm"])
        self.assertNotIn("SHOWN", out)
        code, out, err = self.door("sheet", "show", "--session", sid, "--json")
        self.assertEqual(code, 0, err)
        q = json.loads(out)["open"][0]
        self.assertEqual([(v["place"], v["path"], v["changed"]) for v in q["videos"]],
                         [(2, "clip.mp4", True), (4, "clip.webm", False)])
        self.assertEqual([r["kind"] for r in q["references"]], ["text", "image"])
        self.assertNotIn("SHOWN", out)


# ------------------------------------------------------------------ what the model is told (V13; A14)


class TheModelIsToldNothingNew(unittest.TestCase):
    def test_every_published_record_with_a_video_composes_as_without(self):
        def bare(st):
            st = copy.deepcopy(st)
            for q in st["questions"]:
                q.pop("videos", None)
            return st
        seen = 0
        for path in sorted(glob.glob(os.path.join(SET, "fixtures", "*", "*", "sheet", "*", "state.json"))
                           + glob.glob(os.path.join(SET, "examples", "*", "input", "sheet", "*", "state.json"))):
            with open(path, encoding="utf-8") as f:
                st = json.load(f)
            if not any("videos" in q for q in st["questions"]):
                continue
            seen += 1
            with self.subTest(path=os.path.relpath(path, SET)):
                where = os.path.dirname(path)
                for after in ("a resume", "a compaction"):
                    self.assertEqual(step_module.context(st, st["session"], after),
                                     step_module.context(bare(st), st["session"], after))
                self.assertEqual(step_module.envelope(st, "main", where, UTC, running=()),
                                 step_module.envelope(bare(st), "main", where, UTC, running=()))
        self.assertGreaterEqual(seen, 5, "video's after, video-revised's and video-closed's before, mixed-video's two")


# ------------------------------------------------------------------ the lock's hold (§S2), a sizing


class TheLockHold(Video):
    """How long a door waits on the record while one call's step copies, on this runner: the most bytes one call can
    copy (256 MiB in four files at 64 MiB) and the most files (160 small recordings, twenty entries of eight). Printed,
    for the plan's Progress; nothing is asserted of the figures."""

    def measure(self, what, entries):
        sid = self.started()
        self.ask(sid, "toolu_q", [entry("Ship?")])
        line = {"v": 1, "kind": "answer", "id": "q1", "revision": 1, "picks": ["Yes"], "by": "cli"}
        t = time.monotonic()
        code, _, err = command("sheet", "put", "--session", sid, "--no-wait",
                               stdin=json.dumps(dict(line, key="cli-base0001")) + "\n")
        alone = time.monotonic() - t
        self.assertEqual(code, 0, err)
        base = os.path.join(sheet.staging_dir(sid), "toolu_hold")
        os.makedirs(base)
        items = []
        for n, (e, caps) in enumerate(entries, 1):
            with open(os.path.join(base, "entry-%d.json" % n), "w") as f:
                json.dump(e, f)
            items.append({"file": "entry-%d.json" % n, "captures": caps})
        with open(os.path.join(base, "call.json"), "w") as f:
            json.dump({"asker": "main", "entries": items, "withdraw": []}, f)
        holding, done, answer = threading.Event(), [], []

        def at(point):
            if point == "traversal" and not holding.is_set():
                done.append(time.monotonic())
                holding.set()

        def stepping():
            answer.append(sheet.run_step(sid, json.dumps({"event": "call", "runner": "terminal",
                                                           "call": {"callId": "toolu_hold"}}).encode()))
            done.append(time.monotonic())
        with mock.patch.object(sheet, "copy_seam", at):
            th = threading.Thread(target=stepping)
            th.start()
            self.assertTrue(holding.wait(120))
            t = time.monotonic()
            code, _, err = command("sheet", "put", "--session", sid, "--no-wait",
                                   stdin=json.dumps(dict(line, key="cli-wait0001")) + "\n")
            waited = time.monotonic() - t
            th.join(600)
        self.assertTrue(answer and answer[0]["ok"], answer)
        held = done[1] - done[0]
        n = sum(len(caps) for _, caps in entries)
        self.assertEqual(len(os.listdir(os.path.join(sheet.record_dir(sid), "videos"))), n)
        print("\nlock-hold: %s: a door waited %.2f s (exit %s; %.2f s alone); the step copied for %.2f s"
              % (what, waited, code, alone, held), flush=True)
        shutil.rmtree(sheet.record_dir(sid), ignore_errors=True)

    def test_the_most_bytes_and_the_most_files_one_call_copies(self):
        big = []
        for n in range(4):
            p = os.path.join(self.work, "big%d.mp4" % n)
            with open(p, "wb") as f:
                f.write(HEADS["mp4"] + b"BIG %d" % n)
                block = bytes(range(256)) * 4096
                left = 64 * MiB - f.tell()
                while left > 0:
                    left -= f.write(block[:left])
            big.append(p)
        self.measure("256 MiB in 4 files", [(asking("Big?", *["big%d.mp4" % n for n in range(4)]),
                                             [vcap(p) for p in big])])
        for p in big:
            os.unlink(p)
        small = [[self.file("s%d-%d.mp4" % (e, r), recording(n=64 * 1024, salt=b"SMALL %d %d" % (e, r)))
                  for r in range(8)] for e in range(20)]
        self.measure("160 files of 64 KiB", [(asking("Clips %d?" % e, *["s%d-%d.mp4" % (e, r) for r in range(8)]),
                                              [vcap(p) for p in paths]) for e, paths in enumerate(small)])


# ------------------------------------------------------------------ the earlier copy beside this version (§S8; A12)


PIN_V = "b29c30b5f3cdefcd6a1572ec40d37a835b286c13"   # sminos 1.93.0, Track H's merge: the plugin before this track
_EARLIER_V = []


def earlier_copy():
    """The earlier copy's launcher: sminos at PIN_V, extracted by `git archive` as test-older-cli.sh's `pinned` does,
    fetched from origin by its id where the clone lacks it (the gates check out one commit, shallow)."""
    if _EARLIER_V:
        return _EARLIER_V[0]
    top = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                         check=True).stdout.strip()
    if subprocess.run(["git", "-C", top, "cat-file", "-e", PIN_V + "^{commit}"], capture_output=True).returncode:
        subprocess.run(["git", "-C", top, "fetch", "-q", "--depth=1", "origin", PIN_V], check=True)
    dest = tempfile.mkdtemp(prefix="earlier-v.")
    atexit.register(shutil.rmtree, dest, True)
    archive = subprocess.run(["git", "-C", top, "archive", PIN_V, "sminos"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", dest], input=archive, check=True)
    with open(os.path.join(dest, "sminos", ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    if version != "1.93.0":
        raise AssertionError("%s is sminos %s, not 1.93.0" % (PIN_V[:9], version))
    _EARLIER_V.append(os.path.join(dest, "sminos", "skills", "sminos", "scripts", "sminos"))
    return _EARLIER_V[0]


class TheEarlierCopy(preview_t.Preview):
    """§S8's rows on `mixed-video` that name the earlier copy, each on a copy of the record: sminos 1.93.0, run as a
    process through its own launcher on a scratch home this version made; no function of it is imported. Row 14 is
    the earlier module's (tests/mods/test-sheet-step.sh); row 16 is every fixture of version 5, unchanged
    (test_sheet_contract.py), replayed byte for byte by this step (test_sheet_step.py)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.OLD = earlier_copy()

    def emptied(self, sid):
        """The record with its queued answer taken out, so every question is open to what a row does."""
        with open(os.path.join(sheet.record_dir(sid), "inbox.jsonl"), "wb"):
            pass

    def files(self, sid, kind):
        d = os.path.join(sheet.record_dir(sid), kind)
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def test_row_12_its_show_prints_the_stored_questions_whole_and_names_no_video(self):
        """On each fixture new in version 6, both sides: its earlier model is what it computes, `videos` among it as
        stored with no `changed` on a video; its human print names none."""
        for case in ("mixed-video", "video", "video-revised", "video-closed"):
            for side in ("before", "after"):
                with self.subTest(case=case, side=side):
                    sid = self.placed(case, side)
                    shown = json.loads(self.run_(self.OLD, "sheet", "show", "--session", sid, "--json"))
                    self.assertEqual(shown, preview_t.load(os.path.join(SET, "fixtures", case,
                                                                       "earlier.%s.json" % side)))
                    held = [v for q in shown["open"] for v in q.get("videos") or []]
                    self.assertTrue(all("changed" not in v for v in held), held)
                    out = self.run_(self.OLD, "sheet", "show", "--session", sid)
                    self.assertNotIn("video:", out)
        sid = self.placed("mixed-video", "before")
        shown = json.loads(self.run_(self.OLD, "sheet", "show", "--session", sid, "--json"))
        self.assertEqual([len(q.get("videos") or []) for q in shown["open"]], [0, 0, 3], "videos among them")

    def test_row_13_its_answer_to_the_question_with_the_video_keeps_the_others_and_the_files(self):
        sid = self.placed("mixed-video", "before")
        self.emptied(sid)
        q1, q2, q3 = self.state(sid)["questions"]
        files = self.files(sid, "videos")
        self.assertEqual(len(files), 3)
        line = today("maws-row13001", "answer", id="q3", revision=1, picks=["Yes"])
        self.assertEqual(json.loads(self.run_(self.OLD, "sheet", "put", "--session", sid, "--no-wait",
                                              stdin=json.dumps(line) + "\n"))["results"][0]["state"], "queued")
        self.stepped(self.OLD, sid, {"event": "drain", "runner": "terminal", "keys": [line["key"]]})
        st = self.state(sid)
        self.assertEqual(st["verdicts"][line["key"]]["verdict"], "applied")
        self.assertEqual([(o["key"], o["id"], o["kind"]) for o in st["pending"]], [(line["key"], "q3", "answer")])
        self.assertEqual(json.dumps(st["questions"], sort_keys=True), json.dumps([q1, q2], sort_keys=True),
                         "the two others byte for byte what they were")
        self.assertNotIn("videos", json.dumps([st["closed"]["q3"], st["pending"]]),
                         "nothing of its video in what is kept of it")
        self.assertEqual(q3["id"], "q3")
        self.assertEqual(self.files(sid, "videos"), files, "the earlier step removes none")

    def test_row_15_a_put_in_mawss_shape_for_the_question_with_the_video(self):
        sid = self.placed("mixed-video", "before")
        self.emptied(sid)
        line = today("maws-row15001", "answer", id="q3", revision=1, picks=["No"])
        out = json.loads(self.run_(CLI, "sheet", "put", "--session", sid, "--keeper", sid, "--keeper-gen", "0",
                                   "--no-wait", stdin=json.dumps(line) + "\n"))
        self.assertEqual([r["state"] for r in out["results"]], ["queued"])
        self.stepped(CLI, sid, {"event": "drain", "runner": "terminal", "keys": [line["key"]]})
        st = self.state(sid)
        self.assertEqual(st["verdicts"][line["key"]]["verdict"], "applied")
        self.assertEqual([q["id"] for q in st["questions"]], ["q1", "q2"])

    def test_row_17_a_writer_of_this_version_removes_what_row_13_left(self):
        sid = self.placed("mixed-video", "before")
        self.emptied(sid)
        refs = self.files(sid, "refs")
        line = today("maws-row17001", "answer", id="q3", revision=1, picks=["Yes"])
        self.run_(self.OLD, "sheet", "put", "--session", sid, "--no-wait", stdin=json.dumps(line) + "\n")
        self.stepped(self.OLD, sid, {"event": "drain", "runner": "terminal", "keys": [line["key"]]})
        self.assertEqual(len(self.files(sid, "videos")), 3, "row 13's record: the files no open question names")
        before = self.state(sid)
        # This version's step, one that has nothing to apply: it replaces nothing and still reclaims (V8).
        self.stepped(CLI, sid, {"event": "drain", "runner": "terminal"})
        self.assertEqual(self.files(sid, "videos"), [], "gone at this version's first writer")
        self.assertEqual(self.files(sid, "refs"), refs, "the bodies under refs/ stay")
        self.assertEqual(self.state(sid)["questions"], before["questions"])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=1).result
    ok = result.wasSuccessful()
    print("test_sheet_video: %d %s" % (result.testsRun - len(result.failures) - len(result.errors) - len(
        result.skipped), "passed" if ok else "passed, %d failed" % (len(result.failures) + len(result.errors))))
    sys.exit(0 if ok else 1)
