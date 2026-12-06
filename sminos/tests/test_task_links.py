#!/usr/bin/env python3
"""A linked file opens everywhere: the writer's reading and the linked copies (child B9 of
docs/doperpowers/specs/2026-11-27-task-board-design.md; its execution document
docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md, M1's Proves, §48 and §49).

- The table: links_in gives each case of the published examples/links.json its links, in order; on any input it
  returns a list.
- A link of each kind copied as <id>.linked, its bounds read no further than the bound and one byte; where a path
  resolves; the never-copied places, by name and by real path, in any letter case.
- Each refusal has its line and changes nothing else; three links, three records; a placed file never called
  missing; every use decides that; a revise holds 20 and keeps what could not be read; the store's own room; one
  link fails alone; the deadline, through the real `task` front too.
- An agent's comment and a session's reopen carry their records; the human's words copy nothing; a session's done
  and withdrawal say a note carries none.
- The readers, `show` and `file`; the sweep, an older daemon's included; beneath descriptors; an older sminos over a
  store with linked copies.

Hermetic: test_task_files.Files (test_tasks.Board: HOME and SMINOS_HOME temporary, fresh for each test).
Run: python3 -B sminos/tests/test_task_links.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import errno
import hashlib
import io
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)

from test_task_files import DAY, SIG, Files, blob, sid_  # noqa: E402
from test_tasks import sminos, tasks  # noqa: E402

files = tasks.files
links = tasks.links
SET = os.path.join(os.path.dirname(HERE), "types", "tasks")
REPO = os.path.dirname(os.path.dirname(HERE))
OLD_SMINOS = "b29c30b5f"   # main where this child merges (question sheet C9): its tasks' module implements the set's version 10
APP_ONLY = ". Its link opens in the MAWS app only"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def not_copied(path, why):
    return "linked: not copied, %s: %s%s" % (path, why, APP_ONLY)


# ------------------------------------------------------------ the reading


class Reading(unittest.TestCase):
    def test_the_writer_reads_every_case_of_the_published_table(self):
        with open(os.path.join(SET, "examples", "links.json"), encoding="utf-8") as f:
            table = json.load(f)
        self.assertGreater(len(table), 60)
        for case in table:
            with self.subTest(why=case["why"]):
                self.assertEqual(links.links_in(case["text"]), case["links"], case["text"])

    def test_a_marker_only_row_keeps_the_tables_width(self):
        # A data row of `--` alone is a row, not a blank line: the overflow row after it is drawn by no card.
        text = "| a |\n| --- |\n--\n| visible | [hidden](report.md) |\n"
        self.assertEqual(links.links_in(text), [])
        quoted = "> | a |\n> | --- |\n>\n> | visible | [shown](report.md) |\n"
        self.assertEqual([l["path"] for l in links.links_in(quoted)], ["report.md"])

    def test_the_reading_never_fails(self):
        rng = random.Random(9)
        alphabet = "[]()<>!`$~#:/.\\|^ \t\n\r>-*+1a_\"'éx"
        for _ in range(3000):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80)))
            self.assertIsInstance(links.links_in(text), list)
        for x in (None, 3, b"[a](b.md)"):
            self.assertEqual(links.links_in(x), [])

    def test_a_long_hostile_text_is_read_in_bounded_time(self):
        for text in ("[" * 20000, "[a](" * 5000, "`" * 20000, "<a " * 6000, "[a](b)" * 3000):
            began = time.monotonic()
            links.links_in(text)
            self.assertLess(time.monotonic() - began, 5, text[:12])


# ------------------------------------------------------------ the command


class Linking(Files):
    """A machine with a directory the commands run in (`src`, the session's own folder elsewhere) and a session."""

    def setUp(self):
        super().setUp()
        self.sid = sid_()
        self.hhome = os.environ["HOME"]
        # the account's own home, which the screening reads beside $HOME: a scratch one, so no test looks at the real
        self.account = os.path.join(self.home, "account")
        os.makedirs(self.account)
        own = mock.patch.object(tasks.pwd, "getpwuid", return_value=types.SimpleNamespace(pw_dir=self.account))
        own.start()
        self.addCleanup(own.stop)

    def run_(self, *argv, session=None, stdin=None, env=None, cwd=None):
        was = os.getcwd()
        os.chdir(cwd or self.src)
        try:
            return self.t(*argv, session=self.sid if session is None else session or None, stdin=stdin, env=env)
        finally:
            os.chdir(was)

    def body(self, text):
        return self.put("body.md", text.encode())

    def assign_(self, text, *more, session=None):
        self.body(text)
        return self.run_("assign", "--class", "needed", "--title", "Read it", "--body-file", "body.md", *more,
                         session=session)

    def task(self, tid="t1"):
        return self.state()["tasks"][tid]

    def lines(self, err):
        return [x for x in err.splitlines() if x.startswith("linked: ")]

    def linked_held(self):
        return sorted(n for n in self.held() if n.endswith(".linked"))

    def linked_path(self, data):
        return os.path.join(self.fdir(), sha(data) + ".linked")

    def at_home(self, rel, data=b"secret\n"):
        p = os.path.join(self.hhome, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p


class Kinds(Linking):
    def test_each_kind_is_copied_as_linked_and_its_kind_read_from_its_bytes(self):
        cases = {k: blob(k, b"linked") for k in SIG}
        cases.update({"text/plain": "naïve text\n".encode(), "application/octet-stream": b"a NUL \x00 here",
                      "other": b"\xff\xfe not UTF-8"})
        body = []
        for i, (k, data) in enumerate(cases.items()):
            self.put("f%d.bin" % i, data)
            body.append("[f%d](f%d.bin)" % (i, i))
        code, out, err = self.assign_(" ".join(body))
        self.assertEqual((code, out), (0, 't1 needed "Read it"\n'), err)
        got = {r["path"]: r for r in self.task()["links"]}
        for i, (k, data) in enumerate(cases.items()):
            r = got["f%d.bin" % i]
            want = "application/octet-stream" if k == "other" else k
            self.assertEqual((r["id"], r["kind"], r["bytes"]), (sha(data), want, len(data)), k)
            p = self.linked_path(data)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), data)
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertEqual(self.held(), self.linked_held(), "no copy under a kind's extension")

    def test_a_copy_of_its_bound_is_taken_and_one_byte_more_is_not_reading_no_further(self):
        asked = []
        real = files._read_upto

        def counting(f, n):
            got = real(f, n)
            asked.append(len(got))
            return got
        for kind, bound in (("image/png", files.IMAGE_MAX), ("text/plain", files.LINKED_MAX)):
            for extra, taken in ((0, True), (1, False)):
                with self.subTest(kind=kind, extra=extra):
                    self.fresh()
                    head = SIG["image/png"] if kind == "image/png" else b""
                    self.put("big", head + b"a" * (bound + extra - len(head)) + b"a" * 4096 * (1 - taken))
                    asked.clear()
                    with mock.patch.object(files, "_read_upto", side_effect=counting):
                        code, out, err = self.assign_("[big](big)")
                    self.assertEqual(code, 0, err)
                    self.assertLessEqual(sum(asked), bound + 1, "read no further than the bound and one byte")
                    if taken:
                        self.assertEqual(self.task()["links"][0]["kind"], kind)
                    else:
                        self.assertNotIn("links", self.task())
                        what = "an image" if kind == "image/png" else "a linked file"
                        self.assertEqual(self.lines(err), [not_copied("big", "it is larger than 16 MB, the most for "
                                                                      + what)])

    def test_a_video_past_its_bound_says_so(self):
        p = self.put("big.mov", SIG["video/quicktime"])
        with open(p, "r+b") as f:
            f.truncate(files.VIDEO_MAX + 1)
        code, _, err = self.assign_("[clip](big.mov)")
        self.assertEqual(self.lines(err), [not_copied("big.mov", "it is larger than 64 MB, the most for a video")])


class Where(Linking):
    def test_a_relative_path_is_the_commands_directory_and_not_the_sessions_folder(self):
        self.put("docs/report.md", b"in the command's directory\n")
        os.makedirs(os.path.join(self.root, "docs"), exist_ok=True)
        with open(os.path.join(self.root, "docs", "report.md"), "wb") as f:
            f.write(b"in the session's folder\n")
        self.assign_("[r](docs/report.md)")
        self.assertEqual(self.task()["links"][0]["id"], sha(b"in the command's directory\n"))

    def test_home_absolute_and_a_tilde_name(self):
        self.at_home("notes/a.md", b"home note\n")
        other = self.put("abs.md", b"absolute\n")
        self.put("~bob/x.md", b"a folder named ~bob\n")
        code, _, err = self.assign_("[h](~/notes/a.md) [a](%s) [t](~bob/x.md)" % other)
        self.assertEqual(code, 0, err)
        self.assertEqual([(r["path"], r["id"]) for r in self.task()["links"]],
                         [("~/notes/a.md", sha(b"home note\n")), (other, sha(b"absolute\n")),
                          ("~bob/x.md", sha(b"a folder named ~bob\n"))])

    def test_a_link_through_a_symbolic_link_is_copied_and_one_into_ssh_is_not(self):
        target = self.put("real/report.md", b"real\n")
        os.symlink(target, os.path.join(self.src, "via.md"))
        key = self.at_home(".ssh/config")
        os.symlink(key, os.path.join(self.src, "key.md"))
        code, _, err = self.assign_("[a](via.md) [b](key.md)")
        self.assertEqual([r["path"] for r in self.task()["links"]], ["via.md"])
        self.assertEqual(self.lines(err)[1:], [not_copied("key.md", "the board never copies from there")])

    def test_an_ssh_directory_that_is_a_link_and_names_in_any_case(self):
        elsewhere = os.path.join(self.home, "keys")
        os.makedirs(elsewhere)
        with open(os.path.join(elsewhere, "config"), "wb") as f:
            f.write(b"Host x\n")
        os.symlink(elsewhere, os.path.join(self.hhome, ".ssh"))
        self.put("ID_RSA", b"k")
        self.put("deploy.PEM", b"k")
        self.put(".env.local", b"k")
        self.put("id_ed25519.pub", b"public\n")
        self.at_home(".config/claude-secrets/token", b"k")
        upper = os.path.join(self.hhome, ".SSH", "config")
        code, _, err = self.assign_("[a](%s/config) [b](ID_RSA) [c](deploy.PEM) [d](.env.local) [e](id_ed25519.pub) "
                                    "[f](~/.config/claude-secrets/token) [g](%s)" % (elsewhere, upper))
        self.assertEqual([r["path"] for r in self.task().get("links", [])], ["id_ed25519.pub"])
        never = "the board never copies from there"
        self.assertEqual(self.lines(err)[1:], [not_copied("%s/config" % elsewhere, never), not_copied("ID_RSA", never),
                                               not_copied("deploy.PEM", never), not_copied(".env.local", never),
                                               not_copied("~/.config/claude-secrets/token", never),
                                               not_copied(upper, never)])

    def test_devclouds_seed_at_its_default_place_and_where_its_variable_says(self):
        self.at_home(".config/devcloud/seed.json", b"{}")
        seed = self.put("my-seed.json", b"{}")
        self.body("[a](~/.config/devcloud/seed.json) [b](my-seed.json)")
        code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", "body.md",
                                 env={"DEVCLOUD_SEED_FILE": seed})
        self.assertEqual(code, 0, err)
        self.assertNotIn("links", self.task())
        self.assertEqual(len(self.lines(err)), 2)

    def test_the_sminos_home_but_its_files(self):
        self.ok("stage", "-", stdin=blob(more=b"staged"))
        held = self.stored(blob(more=b"staged"))
        state = os.path.join(os.environ["SMINOS_HOME"], "tasks", "state.json")
        code, _, err = self.assign_("[a](%s) [b](%s)" % (held, state))
        self.assertEqual([r["path"] for r in self.task()["links"]], [held])
        self.assertEqual(self.lines(err)[1:], [not_copied(state, "the board never copies from there")])


class Guarded(Linking):
    """N12's places held in their spirit (the M1 review): a credential is never board content, whatever names it."""
    NEVER = "the board never copies from there"

    def test_devclouds_host_places_and_a_credentials_file_anywhere(self):
        self.assertTrue({"/etc/devcloud", "/var/lib/devcloud"} <= set(links.SYSTEM_PLACES))
        host = os.path.join(self.home, "etc-devcloud")
        env = os.path.join(host, "env")
        os.makedirs(host)
        with open(env, "wb") as f:
            f.write(b"export TOKEN=x\n")
        self.put("engine/.credentials.json", b"{}")
        with mock.patch.object(links, "SYSTEM_PLACES", (host,)):
            code, _, err = self.assign_("[e](%s) [c](engine/.credentials.json) [C](engine/.CREDENTIALS.json)" % env)
        self.assertEqual(code, 0, err)
        self.assertNotIn("links", self.task())
        self.assertEqual(self.lines(err), [not_copied(p, self.NEVER) for p in (
            env, "engine/.credentials.json", "engine/.CREDENTIALS.json")], "a name in any case")

    def test_the_accounts_own_home_is_screened_beside_HOME(self):
        key = os.path.join(self.account, ".ssh", "config")
        os.makedirs(os.path.dirname(key))
        with open(key, "wb") as f:
            f.write(b"Host x\n")
        code, _, err = self.assign_("[k](%s)" % key)
        self.assertEqual((code, self.lines(err)), (0, [not_copied(key, self.NEVER)]), err)
        self.assertNotIn("links", self.task())

    def test_a_firmlinks_name_for_a_place(self):
        """/System/Volumes/Data/Users/x is /Users/x on macOS: the name is folded before it is held."""
        alias = "/System/Volumes/Data" + self.at_home(".ssh/config")
        code, _, err = self.assign_("[k](%s)" % alias)
        self.assertEqual((code, self.lines(err)), (0, [not_copied(alias, self.NEVER)]), err)
        self.assertTrue(links.Guard([self.hhome], tasks.sminos.root()).named(alias, alias))

    def test_a_place_reached_by_a_name_its_check_does_not_know_is_held_by_its_identity(self):
        """What a firmlink or a bind mount does, a place under another name: the place renamed after the guard read
        it. Its name no longer matches; the walk passes its identity and refuses."""
        self.at_home(".ssh/config", b"Host x\n")
        guard = links.Guard([self.hhome], tasks.sminos.root())
        moved = os.path.join(self.hhome, "elsewhere")
        os.rename(os.path.join(self.hhome, ".ssh"), moved)
        real = os.path.realpath(os.path.join(moved, "config"))
        self.assertFalse(guard.named(real, real))
        with self.assertRaises(links.Never):
            guard.open(real)
        ok = os.path.realpath(self.put("a.md", b"a"))
        fd = guard.open(ok)
        try:
            self.assertEqual(os.read(fd, 10), b"a")
        finally:
            os.close(fd)

    def test_the_file_read_is_the_file_checked(self):
        """A swap between the check and the read: the checked path's file replaced by a link to a key. The walk
        follows no link, so the key is not read; the link has the line of a file that could not be read."""
        key = self.at_home(".ssh/config", b"Host secret\n")
        plain = self.put("plain.md", b"plain\n")

        def swap(point, path):
            os.unlink(plain)
            os.symlink(key, plain)
        with mock.patch.object(tasks, "_link_seam", side_effect=swap):
            code, _, err = self.assign_("[p](plain.md)")
        self.assertEqual(code, 0, err)
        self.assertNotIn("links", self.task())
        self.assertEqual(len(self.lines(err)), 1, err)
        self.assertTrue(self.lines(err)[0].startswith("linked: not copied, plain.md: it could not be read ("), err)
        self.assertEqual(self.linked_held(), [])
        with self.assertRaises(OSError):
            links.Guard([self.hhome], tasks.sminos.root()).open(plain)   # a link at the last part, never followed

    PROTECTED = ("it is in a folder macOS protects, which this session does not work in; copy it into the project, "
                 "or attach it with --attach if it is a picture or a video")

    @contextlib.contextmanager
    def lookups(self, worker=False):
        """Every path the file system is asked about while it is open: lstat, stat, open, readlink, realpath;
        `worker`: only the linked copies' worker's (the rest of the command reads its own home's files)."""
        seen = []

        def wrap(fn):
            def asked(p, *a, **k):
                if isinstance(p, (str, bytes)) and (not worker or threading.current_thread().name == "linked-copies"):
                    seen.append(os.fsdecode(p))
                return fn(p, *a, **k)
            return asked
        with mock.patch.object(os, "lstat", wrap(os.lstat)), mock.patch.object(os, "stat", wrap(os.stat)), \
                mock.patch.object(os, "open", wrap(os.open)), mock.patch.object(os, "readlink", wrap(os.readlink)), \
                mock.patch.object(os.path, "realpath", wrap(os.path.realpath)):
            yield seen

    @staticmethod
    def inside(seen, folder):
        return [x for x in seen if ("/%s/" % folder) in x or x.endswith("/" + folder)]

    def test_a_folder_macos_protects_is_not_looked_at(self):
        """Each part of a path is asked of the privacy test before it is looked up, a link's destination's among
        them: a link into the folder, a project link to the folder itself, a firmlink's name, none is looked at
        there. A session working inside the folder reads it."""
        docs = os.path.join(self.hhome, "Documents")
        plan = os.path.join(docs, "plan.md")
        os.makedirs(docs)
        with open(plan, "wb") as f:
            f.write(b"the plan\n")
        os.symlink(plan, os.path.join(self.src, "plan-link.md"))
        os.symlink(docs, os.path.join(self.src, "docs"))
        alias = "/System/Volumes/Data" + plan
        self.body("[a](~/Documents/plan.md) [b](%s) [c](plan-link.md) [d](docs/plan.md)" % alias)
        with mock.patch.object(sminos, "TCC", True):
            with self.lookups() as seen:
                code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", "body.md")
            self.assertEqual(code, 0, err)
            self.assertNotIn("links", self.task())
            self.assertEqual(self.lines(err), [not_copied(p, self.PROTECTED) for p in (
                "~/Documents/plan.md", alias, "plan-link.md", "docs/plan.md")])
            self.assertEqual(self.inside(seen, "Documents"), [], "nothing at or beneath the folder looked up")
            inside = self.put("inside.md", b"[a](~/Documents/plan.md)")
            code, _, err = self.run_("assign", "--class", "needed", "--title", "inside", "--body-file", inside,
                                     cwd=docs)
        self.assertEqual(code, 0, err)
        self.assertEqual([r["path"] for r in self.task("t2")["links"]], ["~/Documents/plan.md"])

    def test_the_accounts_own_protected_folders_beside_HOMEs(self):
        docs = os.path.join(self.account, "Documents")
        os.makedirs(docs)
        plan = os.path.join(docs, "plan.md")
        with open(plan, "wb") as f:
            f.write(b"the plan\n")
        with mock.patch.object(sminos, "TCC", True), self.lookups() as seen:
            code, _, err = self.assign_("[p](%s)" % plan)
        self.assertEqual((code, self.lines(err)), (0, [not_copied(plan, self.PROTECTED)]), err)
        self.assertEqual(self.inside(seen, "Documents"), [])

    def test_a_place_the_privacy_test_withholds_is_held_by_name_and_never_looked_at(self):
        """DEVCLOUD_SEED_FILE on an external volume: the guard keeps its name and asks nothing of it."""
        self.put("a.md", b"a")
        self.body("[a](a.md) [s](/Volumes/Ext/seed.json)")
        with mock.patch.object(sminos, "TCC", True), self.lookups() as seen:
            code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", "body.md",
                                     env={"DEVCLOUD_SEED_FILE": "/Volumes/Ext/seed.json"})
        self.assertEqual(code, 0, err)
        self.assertEqual([r["path"] for r in self.task()["links"]], ["a.md"])
        self.assertEqual(self.lines(err)[1:], [not_copied("/Volumes/Ext/seed.json", self.NEVER)])
        self.assertEqual([x for x in seen if x.startswith("/Volumes/")], [], "nothing on the volume")

    def test_a_path_names_what_the_system_would_name(self):
        """No part is erased: a file with a trailing slash, a missing directory before `..`; a chain of links is
        followed, and a loop of them stops."""
        self.put("README.md", b"readme\n")
        os.symlink("b.md", os.path.join(self.src, "a.md"))
        os.symlink("sub/c.md", os.path.join(self.src, "b.md"))
        os.makedirs(os.path.join(self.src, "sub"))
        os.symlink("../README.md", os.path.join(self.src, "sub", "c.md"))
        os.symlink("y.md", os.path.join(self.src, "x.md"))
        os.symlink("x.md", os.path.join(self.src, "y.md"))
        code, _, err = self.assign_("[s](README.md/) [p](absent/../README.md) [c](a.md) [l](x.md)")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["path"] for r in self.task()["links"]], ["a.md"])
        unread = "it could not be read (%s)"
        self.assertEqual(self.lines(err)[1:], [not_copied("README.md/", unread % "Not a directory"),
                                               not_copied("absent/../README.md", unread % "No such file or directory"),
                                               not_copied("x.md", unread % "Too many levels of symbolic links")])

    def test_a_credentials_file_is_held_by_identity_wherever_it_points(self):
        """~/.claude/.credentials.json a link to a file of another name, and CLAUDE_CONFIG_DIR's likewise: a link to
        that file by its own name is refused."""
        vault = os.path.join(self.src, "vault")
        os.makedirs(vault)
        for n in ("token.json", "other.json"):
            with open(os.path.join(vault, n), "wb") as f:
                f.write(n.encode())
        os.makedirs(os.path.join(self.hhome, ".claude"), exist_ok=True)
        os.symlink(os.path.join(vault, "token.json"), os.path.join(self.hhome, ".claude", ".credentials.json"))
        config = os.path.join(self.home, "engine-config")
        os.makedirs(config)
        os.symlink(os.path.join(vault, "other.json"), os.path.join(config, ".credentials.json"))
        self.body("[t](vault/token.json) [o](vault/other.json)")
        code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", "body.md",
                                 env={"CLAUDE_CONFIG_DIR": config})
        self.assertEqual(code, 0, err)
        self.assertNotIn("links", self.task())
        self.assertEqual(self.lines(err), [not_copied("vault/token.json", self.NEVER),
                                           not_copied("vault/other.json", self.NEVER)])

    def test_a_relative_sminos_home_is_the_stores_from_the_working_directory(self):
        self.assign_("first")
        root = os.environ["SMINOS_HOME"]
        parent, name = os.path.split(root)
        state = os.path.join(root, "tasks", "state.json")
        body = self.put("body.md", ("[s](%s)" % state).encode())
        code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", body, cwd=parent,
                                 env={"SMINOS_HOME": name})
        self.assertEqual((code, self.lines(err)), (0, [not_copied(state, self.NEVER)]), err)
        self.assertNotIn("links", self.task("t2"))

    def test_a_configured_path_is_resolved_as_its_reader_resolves_it(self):
        """DEVCLOUD_SEED_FILE and CLAUDE_CONFIG_DIR relative, through a link and then `..`: the file they name is
        the one beside the link's destination, not the one the spelling names by collapsing `..`."""
        far = os.path.join(self.src, "far", "sub")
        os.makedirs(far)
        os.symlink(far, os.path.join(self.src, "linkdir"))
        self.put("far/seed.json", b"the seed")
        self.put("seed.json", b"a file of the same name, by the spelling")
        self.put("vault/x.json", b"a token")
        os.symlink(os.path.join(self.src, "vault", "x.json"), os.path.join(self.src, "far", ".credentials.json"))
        self.body("[f](far/seed.json) [l](seed.json) [x](vault/x.json)")
        code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", "body.md",
                                 env={"DEVCLOUD_SEED_FILE": "linkdir/../seed.json", "CLAUDE_CONFIG_DIR": "linkdir/.."})
        self.assertEqual(code, 0, err)
        self.assertEqual([r["path"] for r in self.task()["links"]], ["seed.json"])
        self.assertEqual(self.lines(err)[1:], [not_copied("far/seed.json", self.NEVER),
                                               not_copied("vault/x.json", self.NEVER)])

    def test_a_home_inside_a_protected_folder_is_not_looked_up(self):
        """$HOME inside the account's Documents: the homes are resolved under the test of the homes as named, so
        nothing there is looked at, and a link elsewhere is copied."""
        inner = os.path.join(self.account, "Documents", "h")
        os.makedirs(inner)
        self.put("a.md", b"a")
        self.body("[a](a.md)")
        with mock.patch.object(sminos, "TCC", True), self.lookups(worker=True) as seen:
            code, _, err = self.run_("assign", "--class", "needed", "--title", "t", "--body-file", "body.md",
                                     env={"HOME": inner})
        self.assertEqual(code, 0, err)
        self.assertEqual([r["path"] for r in self.task()["links"]], ["a.md"])
        self.assertEqual(self.inside(seen, "Documents"), [], "nothing in the account's Documents looked up")

    def test_a_working_directory_gone_fails_only_the_links_that_need_it(self):
        absolute = self.put("abs.md", b"absolute\n")
        gone = os.path.join(self.home, "gone")
        os.makedirs(gone)
        was = os.getcwd()
        os.chdir(gone)
        os.rmdir(gone)
        try:
            code, out, err = self.t("assign", "--class", "needed", "--title", "t", "--body-file", "-",
                                    session=self.sid, stdin="[a](%s) [r](rel.md)" % absolute)
        finally:
            os.chdir(was)
        self.assertEqual((code, out), (0, 't1 needed "t"\n'), err)
        self.assertEqual([r["path"] for r in self.task()["links"]], [absolute])
        self.assertEqual(self.lines(err)[1:], [not_copied("rel.md", "it could not be read (No such file or "
                                                                    "directory)")])


class Refusals(Linking):
    def same_output_without(self, text, link, *more):
        """The command with `text`, and again over a fresh machine with `link` taken out: (stderr, stdout) of the
        first, after holding its stdout and exit to the second's."""
        code, out, err = self.assign_(text, *more)
        self.assertEqual(code, 0, err)
        state = self.task()
        self.fresh()
        code2, out2, err2 = self.assign_(text.replace(link, ""), *more)
        self.assertEqual((code2, out2), (0, out))
        self.assertEqual(state["body"], text)
        return err

    def test_each_refusal_has_its_line_the_task_is_assigned_and_standard_output_is_as_without_it(self):
        def fifo(p):
            os.mkfifo(p)

        def folder(p):
            os.makedirs(p)

        def unreadable(p):
            with open(p, "wb") as f:
                f.write(b"x")
            os.chmod(p, 0)
        cases = [("build/", folder, "it is a folder"),
                 ("gone.md", None, "it could not be read (No such file or directory)"),
                 ("pipe", fifo, "it is no regular file")]
        if os.geteuid() != 0:
            cases.append(("locked.md", unreadable, "it could not be read (Permission denied)"))
        for path, make, why in cases:
            with self.subTest(path=path):
                self.fresh()
                if make:
                    make(os.path.join(self.src, path.rstrip("/")))
                link = " [x](%s)" % path
                err = self.same_output_without("Read." + link, link)
                self.assertEqual(self.lines(err), [not_copied(path, why)])

    def test_each_never_place_and_name(self):
        places = [".ssh/config", ".gnupg/k", ".aws/credentials", ".azure/a", ".kube/config", ".config/gcloud/c",
                  ".config/gh/hosts.yml", ".config/hcloud/cli.toml", ".config/op/config", ".config/devcloud/x",
                  "Library/Keychains/login.keychain-db", ".docker/config.json", ".codex/auth.json",
                  ".claude/.credentials.json", ".local/state/devcloud/gce/gcloud/credentials.db"]
        names = [".env", ".env.production", ".netrc", ".pgpass", ".git-credentials", ".npmrc", "a.pem", "a.key",
                 "a.p12", "a.pfx", "x.keychain-db", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "id_rsa.bak"]
        for p in places:
            self.at_home(p)
        for n in names:
            self.put(n, b"k")
        text = " ".join("[a](~/%s)" % p for p in places) + " " + " ".join("[b](%s)" % n for n in names)
        code, out, err = self.assign_(text)
        self.assertEqual((code, out), (0, 't1 needed "Read it"\n'), err)
        self.assertNotIn("links", self.task())
        never = "the board never copies from there"
        self.assertEqual(self.lines(err), [not_copied("~/" + p, never) for p in places] +
                         [not_copied(n, never) for n in names])

    def test_the_21st_and_22nd_of_a_body_and_the_9th_of_a_comment(self):
        for i in range(22):
            self.put("f%02d.md" % i, ("file %d\n" % i).encode())
        code, _, err = self.assign_(" ".join("[f](f%02d.md)" % i for i in range(22)))
        self.assertEqual(len(self.task()["links"]), 20)
        self.assertEqual(self.lines(err)[1:], [not_copied("f%02d.md" % i, "a body carries at most 20 copies")
                                               for i in (20, 21)])
        code, out, err = self.run_("comment", "t1", " ".join("[f](f%02d.md)" % i for i in range(9)))
        self.assertEqual((code, out), (0, "t1 comment 1\n"), err)
        self.assertEqual(len(self.task()["comments"][0]["links"]), 8)
        self.assertEqual(self.lines(err)[1:], [not_copied("f08.md", "a comment carries at most 8 copies")])

    def test_a_publish_that_fails_gives_its_place_to_the_next_copy(self):
        names = ["f%02d.md" % i for i in range(21)]
        for n in names:
            self.put(n, n.encode())
        os.makedirs(self.linked_path(b"f00.md"))
        code, _, err = self.assign_(" ".join("[f](%s)" % n for n in names))
        self.assertEqual(code, 0, err)
        self.assertEqual([r["path"] for r in self.task()["links"]], names[1:])
        self.assertEqual(self.lines(err)[1:], [not_copied("f00.md", "its copy could not be kept")])

    def test_a_store_whose_files_would_pass_2_gib(self):
        self.put("a.md", b"0123456789")
        with mock.patch.object(files, "FILES_MAX_BYTES", 5):
            code, out, err = self.assign_("[a](a.md)")
        self.assertEqual((code, out), (0, 't1 needed "Read it"\n'), err)
        self.assertEqual(self.lines(err), [not_copied("a.md", "the board's files are full")])
        self.assertNotIn("links", self.task())

    def test_three_links_three_records_in_order_at_the_steps_time(self):
        for n in ("c.md", "a.md", "b.md"):
            self.put(n, n.encode())
        with mock.patch.object(tasks, "clock", return_value=1764259200.0):
            self.assign_("[c](c.md) [a](a.md#L2) ![b](b.md)")
        self.assertEqual([(r["path"], r["at"]) for r in self.task()["links"]],
                         [(n, "2025-11-27T16:00:00.000Z") for n in ("c.md", "a.md", "b.md")])

    def test_no_link_writes_no_member_and_a_refused_assign_copies_nothing(self):
        self.assign_("no link here")
        self.assertNotIn("links", self.task())
        self.put("a.md", b"a")
        self.body("[a](a.md)")
        code, out, err = self.run_("assign", "--class", "needed", "--title", "x" * 201, "--body-file", "body.md")
        self.assertEqual((code, out, self.lines(err)), (2, "", []))
        self.assertEqual(self.linked_held(), [])
        self.assertFalse([n for n in self.held() if n.startswith(".tmp-")])


class Placed(Linking):
    def test_an_attached_files_image_is_never_called_missing(self):
        shot = self.put("shots/console.png", blob(more=b"console"))
        code, _, err = self.assign_("![the console](console.png)", "--attach", shot)
        self.assertEqual((code, self.lines(err)), (0, []), err)
        self.assertNotIn("links", self.task())

    def test_a_comment_places_nothing_by_a_last_part(self):
        self.assign_("x")
        self.put("console.png", blob(more=b"c"))
        code, _, err = self.run_("comment", "t1", "![c](shots/console.png)", "--attach", "console.png")
        self.assertEqual(self.lines(err), [not_copied("shots/console.png",
                                                      "it could not be read (No such file or directory)")])

    def test_a_link_with_a_line_suffix_beside_an_attached_file(self):
        shot = self.put("shots/console.png", blob(more=b"console"))
        code, _, err = self.assign_("[the log](console.png#L3)", "--attach", shot)
        self.assertEqual(self.lines(err), [not_copied("console.png",
                                                      "it could not be read (No such file or directory)")])

    def test_a_revise_that_detaches_the_file(self):
        shot = self.put("shots/console.png", blob(more=b"console"))
        self.assign_("x", "--attach", shot)
        self.body("![c](console.png)")
        code, _, err = self.run_("revise", "t1", "--body-file", "body.md", "--detach", "console.png")
        self.assertEqual(self.lines(err), [not_copied("console.png",
                                                      "it could not be read (No such file or directory)")])

    def test_a_link_that_names_an_attached_file_and_can_be_read_is_copied(self):
        shot = self.put("console.png", blob(more=b"console"))
        self.assign_("![c](console.png)", "--attach", shot)
        self.assertEqual(self.task()["links"][0]["path"], "console.png")
        self.assertEqual(sorted(self.held()), sorted([sha(blob(more=b"console")) + ".png",
                                                      sha(blob(more=b"console")) + ".linked"]))

    def test_every_use_decides_the_silence(self):
        shot = self.put("shots/x.png", blob(more=b"x"))
        code, _, err = self.assign_("![placed](x.png) [download](x.png#L1)", "--attach", shot)
        self.assertEqual(self.lines(err), [not_copied("x.png", "it could not be read (No such file or directory)")])
        self.fresh()
        shot = self.put("shots/x.png", blob(more=b"x"))
        code, _, err = self.assign_("![placed](x.png) and again ![placed](./x.png)", "--attach", shot)
        self.assertEqual(self.lines(err), [])


class Revise(Linking):
    def twenty_gone(self):
        for i in range(20):
            self.put("f%02d.md" % i, ("file %d\n" % i).encode())
        self.assign_(" ".join("[f](f%02d.md)" % i for i in range(20)))
        for i in range(20):
            os.unlink(os.path.join(self.src, "f%02d.md" % i))
        self.put("new.md", b"new\n")
        return [r for r in self.task()["links"]]

    def test_a_revise_holds_20_the_kept_first(self):
        held = self.twenty_gone()
        self.body(" ".join("[f](f%02d.md)" % i for i in range(20)) + " [n](new.md)")
        code, _, err = self.run_("revise", "t1", "--body-file", "body.md")
        self.assertEqual(self.task()["links"], held)
        self.assertEqual(self.lines(err)[-1], not_copied("new.md", "a body carries at most 20 copies"))
        self.assertNotIn(sha(b"new\n") + ".linked", self.held(), "the copy past the count is discarded")

    def test_a_revise_holds_20_the_new_first(self):
        held = self.twenty_gone()
        self.body("[n](new.md) " + " ".join("[f](f%02d.md)" % i for i in range(20)))
        code, _, err = self.run_("revise", "t1", "--body-file", "body.md")
        got = self.task()["links"]
        self.assertEqual([r["path"] for r in got], ["new.md"] + [r["path"] for r in held[:19]])
        self.assertEqual(got[1:], held[:19])
        self.assertEqual(self.lines(err)[-1], not_copied("f19.md", "a body carries at most 20 copies"))

    def test_what_a_revise_keeps_and_what_it_removes(self):
        self.put("a.md", b"a\n")
        self.put("b.md", b"b\n")
        self.at_home(".ssh/k", b"k")
        with mock.patch.object(tasks, "clock", return_value=1764259200.0):
            self.assign_("[a](a.md) [b](b.md)")
        before = self.task()["links"]
        os.unlink(os.path.join(self.src, "a.md"))
        os.unlink(os.path.join(self.src, "b.md"))
        os.makedirs(os.path.join(self.src, "b.md"))
        self.body("[a](a.md) [b](b.md)")
        code, out, err = self.run_("revise", "t1", "--body-file", "body.md")
        self.assertEqual(out, "t1 revision 2\n")
        self.assertEqual(self.task()["links"], before[:1], "the gone file's kept; the folder's not")
        self.assertTrue(self.lines(err)[0].startswith("linked: kept the copy of a.md made "), err)
        self.body("no links now")
        self.run_("revise", "t1", "--body-file", "body.md")
        self.assertNotIn("links", self.task())
        self.assertEqual(self.task()["revision"], 3)

    def test_a_revise_with_no_body_leaves_links_byte_for_byte(self):
        self.put("a.md", b"a\n")
        self.assign_("[a](a.md)")
        before = json.dumps(self.task()["links"])
        os.unlink(os.path.join(self.src, "a.md"))
        code, _, err = self.run_("revise", "t1", "--title", "Another")
        self.assertEqual((json.dumps(self.task()["links"]), self.lines(err), self.task()["revision"]),
                         (before, [], 2))

    def test_a_never_copied_path_keeps_no_earlier_record(self):
        p = self.put("notes.md", b"n\n")
        self.assign_("[n](%s)" % p)
        shutil.move(p, self.at_home(".ssh/notes.md"))
        os.symlink(os.path.join(self.hhome, ".ssh", "notes.md"), p)
        self.body("[n](%s)" % p)
        self.run_("revise", "t1", "--body-file", "body.md")
        self.assertNotIn("links", self.task())


class Room(Linking):
    def test_a_replace_that_fails_for_room_is_made_again_without_the_copies(self):
        self.put("a.md", b"a\n")
        self.put("b.md", b"b\n")
        self.put("young.md", b"held before\n")
        self.assign_("[y](young.md)")
        young = self.linked_path(b"held before\n")
        self.age(young, 2)
        real = tasks._replace
        failed = []

        def once(state):
            if not failed:
                failed.append(1)
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(state)
        self.body("[a](a.md) [b](b.md) [y](young.md)")
        with mock.patch.object(tasks, "_replace", side_effect=once):
            code, out, err = self.run_("assign", "--class", "needed", "--title", "two", "--body-file", "body.md")
        self.assertEqual((code, out), (0, 't2 needed "two"\n'), err)
        self.assertNotIn("links", self.task("t2"))
        self.assertEqual(self.lines(err), [not_copied(p, "its copy could not be kept")
                                           for p in ("a.md", "b.md", "young.md")])
        self.assertEqual(self.linked_held(), [sha(b"held before\n") + ".linked"], "only the one made young stays")
        self.assertLess(time.time() - os.stat(young).st_mtime, 60, "made young by the first attempt")

    def test_a_retry_for_room_takes_every_temporary_file_away_first(self):
        """A revise whose 20 are filled by kept records holds a copy it does not publish: before the step is made
        again, its temporary file is gone too, so the second attempt has its room."""
        for i in range(20):
            self.put("f%02d.md" % i, b"f%02d" % i)
        self.assign_(" ".join("[f](f%02d.md)" % i for i in range(20)))
        for i in range(20):
            os.unlink(os.path.join(self.src, "f%02d.md" % i))
        self.put("new.md", b"new\n")
        held = self.task()["links"]
        real = tasks._replace
        seen = []

        def once(state):
            if not seen:
                seen.append([n for n in self.held() if n.startswith(".tmp-")])
                raise OSError(errno.ENOSPC, "No space left on device")
            seen.append([n for n in self.held() if n.startswith(".tmp-")])
            return real(state)
        self.body(" ".join("[f](f%02d.md)" % i for i in range(20)) + " [n](new.md)")
        with mock.patch.object(tasks, "_replace", side_effect=once):
            code, out, err = self.run_("revise", "t1", "--body-file", "body.md")
        self.assertEqual((code, out), (0, "t1 revision 2\n"), err)
        self.assertEqual(len(seen[0]), 1, "the first attempt held the new copy's temporary file")
        self.assertEqual(seen[1], [], "the second attempt holds none")
        self.assertEqual(self.task()["links"], held)

    def test_a_copy_that_cannot_be_written_is_kept_not_and_keeps_no_earlier_record(self):
        self.put("a.md", b"a\n")
        self.assign_("[a](a.md)")
        os.unlink(os.path.join(self.src, "a.md"))
        self.put("a.md", b"a, changed\n")
        self.body("[a](a.md)")
        with mock.patch.object(files, "copy", side_effect=OSError(errno.EIO, "I/O error")):
            code, _, err = self.run_("revise", "t1", "--body-file", "body.md")
        self.assertEqual((code, self.lines(err)), (0, [not_copied("a.md", "its copy could not be kept")]))
        self.assertNotIn("links", self.task())


class Alone(Linking):
    def test_one_link_fails_alone(self):
        for n in ("a.md", "b.md", "c.md"):
            self.put(n, n.encode())
        os.makedirs(self.linked_path(b"b.md"))
        code, out, err = self.assign_("[a](a.md) [b](b.md) [c](c.md)")
        self.assertEqual((code, out), (0, 't1 needed "Read it"\n'), err)
        self.assertEqual([r["path"] for r in self.task()["links"]], ["a.md", "c.md"])
        self.assertEqual(self.lines(err), ["linked: copied a.md (4 bytes), c.md (4 bytes)",
                                           not_copied("b.md", "its copy could not be kept")])
        self.assertFalse([n for n in self.held() if n.startswith(".tmp-")])

    def test_bytes_held_as_an_attached_file_are_also_held_as_linked(self):
        data = blob(more=b"both")
        self.stage(data)
        self.put("shot.png", data)
        self.assign_("![s](shot.png)")
        self.assertEqual(sorted(self.held()), sorted([sha(data) + ".png", sha(data) + ".linked"]))


class Deadline(Linking):
    def test_a_stalled_read_is_out_of_time_and_its_late_copy_discarded(self):
        for n in ("a.md", "b.md"):
            self.put(n, n.encode())
        release, discarded = threading.Event(), threading.Event()
        real, real_discard = tasks._copy_link, files.Copy.discard

        def stalled(lk, *a):
            if lk.path == "a.md":
                release.wait(10)
            real(lk, *a)

        def discard(c):
            real_discard(c)
            discarded.set()     # the worker's own discard of its late copy: the last thing it does
        began = time.monotonic()
        with mock.patch.object(tasks, "LINK_BY", 1), mock.patch.object(tasks, "_copy_link", side_effect=stalled), \
                mock.patch.object(files.Copy, "discard", discard):
            code, out, err = self.assign_("[a](a.md) [b](b.md)")
            took = time.monotonic() - began
            release.set()
            self.assertTrue(discarded.wait(10))
        self.assertEqual((code, out), (0, 't1 needed "Read it"\n'), err)
        self.assertLess(took, 5)
        self.assertNotIn("links", self.task())
        self.assertEqual(self.lines(err), [not_copied(p, "the copying ran out of time") for p in ("a.md", "b.md")])
        self.assertEqual(self.linked_held(), [], "the late copy is never under a .linked name")
        self.assertFalse([n for n in self.held() if n.startswith(".tmp-")], "and its temporary file is gone")

    def test_a_command_whose_own_work_took_the_budget_opens_no_link(self):
        self.put("a.md", b"a")
        opened = []
        real = tasks.attach_copies

        def slow(*a):
            time.sleep(1.2)
            return real(*a)
        with mock.patch.object(tasks, "LINK_BY", 1), mock.patch.object(tasks, "attach_copies", side_effect=slow), \
                mock.patch.object(tasks, "_link_seam", side_effect=lambda *a: opened.append(a)):
            code, out, err = self.assign_("[a](a.md)")
        self.assertEqual((code, opened), (0, []), err)
        self.assertEqual(self.lines(err), [not_copied("a.md", "the copying ran out of time")])

    def test_through_the_task_front_a_link_stalled_20_s_still_assigns(self):
        """The `task` plugin's front, its 30 s bound as it ships, over a sminos whose first link's open stalls 20 s:
        the command returns at its 15 s and the task is assigned."""
        self.put("a.md", b"a")
        self.body("[a](a.md)")
        shim = os.path.join(self.home, "sminos-shim")
        with open(shim, "w") as f:
            f.write("#!%s\nimport sys, time\nsys.path.insert(0, %r)\nimport sminos\ntasks = sminos.tasks_module()\n"
                    "tasks._link_seam = lambda point, path: time.sleep(20)\nsminos.main()\n"
                    % (sys.executable, os.path.dirname(tasks.__file__)))
        os.chmod(shim, 0o755)
        env = {k: v for k, v in os.environ.items()}
        env.update(TASK_SMINOS=shim, CLAUDE_CODE_SESSION_ID=self.sid)
        began = time.monotonic()
        got = subprocess.run([sys.executable, "-B", os.path.join(REPO, "task", "cli", "main.py"), "assign-human",
                              "--class", "needed", "--title", "Read it", "--body-file", "body.md"],
                             cwd=self.src, env=env, capture_output=True, text=True, timeout=60)
        took = time.monotonic() - began
        self.assertEqual((got.returncode, got.stdout), (0, 't1 needed "Read it"\n'), got.stderr)
        self.assertIn(not_copied("a.md", "the copying ran out of time"), got.stderr)
        self.assertLess(took, 25)
        self.assertEqual(self.task()["title"], "Read it")


class Words(Linking):
    def test_an_agents_comment_and_a_sessions_reopen_carry_their_records(self):
        self.put("run.log", b"run 1\n")
        self.assign_("x")
        code, _, err = self.run_("comment", "t1", "[log](run.log)")
        self.assertEqual(self.task()["comments"][0]["links"][0]["path"], "run.log")
        self.done("t1")
        self.put("run2.log", b"run 2\n")
        code, out, err = self.run_("reopen", "t1", "--comment", "again: [log](run2.log)")
        self.assertEqual((code, out), (0, "t1 reopened: revision 2\n"), err)
        self.assertEqual(self.task()["comments"][-1]["links"][0]["path"], "run2.log")

    def test_the_humans_comment_copies_nothing_and_says_nothing(self):
        self.put("a.md", b"a")
        self.assign_("x")
        code, out, err = self.run_("comment", "t1", "see [a](a.md)", session=False)
        self.assertEqual((code, self.lines(err)), (0, []), err)
        self.assertNotIn("links", self.task()["comments"][0])
        self.assertEqual(self.linked_held(), [])

    def test_a_sessions_done_and_a_withdrawal_carry_no_copy_and_say_so(self):
        self.put("a.md", b"a")
        self.assign_("x")
        self.assign_("y")
        code, out, err = self.run_("done", "t1", "--note", "see [a](a.md) and [b](b.md) and [a](a.md#L2)")
        self.assertEqual((code, out), (0, "t1 done\n"), err)
        self.assertEqual(self.lines(err), ["linked: a note carries no copy of %s: a file the human should open goes "
                                           "in a comment" % p for p in ("a.md", "b.md")])
        code, out, err = self.run_("withdraw", "t2", "--reason", "it is in [a](a.md)")
        self.assertEqual((code, out), (0, "t2 withdrawn\n"), err)
        self.assertEqual(len(self.lines(err)), 1)
        self.assertEqual(self.linked_held(), [])

    def test_the_help_says_a_linked_file_is_copied(self):
        for verb in ("assign", "revise", "comment"):
            code, out, err = self.run_(verb, "--help")
            self.assertIn("a file it links by a path is copied to the board", " ".join(out.split()), verb)


class BrokenErr(io.StringIO):
    """A standard error that cannot be written (a closed pipe)."""

    def write(self, s):
        raise OSError(errno.EPIPE, "Broken pipe")

    def flush(self):
        raise OSError(errno.EPIPE, "Broken pipe")


class Diagnostics(Linking):
    def broken(self, *argv, session):
        out, was = io.StringIO(), os.getcwd()
        os.chdir(self.src)
        try:
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": session}), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(BrokenErr()):
                sminos.forget_caches()
                try:
                    sminos.main(["task"] + list(argv))
                    code = 0
                except SystemExit as e:
                    code = e.code or 0
                finally:
                    sminos.forget_caches()
        finally:
            os.chdir(was)
        return code, out.getvalue()

    def test_a_standard_error_that_cannot_be_written_changes_nothing(self):
        """§49's lines are diagnostics: after the step and its settlement, and best-effort. A session's done and
        reopen of another session's task still settle their notice, and a command with nothing to say says nothing."""
        self.put("a.md", b"a")
        self.assign_("no link here", session=sid_())
        settled, real = [], tasks.settle_made

        def settle(*a, **k):
            settled.append(a[1])
            return real(*a, **k)
        with mock.patch.object(tasks, "settle_made", side_effect=settle):
            self.assertEqual(self.broken("done", "t1", "--note", "see [a](a.md)", session=self.sid), (0, "t1 done\n"))
            self.assertEqual(settled, ["t1"])
            code, out = self.broken("reopen", "t1", "--comment", "again: [a](a.md)", session=self.sid)
            self.assertEqual((code, settled), (0, ["t1", "t1"]))
            self.assertTrue(out.startswith("t1 reopened: revision "), out)
        self.assertEqual(self.task()["comments"][-1]["links"][0]["path"], "a.md")
        self.assertEqual(self.broken("comment", "t1", "no link", session=self.sid), (0, "t1 comment 2\n"))

    def test_a_standard_error_closed_from_the_start(self):
        """fd 2 closed when the command began: sys.stderr is None, and the lines are not written."""
        self.put("a.md", b"a")
        out = io.StringIO()
        was = os.getcwd()
        os.chdir(self.src)
        try:
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": self.sid}), \
                    contextlib.redirect_stdout(out), mock.patch.object(sys, "stderr", None), \
                    mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"see [a](a.md)"))):
                sminos.forget_caches()
                try:
                    sminos.main(["task", "assign", "--class", "needed", "--title", "t", "--body-file", "-"])
                    code = 0
                except SystemExit as e:
                    code = e.code or 0
                finally:
                    sminos.forget_caches()
        finally:
            os.chdir(was)
        self.assertEqual((code, out.getvalue()), (0, 't1 needed "t"\n'))
        self.assertEqual([r["path"] for r in self.task()["links"]], ["a.md"])


class Readers(Linking):
    def test_every_reader_says_the_links_version_and_links_everywhere(self):
        self.put("a.md", b"a")
        self.assign_("[a](a.md)")
        self.run_("comment", "t1", "no link")
        self.human(self.line("comment", text="a word"))
        listed = json.loads(self.ok("list", "--json"))
        shown = json.loads(self.ok("show", "t1", "--json"))
        self.assertEqual((listed["set"], shown["set"]), (11, 11))
        for t in (listed["tasks"][0], shown["task"]):
            self.assertEqual([r["path"] for r in t["links"]], ["a.md"])
            self.assertEqual([c["links"] for c in t["comments"]], [[], []])

    def test_an_entry_that_does_not_read_is_left_out_and_the_store_unchanged(self):
        self.put("a.md", b"a")
        self.assign_("[a](a.md)")
        s = self.state()
        good = s["tasks"]["t1"]["links"][0]
        bad = [dict(good, kind="text/html"), dict(good, path="p" * 1025), {k: v for k, v in good.items() if k != "at"},
               dict(good, path="a\nb"), dict(good, bytes=-1), "x",
               # a time of the store's form that the calendar does not have: February 31, a 61st second
               dict(good, path="feb.md", at="2026-02-31T10:00:00.000Z"),
               dict(good, path="sec.md", at="2026-11-27T10:00:61.000Z")]
        s["tasks"]["t1"]["links"] = [good] + bad
        self.write_state(s)
        raw = self.raw()
        shown = json.loads(self.ok("show", "t1", "--json"))["task"]
        self.assertEqual(shown["links"], [good])
        text = self.ok("show", "t1", session=self.sid)
        self.assertEqual(text.count("text/plain"), 1)
        self.assertEqual(self.raw(), raw)
        # a revise over such a record, its file not there: nothing kept of it, and the line of a file not read
        self.body("[f](feb.md)")
        code, _, err = self.run_("revise", "t1", "--body-file", "body.md")
        self.assertEqual(code, 0, err)
        self.assertNotIn("links", self.task())
        self.assertEqual(len(self.lines(err)), 1, err)
        self.assertIn("could not be read", err)

    def test_show_prints_each_copy_with_its_path_and_file_its_bytes(self):
        self.put("a.md", b"the a file\n")
        self.put("run.log", b"the log\n")
        self.assign_("[a](a.md)")
        self.run_("comment", "t1", "[log](run.log)")
        text = self.ok("show", "t1", session=self.sid)
        lines = text.splitlines()
        at = lines.index("  linked")
        self.assertTrue(lines[at + 1].startswith("    a.md  text/plain  11 bytes  copied "), text)
        path = lines[at + 1].split("  ")[-1]
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"the a file\n")
        [under] = [x for x in lines if x.startswith("    linked  run.log  text/plain  8 bytes  copied ")]
        self.assertTrue(under.endswith(self.linked_path(b"the log\n")))

    def test_file_prints_a_linked_copys_bytes_once_and_refuses_neither(self):
        data = blob(more=b"both")
        self.stage(data)
        self.put("s.png", data)
        self.put("t.md", b"text\n")
        self.assign_("![s](s.png) [t](t.md)")
        got = subprocess.run([sys.executable, "-B", os.path.join(os.path.dirname(tasks.__file__), "sminos.py"),
                              "task", "file", sha(b"text\n")], capture_output=True)
        self.assertEqual((got.returncode, got.stdout), (0, b"text\n"), got.stderr)
        got = subprocess.run([sys.executable, "-B", os.path.join(os.path.dirname(tasks.__file__), "sminos.py"),
                              "task", "file", sha(data)], capture_output=True)
        self.assertEqual(got.stdout, data)
        code, out, err = self.t("file", "e" * 64)
        self.assertEqual(code, 3, err)


class Sweep(Linking):
    def later(self, seconds):
        real = time.time
        p = mock.patch.object(tasks, "clock", side_effect=lambda: real() + seconds)
        p.start()
        self.addCleanup(p.stop)

    def test_what_a_links_list_names_stays_and_the_rest_goes_a_day_later(self):
        for n in ("task.md", "comment.md", "old.md", "young.md"):
            self.put(n, n.encode())
        self.assign_("[t](task.md) [o](old.md) [y](young.md)")
        self.run_("comment", "t1", "[c](comment.md)")
        self.body("[t](task.md)")
        self.run_("revise", "t1", "--body-file", "body.md")
        for n in ("task.md", "comment.md", "old.md"):
            self.age(self.linked_path(n.encode()), 2)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.linked_held(), sorted(sha(n.encode()) + ".linked"
                                                    for n in ("task.md", "comment.md", "young.md")))

    def test_a_task_removed_takes_its_linked_copies(self):
        self.put("a.md", b"a")
        self.assign_("[a](a.md)")
        self.done("t1")
        self.human({"v": 1, "key": str(__import__("uuid").uuid4()), "act": "shown", "task": "t1",
                    "session": self.sid, "keys": ["t1.1"]})
        self.age(self.linked_path(b"a"), 2)
        self.later(31 * DAY)
        self.assertEqual(tasks.hourly(), [])
        self.assertEqual(self.state()["tasks"], {})
        self.assertEqual(self.linked_held(), [])

    def test_a_linked_copy_and_a_file_of_equal_bytes_are_each_kept_by_their_own_list(self):
        data = blob(more=b"equal")
        shot = self.put("shot.png", data)
        self.assign_("![s](shot.png)", "--attach", shot)
        self.body("no link")
        self.run_("revise", "t1", "--body-file", "body.md")
        for n in self.held():
            self.age(os.path.join(self.fdir(), n), 2)
        tasks.hourly()
        self.assertEqual(self.held(), [sha(data) + ".png"])
        self.fresh()
        shot = self.put("shot.png", data)
        self.assign_("![s](shot.png)", "--attach", shot)
        self.run_("revise", "t1", "--detach", "shot.png")
        for n in self.held():
            self.age(os.path.join(self.fdir(), n), 2)
        tasks.hourly()
        self.assertEqual(self.held(), [sha(data) + ".linked"])

    def test_an_older_daemon_removes_no_linked_copy(self):
        old = old_sminos(self)
        self.put("a.md", b"a")
        self.assign_("[a](a.md)")
        self.body("no link")
        self.run_("revise", "t1", "--body-file", "body.md")
        self.age(self.linked_path(b"a"), 2)
        got = subprocess.run([sys.executable, "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import sminos; "
                              "print(sminos.sibling_module('sminos_tasks').hourly())", old],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual((got.returncode, got.stdout.strip()), (0, "[]"), got.stderr)
        self.assertEqual(self.linked_held(), [sha(b"a") + ".linked"])


class Descriptors(Linking):
    def swap(self):
        other = os.path.join(self.home, "other")
        os.makedirs(other, exist_ok=True)
        for n in os.listdir(self.fdir()):
            with open(os.path.join(other, n), "wb") as f:
                f.write(b"OTHER")
            self.age(os.path.join(other, n), 2)
        os.rename(self.fdir(), os.path.join(self.home, "moved"))
        os.symlink(other, self.fdir())
        return other

    def test_a_swap_in_a_read_a_publish_and_the_sweep(self):
        self.put("a.md", b"the real bytes\n")
        self.assign_("[a](a.md)")
        fid = sha(b"the real bytes\n")
        got = []
        with mock.patch.object(files, "_seam", side_effect=lambda p: got.append(self.swap()) if p == "opened"
                               and not got else None):
            read = files.read_file(fid)
        self.assertIn(read, (b"the real bytes\n", None))
        self.fresh()
        self.put("a.md", b"first\n")
        self.assign_("[a](a.md)")
        self.put("b.md", b"second\n")
        other = []

        def seam(point):
            if point == "publishing" and not other:
                d = self.swap()
                other.append((d, sorted(os.listdir(d))))
        with mock.patch.object(files, "_seam", side_effect=seam):
            code, _, err = self.assign_("[b](b.md)")
        self.assertEqual(code, 0, err)
        d, then = other[0]
        self.assertEqual(sorted(os.listdir(d)), then, "nothing written into the other directory")
        self.fresh()
        self.put("a.md", b"old\n")
        self.assign_("[a](a.md)")
        self.body("none")
        self.run_("revise", "t1", "--body-file", "body.md")
        self.age(self.linked_path(b"old\n"), 2)
        swept = []
        with mock.patch.object(files, "_seam", side_effect=lambda p: swept.append(self.swap()) if p == "sweep"
                               and not swept else None):
            tasks.hourly()
        self.assertIn(sha(b"old\n") + ".linked", os.listdir(swept[0]))

    def test_a_linked_files_directory_a_link_at_its_name_and_a_directory_there_are_refused(self):
        self.put("a.md", b"a\n")
        self.assign_("[a](a.md)")
        fid, p = sha(b"a\n"), self.linked_path(b"a\n")
        os.unlink(p)
        os.symlink(self.put("elsewhere", b"a\n"), p)
        self.assertEqual((files.read_file(fid), files.find_linked(fid)), (None, None), "a link at its name")
        os.unlink(p)
        os.mkdir(p)
        self.assertEqual((files.read_file(fid), files.find_linked(fid)), (None, None), "a directory at its name")
        os.rmdir(p)
        with open(p, "wb") as f:
            f.write(b"a\n")
        self.assertEqual((files.read_file(fid), files.find_linked(fid)), (b"a\n", ("text/plain", 2)))
        moved = os.path.join(self.home, "moved")
        os.rename(self.fdir(), moved)
        os.symlink(moved, self.fdir())
        self.assertEqual((files.read_file(fid), files.find_linked(fid)), (None, None), "files a link")


# ------------------------------------------------------------ an older sminos (Q.h)


def old_sminos(case):
    """OLD_SMINOS's scripts directory, taken from git into a temporary directory; the test skipped where this
    checkout's history does not hold that commit (a shallow clone)."""
    repo = subprocess.run(["git", "-C", HERE, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if repo.returncode or subprocess.run(["git", "-C", HERE, "cat-file", "-e", OLD_SMINOS + "^{commit}"],
                                         capture_output=True).returncode:
        case.skipTest("the set-10 sminos is taken from commit %s, which this checkout's history does not hold (a "
                      "shallow clone): fetch it to run this proof" % OLD_SMINOS)
    out = tempfile.mkdtemp(prefix="sminos-set10-")
    case.addCleanup(shutil.rmtree, out, True)
    scripts = "sminos/skills/sminos/scripts"
    archive = subprocess.run(["git", "-C", repo.stdout.strip(), "archive", OLD_SMINOS, scripts], capture_output=True,
                             check=True).stdout
    subprocess.run(["tar", "-x", "-C", out], input=archive, check=True)
    with open(os.path.join(out, scripts, "sminos_tasks.py")) as f:
        case.assertIn("\nSET = 10 ", f.read(), "the sminos of the set's version 10")
    return os.path.join(out, scripts)


class Older(Linking):
    def run_old(self, old, *argv, session=None):
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        got = subprocess.run([sys.executable, "-B", os.path.join(old, "sminos.py"), "task", *argv], cwd=self.src,
                             capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual((got.returncode, got.stderr), (0, ""), argv)
        return got.stdout

    def test_an_older_sminos_reads_writes_and_leaves_the_links(self):
        old = old_sminos(self)
        self.put("a.md", b"a\n")
        self.put("run.log", b"log\n")
        self.assign_("[a](a.md)")
        self.run_("comment", "t1", "[log](run.log)")
        before = self.task()
        listed = json.loads(self.run_old(old, "list", "--json"))
        self.assertEqual(listed["set"], 10)
        shown = self.run_old(old, "show", "t1", session=self.sid)
        self.assertNotIn(".linked", shown)
        self.assertNotIn("linked", shown.replace("[a](a.md)", ""))
        self.run_("comment", "t1", "a word from the human", session="")    # an outcome the asker is owed
        start = self.run_("remind", "--session", self.sid)[1]
        self.assertIn("The human acted on tasks you assigned: commented on t1.", start)
        self.assertEqual(self.run_old(old, "remind", "--session", self.sid), start, "the older start line")
        self.body("[a](a.md) and more")
        self.run_old(old, "revise", "t1", "--body-file", "body.md", session=self.sid)
        self.run_old(old, "comment", "t1", "another word", session=self.sid)
        after = self.task()
        self.assertEqual(json.dumps(after["links"]), json.dumps(before["links"]))
        self.assertEqual(json.dumps(after["comments"][0]["links"]), json.dumps(before["comments"][0]["links"]))
        self.assertEqual((after["revision"], len(after["comments"])), (2, 3), "the older writer made each step")
        sys.stdout.write("\n  older sminos (set 10, %s): list --json, show, remind, revise, comment over linked "
                         "copies: run, links kept ... " % OLD_SMINOS)


if __name__ == "__main__":
    unittest.main(verbosity=1)
