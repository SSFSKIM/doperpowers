#!/usr/bin/env python3
"""A seat's worktree, made by sminos (sminos_worktrees; the sminos agent tools
spec's B6 worktree ruling), against real git repositories:

- the path, the branch and the base are what the engine's `--worktree` gave
  (measured on 2.1.346): `<main checkout>/.claude/worktrees/<name>` from any
  worktree of the repository, `worktree-<name>` with no upstream, cut from
  origin's HEAD, else origin/main, else HEAD with no origin, or HEAD under
  `worktree.baseRef: "head"`, whichever settings layer names it;
- an existing worktree is reused as it is, and an existing branch checked
  out, never reset;
- retire removes a worktree's directory only when git status, untracked and
  ignored files included, is empty, never its branch, and leaves one that is
  dirty, has untracked or ignored files, or is locked, with a line saying so.

Run: python3 -B sminos/tests/test_worktrees.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "skills", "sminos", "scripts"))

import sminos_worktrees as wt  # noqa: E402

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], check=True, capture_output=True, text=True).stdout.strip()


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def commit(cwd, message):
    git(cwd, "commit", "-q", "--allow-empty", "-m", message)
    return git(cwd, "rev-parse", "HEAD")


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {**GIT_ENV, "CLAUDE_CONFIG_DIR": os.path.join(self.tmp, "config")})
        env.start()
        self.addCleanup(env.stop)
        os.makedirs(os.path.join(self.tmp, "config"))
        self.remote = os.path.join(self.tmp, "remote.git")
        git(self.tmp, "init", "-q", "--bare", "-b", "main", self.remote)
        self.work = os.path.join(self.tmp, "work")
        git(self.tmp, "init", "-q", "-b", "main", self.work)
        self.a = commit(self.work, "A")
        git(self.work, "remote", "add", "origin", self.remote)
        git(self.work, "push", "-q", "origin", "main")
        git(self.work, "fetch", "-q", "origin")
        self.b = commit(self.work, "B")          # local main ahead of origin
        git(self.work, "checkout", "-q", "-b", "feature")
        self.c = commit(self.work, "C")          # the checkout's HEAD

    def path(self, name):
        return os.path.join(self.work, ".claude", "worktrees", name)

    def tip(self, branch):
        return git(self.work, "rev-parse", "refs/heads/%s" % branch)


class Make(Repo):
    def test_the_engines_path_branch_and_base_from_origins_mainline_never_fetched(self):
        other = os.path.join(self.tmp, "other")
        git(self.tmp, "clone", "-q", self.remote, other)
        commit(other, "D")
        git(other, "push", "-q", "origin", "main")   # newer upstream, not fetched here
        got = wt.make(self.work, "feat x/1")
        self.assertEqual(got, self.path("feat-x-1"))
        self.assertTrue(os.path.isdir(got))
        self.assertEqual(self.tip("worktree-feat-x-1"), self.a, "origin/main as this checkout knows it")
        self.assertEqual(git(self.work, "for-each-ref", "--format=%(upstream)", "refs/heads/worktree-feat-x-1"), "",
                         "no upstream")

    def test_origins_head_is_the_mainline_where_it_is_set(self):
        git(self.work, "push", "-q", "origin", "feature:dev")
        git(self.work, "fetch", "-q", "origin")
        git(self.work, "remote", "set-head", "origin", "dev")
        wt.make(self.work, "w")
        self.assertEqual(self.tip("worktree-w"), self.c)

    def test_head_with_no_origin_or_under_baseref_head_in_any_layer(self):
        git(self.work, "remote", "remove", "origin")
        wt.make(self.work, "solo")
        self.assertEqual(self.tip("worktree-solo"), self.c)
        git(self.work, "remote", "add", "origin", self.remote)
        git(self.work, "fetch", "-q", "origin")
        layers = {"user": os.path.join(self.tmp, "config", "settings.json"),
                  "project": os.path.join(self.work, ".claude", "settings.json"),
                  "local": os.path.join(self.work, ".claude", "settings.local.json"),
                  "launch": os.path.join(self.tmp, "launch.json")}
        for i, (layer, file) in enumerate(layers.items()):
            with self.subTest(layer=layer):
                os.makedirs(os.path.dirname(file), exist_ok=True)
                with open(file, "w") as f:
                    json.dump({"worktree": {"baseRef": "head"}}, f)
                wt.make(self.work, "h%d" % i, layers["launch"] if layer == "launch" else "")
                self.assertEqual(self.tip("worktree-h%d" % i), self.c)
                os.unlink(file)
        with open(layers["user"], "w") as f:
            json.dump({"worktree": {"baseRef": "head"}}, f)
        with open(layers["launch"], "w") as f:
            json.dump({"worktree": {"baseRef": "fresh"}}, f)
        wt.make(self.work, "later", layers["launch"])
        self.assertEqual(self.tip("worktree-later"), self.a, "the launch's settings come last")

    def test_a_mainline_this_checkout_does_not_know_is_refused(self):
        git(self.work, "update-ref", "-d", "refs/remotes/origin/main")
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "w")
        self.assertIn('worktree.baseRef to "head"', str(cm.exception))
        self.assertFalse(os.path.exists(self.path("w")))

    def test_from_a_linked_worktree_it_goes_under_the_main_checkout(self):
        first = wt.make(self.work, "one")
        got = wt.make(first, "two")
        self.assertEqual(got, self.path("two"))

    def test_an_existing_worktree_is_reused_and_an_existing_branch_never_reset(self):
        got = wt.make(self.work, "w")
        write(os.path.join(got, "marker"), "work in progress")
        self.assertEqual(wt.make(self.work, "w"), got)
        self.assertTrue(os.path.exists(os.path.join(got, "marker")), "reused as it is")
        later = commit(got, "work")
        os.unlink(os.path.join(got, "marker"))
        git(self.work, "worktree", "remove", got)
        self.assertEqual(wt.make(self.work, "w"), got)
        self.assertEqual(self.tip("worktree-w"), later, "the branch checked out, not reset to the base")
        self.assertEqual(git(got, "rev-parse", "HEAD"), later)

    def test_a_registration_whose_directory_is_gone_is_made_again(self):
        got = wt.make(self.work, "w")
        shutil.rmtree(got)
        self.assertEqual(wt.make(self.work, "w"), got)
        self.assertTrue(os.path.isdir(got))

    def test_what_is_no_worktree_is_refused(self):
        os.makedirs(self.path("taken"))
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "taken")
        self.assertIn("no worktree", str(cm.exception))
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.tmp, "w")
        self.assertIn("in no git repository", str(cm.exception))


class Retired(Repo):
    def seat(self, name="w"):
        return {"worktree": name, "cwd": wt.make(self.work, name)}

    def test_a_clean_worktree_is_removed_and_its_branch_kept(self):
        s = self.seat()
        note = wt.retired_note(s)
        self.assertIn("was clean and is removed", note)
        self.assertIn("branch worktree-w is kept", note)
        self.assertFalse(os.path.exists(s["cwd"]))
        self.assertEqual(self.tip("worktree-w"), self.a)

    def test_changed_untracked_or_ignored_files_leave_it_in_place(self):
        def changed(d):
            write(os.path.join(d, "f"), "1")
            git(d, "add", "f")
            git(d, "commit", "-q", "-m", "f")
            write(os.path.join(d, "f"), "2")

        def ignored(d):
            write(os.path.join(d, ".gitignore"), "build/\n")
            git(d, "add", ".gitignore")
            git(d, "commit", "-q", "-m", "ignore")
            os.makedirs(os.path.join(d, "build"))
            write(os.path.join(d, "build", "out"), "x")
        cases = {"changed": changed, "untracked": lambda d: write(os.path.join(d, "new"), "x"), "ignored": ignored}
        for name, dirty in cases.items():
            with self.subTest(case=name):
                s = self.seat(name)
                dirty(s["cwd"])
                note = wt.retired_note(s)
                self.assertIn("is not clean", note)
                self.assertIn("left in place", note)
                self.assertTrue(os.path.isdir(s["cwd"]))
                self.assertTrue(git(self.work, "branch", "--list", "worktree-%s" % name))

    def test_a_locked_worktree_is_left_in_place(self):
        s = self.seat()
        git(self.work, "worktree", "lock", "--reason", "claude session w", s["cwd"])
        note = wt.retired_note(s)
        self.assertIn("is locked (claude session w)", note)
        self.assertTrue(os.path.isdir(s["cwd"]))

    def test_no_worktree_there_is_the_branch_note_and_nothing_else(self):
        self.assertEqual(wt.retired_note({"worktree": "", "cwd": self.work}), "")
        note = wt.retired_note({"worktree": "gone", "cwd": self.work})
        self.assertIn("work is on branch worktree-gone", note)
        s = self.seat()
        shutil.rmtree(s["cwd"])
        self.assertIn("work is on branch worktree-w", wt.retired_note(s))


if __name__ == "__main__":
    unittest.main()
