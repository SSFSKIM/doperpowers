"""The source state of a job (pool/client/snapshot.py): what arrives at the coordinator is the worktree as it was, only
what it lacks is sent, and nothing of the worktree or its repository is touched."""

import hashlib
import os
import pathlib
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from pool_standin import ClientBase, git
from pool.client import common, index, snapshot
from pool.client.repository import Repository


class SnapshotTest(ClientBase):
    def submit(self, *argv, cwd=None):
        code, out, err = self.client("run", "--detach", *argv, "--", "true", cwd=cwd)
        self.assertEqual(code, 0, err)
        return self.job(int(out))["submission"]

    def arrived(self, asked):
        """{path: (mode, content)} of the submission's commit in the coordinator's repository."""
        repo = self.pool.repo(asked["project"])
        listed = git(repo, "ls-tree", "-r", "-z", asked["commit"]).decode("utf-8", "surrogateescape").split("\0")[:-1]
        rows = [line.partition("\t")[::2] for line in listed]
        return {path: (row.split()[0], git(repo, "cat-file", "blob", row.split()[2])) for row, path in rows}

    def fingerprint(self):
        """Everything of the worktree and its repository, contents and times; an object's time apart, which git renews
        when it would have written the object again, so that a collection running meanwhile leaves it."""
        found = {}
        for folder, folders, files in os.walk(self.work):
            for name in folders + files:
                path = os.path.join(folder, name)
                stat = os.lstat(path)
                found[path] = (stat.st_mode, stat.st_size, 0 if "/.git/objects/" in path else stat.st_mtime_ns, stat.st_ino,
                               pathlib.Path(path).read_bytes() if os.path.isfile(path) else None)
        return found

    def test_everything_git_would_see_arrives_and_nothing_changes_here(self):
        w = self.work
        (w / "sub/deep").mkdir(parents=True)
        (w / "gone.txt").write_text("x")
        (w / "tool").write_text("#!/bin/sh\n")
        (w / "kept").write_text("same\n")
        (w / "becomes-dir").write_text("x")
        (w / "forced.o").write_text("tracked though ignored\n")
        (w / ".gitignore").write_text("build/\n*.o\n")
        git(w, "add", "-A")
        git(w, "add", "-f", "forced.o")
        git(w, "commit", "-q", "-m", "second")
        # What a session leaves lying about: staged and unstaged at once, deletions, modes, links, odd names.
        (w / "main.c").write_text("staged\n")
        git(w, "add", "main.c")
        (w / "main.c").write_text("later\n")
        (w / "gone.txt").unlink()
        (w / "becomes-dir").unlink()
        (w / "becomes-dir").mkdir()
        (w / "becomes-dir/in").write_text("in\n")
        (w / "tool").chmod(0o755)
        (w / "forced.o").write_text("edited\n")
        (w / "other.o").write_text("ignored\n")
        (w / "build").mkdir()
        (w / "build/out").write_text("ignored\n")
        (w / "sub/deep/new file\n한글.txt").write_bytes(b"\0\xff")
        os.symlink("../main.c", w / "sub/link")
        os.symlink("/nowhere", w / "dangling")
        (w / "empty").mkdir()
        before = self.fingerprint()
        asked = self.submit()
        self.assertEqual(self.fingerprint(), before)
        # Two spellings of the name: macOS may give it back decomposed.
        got = {path.replace("\udcff", ""): value for path, value in self.arrived(asked).items()}
        self.assertEqual(got.pop("main.c"), ("100644", b"later\n"))
        self.assertEqual(got.pop("tool"), ("100755", b"#!/bin/sh\n"))
        self.assertEqual(got.pop("becomes-dir/in"), ("100644", b"in\n"))
        self.assertEqual(got.pop("forced.o"), ("100644", b"edited\n"))
        self.assertEqual(got.pop("sub/link"), ("120000", b"../main.c"))
        self.assertEqual(got.pop("dangling"), ("120000", b"/nowhere"))
        self.assertEqual(got.pop("kept"), ("100644", b"same\n"))
        self.assertEqual(got.pop(".gitignore"), ("100644", b"build/\n*.o\n"))
        self.assertEqual(list(got.values()), [("100644", b"\0\xff")])
        self.assertEqual((asked["dirty"], asked["base"]), (True, git(w, "rev-parse", "HEAD").decode().strip()))
        self.assertEqual(git(self.pool.repo("someone/thing"), "rev-parse", asked["commit"] + "^").decode().strip(),
                         asked["base"])

    def test_a_clean_worktree_is_head_and_is_sent_once(self):
        head = git(self.work, "rev-parse", "HEAD").decode().strip()
        first = self.submit()
        self.assertEqual((first["commit"], first["base"], first["dirty"]), (head, head, False))
        self.assertEqual([bool(pack) for pack in self.pool.packs], [False, True])   # asks before it sends a history
        self.pool.packs.clear()
        self.assertEqual(self.submit()["commit"], head)
        self.assertEqual(self.pool.packs, [b""])

    def test_of_a_large_repository_a_part_alone_is_sent(self):
        w = self.work
        for path in ("white/box/a", "white/b", "docs/x/y", "large/z", "devenv/pool.toml", "Cargo.toml"):
            (w / path).parent.mkdir(parents=True, exist_ok=True)
            (w / path).write_text(path)
        git(w, "add", "-A")
        git(w, "commit", "-q", "-m", "second")
        (w / "docs/x/new").write_text("not in git yet")
        (w / "large/more").write_text("neither")
        asked = self.submit("--only", "white/box", "--only", "./docs/", "--only", "docs/x", "--only", "Cargo.toml")
        self.assertEqual(sorted(self.arrived(asked)), ["Cargo.toml", "devenv/pool.toml", "docs/x/new", "docs/x/y", "white/box/a"])
        repo = self.pool.repo(asked["project"])
        self.assertEqual((git(repo, "rev-list", "--count", asked["commit"]).strip(), asked["base"]), (b"1", asked["commit"]))
        self.assertNotIn(b" large", git(repo, "cat-file", "--batch-all-objects", "--batch-check"))
        self.assertEqual(git(w, "status", "--porcelain").decode().split(), ["??", "docs/x/new", "??", "large/more"])
        self.assertEqual(self.submit("--only", "docs", "--only", "white/box", "--only", "Cargo.toml")["commit"], asked["commit"])
        self.assertIn("large/z", self.arrived(self.submit()))       # and the whole after a part
        for wrong, said in (("nothing", "nothing here of that name"), ("..", "below the checkout")):
            code, _, err = self.client("run", "--only", wrong, "--", "true")
            self.assertEqual((code, said in err), (common.REFUSED, True), err)
        code, _, err = self.client("run", "--only", "docs", "--", "true", cwd=w / "large")
        self.assertIn("would start in large", err)

    def test_the_same_files_make_the_same_commit_and_an_edit_sends_itself_alone(self):
        (self.work / "large").write_bytes(os.urandom(300_000))
        first = self.submit()
        self.pool.packs.clear()
        self.assertEqual(self.submit()["commit"], first["commit"])
        self.assertEqual(self.pool.packs, [b""])
        self.pool.packs.clear()
        (self.work / "main.c").write_text("edited\n")
        second = self.submit()
        self.assertNotEqual(second["commit"], first["commit"])
        self.assertEqual(len(self.pool.packs), 1)       # no question first: what is there is remembered
        self.assertLess(len(self.pool.packs[0]), 2000)
        self.assertEqual(len(self.arrived(second)["large"][1]), 300_000)

    def test_an_edit_in_the_second_the_index_was_written_is_seen(self):
        # Same length, same second: only the content tells. A copy of the index with a time of its own would hide it.
        path = self.work / "main.c"
        for n in range(6):
            path.write_text(f"int main() {{{n}}}\n")
            git(self.work, "add", "-A")
            path.write_text(f"int main() {{{n + 1}}}\n")
            self.assertEqual(self.arrived(self.submit())["main.c"][1], f"int main() {{{n + 1}}}\n".encode())

    def test_a_file_ignored_since_the_last_run_stays_here(self):
        (self.work / "trace.bin").write_text("untracked\n")
        self.assertIn("trace.bin", self.arrived(self.submit()))
        with open(self.work / ".git/info/exclude", "a") as f:
            f.write("trace.bin\n")
        self.assertNotIn("trace.bin", self.arrived(self.submit()))

    def test_no_object_and_no_file_is_left_in_the_repository(self):
        (self.work / "main.c").write_text("edited\n")
        before = sorted(p.name for p in (self.work / ".git").rglob("*"))
        self.submit()
        self.assertEqual(sorted(p.name for p in (self.work / ".git").rglob("*")), before)
        left = [p.name for p in (self.tmp / "cache").rglob("index*")]
        self.assertEqual(left, [])

    def test_another_worktree_a_folder_below_and_a_split_index(self):
        git(self.work, "config", "core.splitIndex", "true")
        other = self.tmp / "side"
        git(self.work, "worktree", "add", "-q", "-b", "side", str(other))
        (other / "src").mkdir()
        (other / "src/new").write_text("new\n")
        git(other, "add", "-A")
        (other / "src/new").write_text("newer\n")
        before = sorted(p.name for p in (self.work / ".git").rglob("*"))
        asked = self.submit(cwd=other / "src")
        self.assertEqual((asked["worktree"], asked["cwd"]), ("side", "src"))
        self.assertEqual(self.arrived(asked)["src/new"][1], b"newer\n")
        self.assertEqual(sorted(p.name for p in (self.work / ".git").rglob("*")), before)

    def test_a_hooks_environment_selects_nothing(self):
        # A git hook exports the repository it runs for; the worktree the command stands in is the one that goes.
        (self.work / "new").write_text("new\n")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.work / ".git"), "GIT_INDEX_FILE": str(self.tmp / "none")}):
            self.assertIn("new", self.arrived(self.submit()))
        self.assertFalse((self.tmp / "none").exists())

    def another(self):
        """A second repository, of another project, that tracks what the first one ignores."""
        other = self.tmp / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        git(other, "remote", "add", "origin", "git@example.com:some/other.git")
        (other / "ignored.txt").write_text("theirs\n")
        git(other, "add", "-A")
        git(other, "commit", "-q", "-m", "other")
        return other

    def test_another_repository_in_the_environment_mixes_nothing_in(self):
        other = self.another()
        (self.work / ".gitignore").write_text("ignored.txt\n")
        (self.work / "ignored.txt").write_text("private\n")
        for selected in ({"GIT_DIR": str(other / ".git")}, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)},
                         {"GIT_CONFIG": str(other / ".git/config")}):
            for argv in (("run", "--detach", "--", "true"), ("ps",)):
                with mock.patch.dict(os.environ, selected):
                    command = self.command(*argv)
                _, err = command.communicate(timeout=20)
                self.assertEqual(command.returncode, 0, err)
            asked = self.job()["submission"]
            self.assertEqual((asked["project"], asked["worktree"]), ("someone/thing", "work"), selected)
            self.assertEqual(sorted(self.arrived(asked)), [".gitignore", "main.c"])
            self.assertIn("project=someone/thing", self.pool.asked[-1][1])

    # --- the bytes on the disk ---

    def filtered(self, **ways):
        """`*.dat` goes through a filter that writes down that it ran."""
        for name, value in {"clean": f"touch '{self.tmp}/ran'; tr a-z A-Z", "smudge": "tr A-Z a-z", **ways}.items():
            git(self.work, "config", f"filter.up.{name}", value)
        (self.work / ".gitattributes").write_text("*.dat filter=up\n")

    def test_a_filtered_file_goes_as_it_lies_here(self):
        self.filtered(required="true")
        (self.work / "same.dat").write_text("same\n")
        (self.work / 'odd "a\nb.dat').write_text("odd\n")
        (self.work / '"q\\.dat').write_text("quoted\n")
        (self.work / "edited.dat").write_text("before\n")
        for path in self.work.glob("*.dat"):
            os.utime(path, (1_700_000_000, 1_700_000_000))      # written this second, git would look at them again
        self.commit()
        self.assertEqual(git(self.work, "show", "HEAD:same.dat"), b"SAME\n")
        (self.tmp / "ran").unlink()
        want = {"same.dat": b"same\n", 'odd "a\nb.dat': b"odd\n", '"q\\.dat': b"quoted\n", "edited.dat": b"before\n"}
        asked = self.submit()
        self.assertEqual({path: body for path, (_, body) in self.arrived(asked).items() if path in want}, want)
        self.assertFalse(asked["dirty"])        # nobody edited anything
        (self.work / "edited.dat").write_text("edited\n")
        (self.work / "new.dat").write_text("new\n")
        (self.work / "same.dat").chmod(0o755)
        for _ in range(2):
            asked = self.submit()
            self.assertTrue(asked["dirty"])
            got = self.arrived(asked)
            self.assertEqual((got["same.dat"], got["edited.dat"][1], got["new.dat"][1]),
                             (("100755", b"same\n"), b"edited\n", b"new\n"))
        self.assertFalse((self.tmp / "ran").exists())

    def test_a_file_whose_filter_is_taken_away_goes_as_it_lies_here(self):
        self.filtered()
        path = self.work / "same.dat"
        path.write_text("same\n")
        os.utime(path, (1_700_000_000, 1_700_000_000))
        self.commit()

        def sent():
            return self.arrived(self.submit())["same.dat"][1]
        self.assertEqual(sent(), b"same\n")
        for step in (lambda: (self.work / ".gitattributes").unlink(), lambda: git(self.work, "add", "-A"),
                     lambda: git(self.work, "commit", "-qm", "no filter"), lambda: None):
            step()
            self.assertEqual(sent(), b"same\n")
        self.assertEqual(git(self.work, "show", "HEAD:same.dat"), b"SAME\n")
        [old] = (self.tmp / "cache/devcloud/pool").glob("*/objects/info/alternates")
        os.utime(old, (0, 0))       # the store empties itself, and still knows
        for _ in range(2):
            self.assertEqual(sent(), b"same\n")

    def test_a_filter_that_is_a_process_and_one_of_this_clone_alone(self):
        self.filtered(process="false", required="true")
        (self.work / ".gitattributes").rename(self.work / ".git/info/attributes")
        (self.work / "a.dat").write_text("new\n")
        self.assertEqual(self.arrived(self.submit())["a.dat"][1], b"new\n")

    def test_a_filtered_file_is_read_once(self):
        self.filtered()
        path = self.work / "a.dat"
        path.write_text("same\n")
        self.commit()
        os.utime(path, (1_700_000_000, 1_700_000_000))
        asked = self.submit()
        with mock.patch.object(Repository, "git", autospec=True, side_effect=Repository.git) as git_asked:
            self.assertEqual(self.submit()["commit"], asked["commit"])
        self.assertNotIn("hash-object", [call.args[1] for call in git_asked.call_args_list])
        path.write_text("else\n")
        os.utime(path, (1_700_000_000, 1_700_000_000))
        self.assertEqual(self.arrived(self.submit())["a.dat"][1], b"else\n")
        # What is remembered is worth nothing without its objects.
        [store] = [path for path in (self.tmp / "cache/devcloud/pool").iterdir() if (path / "objects").exists()]
        for objects in (store / "objects").glob("??"):
            subprocess.run(["rm", "-rf", str(objects)], check=True)
        self.assertEqual(self.arrived(self.submit())["a.dat"][1], b"else\n")

    def test_line_ends_encodings_and_ids_go_as_they_lie_here(self):
        (self.work / ".gitattributes").write_text("*.bat text eol=crlf\n*.txt text\n*.id ident\n*.u16 working-tree-encoding=UTF-16\n")
        want = {"run.bat": b"a\r\nb\r\n", "mixed.txt": b"a\r\nb\n", "plain.txt": b"a\n", "x.id": b"$Id: 12 $\n",
                "wide.u16": "\u4e00a".encode("utf-16")}
        for name, body in want.items():
            (self.work / name).write_bytes(body)
        for prepare in (lambda: None, self.commit):         # untracked, and unchanged since the commit
            prepare()
            got = self.arrived(self.submit())
            self.assertEqual({name: got[name][1] for name in want}, want)
        self.assertEqual(git(self.work, "show", "HEAD:run.bat"), b"a\nb\n")
        # Git still holds what the attributes made that were there when it was committed.
        (self.work / ".gitattributes").write_text("")
        self.assertEqual(self.arrived(self.submit())["run.bat"][1], want["run.bat"])
        (self.work / ".gitattributes").unlink()
        self.assertEqual(self.arrived(self.submit())["run.bat"][1], want["run.bat"])

    def test_line_ends_this_mac_converts_go_as_they_lie_here(self):
        git(self.work, "config", "core.autocrlf", "input")
        (self.work / "dos").write_bytes(b"a\r\nb\r\n")
        self.commit()
        self.assertEqual(git(self.work, "show", "HEAD:dos"), b"a\nb\n")
        self.assertEqual(self.arrived(self.submit())["dos"][1], b"a\r\nb\r\n")

    def test_a_repository_without_any_of_this_starts_no_program_for_it(self):
        (self.work / ".gitattributes").write_text("# text=auto\n*.c diff=cpp linguist-generated -text\n")
        self.commit()
        (self.work / "main.c").write_text("edited\n")
        with mock.patch.object(Repository, "git", autospec=True, side_effect=Repository.git) as asked:
            self.submit()
        self.assertEqual([call.args[1] for call in asked.call_args_list], ["add", "write-tree", "pack-objects"])

    def test_line_ends_that_are_the_same_cost_one_look(self):
        (self.work / ".gitattributes").write_text("* text=auto\n")
        self.commit()
        self.submit()
        (self.work / "main.c").write_text("edited\n")
        with mock.patch.object(Repository, "git", autospec=True, side_effect=Repository.git) as asked:
            self.submit()
        self.assertEqual([call.args[1] for call in asked.call_args_list], ["add", "write-tree", "pack-objects"])
        (self.work / "main.c").write_bytes(b"edited\r\n")
        self.assertEqual(self.arrived(self.submit())["main.c"][1], b"edited\r\n")

    # --- files git is told not to look at ---

    def marks(self, version):
        for name in ("assumed", "assumed-gone", "skipped", "skipped-gone", "same", "sub/below-a", "sub/below-b"):
            path = self.work / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("old\n")
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "--allow-empty", "-m", "marks")
        git(self.work, "update-index", "--index-version", str(version), "--force-write-index")
        git(self.work, "update-index", "--assume-unchanged", "assumed", "assumed-gone", "same")
        git(self.work, "update-index", "--skip-worktree", "skipped", "skipped-gone", "sub/below-b")
        for name in ("assumed", "skipped", "sub/below-b"):
            (self.work / name).write_text("new\n")
        for name in ("assumed-gone", "skipped-gone"):
            (self.work / name).unlink()
        self.assertEqual(git(self.work, "status", "--porcelain"), b"")

    def test_marked_files_go_as_they_lie_here(self):
        for version in (2, 4):
            with self.subTest(version):
                self.marks(version)
                before = (self.work / ".git/index").read_bytes()
                self.assertEqual(before[7], 3 if version == 2 else 4)
                asked = self.submit()
                got = self.arrived(asked)
                self.assertEqual({name: got[name][1] for name in ("assumed", "skipped", "same", "sub/below-a", "sub/below-b")},
                                 {"assumed": b"new\n", "skipped": b"new\n", "same": b"old\n", "sub/below-a": b"old\n",
                                  "sub/below-b": b"new\n"})
                self.assertEqual([name for name in got if "gone" in name], [])
                self.assertTrue(asked["dirty"])
                self.assertEqual((self.work / ".git/index").read_bytes(), before)
                git(self.work, "update-index", "--no-assume-unchanged", "assumed", "assumed-gone", "same")
                git(self.work, "update-index", "--no-skip-worktree", "skipped", "skipped-gone", "sub/below-b")

    def test_names_longer_than_the_index_says(self):
        for hashed, form in ((20, "sha1"), (32, "sha256")):
            repo = self.tmp / form
            repo.mkdir()
            git(repo, "init", "-q", f"--object-format={form}")
            blob = git(repo, "hash-object", "-w", "--stdin", input=b"12345").decode().strip()
            names = ["a", "b" * 4094, "c" * 4095, "d" * 5003, "e"]
            for version in ("2", "4"):
                git(repo, "update-index", "--index-version", version, "--index-info",
                    input="".join(f"100644 {blob}\t{name}\n" for name in names).encode())
                git(repo, "update-index", "--skip-worktree", "c" * 4095, "e")
                data = (repo / ".git/index").read_bytes()
                found, apart = index.marked(data, hashed)
                self.assertEqual((len(found), apart), (2, False))
                self.assertEqual([(entry[0].decode(), entry[3]) for entry in index.files(data, hashed)],
                                 [(name, blob) for name in names])
                (repo / ".git/index").write_bytes(index.unmarked(data, found, hashed))
                self.assertEqual({line[0] for line in git(repo, "ls-files", "-v").decode().splitlines()}, {"H"})
                git(repo, "fsck")

    def test_marks_in_a_split_index(self):
        git(self.work, "config", "core.splitIndex", "true")
        self.marks(2)
        git(self.work, "update-index", "--split-index")
        got = self.arrived(self.submit())
        self.assertEqual((got["assumed"][1], got["skipped"][1], "skipped-gone" in got), (b"new\n", b"new\n", False))

    def test_an_edit_of_a_marked_file_that_its_time_does_not_tell(self):
        path = self.work / "assumed"
        for text in ("old\n", "new\n"):
            path.write_text(text)
            os.utime(path, (1_700_000_000, 1_700_000_000))
            if text == "old\n":
                git(self.work, "config", "core.trustctime", "false")
                self.commit()
                git(self.work, "update-index", "--assume-unchanged", "assumed")
        self.assertEqual(self.arrived(self.submit())["assumed"][1], b"new\n")

    def test_a_sparse_checkout_goes_as_it_is(self):
        for path in ("in/a", "out/a", "out/deep/b"):
            (self.work / path).parent.mkdir(parents=True, exist_ok=True)
            (self.work / path).write_text("x\n")
        self.commit()
        for sparse in ("--no-sparse-index", "--sparse-index"):
            with self.subTest(sparse):
                git(self.work, "sparse-checkout", "set", "--cone", sparse, "in")
                self.assertFalse((self.work / "out").exists())
                (self.work / "in/a").write_text("edited\n")
                got = self.arrived(self.submit())
                self.assertEqual({path: body for path, (_, body) in got.items() if "/" in path}, {"in/a": b"edited\n"})
                self.assertIn("main.c", got)
                (self.work / "out/deep").mkdir(parents=True)
                (self.work / "out/deep/b").write_text("put here by hand\n")
                self.assertEqual(self.arrived(self.submit())["out/deep/b"][1], b"put here by hand\n")
                git(self.work, "checkout", "-q", "-f", "main")
                subprocess.run(["rm", "-rf", str(self.work / "out")], check=True)
                git(self.work, "sparse-checkout", "disable")
                git(self.work, "checkout", "-q", "-f", "main")

    def test_no_hook_of_the_repository_runs(self):
        hook = self.work / ".git/hooks/post-index-change"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\ntouch '{self.tmp}/ran'\n")
        hook.chmod(0o755)
        (self.work / "main.c").write_text("edited\n")
        self.submit()
        self.assertFalse((self.tmp / "ran").exists())

    def test_a_merge_in_progress_goes_as_the_files_are(self):
        git(self.work, "checkout", "-q", "-b", "theirs")
        (self.work / "main.c").write_text("theirs\n")
        self.commit()
        git(self.work, "checkout", "-q", "main")
        (self.work / "main.c").write_text("ours\n")
        self.commit()
        git(self.work, "merge", "theirs", check=False)
        self.assertIn(b"<<<<<<<", self.arrived(self.submit())["main.c"][1])
        self.assertIn(b"UU main.c", git(self.work, "status", "--porcelain"))

    def test_a_coordinator_that_lost_its_source_gets_it_again(self):
        self.submit()
        repo = self.pool.repo("someone/thing")
        subprocess.run(["rm", "-rf", str(repo)], check=True)
        (self.work / "main.c").write_text("edited\n")
        self.assertEqual(self.arrived(self.submit())["main.c"][1], b"edited\n")

    def test_what_the_coordinator_has_and_this_clone_does_not_is_no_trouble(self):
        repo = self.pool.repo("someone/thing")
        tree = git(repo, "hash-object", "-w", "-t", "tree", "--stdin", input=b"").decode().strip()
        foreign = git(repo, "commit-tree", tree, "-m", "elsewhere").decode().strip()
        git(repo, "update-ref", "refs/jobs/x", foreign)
        self.assertIn("main.c", self.arrived(self.submit()))
        with mock.patch.object(snapshot.Snapshot, "present", side_effect=AssertionError):   # and is not tried again
            (self.work / "main.c").write_text("edited\n")
            self.submit()

    def test_two_runs_of_one_worktree_at_once(self):
        for n in range(40):
            (self.work / f"f{n}").write_text(f"{n}\n")
        out = []
        script = f"import sys; sys.path[:0] = {sys.path!r}\nfrom pool.client import cli; sys.exit(cli.main(sys.argv[1:]))"
        runs = [subprocess.Popen([sys.executable, "-c", script, "run", "--detach", "--", f"echo {n}"], cwd=self.work,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for n in range(5)]
        for run in runs:
            said, err = run.communicate(timeout=60)
            self.assertEqual(run.returncode, 0, err)
            out.append(self.job(int(said))["submission"]["commit"])
        self.assertEqual(len(set(out)), 1)
        self.assertEqual(len(self.arrived({"project": "someone/thing", "commit": out[0]})), 42)

    def test_files_that_come_and_go_while_git_looks(self):
        stop = threading.Event()

        def churn():
            n = 0
            while not stop.is_set():
                path = self.work / f"tmp{n % 7}"
                path.write_text(str(n))
                path.unlink()
                time.sleep(0.02)
                n += 1
        thread = threading.Thread(target=churn)
        thread.start()
        try:
            for _ in range(5):
                self.assertIn("main.c", self.arrived(self.submit()))
        finally:
            stop.set()
            thread.join()

    def refused(self, *words, cwd=None):
        code, out, err = self.client("run", "--detach", "--", "true", cwd=cwd)
        self.assertEqual((code, out), (240, ""), err)
        for word in words:
            self.assertIn(word, err)
        self.assertEqual(self.pool.jobs, {})

    def test_a_repository_inside_is_refused_with_what_to_do(self):
        inner = self.work / "vendor/inner"
        inner.mkdir(parents=True)
        git(inner, "init", "-q")
        (inner / "a").write_text("a")
        self.refused("vendor/inner", "ignore")          # git's own no: it has no commit yet
        git(inner, "add", "-A")
        git(inner, "commit", "-q", "-m", "inner")
        self.refused("vendor/inner is a git repository inside", "info/exclude")
        with open(self.work / ".git/info/exclude", "a") as f:
            f.write("/vendor/inner\n")
        self.submit()

    def test_a_submodule_is_refused(self):
        inner = self.tmp / "inner"
        inner.mkdir()
        git(inner, "init", "-q")
        (inner / "a").write_text("a")
        git(inner, "add", "-A")
        git(inner, "commit", "-q", "-m", "inner")
        git(self.work, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(inner), "dep")
        self.commit()
        self.refused("submodules (dep)")

    def test_a_file_of_the_size_that_looks_like_a_submodule_is_none(self):
        (self.work / "blob").write_bytes(b"x" * 0xE000)
        with mock.patch.object(Repository, "git", autospec=True, side_effect=Repository.git) as asked:
            self.submit()
        self.assertIn("ls-files", [call.args[1] for call in asked.call_args_list])

    def test_places_that_have_no_source_state(self):
        bare = self.tmp / "nothing"
        bare.mkdir()
        self.refused("no git worktree here", cwd=bare)
        git(bare, "init", "-q")
        self.refused("Commit something first", cwd=bare)
        shallow = self.tmp / "shallow"
        self.commit_twice()
        git(self.tmp, "clone", "-q", "--depth", "1", f"file://{self.work}", str(shallow))
        self.refused("git fetch --unshallow", cwd=shallow)

    def commit_twice(self):
        for text in ("a", "b"):
            (self.work / "main.c").write_text(text)
            self.commit()

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_file_that_cant_be_read_is_named(self):
        path = self.work / "secret"
        path.write_text("x")
        path.chmod(0)
        self.addCleanup(path.chmod, 0o600)
        self.refused("secret", "Permission denied")

    def test_a_repository_named_by_sha256(self):
        self.work = self.tmp / "modern"
        self.work.mkdir()
        git(self.work, "init", "-q", "--object-format=sha256")
        git(self.work, "remote", "add", "origin", "https://example.com/someone/modern.git")
        (self.work / "a").write_text("a")
        self.commit()
        (self.work / "a").write_text("b")
        path = self.pool.root / "someone/modern.git"
        path.parent.mkdir(parents=True)
        git(self.tmp, "init", "-q", "--bare", "--object-format=sha256", str(path))
        self.assertEqual(self.arrived(self.submit())["a"][1], b"b")

    def test_the_commit_written_here_is_the_one_git_would_write(self):
        (self.work / "main.c").write_text("edited\n")
        asked = self.submit()
        whole = git(self.pool.repo("someone/thing"), "cat-file", "commit", asked["commit"])
        self.assertEqual(hashlib.sha1(b"commit %d\0" % len(whole) + whole).hexdigest(), asked["commit"])
        git(self.pool.repo("someone/thing"), "fsck", "--strict")

    def test_an_old_store_starts_anew_and_abandoned_ones_go(self):
        (self.work / "large").write_bytes(os.urandom(50_000))
        self.submit()
        [store] = (self.tmp / "cache/devcloud/pool").iterdir()
        other = store.with_name("other-1")
        (other / "objects").mkdir(parents=True)
        (other / "lock").touch()
        os.utime(other / "lock", (0, 0))
        os.utime(store / "objects/info/alternates", (0, 0))
        user = os.open(store / "lock", os.O_RDWR)
        import fcntl
        fcntl.flock(user, fcntl.LOCK_SH)                # while another run uses it, it stays
        self.submit()
        self.assertTrue((store / "objects").exists())
        os.close(user)
        self.submit()
        self.assertFalse((store / "objects").exists())
        self.assertFalse(other.exists())
        self.assertIn("large", self.arrived(self.submit()))
        self.assertLess(time.time() - (store / "objects/info/alternates").stat().st_mtime, 60)

    def test_a_project_name_never_carries_the_origins_password(self):
        git(self.work, "remote", "set-url", "origin", "https://user:synthetic@example.com/thing.git")
        self.refused("--project owner/repo")
        self.assertNotIn("synthetic", self.client("run", "--detach", "--", "true")[2])
        self.client("ps")
        self.assertNotIn("synthetic", str(self.pool.asked))
        self.assertEqual(self.submit("--project", "someone/thing")["project"], "someone/thing")

    def test_project_names(self):
        from pool.client.common import project_of
        for url in ("git@host:own/repo.git", "https://u:p@host/own/repo", "ssh://git@host:22/own/repo.git\n", "/x/own/repo/"):
            self.assertEqual(project_of(url), "own/repo", url)
        for url, name in (("host:own/repo", "own/repo"), ("[::1]:own/repo.git", "own/repo"), ("../own/repo", "own/repo"),
                          ("https://host/own/repo.git?token=se/cret", "own/repo"), ("https://host/own/repo#a/b", "own/repo")):
            self.assertEqual(project_of(url), name, url)
        # A server that has the repository at its root: what stands before it is no owner, and may be a secret.
        for url in ("https://user:synthetic@host/repo.git", "https://synthetic@host/repo", "ssh://git@host:22/repo",
                    "https://host/repo?a=b/synthetic", "https://host/repo#x/synthetic", "user:synthetic@host/repo",
                    "https://user:syn/thetic@host/repo", "x::https://user:synthetic@host/repo", "git@host:repo", "../repo"):
            self.assertIsNone(project_of(url), url)
        self.assertIsNone(project_of(""))
        self.assertIsNone(project_of(str(pathlib.PurePath("repo"))))


if __name__ == "__main__":
    unittest.main()
