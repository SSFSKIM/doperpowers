#!/usr/bin/env python3
"""A seat's worktree, made by sminos (sminos_worktrees; the sminos agent tools
spec's B6 worktree ruling), against real git repositories:

- the path, the branch and the base are what the engine's `--worktree` gave
  (measured on 2.1.346): `<main checkout>/.claude/worktrees/<name>` from any
  worktree of the repository, `worktree-<name>` with no upstream, cut from
  origin's HEAD, else origin/main, else HEAD with no origin, or HEAD under
  `worktree.baseRef: "head"`, whichever settings layer names it;
- `worktree.sparsePaths` and `worktree.symlinkDirectories` give a new
  checkout what the engine gave one (measured on 2.1.346), and a reused one
  is left as it is;
- an existing worktree is reused only on its expected branch, an existing
  branch checked out, never reset; a registration whose directory is gone is
  repaired alone, the repository's others untouched;
- retire removes a worktree's directory only when it is the seat's alone (no
  other seat's directory in it), on its branch, its process stopped and git
  status, untracked and ignored files included, empty (the settings' links
  keep it too, never unlinked), and only while every seat record could be
  read; never its branch; and leaves anything else with a line saying why;
- a refill verifies the checkout there (path, branch) and restores one a
  clean retire removed from its kept branch; a resume never from a new one,
  a fresh fill from a new one when the branch is gone too;
- a WorktreeCreate hook in any settings layer is seen.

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


def git(cwd, *args, check=True):
    return subprocess.run(["git", "-C", cwd, *args], check=check, capture_output=True, text=True).stdout.strip()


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

    def test_inline_launch_settings_and_a_home_relative_path_are_read_as_the_launch_reads_them(self):
        # `--settings` takes a file or a JSON object inline (sminos.launch_settings): both are the launch's layer.
        self.assertFalse(wt.create_hook(self.work, '{"model": "haiku"}'))
        hook = {"hooks": {"WorktreeCreate": [{"hooks": [{"type": "command", "command": "true"}]}]}}
        self.assertTrue(wt.create_hook(self.work, json.dumps(hook)), "an inline hook")
        wt.make(self.work, "inline", ' {"worktree": {"baseRef": "head"}}')
        self.assertEqual(self.tip("worktree-inline"), self.c, "an inline baseRef")
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        write(os.path.join(home, "s.json"), json.dumps({"worktree": {"baseRef": "head"}}))
        with mock.patch.dict(os.environ, {"HOME": home}):
            wt.make(self.work, "tilde", "~/s.json")
        self.assertEqual(self.tip("worktree-tilde"), self.c, "a path under ~")
        for bad in ("{not json", os.path.join(self.tmp, "none.json")):
            with self.subTest(bad=bad), self.assertRaises(wt.Refused):
                wt.make(self.work, "bad", bad)
            self.assertFalse(os.path.exists(self.path("bad")), "nothing made from a reading that missed them")

    def test_a_mainline_this_checkout_does_not_know_is_refused(self):
        git(self.work, "update-ref", "-d", "refs/remotes/origin/main")
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "w")
        self.assertIn('worktree.baseRef to "head"', str(cm.exception))
        self.assertFalse(os.path.exists(self.path("w")))

    def test_from_a_linked_worktree_it_goes_under_the_main_checkout_cut_from_that_checkout(self):
        first = wt.make(self.work, "one")
        own = commit(first, "the linked checkout's own")
        launch = os.path.join(self.tmp, "launch.json")
        write(launch, json.dumps({"worktree": {"baseRef": "head"}}))
        got = wt.make(first, "two", launch)
        self.assertEqual(got, self.path("two"))
        self.assertEqual(self.tip("worktree-two"), own, "HEAD of the checkout the spawn ran in, not the main one's")
        gitdir = git(got, "rev-parse", "--absolute-git-dir")
        with open(os.path.join(gitdir, "CLAUDE_BASE")) as f:
            self.assertEqual(f.read().strip(), own, "the base recorded as the engine records it")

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

    def test_a_registration_whose_directory_is_gone_is_repaired_alone(self):
        got = wt.make(self.work, "w")
        later = commit(got, "work")
        other = wt.make(self.work, "v")
        shutil.rmtree(got)
        shutil.rmtree(other)
        self.assertEqual(wt.make(self.work, "w"), got)
        self.assertTrue(os.path.isdir(got))
        self.assertEqual(git(got, "rev-parse", "HEAD"), later)
        self.assertIn(other, git(self.work, "worktree", "list", "--porcelain"),
                      "another seat's registration is no prune's to drop")

    def test_a_gone_registration_on_another_branch_or_locked_is_refused(self):
        got = wt.make(self.work, "w")
        git(got, "switch", "-q", "-c", "elsewhere")
        shutil.rmtree(got)
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "w")
        self.assertIn("registered for elsewhere", str(cm.exception))
        locked = wt.make(self.work, "l")
        git(self.work, "worktree", "lock", "--reason", "held", locked)
        shutil.rmtree(locked)
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "l")
        self.assertIn("locked (held)", str(cm.exception))

    def test_a_worktree_on_another_branch_or_detached_is_not_reused(self):
        switched = wt.make(self.work, "s")
        git(switched, "switch", "-q", "-c", "mine")
        detached = wt.make(self.work, "d")
        git(detached, "switch", "-q", "--detach")
        for name, said in (("s", "on mine"), ("d", "on a detached HEAD")):
            with self.subTest(name=name):
                with self.assertRaises(wt.Refused) as cm:
                    wt.make(self.work, name)
                self.assertIn(said, str(cm.exception))
                self.assertIn("not this seat's", str(cm.exception))

    def test_what_is_no_worktree_is_refused(self):
        os.makedirs(self.path("taken"))
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "taken")
        self.assertIn("no worktree", str(cm.exception))
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.tmp, "w")
        self.assertIn("in no git repository", str(cm.exception))


class Settings(Repo):
    """sparsePaths and symlinkDirectories, against what the engine made on 2.1.346 from the same settings."""

    def setUp(self):
        super().setUp()
        for rel in ("src/a/f", "docs/d", "top.txt"):
            os.makedirs(os.path.dirname(os.path.join(self.work, rel)), exist_ok=True)
            write(os.path.join(self.work, rel), rel)
        write(os.path.join(self.work, ".gitignore"), "node_modules/\n.venv\nsrc/gen/\ncache/\n")
        git(self.work, "add", ".")
        git(self.work, "commit", "-q", "-m", "tree")
        for d in ("node_modules", ".venv", "src/gen", "deep/cache"):
            os.makedirs(os.path.join(self.work, d))
        self.launch = os.path.join(self.tmp, "launch.json")
        write(self.launch, json.dumps({"worktree": {
            "baseRef": "head", "sparsePaths": ["src"],
            "symlinkDirectories": ["node_modules", ".venv", "src/gen", "deep/cache", "docs", "missing", "../out",
                                   "/abs"]}}))

    def test_a_new_checkout_is_sparse_and_linked_as_the_engines(self):
        got = wt.make(self.work, "s", self.launch)
        files = sorted(os.path.relpath(os.path.join(d, f), got) for d, _, fs in os.walk(got) for f in fs
                       if f != ".git")
        self.assertEqual(files, [".gitignore", "src/a/f", "top.txt"], "cone mode: the top's files and src/")
        self.assertEqual(git(self.work, "config", "extensions.worktreeConfig"), "true")
        self.assertEqual(git(self.work, "config", "claude.enabledWorktreeConfigExtension"), "true")
        self.assertEqual(git(got, "config", "--worktree", "core.sparseCheckout"), "true")
        self.assertEqual(git(got, "config", "--worktree", "core.sparseCheckoutCone"), "true")
        self.assertEqual(git(got, "sparse-checkout", "list"), "src")
        self.assertNotEqual(git(self.work, "config", "--get", "core.sparseCheckout", check=False), "true",
                            "the main checkout stays whole")
        # docs, left out of the sparse checkout, is not there when the links are made: linked, as the engine did.
        links = {rel: os.readlink(os.path.join(got, rel)) for rel in ("node_modules", ".venv", "src/gen", "docs")}
        self.assertEqual(links, {rel: os.path.join(self.work, rel) for rel in links})
        for passed in ("deep", "missing"):
            self.assertFalse(os.path.islink(os.path.join(got, passed)), passed)
        self.assertFalse(os.path.lexists(os.path.join(self.tmp, "out")))

    def test_a_reused_checkout_is_left_as_it_is(self):
        plain = os.path.join(self.tmp, "plain.json")
        write(plain, json.dumps({"worktree": {"baseRef": "head"}}))
        got = wt.make(self.work, "r", plain)
        self.assertEqual(wt.make(self.work, "r", self.launch), got)
        self.assertTrue(os.path.isfile(os.path.join(got, "docs", "d")), "no sparse checkout laid on it")
        self.assertFalse(os.path.islink(os.path.join(got, "docs")))
        self.assertFalse(os.path.lexists(os.path.join(got, "node_modules")))

    def test_a_tracked_directory_in_the_checkout_is_never_linked_over(self):
        write(self.launch, json.dumps({"worktree": {"baseRef": "head", "symlinkDirectories": ["docs"]}}))
        got = wt.make(self.work, "t", self.launch)
        self.assertFalse(os.path.islink(os.path.join(got, "docs")))
        self.assertTrue(os.path.isfile(os.path.join(got, "docs", "d")))

    def test_its_links_keep_a_retire_and_are_never_unlinked(self):
        got = wt.make(self.work, "c", self.launch)
        note = wt.retired_note({"worktree": "c", "cwd": got}, True)
        self.assertIn("is not clean", note)
        self.assertIn("symlinkDirectories", note)
        self.assertTrue(os.path.islink(os.path.join(got, "node_modules")), "nothing unlinked")
        self.assertTrue(os.path.isdir(got))

    def test_a_link_made_by_hand_keeps_it_with_no_settings(self):
        got = wt.make(self.work, "h", "")
        os.symlink(os.path.join(self.work, "node_modules"), os.path.join(got, "node_modules"))
        self.assertIn("is not clean", wt.retired_note({"worktree": "h", "cwd": got}, True))
        self.assertTrue(os.path.islink(os.path.join(got, "node_modules")))

    def test_a_create_hook_in_any_layer_is_seen(self):
        self.assertFalse(wt.create_hook(self.work, self.launch))
        hook = {"hooks": {"WorktreeCreate": [{"hooks": [{"type": "command", "command": "true"}]}]}}
        for file in (os.path.join(self.tmp, "config", "settings.json"),
                     os.path.join(self.work, ".claude", "settings.local.json"), self.launch):
            with self.subTest(file=file):
                os.makedirs(os.path.dirname(file), exist_ok=True)
                write(file, json.dumps(hook))
                self.assertTrue(wt.create_hook(self.work, self.launch))
                os.unlink(file)
        write(self.launch, json.dumps({"hooks": {"WorktreeCreate": []}}))
        self.assertFalse(wt.create_hook(self.work, self.launch))


class Retired(Repo):
    def seat(self, name="w"):
        return {"worktree": name, "cwd": wt.make(self.work, name), "alias": name}

    def test_a_clean_worktree_is_removed_and_its_branch_kept(self):
        s = self.seat()
        note = wt.retired_note(s, True)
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
                note = wt.retired_note(s, True)
                self.assertIn("is not clean", note)
                self.assertIn("left in place", note)
                self.assertTrue(os.path.isdir(s["cwd"]))
                self.assertTrue(git(self.work, "branch", "--list", "worktree-%s" % name))

    def test_a_locked_worktree_is_left_in_place(self):
        s = self.seat()
        git(self.work, "worktree", "lock", "--reason", "claude session w", s["cwd"])
        note = wt.retired_note(s, True)
        self.assertIn("is locked (claude session w)", note)
        self.assertTrue(os.path.isdir(s["cwd"]))

    def test_a_detached_or_switched_checkout_is_left_in_place_even_clean(self):
        switched, detached = self.seat("s"), self.seat("d")
        git(switched["cwd"], "switch", "-q", "-c", "mine")
        git(detached["cwd"], "switch", "-q", "--detach")
        for s, said in ((switched, "it is on mine, not worktree-s"), (detached, "it is on a detached HEAD")):
            with self.subTest(seat=s["worktree"]):
                note = wt.retired_note(s, True)
                self.assertIn(said, note)
                self.assertIn("left in place", note)
                self.assertTrue(os.path.isdir(s["cwd"]))

    def test_a_process_not_confirmed_stopped_or_another_seat_in_it_keeps_it(self):
        s = self.seat()
        note = wt.retired_note(s, False)
        self.assertIn("not confirmed stopped", note)
        self.assertTrue(os.path.isdir(s["cwd"]))
        for other in ({"alias": "o", "cwd": s["cwd"], "worktree": ""},
                      {"alias": "o", "cwd": self.work, "worktree": "w"}):
            with self.subTest(other=other):
                note = wt.retired_note(s, True, [other])
                self.assertIn("seat o works in it too", note)
                self.assertTrue(os.path.isdir(s["cwd"]))
        sub = os.path.join(s["cwd"], "src")
        os.makedirs(sub)
        write(os.path.join(sub, "f"), "tracked")
        git(s["cwd"], "add", "src")
        git(s["cwd"], "commit", "-q", "-m", "src")
        note = wt.retired_note(s, True, [{"alias": "sub", "cwd": sub, "worktree": ""}])
        self.assertIn("seat sub works in it too", note, "a seat launched in a directory inside it")
        self.assertTrue(os.path.isdir(sub))
        self.assertIn("was clean and is removed",
                      wt.retired_note(s, True, [{"alias": "o", "cwd": self.work, "worktree": "x"},
                                                {"alias": "n", "cwd": s["cwd"] + "-next", "worktree": ""}]))

    def test_ownership_evidence_that_cannot_be_read_keeps_it(self):
        s = self.seat()
        note = wt.retired_note(s, True, [], ["/home/seats/broken.json"])
        self.assertIn("1 seat record could not be read (/home/seats/broken.json)", note)
        self.assertIn("left in place", note)
        note = wt.retired_note(s, "the engine's session records could not all be read (a record)")
        self.assertIn("left in place: the engine's session records could not all be read", note)
        self.assertTrue(os.path.isdir(s["cwd"]))
        self.assertIn("was clean and is removed", wt.retired_note(s, True, [], []))

    def test_no_worktree_there_is_the_branch_note_and_nothing_else(self):
        self.assertEqual(wt.retired_note({"worktree": "", "cwd": self.work}, True), "")
        note = wt.retired_note({"worktree": "gone", "cwd": self.work}, True)
        self.assertIn("work is on branch worktree-gone", note)
        s = self.seat()
        shutil.rmtree(s["cwd"])
        self.assertIn("work is on branch worktree-w", wt.retired_note(s, True))


class Restored(Repo):
    def test_a_refill_gets_back_the_checkout_a_clean_retire_removed(self):
        s = {"worktree": "w", "cwd": wt.make(self.work, "w")}
        later = commit(s["cwd"], "work")
        self.assertIn("is removed", wt.retired_note(s, True))
        self.assertEqual(wt.restore(s), s["cwd"])
        self.assertEqual(git(s["cwd"], "rev-parse", "--abbrev-ref", "HEAD"), "worktree-w")
        self.assertEqual(git(s["cwd"], "rev-parse", "HEAD"), later)
        self.assertEqual(wt.restore(s), s["cwd"], "one that is there is the seat's cwd as it is")
        self.assertEqual(wt.restore({"worktree": "", "cwd": self.work}), self.work)

    def test_under_a_create_hook_a_fresh_fill_launches_from_the_main_checkout_and_a_resume_is_refused(self):
        s = {"worktree": "w", "cwd": wt.make(self.work, "w")}
        self.assertIn("is removed", wt.retired_note(s, True))
        launch = os.path.join(self.tmp, "launch.json")
        write(launch, json.dumps({"hooks": {"WorktreeCreate": [{"hooks": [{"type": "command", "command": "x"}]}]}}))
        self.assertEqual(wt.restore(s, launch, fresh=True), self.work)
        with self.assertRaises(wt.Refused) as cm:
            wt.restore(s, launch)
        self.assertIn("fill it fresh", str(cm.exception))
        self.assertFalse(os.path.exists(s["cwd"]))

    def test_a_resume_is_not_refused_for_settings_that_cannot_be_read_now_and_a_fresh_fill_is(self):
        s = {"worktree": "w", "cwd": wt.make(self.work, "w")}
        gone = os.path.join(self.tmp, "gone.json")
        self.assertEqual(wt.restore(s, gone), s["cwd"], "a checkout there")
        self.assertIn("is removed", wt.retired_note(s, True))
        self.assertEqual(wt.restore(s, gone), s["cwd"], "and one checked out again from its kept branch")
        self.assertIn("is removed", wt.retired_note(s, True))
        with self.assertRaises(wt.Refused):
            wt.restore(s, gone, fresh=True)

    def test_a_checkout_there_is_verified_before_a_refill(self):
        s = {"worktree": "w", "cwd": wt.make(self.work, "w")}
        git(s["cwd"], "switch", "-q", "-c", "elsewhere")
        with self.assertRaises(wt.Refused) as cm:
            wt.restore(s)
        self.assertIn("is on elsewhere, not worktree-w", str(cm.exception))
        git(s["cwd"], "switch", "-q", "--detach")
        with self.assertRaises(wt.Refused) as cm:
            wt.restore(s)
        self.assertIn("a detached HEAD", str(cm.exception))
        plain = {"worktree": "p", "cwd": self.path("p")}
        os.makedirs(plain["cwd"])
        with self.assertRaises(wt.Refused) as cm:
            wt.restore(plain)
        self.assertIn("no worktree registered", str(cm.exception))

    def test_a_resume_whose_branch_is_gone_too_is_refused_and_a_fresh_fill_makes_it_anew(self):
        s = {"worktree": "w", "cwd": wt.make(self.work, "w")}
        self.assertIn("is removed", wt.retired_note(s, True))
        git(self.work, "branch", "-D", "worktree-w")
        with self.assertRaises(wt.Refused) as cm:
            wt.restore(s)
        self.assertIn("so is its branch worktree-w", str(cm.exception))
        self.assertFalse(os.path.exists(s["cwd"]))
        self.assertEqual(git(self.work, "branch", "--list", "worktree-w"), "")
        # A fresh fill is a new conversation: both made anew from today's base, as a spawn would.
        self.assertEqual(wt.restore(s, fresh=True), s["cwd"])
        self.assertEqual(self.tip("worktree-w"), self.a)

    def test_a_gone_directory_that_is_no_worktree_path_is_refused(self):
        with self.assertRaises(wt.Refused):
            wt.restore({"worktree": "w", "cwd": os.path.join(self.tmp, "nowhere")})


if __name__ == "__main__":
    unittest.main()
