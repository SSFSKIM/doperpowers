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
from pool.client import snapshot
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

    def test_project_names(self):
        from pool.client.common import project_of
        for url in ("git@host:own/repo.git", "https://u:p@host/own/repo", "ssh://git@host:22/own/repo.git\n", "/x/own/repo/"):
            self.assertEqual(project_of(url), "own/repo", url)
        self.assertIsNone(project_of(""))
        self.assertIsNone(project_of(str(pathlib.PurePath("repo"))))


if __name__ == "__main__":
    unittest.main()
