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
        got, managed = wt.make(self.work, "feat x/1")
        self.assertTrue(managed)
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
        first, _ = wt.make(self.work, "one")
        own = commit(first, "the linked checkout's own")
        launch = os.path.join(self.tmp, "launch.json")
        write(launch, json.dumps({"worktree": {"baseRef": "head"}}))
        got, _ = wt.make(first, "two", launch)
        self.assertEqual(got, self.path("two"))
        self.assertEqual(self.tip("worktree-two"), own, "HEAD of the checkout the spawn ran in, not the main one's")
        gitdir = git(got, "rev-parse", "--absolute-git-dir")
        with open(os.path.join(gitdir, "CLAUDE_BASE")) as f:
            self.assertEqual(f.read().strip(), own, "the base recorded as the engine records it")

    def test_an_existing_worktree_is_reused_and_an_existing_branch_never_reset(self):
        got, m1 = wt.make(self.work, "w")
        self.assertTrue(m1)
        write(os.path.join(got, "marker"), "work in progress")
        self.assertEqual(wt.make(self.work, "w"), (got, False))
        self.assertTrue(os.path.exists(os.path.join(got, "marker")), "reused as it is")
        later = commit(got, "work")
        os.unlink(os.path.join(got, "marker"))
        git(self.work, "worktree", "remove", got)
        self.assertEqual(wt.make(self.work, "w"), (got, True))
        self.assertEqual(self.tip("worktree-w"), later, "the branch checked out, not reset to the base")
        self.assertEqual(git(got, "rev-parse", "HEAD"), later)

    def test_a_registration_whose_directory_is_gone_is_repaired_alone(self):
        got, _ = wt.make(self.work, "w")
        later = commit(got, "work")
        other, _ = wt.make(self.work, "v")
        shutil.rmtree(got)
        shutil.rmtree(other)
        self.assertEqual(wt.make(self.work, "w"), (got, True))
        self.assertTrue(os.path.isdir(got))
        self.assertEqual(git(got, "rev-parse", "HEAD"), later)
        self.assertIn(other, git(self.work, "worktree", "list", "--porcelain"),
                      "another seat's registration is no prune's to drop")

    def test_a_gone_registration_on_another_branch_or_locked_is_refused(self):
        got, _ = wt.make(self.work, "w")
        git(got, "switch", "-q", "-c", "elsewhere")
        shutil.rmtree(got)
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "w")
        self.assertIn("registered for elsewhere", str(cm.exception))
        locked, _ = wt.make(self.work, "l")
        git(self.work, "worktree", "lock", "--reason", "held", locked)
        shutil.rmtree(locked)
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "l")
        self.assertIn("locked (held)", str(cm.exception))

    def test_a_worktree_on_another_branch_or_detached_is_not_reused(self):
        switched, _ = wt.make(self.work, "s")
        git(switched, "switch", "-q", "-c", "mine")
        detached, _ = wt.make(self.work, "d")
        git(detached, "switch", "-q", "--detach")
        for name, said in (("s", "on mine"), ("d", "on a detached HEAD")):
            with self.subTest(name=name):
                with self.assertRaises(wt.Refused) as cm:
                    wt.make(self.work, name)
                self.assertIn(said, str(cm.exception))
                self.assertIn("not this thread's", str(cm.exception))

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
        got, _ = wt.make(self.work, "s", self.launch)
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
        got, _ = wt.make(self.work, "r", plain)
        self.assertEqual(wt.make(self.work, "r", self.launch), (got, False))
        self.assertTrue(os.path.isfile(os.path.join(got, "docs", "d")), "no sparse checkout laid on it")
        self.assertFalse(os.path.islink(os.path.join(got, "docs")))
        self.assertFalse(os.path.lexists(os.path.join(got, "node_modules")))

    def test_a_tracked_directory_in_the_checkout_is_never_linked_over(self):
        write(self.launch, json.dumps({"worktree": {"baseRef": "head", "symlinkDirectories": ["docs"]}}))
        got, _ = wt.make(self.work, "t", self.launch)
        self.assertFalse(os.path.islink(os.path.join(got, "docs")))
        self.assertTrue(os.path.isfile(os.path.join(got, "docs", "d")))

    def test_its_links_keep_a_retire_and_are_never_unlinked(self):
        got, managed = wt.make(self.work, "c", self.launch)
        note = wt.retired_note({"worktree": "c", "cwd": got, "worktree_managed": managed}, True)
        self.assertIn("is not clean", note)
        self.assertIn("symlinkDirectories", note)
        self.assertTrue(os.path.islink(os.path.join(got, "node_modules")), "nothing unlinked")
        self.assertTrue(os.path.isdir(got))

    def test_a_link_made_by_hand_keeps_it_with_no_settings(self):
        got, m = wt.make(self.work, "h", "")
        os.symlink(os.path.join(self.work, "node_modules"), os.path.join(got, "node_modules"))
        self.assertIn("is not clean", wt.retired_note({"worktree": "h", "cwd": got, "worktree_managed": m}, True))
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
        path, managed = wt.make(self.work, name)
        return {"worktree": name, "cwd": path, "alias": name, "worktree_managed": managed}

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
                self.assertIn("thread o works in it too", note)
                self.assertTrue(os.path.isdir(s["cwd"]))
        sub = os.path.join(s["cwd"], "src")
        os.makedirs(sub)
        write(os.path.join(sub, "f"), "tracked")
        git(s["cwd"], "add", "src")
        git(s["cwd"], "commit", "-q", "-m", "src")
        note = wt.retired_note(s, True, [{"alias": "sub", "cwd": sub, "worktree": ""}])
        self.assertIn("thread sub works in it too", note, "a seat launched in a directory inside it")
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

    def test_unmanaged_or_reused_worktree_is_never_removed(self):
        s = self.seat("pre")
        for val in (False, None):
            rec = {**s}
            if val is None:
                rec.pop("worktree_managed", None)
            else:
                rec["worktree_managed"] = val
            note = wt.retired_note(rec, True)
            self.assertIn("not created by sminos", note)
            self.assertTrue(os.path.isdir(s["cwd"]))

    def test_stopped_human_thread_or_unreadable_thread_record_keeps_worktree(self):
        s = self.seat("ht")
        sub = os.path.join(s["cwd"], "nested")
        os.makedirs(sub)
        # Clean git status: remove nested empty dir after testing containment with launch.cwd
        note = wt.retired_note(s, True, threads=[{"thread": "t1", "alias": "human-one", "launch": {"cwd": s["cwd"]}}])
        self.assertIn("human-one", note)
        self.assertTrue(os.path.isdir(s["cwd"]))
        note2 = wt.retired_note(s, True, threads=[{"thread": "t2", "alias": "nested-h", "launch": {"cwd": sub}}])
        self.assertIn("nested-h", note2)
        self.assertTrue(os.path.isdir(s["cwd"]))
        note3 = wt.retired_note(s, True, threads_unread=["corrupt.json"])
        self.assertIn("thread record could not be read", note3)
        self.assertTrue(os.path.isdir(s["cwd"]))

    def test_worktree_lock_round_trip(self):
        locks = os.path.join(self.tmp, "locks")
        with wt.worktree_lock(locks, self.work, "lk"):
            self.assertTrue(os.path.isdir(locks))

    def test_failed_setup_rolls_back_and_incomplete_sentinel_refuses_retry(self):
        # Force sparsePaths setup failure -> rollback removes half-set-up checkout
        bad_settings = os.path.join(self.tmp, "bad_sparse.json")
        write(bad_settings, json.dumps({"worktree": {"baseRef": "head", "sparsePaths": ["../escape"]}}))
        with self.assertRaises(wt.Refused):
            wt.make(self.work, "broken", bad_settings)
        self.assertFalse(os.path.exists(self.path("broken")), "failed setup rolled back empty directory")

        # Simulate SIGKILL mid-setup by planting INIT_FILE inside a registered worktree's gitdir
        got, managed = wt.make(self.work, "half")
        self.assertTrue(managed)
        gd = wt.git_dir_of(got)
        write(os.path.join(gd, wt.INIT_FILE), "initializing\n")
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "half")
        self.assertIn("incomplete worktree", str(cm.exception))
        self.assertIn("git worktree remove --force", str(cm.exception))

    def test_creation_token_and_locked_root_prevent_removing_replaced_checkout(self):
        path, managed = wt.make(self.work, "tok")
        self.assertTrue(managed)
        tok = wt.read_token(path)
        self.assertTrue(tok)
        seat = {"worktree": "tok", "cwd": path, "alias": "tok", "worktree_managed": True, "worktree_token": tok}

        # Missing locked_root with require_token=True refuses unlocked removal
        note_no_lock = wt.retired_note(seat, True, locked_root="", require_token=True)
        self.assertIn("could not be locked safely", note_no_lock)
        self.assertTrue(os.path.isdir(path))

        # Wrong token (simulating manual re-checkout at same path) refuses removal
        wrong = {**seat, "worktree_token": "0" * 32}
        note_bad_tok = wt.retired_note(wrong, True, locked_root=self.work, require_token=True)
        self.assertIn("creation token does not match", note_bad_tok)
        self.assertTrue(os.path.isdir(path))

        # Matching token + locked_root removes cleanly and reports removed_out
        removed = []
        note_ok = wt.retired_note(seat, True, locked_root=self.work, require_token=True, removed_out=removed)
        self.assertIn("was clean and is removed", note_ok)
        self.assertEqual(removed, [True])
        self.assertFalse(os.path.exists(path))

    def test_managed_checkout_of_and_relocated_or_protected_cwds(self):
        path, managed = wt.make(self.work, "chk")
        self.assertTrue(managed)
        tok = wt.read_token(path)
        sub = os.path.join(path, "sub")
        os.makedirs(sub)
        self.assertEqual(wt.managed_checkout_of(path), (os.path.realpath(self.work), "chk"))
        self.assertEqual(wt.managed_checkout_of(sub), (os.path.realpath(self.work), "chk"))
        self.assertEqual(wt.managed_checkout_of(self.work), ("", ""))
        self.assertEqual(wt.managed_checkout_of(path, refused_fn=lambda _: True), ("", ""))
        os.rmdir(sub)

        seat = {"seat_id": "s1", "worktree": "chk", "cwd": path, "alias": "chk",
                "worktree_managed": True, "worktree_token": tok}
        other = {"seat_id": "s2", "alias": "reloc", "cwd": self.work, "worktree": ""}

        # Another seat whose effective/relocated wake cwd is inside `path` blocks removal
        note_rel = wt.retired_note(seat, True, [other], locked_root=self.work, require_token=True,
                                   extra_cwds=lambda kind, rec: ([path], "") if rec.get("seat_id") == "s2" else ([], ""))
        self.assertIn("thread reloc works in it too", note_rel)
        self.assertTrue(os.path.isdir(path))

        # Unreadable transcript location fails closed
        note_un = wt.retired_note(seat, True, [other], locked_root=self.work, require_token=True,
                                  extra_cwds=lambda kind, rec: ([], "reloc") if rec.get("seat_id") == "s2" else ([], ""))
        self.assertIn("could not be read", note_un)
        self.assertTrue(os.path.isdir(path))

        # Protected folder guard on target or another seat keeps checkout without running git
        note_prot = wt.retired_note(seat, True, locked_root=self.work, require_token=True,
                                    refused_fn=lambda p: p == path)
        self.assertIn("protected folder", note_prot)
        self.assertTrue(os.path.isdir(path))


    def test_case_insensitive_samefile_containment_and_protected_worktree_skip(self):
        path, managed = wt.make(self.work, "FeatureA")
        self.assertTrue(managed)
        tok = wt.read_token(path)
        alt = os.path.join(os.path.dirname(path), "featurea")
        if os.path.exists(alt) and os.path.samefile(path, alt):
            # Case-insensitive filesystem (macOS APFS): alternate case matches same/inside/managed_checkout_of/retire
            self.assertTrue(wt.same(path, alt))
            self.assertTrue(wt.inside(alt, path))
            self.assertEqual(wt.managed_checkout_of(alt)[1].lower(), "featurea")
            seat = {"seat_id": "s1", "worktree": "FeatureA", "cwd": path, "alias": "a",
                    "worktree_managed": True, "worktree_token": tok}
            other = {"seat_id": "s2", "alias": "b", "cwd": alt, "worktree": ""}
            note = wt.retired_note(seat, True, [other], locked_root=self.work, require_token=True)
            self.assertIn("thread b works in it too", note)
            self.assertTrue(os.path.isdir(path))
        # Protected linked worktree outside .claude/worktrees is never probed by realpath
        protected = os.path.join(self.tmp, "Documents", "secret-wt")
        probed = []
        real_realpath = os.path.realpath

        def spy_realpath(x):
            probed.append(x)
            return real_realpath(x)

        fake_trees = [{"path": self.work, "branch": "main", "locked": None, "bare": False, "prunable": False},
                      {"path": protected, "branch": "other", "locked": None, "bare": False, "prunable": False},
                      {"path": path, "branch": "worktree-FeatureA", "locked": None, "bare": False, "prunable": False}]
        with mock.patch.object(wt, "worktrees", return_value=fake_trees), \
                mock.patch("os.path.realpath", side_effect=spy_realpath):
            got = wt.managed_checkout_of(path, refused_fn=lambda x: "Documents" in x)
        self.assertEqual(got[1], "FeatureA")
        self.assertNotIn(protected, probed, "protected worktree must never reach os.path.realpath")

    def test_pre_registration_sentinel_and_unreadable_gitdir_fail_closed(self):
        # 1. Pre-registration sentinel blocks reusing a bare --no-checkout tree even with no INIT_FILE inside it
        bare_path = self.path("precrash")
        git(self.work, "worktree", "add", "--no-checkout", "-b", "worktree-precrash", bare_path, "HEAD")
        pre = wt._pre_init_path(self.work, "precrash")
        write(pre, "initializing\n")
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "precrash")
        self.assertIn("incomplete worktree", str(cm.exception))
        os.unlink(pre)
        git(self.work, "worktree", "remove", "--force", bare_path)

        # 2. Unreadable private gitdir during make() fails closed and rolls back (never returns managed=True)
        with mock.patch.object(wt, "git_dir_of", return_value=""):
            with self.assertRaises(wt.Refused) as cm2:
                wt.make(self.work, "nogd")
        self.assertIn("private git directory", str(cm2.exception))
        self.assertFalse(os.path.exists(self.path("nogd")))


    def test_no_global_worktree_list_symlinked_parent_and_corrupted_reuse_refused(self):
        # 1. Verify no global `git worktree list` runs during discovery, make, entry, or retire
        git_calls = []
        real_git = wt.git

        def spy_git(cwd, *args):
            git_calls.append(args)
            return real_git(cwd, *args)

        with mock.patch.object(wt, "git", side_effect=spy_git):
            path, managed = wt.make(self.work, "nolist")
            self.assertTrue(managed)
            self.assertEqual(wt.managed_checkout_of(path)[1], "nolist")
            tok = wt.read_token(path)
            seat = {"seat_id": "s1", "worktree": "nolist", "cwd": path, "alias": "a",
                    "worktree_managed": True, "worktree_token": tok}
            note = wt.retired_note(seat, True, locked_root=self.work, require_token=True)
            self.assertIn("was clean and is removed", note)
        self.assertFalse(any(a[:2] == ("worktree", "list") for a in git_calls),
                         "global git worktree list must never run: %r" % (git_calls,))

        # 2. Corrupted/prunable checkout (missing .git) is refused on reuse rather than silently accepted
        bad_path, _ = wt.make(self.work, "corrupt")
        os.rename(os.path.join(bad_path, ".git"), os.path.join(bad_path, ".git.moved"))
        with self.assertRaises(wt.Refused) as cm:
            wt.make(self.work, "corrupt")
        self.assertIn(".git pointer is missing", str(cm.exception))
        os.rename(os.path.join(bad_path, ".git.moved"), os.path.join(bad_path, ".git"))

        # 3. Symlinked `.claude/worktrees` directory to a differently named location still locks & detects
        ext_repo = os.path.join(self.tmp, "sym-repo")
        os.makedirs(ext_repo)
        git(ext_repo, "init", "-q")
        commit(ext_repo, "init")
        ext_store = os.path.join(self.tmp, "external-wt-pool")
        os.makedirs(ext_store)
        os.makedirs(os.path.join(ext_repo, ".claude"), exist_ok=True)
        os.symlink(ext_store, os.path.join(ext_repo, ".claude", "worktrees"))
        sym_wt, sym_managed = wt.make(ext_repo, "sym1")
        self.assertTrue(sym_managed)
        self.assertEqual(wt.managed_checkout_of(sym_wt), (os.path.realpath(ext_repo), "sym1"))


    def test_round4_protected_symlink_tag_collision_separate_gitdir_corrupt_index_and_broken_ptr(self):
        # 1. Symlinked .claude/worktrees -> protected folder is rejected by both make() and managed_checkout_of()
        prot_repo = os.path.join(self.tmp, "prot-repo")
        os.makedirs(prot_repo)
        git(prot_repo, "init", "-q")
        commit(prot_repo, "init")
        prot_pool = os.path.join(self.tmp, "Documents", "wt-pool")
        os.makedirs(prot_pool)
        os.makedirs(os.path.join(prot_repo, ".claude"), exist_ok=True)
        os.symlink(prot_pool, os.path.join(prot_repo, ".claude", "worktrees"))
        refused = lambda p: "Documents" in p  # noqa: E731
        with self.assertRaises(wt.Refused) as cm:
            wt.make(prot_repo, "secret", refused_fn=refused)
        self.assertIn("protected folder", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(prot_pool, "secret")))
        self.assertEqual(wt.managed_checkout_of(prot_repo, refused_fn=refused), ("", ""))

        # 2. Tag sharing the branch name (`worktree-tagtest`) does not break reuse (full refs/heads/ check)
        tag_wt, _ = wt.make(self.work, "tagtest")
        git(self.work, "tag", "worktree-tagtest", "HEAD")
        self.assertEqual(wt.make(self.work, "tagtest"), (tag_wt, False))

        # 3. Corrupted private git index refuses reuse cleanly without recommending --force
        idx_wt, _ = wt.make(self.work, "badidx")
        idx_gd = wt.git_dir_of(idx_wt)
        idx_file = os.path.join(idx_gd, "index")
        with open(idx_file, "rb") as f:
            orig_idx = f.read()
        with open(idx_file, "wb") as f:
            f.write(b"NOT_A_VALID_GIT_INDEX")
        try:
            with self.assertRaises(wt.Refused) as cm_idx:
                wt.make(self.work, "badidx")
            self.assertIn("unreadable", str(cm_idx.exception))
            self.assertNotIn("--force", str(cm_idx.exception))
        finally:
            with open(idx_file, "wb") as f:
                f.write(orig_idx)

        # 4. Separate git dir without core.worktree: linked worktree is NOT treated as main_root
        sep_main = os.path.join(self.tmp, "sep-main")
        sep_gd = os.path.join(self.tmp, "sep-gitdir")
        os.makedirs(sep_main)
        git(sep_main, "init", "-q", "--separate-git-dir", sep_gd)
        commit(sep_main, "init")
        sep_wt, _ = wt.make(sep_main, "sep1")
        with self.assertRaises(wt.Refused) as cm_sep:
            wt.main_root(sep_wt)
        self.assertIn("core.worktree", str(cm_sep.exception))

        # 5. Broken .git pointer inside .claude/worktrees/<name> still resolves via lexical ancestry
        broken_dir = self.path("broken-ptr")
        os.makedirs(broken_dir, exist_ok=True)
        write(os.path.join(broken_dir, ".git"), "gitdir: /nonexistent/private/gitdir\n")
        self.assertEqual(wt.managed_checkout_of(broken_dir), (os.path.realpath(self.work), "broken-ptr"))


    def test_round5_chained_symlinks_missing_index_nested_ancestor_and_dotgit_separate_dir(self):
        # 1. Chained symlink `.claude/worktrees -> link1 -> Documents/pool` refused lexically
        r1 = os.path.join(self.tmp, "chain-repo")
        os.makedirs(r1)
        git(r1, "init", "-q")
        commit(r1, "init")
        docs_pool = os.path.join(self.tmp, "Documents", "chain-pool")
        os.makedirs(docs_pool)
        mid_link = os.path.join(self.tmp, "mid-pool-link")
        os.symlink(docs_pool, mid_link)
        os.makedirs(os.path.join(r1, ".claude"), exist_ok=True)
        os.symlink(mid_link, os.path.join(r1, ".claude", "worktrees"))
        with self.assertRaises(wt.Refused):
            wt.make(r1, "c1", refused_fn=lambda p: "Documents" in p)
        self.assertFalse(os.path.exists(os.path.join(docs_pool, "c1")))

        # 2. Missing private index file refuses reuse
        mi_wt, _ = wt.make(self.work, "noindex")
        mi_idx = os.path.join(wt.git_dir_of(mi_wt), "index")
        os.unlink(mi_idx)
        with self.assertRaises(wt.Refused):
            wt.make(self.work, "noindex")

        # 3. Nearest enclosing worktree chosen on nested repo broken pointer
        outer = os.path.join(self.tmp, "outer", ".claude", "worktrees", "outer-wt", "nested")
        inner = os.path.join(outer, ".claude", "worktrees", "inner-wt")
        os.makedirs(inner)
        self.assertEqual(wt._lexical_worktree_ancestor(inner), (os.path.abspath(outer), "inner-wt"))

        # 4. `git init --separate-git-dir <storage>/.git` uses main checkout, not `<storage>`
        storage = os.path.join(self.tmp, "dotgit-storage")
        main_dir = os.path.join(self.tmp, "dotgit-main")
        os.makedirs(storage)
        os.makedirs(main_dir)
        git(main_dir, "init", "-q", "--separate-git-dir", os.path.join(storage, ".git"))
        commit(main_dir, "init")
        self.assertEqual(os.path.realpath(wt.main_root(main_dir)), os.path.realpath(main_dir))


if __name__ == "__main__":
    unittest.main()
