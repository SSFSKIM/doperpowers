#!/usr/bin/env python3
"""The Task Board's files (child B7 of docs/doperpowers/specs/2026-11-27-task-board-design.md; its execution
document docs/doperpowers/plans/2026-12-02-task-board-b7-files-html.md, M1's Proves, §29).

- The kinds, by signature and never by name; the bounds, read no further than the bound and one byte.
- An agent's `--attach` on assign, revise and comment: the copies, their modes, one copy for equal bytes, the
  refusals with nothing changed; revise's replace by name and `--detach`.
- `stage` and `file`; the human's lines with files: applied with their records and `form` 3, once by the key;
  `file-missing`; a comment with a file and no words; the lines the door refuses; the command line's
  `--attach` from a terminal.
- The readers: `set` (7 then, the set's version now) and `files` everywhere; `show`'s paths.
- The sweep: what a kept task names stays, the rest goes a day later, against what is written, with no store,
  never across a staging, beneath directory descriptors.

Hermetic: test_tasks.Board (HOME and SMINOS_HOME temporary, fresh for each test).
Run: python3 -B sminos/tests/test_task_files.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import fcntl
import hashlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid as uuidlib
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_tasks import CLI, Board, sminos, tasks  # noqa: E402

files = sminos.sibling_module("sminos_task_files")
DAY = 86400

SIG = {     # each kind's signature, and a few bytes more (§29's table); never a picture of anything
    "image/png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR",
    "image/jpeg": b"\xff\xd8\xff\xe0\x00\x10JFIF\x00",
    "image/gif": b"GIF89a\x01\x00\x01\x00",
    "image/webp": b"RIFF\x24\x00\x00\x00WEBPVP8 ",
    "video/quicktime": b"\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00",
    "video/mp4": b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00",
    "video/webm": b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm",
}
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
       "video/quicktime": "mov", "video/mp4": "mp4", "video/webm": "webm"}


def blob(kind="image/png", more=b""):
    return SIG[kind] + more


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Counting(io.BytesIO):
    """A source that counts the bytes it was asked to give."""

    def __init__(self, data):
        super().__init__(data)
        self.given = 0

    def read(self, n=-1):
        got = super().read(n)
        self.given += len(got)
        return got


class Files(Board):
    def setUp(self):
        super().setUp()
        self.src = os.path.join(self.home, "src")
        os.makedirs(self.src)

    def put(self, name, data):
        path = os.path.join(self.src, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def fdir(self):
        return os.path.join(tasks.tasks_dir(), "files")

    def held(self):
        d = self.fdir()
        return sorted(os.listdir(d)) if os.path.isdir(d) else []

    def stored(self, data, kind="image/png"):
        return os.path.join(self.fdir(), "%s.%s" % (sha(data), EXT[kind]))

    def stage(self, data):
        out = json.loads(self.ok("stage", "-", stdin=data))
        return out["file"]["id"]

    def t(self, *argv, session=None, stdin=None, env=None):
        """Board.t, with standard input given as text or as bytes."""
        data = stdin if isinstance(stdin, bytes) else (stdin or "").encode()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}), mock.patch.object(sys, "stdin", BytesStdin(data)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            if session:
                os.environ["CLAUDE_CODE_SESSION_ID"] = session
            sminos.forget_caches()
            try:
                sminos.main(["task"] + list(argv))
                code = 0
            except SystemExit as e:
                code = e.code or 0
            finally:
                sminos.forget_caches()
        return code, out.getvalue(), err.getvalue()

    def human(self, *lines):
        out = self.ok("act", stdin="".join(json.dumps(x) + "\n" for x in lines))
        return [json.loads(x) for x in out.splitlines()]

    def age(self, path, days):
        t = time.time() - days * DAY
        os.utime(path, (t, t))

    def line(self, act, task="t1", text="", files=None, key=None, **more):
        x = {"v": 1, "key": key or str(uuidlib.uuid4()), "act": act, "task": task}
        if act in ("done", "decline"):
            x["revision"] = more.pop("revision", 1)
        x.update(text=text, wake=None)
        if files is not None:
            x["files"] = files
        x.update(more)
        return x


class BytesStdin:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def isatty(self):
        return False


# ------------------------------------------------------------ the kinds and the bounds


class Kinds(unittest.TestCase):
    def test_each_kind_by_its_signature(self):
        for kind, data in SIG.items():
            with self.subTest(kind=kind):
                self.assertEqual(files.kind_of(data), kind)
                self.assertEqual(files.EXTENSION[kind], EXT[kind])

    def test_what_is_none_of_them(self):
        for why, data in (("an HEIC", b"\x00\x00\x00\x18ftypheic\x00\x00\x00\x00"),
                          ("an AVIF", b"\x00\x00\x00\x18ftypavif\x00\x00\x00\x00"),
                          ("an SVG", b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"),
                          ("a PDF", b"%PDF-1.7\n"), ("nothing", b""), ("text", b"hello"),
                          ("a Matroska", b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x88matroska"),
                          ("a RIFF that is no WebP", b"RIFF\x24\x00\x00\x00WAVEfmt "),
                          ("a GIF of no version", b"GIF90a\x01\x00")):
            with self.subTest(why=why):
                self.assertIsNone(files.kind_of(data))

    def test_a_file_of_its_bound_is_taken_and_one_byte_more_refused_reading_no_further(self):
        for kind, bound in (("image/png", files.IMAGE_MAX), ("video/webm", files.VIDEO_MAX)):
            with self.subTest(kind=kind):
                exact = Counting(blob(kind).ljust(bound, b"\x00"))
                self.assertEqual(files.read_source(exact, "x"), (kind, exact.getvalue()))
                over = Counting(blob(kind).ljust(bound + 100, b"\x00"))
                with self.assertRaises(files.Refused) as got:
                    files.read_source(over, "x")
                self.assertEqual(got.exception.code, 2)
                self.assertIn("larger than", got.exception.message)
                self.assertLessEqual(over.given, bound + 1)

    def test_a_name_held_to_its_rule(self):
        for name in ("console.png", "a b.png", "é.png", "x" * 100, "-", ".hidden"):
            with self.subTest(name=name):
                self.assertEqual(files.checked_name(name), name)
        for name in ("", "x" * 101, ".", "..", "a/b", "a\\b", "a\x01b", "a\x7fb", "a\x85b", "a\ud800b"):
            with self.subTest(name=name):
                with self.assertRaises(files.Refused) as got:
                    files.checked_name(name)
                self.assertEqual(got.exception.code, 2)


# ------------------------------------------------------------ an agent's --attach


class Attach(Files):
    def test_an_assign_with_two_files_keeps_their_records_and_copies(self):
        sid = sid_()
        png, mp4 = blob("image/png", b"one"), blob("video/mp4", b"two")
        self.put("console.png", png)
        self.put("run.mp4", mp4)
        out = self.ok("assign", "--class", "needed", "--title", "Rotate the key", "--attach",
                      os.path.join(self.src, "console.png"), "--attach", os.path.join(self.src, "run.mp4"),
                      session=sid)
        self.assertEqual(out, 't1 needed "Rotate the key"\n')
        t = self.state()["tasks"]["t1"]
        self.assertEqual(t["files"], [
            {"id": sha(png), "name": "console.png", "kind": "image/png", "bytes": len(png)},
            {"id": sha(mp4), "name": "run.mp4", "kind": "video/mp4", "bytes": len(mp4)}])
        self.assertEqual(self.held(), sorted([sha(png) + ".png", sha(mp4) + ".mp4"]))
        for data, kind in ((png, "image/png"), (mp4, "video/mp4")):
            p = self.stored(data, kind)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), data)
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.fdir()).st_mode), 0o700)

    def test_no_file_writes_no_member(self):
        self.assign(sid_())
        self.assertNotIn("files", self.state()["tasks"]["t1"])

    def test_each_kind_is_taken_under_a_name_that_says_otherwise(self):
        sid = sid_()
        for i, kind in enumerate(SIG):
            with self.subTest(kind=kind):
                p = self.put("notes-%d.txt" % i, blob(kind, b"%d" % i))
                self.ok("assign", "--class", "optional", "--title", "x", "--attach", p, session=sid)
                [rec] = self.state()["tasks"]["t%d" % (i + 1)]["files"]
                self.assertEqual((rec["kind"], rec["name"]), (kind, "notes-%d.txt" % i))
                self.assertTrue(os.path.exists(self.stored(blob(kind, b"%d" % i), kind)))

    def test_the_same_bytes_twice_are_one_file_and_each_task_keeps_its_name(self):
        sid = sid_()
        data = blob()
        a, b = self.put("a/console.png", data), self.put("b/after.png", data)
        self.ok("assign", "--class", "optional", "--title", "x", "--attach", a, session=sid)
        self.ok("assign", "--class", "optional", "--title", "y", "--attach", b, session=sid)
        s = self.state()["tasks"]
        self.assertEqual([s["t1"]["files"][0]["name"], s["t2"]["files"][0]["name"]], ["console.png", "after.png"])
        self.assertEqual(self.held(), [sha(data) + ".png"])

    def test_a_bad_file_makes_no_task_and_prints_no_id(self):
        sid = sid_()
        good = self.put("console.png", blob())
        self.assign(sid)
        before = self.raw()
        cases = [("no image", [self.put("notes.txt", b"just text")], 2, "is no image or video the board takes"),
                 ("an empty file", [self.put("empty.png", b"")], 2, "no image or video"),
                 ("an SVG", [self.put("d.svg", b"<svg></svg>")], 2, "no image or video"),
                 ("unreadable", [os.path.join(self.src, "absent.png")], 2, "could not be read"),
                 ("a repeated name", [good, self.put("other/console.png", blob(more=b"2"))], 2, "stands once"),
                 ("a name past 100", [self.put("x" * 101 + ".png", blob())], 2, "name"),
                 ("21 files", [self.put("n%d.png" % i, blob(more=b"%d" % i)) for i in range(21)], 2, "20")]
        for why, paths, code, says in cases:
            with self.subTest(why=why):
                argv = ["assign", "--class", "needed", "--title", "x"]
                for p in paths:
                    argv += ["--attach", p]
                got, out, err = self.t(*argv, session=sid)
                self.assertEqual((got, out), (code, ""), err)
                self.assertIn(says, err)
                self.assertEqual(self.raw(), before)
        self.assertIn("notes.txt is no image or video the board takes (PNG, JPEG, GIF, WebP; MP4, MOV, WebM)",
                      self.t("assign", "--class", "needed", "--title", "x", "--attach",
                             os.path.join(self.src, "notes.txt"), session=sid)[2])

    def test_a_revise_replaces_by_name_and_detaches_each_alone_a_revise(self):
        sid = sid_()
        one, two, three = blob(more=b"1"), blob(more=b"2"), blob("video/webm", b"3")
        self.ok("assign", "--class", "needed", "--title", "x", "--attach", self.put("console.png", one),
                "--attach", self.put("run.webm", three), session=sid)
        s0 = self.state()
        t0 = s0["tasks"]["t1"]
        with mock.patch.object(tasks, "clock", return_value=time.time() + 5):
            self.assertEqual(self.ok("revise", "t1", "--attach", self.put("new/console.png", two), session=sid),
                             "t1 revision 2\n")
        s1 = self.state()
        t1 = s1["tasks"]["t1"]
        self.assertEqual(t1["files"], [{"id": sha(two), "name": "console.png", "kind": "image/png", "bytes": len(two)},
                                       t0["files"][1]], "replaced in its place, the other as it was")
        self.assertEqual((t1["revision"], t1["agentSeq"]), (2, s1["seq"]))
        self.assertNotEqual(t1["updatedAt"], t0["updatedAt"])
        with mock.patch.object(tasks, "clock", return_value=time.time() + 10):
            self.assertEqual(self.ok("revise", "t1", "--detach", "run.webm", session=sid), "t1 revision 3\n")
        t2 = self.state()["tasks"]["t1"]
        self.assertEqual([f["name"] for f in t2["files"]], ["console.png"])
        self.assertEqual(t2["revision"], 3)
        self.assertNotEqual(t2["updatedAt"], t1["updatedAt"])
        self.ok("revise", "t1", "--detach", "console.png", session=sid)
        self.assertNotIn("files", self.state()["tasks"]["t1"], "the member absent, never empty")

    def test_detach_of_a_name_not_held_and_a_revise_past_20_change_nothing(self):
        sid = sid_()
        argv = ["assign", "--class", "needed", "--title", "x"]
        for i in range(20):
            argv += ["--attach", self.put("n%d.png" % i, blob(more=b"%d" % i))]
        self.ok(*argv, session=sid)
        before = self.raw()
        code, _, err = self.t("revise", "t1", "--detach", "absent.png", session=sid)
        self.assertEqual(code, 3, err)
        self.assertIn("absent.png", err)
        code, _, err = self.t("revise", "t1", "--attach", self.put("n20.png", blob(more=b"20")), session=sid)
        self.assertEqual(code, 3, err)
        self.assertIn("20", err)
        self.assertEqual(self.raw(), before)
        self.ok("revise", "t1", "--detach", "n0.png", "--attach", self.put("n20.png", blob(more=b"20")),
                session=sid)
        self.assertEqual(len(self.state()["tasks"]["t1"]["files"]), 20, "detached first, then attached")

    def test_an_agents_comment_keeps_its_file_and_the_reader_gives_it_there(self):
        sid = sid_()
        self.assign(sid)
        data = blob(more=b"c")
        self.assertEqual(self.ok("comment", "t1", "the page after step 2", "--attach",
                                 self.put("console.png", data), session=sid), "t1 comment 1\n")
        [c] = self.state()["tasks"]["t1"]["comments"]
        self.assertEqual(c["files"], [{"id": sha(data), "name": "console.png", "kind": "image/png",
                                       "bytes": len(data)}])
        [rc] = json.loads(self.ok("show", "t1", "--json"))["task"]["comments"]
        self.assertEqual(rc["files"], c["files"])

    def test_an_agents_comment_with_a_file_and_no_text_is_a_usage_error(self):
        sid = sid_()
        self.assign(sid)
        before = self.raw()
        code, _, err = self.t("comment", "t1", "--attach", self.put("console.png", blob()), session=sid)
        self.assertEqual(code, 2, err)
        self.assertEqual(self.raw(), before)

    def test_an_older_writers_steps_keep_the_files_it_does_not_know(self):
        """A store with files on a task, an agent's comment and an outcome, written by hand: the sminos of the set's
        version 6 (OLD_WRITER's own scripts, run as a process) revises the task, comments on it and takes the
        human's done at its door, and every file stays where it was (every writer changes a task in place)."""
        old = old_writer(self)
        sid = sid_()
        self.assign(sid)
        self.human(self.line("comment", text="this is what I see"))
        self.ok("comment", "t1", "thanks", session=sid)
        rec = {"id": "a" * 64, "name": "x.png", "kind": "image/png", "bytes": 1}
        mine = dict(rec, id="b" * 64, name="mine.png")
        theirs = dict(rec, id="c" * 64, name="proof.png")
        s = self.state()
        t = s["tasks"]["t1"]
        t["files"] = [rec]
        [agents] = [c for c in t["comments"] if c["by"] != "human"]
        agents["files"] = [mine]
        t["outcomes"][0].update(files=[theirs], form=3)
        self.write_state(s)

        def run(*argv, session=None, stdin=""):
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
            if session:
                env["CLAUDE_CODE_SESSION_ID"] = session
            got = subprocess.run([sys.executable, "-B", old, "task", *argv], input=stdin.encode(),
                                 capture_output=True, env=env, timeout=60)
            self.assertEqual(got.returncode, 0, got.stderr.decode())
            return got.stdout.decode()

        run("revise", "t1", "--title", "y", session=sid)
        run("comment", "t1", "more", session=sid)
        out = run("act", stdin=json.dumps(self.line("done", revision=2)) + "\n")
        self.assertEqual(json.loads(out)["verdict"], "applied", out)
        t = self.state()["tasks"]["t1"]
        self.assertEqual((t["title"], t["state"], len(t["comments"]), len(t["outcomes"])), ("y", "done", 3, 2),
                         "the older writer made each step")
        self.assertEqual(t["files"], [rec])
        self.assertEqual([c.get("files") for c in t["comments"]], [None, [mine], None])
        self.assertEqual((t["outcomes"][0]["files"], t["outcomes"][0]["form"]), ([theirs], 3))
        self.assertNotIn("files", t["outcomes"][1])


OLD_WRITER = "d3d4fcda9"    # the last commit before B7: its tasks' module writes the set's version 6


def old_writer(case):
    """The path of OLD_WRITER's sminos.py, its scripts directory taken from git into a temporary directory; the
    test skipped where this checkout does not hold that commit (a shallow clone)."""
    repo = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if repo.returncode or subprocess.run(["git", "-C", HERE, "cat-file", "-e", OLD_WRITER + "^{commit}"],
                                         capture_output=True).returncode:
        case.skipTest("the set-6 writer is taken from commit %s, which this checkout's history does not hold (a "
                      "shallow clone): fetch it to run this proof" % OLD_WRITER)
    out = tempfile.mkdtemp(prefix="sminos-set6-")
    case.addCleanup(shutil.rmtree, out, True)
    scripts = "sminos/skills/sminos/scripts"
    archive = subprocess.run(["git", "-C", repo.stdout.strip(), "archive", OLD_WRITER, scripts], capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    with open(os.path.join(out, scripts, "sminos_tasks.py")) as f:
        case.assertIn("\nSET = 6 ", f.read(), "the writer of the set's version 6")
    return os.path.join(out, scripts, "sminos.py")


def sid_():
    return str(uuidlib.uuid4())


# ------------------------------------------------------------ stage and file


class Stage(Files):
    def test_a_path_and_standard_input_answer_the_same_id(self):
        data = blob(more=b"s")
        a = json.loads(self.ok("stage", self.put("proof.png", data)))
        b = json.loads(self.ok("stage", stdin=data))
        want = {"v": 1, "set": 11, "file": {"id": sha(data), "kind": "image/png", "bytes": len(data)}}
        self.assertEqual((a, b), (want, want))
        self.assertEqual(self.held(), [sha(data) + ".png"])
        self.assertFalse(os.path.exists(tasks.state_path()), "staging makes no store")

    def test_a_session_may_stage_too(self):
        self.assertEqual(json.loads(self.ok("stage", stdin=blob(), session=sid_()))["file"]["kind"], "image/png")

    def test_staging_bytes_the_store_holds_makes_their_copy_young(self):
        data = blob()
        self.stage(data)
        self.age(self.stored(data), 2)
        self.stage(data)
        self.assertLess(time.time() - os.stat(self.stored(data)).st_mtime, 60)
        self.assertEqual(self.held(), [sha(data) + ".png"], "no temporary file left")

    def test_the_refusals(self):
        self.stage(blob(more=b"held"))
        for why, data, code in (("text", b"hello", 2), ("a PDF", b"%PDF-1.7", 2)):
            with self.subTest(why=why):
                got, out, err = self.t("stage", stdin=data)
                self.assertEqual((got, out), (code, ""), err)
        with mock.patch.object(files, "FILES_MAX_BYTES", 40):
            got, out, err = self.t("stage", stdin=blob(more=b"x" * 30))
            self.assertEqual((got, out), (3, ""), err)
            self.assertIn("full", err)
            self.assertIn("%d bytes" % len(blob(more=b"held")), err, "says how much they hold")
            self.assertEqual(json.loads(self.ok("stage", stdin=blob(more=b"held")))["file"]["id"],
                             sha(blob(more=b"held")), "bytes already held are never refused as full")
        with mock.patch.object(files, "IMAGE_MAX", 20):
            got, _, err = self.t("stage", stdin=blob(more=b"x" * 20))
            self.assertEqual(got, 2, err)
            self.assertIn("larger than", err)
        self.assertEqual(self.held(), [sha(blob(more=b"held")) + ".png"])

    def test_a_copy_that_cannot_be_written_is_exit_1_from_a_path_and_from_standard_input(self):
        """The source read well and the store not written: exit 1, blaming the store and never the source."""
        os.makedirs(tasks.tasks_dir())
        with open(self.fdir(), "w") as f:
            f.write("not a directory")
        path = self.put("proof.png", blob())
        for argv, stdin in ((("stage", path), None), (("stage", "-"), blob())):
            with self.subTest(argv=argv):
                got, out, err = self.t(*argv, stdin=stdin)
                self.assertEqual((got, out), (1, ""), err)
                self.assertIn("could not be written", err)
                self.assertNotIn("could not be read", err)

    def test_a_lock_not_had_is_the_boards_busy_exit_and_leaves_no_copy(self):
        os.makedirs(tasks.tasks_dir())
        path = self.put("proof.png", blob())
        with open(os.path.join(tasks.tasks_dir(), ".lock"), "a") as lock, \
                mock.patch.object(files, "LOCK_WAIT", 0.2):
            fcntl.flock(lock, fcntl.LOCK_EX)
            for argv, stdin in ((("stage", path), None), (("stage", "-"), blob())):
                with self.subTest(argv=argv):
                    got, out, err = self.t(*argv, stdin=stdin)
                    self.assertEqual((got, out), (tasks.EXIT_BUSY, ""), err)
                    self.assertIn("lock", err)
        self.assertEqual(self.held(), [], "the copy made before the lock was sought is gone")

    def cli(self, *argv):
        env = dict(os.environ)
        env.pop("CLAUDE_CODE_SESSION_ID", None)
        return subprocess.run([CLI, "task", *argv], capture_output=True, env=env)

    def test_file_prints_a_held_files_bytes_and_nothing_else(self):
        data = blob("video/quicktime", os.urandom(4096))
        fid = self.stage(data)
        got = self.cli("file", fid)
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, data, b""))

    def test_file_refuses_an_id_it_does_not_hold_and_one_that_is_no_id(self):
        self.stage(blob())
        for fid, code in (("0" * 64, 3), ("A" * 64, 2), ("abc", 2), (sha(blob()) + ".png", 2)):
            with self.subTest(fid=fid):
                got = self.cli("file", fid)
                self.assertEqual((got.returncode, got.stdout), (code, b""))


# ------------------------------------------------------------ the human's files


class HumanFiles(Files):
    def setUp(self):
        super().setUp()
        self.sid = sid_()
        self.assign(self.sid)

    def ref(self, data, name):
        return {"id": self.stage(data), "name": name}

    def test_a_done_a_decline_and_a_comment_keep_their_files_on_their_outcomes(self):
        self.assign(self.sid)
        png, mov = blob(more=b"p"), blob("video/quicktime", b"m")
        c, d, x = (self.line("comment", text="this is what I see", files=[self.ref(png, "shot.png")]),
                   self.line("done", files=[self.ref(png, "a.png"), self.ref(mov, "proof.mov")]),
                   self.line("decline", task="t2", text="not mine", files=[self.ref(mov, "why.mov")]))
        verdicts = self.human(c, d, x)
        self.assertEqual([v["verdict"] for v in verdicts], ["applied"] * 3)
        s = self.state()["tasks"]
        o1, o2 = s["t1"]["outcomes"]
        [o3] = s["t2"]["outcomes"]
        rec = lambda data, kind, name: {"id": sha(data), "name": name, "kind": kind, "bytes": len(data)}  # noqa
        self.assertEqual(o1["files"], [rec(png, "image/png", "shot.png")])
        self.assertEqual(o2["files"], [rec(png, "image/png", "a.png"), rec(mov, "video/quicktime", "proof.mov")])
        self.assertEqual(o3["files"], [rec(mov, "video/quicktime", "why.mov")])
        self.assertEqual([o["form"] for o in (o1, o2, o3)], [3, 3, 3])
        [entry] = s["t1"]["comments"]
        self.assertNotIn("files", entry, "a human's comment's files are on its outcome")
        self.assertEqual(entry["text"], "this is what I see")
        self.assertNotIn("wordless", entry)
        again = self.human(d)
        self.assertEqual(again, [verdicts[1]], "the same line again answers the first verdict")
        other = dict(d, files=[self.ref(png, "b.png")])
        self.assertEqual(self.human(other)[0]["reason"], "key-reused")

    def test_file_missing_changes_nothing_is_kept_and_a_new_key_applies(self):
        data = blob(more=b"gone")
        fid = self.stage(data)
        os.unlink(self.stored(data))
        before = self.state()
        line = self.line("done", files=[{"id": fid, "name": "proof.png"}])
        v = self.human(line)[0]
        self.assertEqual(v, {"v": 1, "key": line["key"], "act": "done", "verdict": "refused",
                             "reason": "file-missing"})
        after = self.state()
        self.assertEqual(after["tasks"], before["tasks"])
        self.assertEqual(after["applied"][line["key"]]["verdict"], v, "kept by its key")
        self.stage(data)
        self.assertEqual(self.human(line), [v], "the same line still answers file-missing")
        self.assertEqual(self.human(dict(line, key=str(uuidlib.uuid4())))[0]["verdict"], "applied")

    def test_staging_again_over_a_damaged_copy_of_its_size_replaces_it(self):
        """A copy at the file's name, of its size, that is not held (other bytes): a staging of the right bytes puts
        them there, and an act under a new key applies."""
        data = blob(more=b"the console")
        fid = self.stage(data)
        with open(self.stored(data), "wb") as f:
            f.write(b"\x00" * len(data))
        line = self.line("done", files=[{"id": fid, "name": "proof.png"}])
        self.assertEqual(self.human(line)[0]["reason"], "file-missing")
        self.assertEqual(self.stage(data), fid)
        with open(self.stored(data), "rb") as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(self.held(), [fid + ".png"], "no temporary file left")
        self.assertEqual(self.human(dict(line, key=str(uuidlib.uuid4())))[0]["verdict"], "applied")

    def test_a_file_that_is_not_its_kind_or_past_its_bound_is_missing(self):
        data = blob(more=b"x")
        fid = self.stage(data)
        with open(self.stored(data), "wb") as f:
            f.write(b"no longer a picture")
        self.assertEqual(self.human(self.line("comment", text="x", files=[{"id": fid, "name": "a.png"}]))[0]
                         ["reason"], "file-missing")

    def test_the_door_checks_the_key_unknown_closed_and_stale_before_the_files(self):
        missing = [{"id": "0" * 64, "name": "a.png"}]
        self.assertEqual(self.human(self.line("done", task="t9", files=missing))[0]["verdict"], "unknown")
        self.assertEqual(self.human(self.line("done", revision=2, files=missing))[0]["verdict"], "stale")
        self.done("t1")
        self.assertEqual(self.human(self.line("comment", text="x", files=missing))[0]["verdict"], "closed")

    def test_a_line_without_files_is_the_line_it_was_and_its_outcome_form_2(self):
        line = self.line("done", text="logged in")
        self.assertEqual(tasks.check_line(dict(line)), line)
        self.assertEqual(tasks.digest(line), hashlib.sha256(json.dumps(line, sort_keys=True, ensure_ascii=False,
                                                                       separators=(",", ":")).encode()).hexdigest())
        self.human(line)
        o = self.state()["tasks"]["t1"]["outcomes"][0]
        self.assertEqual(o["form"], 2)
        self.assertNotIn("files", o)

    def test_a_comment_with_a_file_and_no_words(self):
        line = self.line("comment", text="", files=[self.ref(blob(more=b"w"), "shot.png")])
        self.assertEqual(self.human(line)[0]["verdict"], "applied")
        t = self.state()["tasks"]["t1"]
        [entry], [o] = t["comments"], t["outcomes"]
        self.assertEqual((entry["text"], entry["wordless"]), ("(1 file)", True))
        self.assertEqual((o["text"], o["form"], len(o["files"])), ("", 3, 1))
        three = [self.ref(blob(more=b"%d" % i), "s%d.png" % i) for i in range(3)]
        self.human(self.line("comment", text="", files=three))
        self.assertEqual(self.state()["tasks"]["t1"]["comments"][1]["text"], "(3 files)")
        shown = self.ok("show", "t1")
        hist = [x for x in shown.splitlines() if x.strip().startswith("commented")]
        self.assertEqual(len(hist), 2)
        self.assertTrue(all('"' not in x for x in hist), "no words quoted for a wordless comment")
        self.assertNotIn("(1 file)", shown)
        reader = json.loads(self.ok("show", "t1", "--json"))["task"]["comments"]
        self.assertTrue(all(1 <= len(c["text"]) <= 10000 for c in reader), "a text an older surface reads")
        self.assertEqual([len(c["files"]) for c in reader], [1, 3])

    def test_lines_the_door_refuses_whole(self):
        ref = self.ref(blob(), "a.png")
        bad = [("a comment with no words and no files", self.line("comment", text="")),
               ("a decline with no words and files", self.line("decline", text="", files=[ref])),
               ("files empty", self.line("done", files=[])),
               ("nine files", self.line("done", files=[dict(ref, name="%d.png" % i) for i in range(9)])),
               ("a repeated name", self.line("done", files=[ref, ref])),
               ("an entry with more", self.line("done", files=[dict(ref, kind="image/png")])),
               ("an entry with less", self.line("done", files=[{"id": ref["id"]}])),
               ("an id of capitals", self.line("done", files=[dict(ref, id=ref["id"].upper())])),
               ("a name with a slash", self.line("done", files=[dict(ref, name="a/b.png")])),
               ("files not a list", self.line("done", files=ref)),
               ("a reopen with files", dict(self.line("reopen", revision=1), files=[ref])),
               ("a seen with files", {"v": 1, "key": str(uuidlib.uuid4()), "act": "seen", "task": "t1", "seq": 1,
                                      "files": [ref]})]
        before = self.raw()
        for why, line in bad:
            with self.subTest(why=why):
                good = self.line("comment", text="fine")
                code, out, err = self.t("act", stdin=json.dumps(good) + "\n" + json.dumps(line) + "\n")
                self.assertEqual((code, out), (2, ""), err)
                self.assertEqual(self.raw(), before)

    def test_done_and_decline_and_the_humans_comment_attach_from_a_terminal(self):
        self.assign(self.sid)
        self.assign(self.sid)
        p = self.put("proof.png", blob(more=b"t"))
        v = self.done("t1", "--note", "rotated", "--attach", p)
        self.assertEqual(v["verdict"], "applied")
        o = self.state()["tasks"]["t1"]["outcomes"][0]
        self.assertEqual((o["files"][0]["name"], o["form"]), ("proof.png", 3))
        code, out, err = self.t("decline", "t2", "--reason", "not mine", "--attach", p)
        self.assertEqual(code, 0, err)
        code, out, err = self.t("comment", "t3", "--attach", p)
        self.assertEqual(code, 0, err)
        t3 = self.state()["tasks"]["t3"]
        self.assertEqual((t3["comments"][0]["text"], t3["outcomes"][0]["text"]), ("(1 file)", ""))

    def test_a_refused_file_from_a_terminal_applies_nothing(self):
        before = self.raw()
        code, out, err = self.t("done", "t1", "--attach", self.put("notes.txt", b"text"))
        self.assertEqual((code, out), (2, ""), err)
        self.assertEqual(self.raw(), before)

    def test_comment_attach_in_a_session_is_the_agents(self):
        self.ok("comment", "t1", "mine", "--attach", self.put("a.png", blob()), session=self.sid)
        [c] = self.state()["tasks"]["t1"]["comments"]
        self.assertEqual((c["by"]["session"], len(c["files"])), (self.sid, 1))
        self.assertEqual(self.state()["tasks"]["t1"]["outcomes"], [])


# ------------------------------------------------------------ the readers


class Readers(Files):
    def test_every_reader_says_its_set_and_files_everywhere(self):
        self.assertEqual(json.loads(self.ok("list", "--json"))["set"], 11, "an empty board too")
        sid = sid_()
        self.assign(sid)
        self.ok("comment", "t1", "an agent's", session=sid)
        self.human(self.line("comment", text="a human's"))
        self.done("t1")
        for argv in (("list", "--json"), ("list", "--all", "--json"), ("list", "--closed", "--json"),
                     ("waiting", "--json")):
            with self.subTest(argv=argv):
                self.assertEqual(json.loads(self.ok(*argv))["set"], 11)
        t = json.loads(self.ok("show", "t1", "--json"))
        self.assertEqual(t["set"], 11)
        task = t["task"]
        self.assertEqual(task["files"], [])
        self.assertEqual([c["files"] for c in task["comments"]], [[], []])
        self.assertEqual([o["files"] for o in task["outcomes"]], [[], []])
        [row] = json.loads(self.ok("list", "--all", "--json"))["tasks"]
        self.assertEqual((row["files"], [c["files"] for c in row["comments"]]), ([], [[], []]))

    def test_show_prints_each_file_with_its_path(self):
        sid = sid_()
        png, mov = blob(more=b"a"), blob("video/quicktime", b"b" * 3000)
        self.ok("assign", "--class", "needed", "--title", "x", "--body-file", "-", "--attach",
                self.put("console.png", png), session=sid, stdin="the body\n")
        self.ok("comment", "t1", "look", "--attach", self.put("console.png", png), session=sid)
        self.done("t1", "--attach", self.put("proof.mov", mov))
        text = self.ok("show", "t1")
        lines = text.splitlines()
        i = lines.index("  files")
        self.assertGreater(i, lines.index("    the body"))
        self.assertEqual(lines[i + 1].split(), ["console.png", "image/png", "%d" % len(png), "bytes",
                                               self.stored(png)])
        self.assertIn("    file  proof.mov  video/quicktime  3 KB  %s" % self.stored(mov, "video/quicktime"), lines)
        self.assertEqual(sum(1 for x in lines if x.startswith("    file  console.png")), 1, "under the comment")
        with open(self.stored(mov, "video/quicktime"), "rb") as f:
            self.assertEqual(f.read(), mov)

    def test_a_task_with_no_files_shows_as_before(self):
        self.assign(sid_())
        self.assertNotIn("files", self.ok("show", "t1"))


# ------------------------------------------------------------ the sweep


class Sweep(Files):
    def later(self, seconds):
        real = time.time
        p = mock.patch.object(tasks, "clock", side_effect=lambda: real() + seconds)
        p.start()
        self.addCleanup(p.stop)

    def test_what_a_kept_task_names_stays_and_the_rest_goes_a_day_later(self):
        sid = sid_()
        data = {k: blob(more=k.encode()) for k in ("open", "closed", "comment", "outcome", "young", "old", "two")}
        self.ok("assign", "--class", "needed", "--title", "x", "--attach", self.put("open.png", data["open"]),
                "--attach", self.put("two.png", data["two"]), session=sid)
        self.ok("assign", "--class", "needed", "--title", "y", "--attach", self.put("closed.png", data["closed"]),
                "--attach", self.put("two2.png", data["two"]), session=sid)
        self.ok("comment", "t1", "c", "--attach", self.put("comment.png", data["comment"]), session=sid)
        self.done("t2", "--attach", self.put("outcome.png", data["outcome"]))
        self.stage(data["old"])
        self.stage(data["young"])
        tmp = os.path.join(self.fdir(), ".tmp-left")
        with open(tmp, "wb") as f:
            f.write(b"x")
        for k in data:
            if k != "young":
                self.age(self.stored(data[k]), 2)
        self.age(tmp, 2)
        seq = self.state()["seq"]
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.held(), sorted(sha(data[k]) + ".png" for k in data if k != "old"))
        self.assertEqual(self.state()["seq"], seq, "a sweep alone moves no seq")

    def test_a_task_removed_takes_its_files_and_one_another_names_stays(self):
        sid = sid_()
        shared, own = blob(more=b"shared"), blob(more=b"own")
        self.ok("assign", "--class", "needed", "--title", "x", "--attach", self.put("a.png", shared),
                "--attach", self.put("own.png", own), session=sid)
        self.ok("assign", "--class", "needed", "--title", "y", "--attach", self.put("b.png", shared), session=sid)
        self.done("t1")
        self.human({"v": 1, "key": str(uuidlib.uuid4()), "act": "shown", "task": "t1", "session": sid,
                    "keys": ["t1.1"]})
        for d in (shared, own):
            self.age(self.stored(d), 2)
        self.later(31 * DAY)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(sorted(self.state()["tasks"]), ["t2"])
        self.assertEqual(self.held(), [sha(shared) + ".png"])

    def test_a_replace_that_fails_in_the_prune_loses_no_file(self):
        sid = sid_()
        own = blob(more=b"own")
        self.ok("assign", "--class", "needed", "--title", "x", "--attach", self.put("own.png", own), session=sid)
        self.done("t1")
        self.human({"v": 1, "key": str(uuidlib.uuid4()), "act": "shown", "task": "t1", "session": sid,
                    "keys": ["t1.1"]})
        self.age(self.stored(own), 2)
        self.later(31 * DAY)
        with mock.patch.object(tasks, "_replace", side_effect=OSError("the disk is full")):
            problems = tasks.hourly()
        self.assertTrue(any("the disk is full" in p for p in problems), problems)
        self.assertIn("t1", self.state()["tasks"])
        self.assertEqual(self.held(), [sha(own) + ".png"])

    def test_with_no_store_a_staged_copy_a_day_old_goes_and_no_store_is_made(self):
        old, young = blob(more=b"old"), blob(more=b"young")
        self.stage(old)
        self.stage(young)
        self.age(self.stored(old), 2)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.held(), [sha(young) + ".png"])
        self.assertFalse(os.path.exists(tasks.state_path()))

    def test_no_tasks_directory_no_sweep_and_nothing_made(self):
        self.assertEqual(tasks.hourly(), [])
        self.assertFalse(os.path.exists(tasks.tasks_dir()))

    def test_a_staging_and_the_sweep_never_cross(self):
        data = blob(more=b"cross")
        for when in ("copied", "published"):
            with self.subTest(sweep_runs=when):
                self.fresh()
                self.src = os.path.join(self.home, "src")
                self.stage(data)
                self.age(self.stored(data), 2)
                ran = []

                def seam(point, when=when):
                    if point == when and not ran:
                        ran.append(tasks.hourly())
                with mock.patch.object(files, "_seam", side_effect=seam):
                    fid = self.stage(data)
                self.assertEqual((fid, ran), (sha(data), [[]]))
                self.assertTrue(os.path.exists(self.stored(data)))

    def test_a_publish_and_a_sweep_wait_for_each_other(self):
        self.stage(blob(more=b"held"))
        run = {"sweep": tasks.hourly, "publish": lambda: files.stage(*files.read_source(io.BytesIO(blob(more=b"new")), "-"))}
        inside_of = {"sweep": "sweep", "publish": "publishing"}     # each point is reached holding the lock
        for first, second in (("sweep", "publish"), ("publish", "sweep")):
            with self.subTest(first=first):
                order, inside, release = [], threading.Event(), threading.Event()

                def seam(point, first=first):
                    if point == inside_of[first] and not inside.is_set():
                        inside.set()
                        release.wait(5)
                with mock.patch.object(files, "_seam", side_effect=seam):
                    one = threading.Thread(target=lambda: (run[first](), order.append(first)))
                    one.start()
                    self.assertTrue(inside.wait(5))
                    two = threading.Thread(target=lambda: (run[second](), order.append(second)))
                    two.start()
                    time.sleep(0.3)
                    self.assertEqual(order, [], "the second waits for the lock")
                    release.set()
                    one.join(5)
                    two.join(5)
                self.assertEqual(order, [first, second])


# ------------------------------------------------------------ beneath directory descriptors


class Descriptors(Files):
    def swap(self):
        """tasks/files replaced by a link to another directory that holds other bytes of the same kind under the
        same names, two days old."""
        other = os.path.join(self.home, "other")
        os.makedirs(other, exist_ok=True)
        for n in os.listdir(self.fdir()):
            with open(os.path.join(other, n), "wb") as f:
                f.write(blob(more=b"OTHER"))
            self.age(os.path.join(other, n), 2)
        os.rename(self.fdir(), os.path.join(self.home, "moved"))
        os.symlink(other, self.fdir())
        return other

    def test_a_swap_between_the_directory_and_the_file_is_not_read(self):
        data = blob(more=b"real")
        fid = self.stage(data)
        got = []

        def seam(point):
            if point == "opened" and not got:
                got.append(self.swap())
        with mock.patch.object(files, "_seam", side_effect=seam):
            read = files.read_file(fid)
        self.assertTrue(got)
        self.assertIn(read, (data, None), "the original bytes, or nothing")

    def test_a_swap_in_a_publish_writes_nothing_into_the_other_directory(self):
        self.stage(blob(more=b"first"))
        other = []

        def seam(point):
            if point == "publishing" and not other:
                d = self.swap()
                other.append((d, sorted(os.listdir(d))))
        with mock.patch.object(files, "_seam", side_effect=seam):
            code, _, err = self.t("stage", stdin=blob(more=b"second"))
        self.assertEqual(code, 0, err)
        d, then = other[0]
        self.assertEqual(sorted(os.listdir(d)), then, "nothing written into the other directory")
        self.assertIn(sha(blob(more=b"second")) + ".png", os.listdir(os.path.join(self.home, "moved")))

    def test_a_swap_in_the_sweep_unlinks_nothing_from_the_other_directory(self):
        data = blob(more=b"old")
        self.stage(data)
        self.age(self.stored(data), 2)
        other = []

        def seam(point):
            if point == "sweep" and not other:
                other.append(self.swap())
        with mock.patch.object(files, "_seam", side_effect=seam):
            tasks.hourly()
        self.assertIn(sha(data) + ".png", os.listdir(other[0]))

    def test_a_linked_directory_a_linked_file_and_a_directory_at_a_files_name_are_refused(self):
        data = blob(more=b"x")
        fid = self.stage(data)
        real = self.stored(data)
        with open(real, "rb") as f:
            kept = f.read()
        os.unlink(real)
        elsewhere = self.put("elsewhere.png", kept)
        os.symlink(elsewhere, real)
        self.assertIsNone(files.read_file(fid), "the file a link")
        self.assertIsNone(files.find(fid))
        os.unlink(real)
        os.mkdir(real)
        self.assertIsNone(files.read_file(fid), "a directory at its name")
        os.rmdir(real)
        with open(real, "wb") as f:
            f.write(kept)
        self.assertEqual(files.read_file(fid), kept)
        moved = os.path.join(self.home, "moved")
        os.rename(self.fdir(), moved)
        os.symlink(moved, self.fdir())
        self.assertIsNone(files.read_file(fid), "files a link")
        self.assertIsNone(files.find(fid))
        code, out, err = self.t("file", fid)
        self.assertEqual(code, 3, err)


if __name__ == "__main__":
    unittest.main(verbosity=1)
