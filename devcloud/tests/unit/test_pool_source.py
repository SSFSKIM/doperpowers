"""What the coordinator keeps of the repositories: real git, a clone that edits and submits."""

import os
import pathlib
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

import _path  # noqa: F401
from pool import wire
from pool.coord import source


class SourceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.clone, state = pathlib.Path(folder.name) / "clone", pathlib.Path(folder.name) / "state"
        self.clone.mkdir()
        state.mkdir()
        self.git("init", "-q")
        self.big = os.urandom(200_000)
        (self.clone / "big").write_bytes(self.big)
        self.sources = source.Sources(state)
        for name, value in (("STATES", 3), ("PACKS", 4), ("SPARE", 0)):
            patch = mock.patch.object(source, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *args, data=b""):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=self.clone, input=data, capture_output=True,
                              check=True).stdout

    def state(self, n):
        """A source state: one line after the big file, on top of the one commit there is, as the client makes it."""
        (self.clone / "big").write_bytes(self.big + b"%d" % n)
        self.git("add", "-A")
        return self.commit(self.git("write-tree").decode().strip(), str(n), *(["-p", self.base] if hasattr(self, "base") else []))

    def commit(self, tree, says, *parent):
        return self.git("commit-tree", tree, *parent, "-m", says).decode().strip()

    def send(self, commit, held=()):
        pack = self.git("pack-objects", "--revs", "--thin", "--stdout", "-q", data="".join(f"{x}\n" for x in [commit, *("^" + h for h in held)]).encode())
        self.sources.receive("p", commit, pack)
        return len(pack)

    def size(self):
        return sum(path.stat().st_size for path in (self.sources.repo("p") / "objects/pack").glob("*.pack"))

    def whole(self, commit):
        return self.sources.pack("p", commit, []).read().startswith(b"PACK")

    def test_a_day_of_submissions(self):
        self.base = self.state(0)
        self.send(self.base)
        made = [self.state(n) for n in range(1, 7)]
        self.assertTrue(all(self.send(commit, [self.base]) < 5000 for commit in made))
        self.assertGreater(self.size(), 7 * 200_000)            # each pack has the big file whole
        self.sources.tidy(set())
        self.assertLess(self.size(), 300_000)
        self.assertEqual(len(self.sources.have("p")), 7)
        self.assertTrue(all(map(self.whole, made)))

        # A week later only the newest ones are left, and those of jobs that wait or were submitted again meanwhile.
        repo, week = self.sources.repo("p"), time.time() + 8 * 86400
        self.sources.receive("p", made[1], b"")
        self.assertEqual(self.sources.have("p")[0], made[1])
        self.sources.tidy({made[0]}, now=week)
        kept = self.sources.have("p")
        self.assertEqual(kept, [made[1], made[5], made[4], made[0]])
        self.assertTrue(all(map(self.whole, kept)))
        with self.assertRaises(wire.WireError) as gone:
            self.sources.pack("p", made[2], [])
        self.assertEqual(gone.exception.body["code"], "gone")
        self.assertEqual(len(list((repo / "objects/pack").glob("*.pack"))), 1)

        # A Mac that remembers one that went is told what there is.
        later = self.commit(made[2] + "^{tree}", "later", "-p", made[2])
        with self.assertRaises(wire.WireError) as need:
            self.send(later, [made[2]])
        self.assertEqual(need.exception.body["code"], "need-source")
        self.assertNotIn(made[2], need.exception.body["have"])
        self.send(later, need.exception.body["have"][:3])
        self.assertTrue(self.whole(later))

        # Not again before the week is over; the disk being short, after a day.
        self.sources.tidy(set(), now=week + 2 * 86400)
        self.assertIn(made[0], self.sources.have("p"))
        with mock.patch.object(source, "SPARE", 1.0):
            self.sources.tidy(set(), now=week + 2 * 86400)
        self.assertNotIn(made[0], self.sources.have("p"))

    def test_submissions_go_on_while_old_ones_go(self):
        self.base = self.state(0)
        self.send(self.base)
        made = [self.state(n) for n in range(1, 8)]
        for commit in made[:-1]:
            self.send(commit, [self.base])
        closure = self.sources.closure

        def meanwhile(repo, commits, beside):
            packed = closure(repo, commits, beside)
            if not beside:
                self.sources.receive("p", made[0], b"")         # an old one again, which was not to stay
                self.send(made[-1], [self.base])
            return packed
        with mock.patch.object(self.sources, "closure", meanwhile):
            self.sources.tidy(set(), now=time.time() + 8 * 86400)
        kept = self.sources.have("p")
        self.assertIn(made[0], kept)
        self.assertEqual(kept[0], made[-1])
        self.assertTrue(all(map(self.whole, kept)))

    def test_an_edit_left_as_it_was(self):
        """The client names the trees of what is held too, so a file that two states share and no commit has does not come again."""
        (self.clone / "small").write_bytes(b"0")
        self.base = self.state(0)
        self.send(self.base)
        first = self.state(1)
        self.send(first, [self.base])
        (self.clone / "small").write_bytes(b"1")
        second = self.state(1)
        self.assertLess(self.send(second, [first, self.base, first + "^{tree}"]), 1000)
        self.assertTrue(self.whole(second))

    def test_one_that_was_cut_off_comes_again(self):
        self.base = self.state(0)
        pack = self.git("pack-objects", "--revs", "--stdout", "-q", data=self.base.encode() + b"\n")
        with mock.patch.object(source.wire, "sync_dir", side_effect=[None, OSError]), self.assertRaises(OSError):
            self.sources.receive("p", self.base, pack)
        self.assertEqual(self.sources.have("p"), [])
        self.sources.receive("p", self.base, pack)
        self.assertTrue(self.whole(self.base))

    def test_a_pack_nobody_waits_for_ends(self):
        self.base = self.state(0)
        self.send(self.base)
        slow = pathlib.Path(self.sources.root) / "git"
        slow.write_text("#!/bin/sh\ncase \"$*\" in *pack-objects*) exec sleep 60;; esac\nexec " + shutil.which("git") + ' "$@"\n')
        slow.chmod(0o755)
        begun = time.monotonic()
        with mock.patch.dict(os.environ, PATH=f"{self.sources.root}:{os.environ['PATH']}"), self.assertRaises(ConnectionAbortedError):
            self.sources.pack("p", self.base, [], gone=lambda: True)
        self.assertLess(time.monotonic() - begun, 20)
        with mock.patch.dict(os.environ, PATH=f"{self.sources.root}:{os.environ['PATH']}"), mock.patch.object(source, "FLOOR_GB", 1e9), \
                self.assertRaises(wire.WireError) as full:
            self.sources.pack("p", self.base, [])
        with mock.patch.dict(os.environ, PATH=f"{self.sources.root}:{os.environ['PATH']}"), mock.patch.object(source, "FLOOR_GB", 1e9), \
                self.assertRaisesRegex(OSError, "too full"):
            self.sources.closure(self.sources.repo("p"), [self.base], [])
        self.assertEqual((full.exception.status, full.exception.body["code"]), (503, "no-room"))
        for _ in range(source.SENDING):                         # and lets go of its place
            self.assertTrue(self.sources.sending.acquire(blocking=False))
        self.assertFalse(self.sources.sending.acquire(blocking=False))
        for _ in range(source.SENDING):
            self.sources.sending.release()
        self.assertTrue(self.whole(self.base))


if __name__ == "__main__":
    unittest.main()
