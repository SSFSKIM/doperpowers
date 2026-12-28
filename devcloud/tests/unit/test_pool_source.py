"""What the coordinator keeps of the repositories: real git, a clone that edits and submits."""

import os
import pathlib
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
        for name, value in (("STATES", 3), ("PACKS", 4)):
            patch = mock.patch.object(source, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *args, data=b""):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=self.clone, input=data, capture_output=True,
                              check=True).stdout.strip()

    def state(self, n):
        """A source state: one line after the big file, on top of the one commit there is, as the client makes it."""
        (self.clone / "big").write_bytes(self.big + b"%d" % n)
        self.git("add", "-A")
        tree = self.git("write-tree").decode()
        return self.git("commit-tree", tree, *(["-p", self.base] if hasattr(self, "base") else []), "-m", str(n)).decode()

    def send(self, commit, held=()):
        pack = self.git("pack-objects", "--revs", "--thin", "--stdout", "-q", data="".join(f"{x}\n" for x in [commit, *("^" + h for h in held)]).encode())
        self.sources.receive("p", commit, pack)
        return len(pack)

    def size(self):
        return sum(path.stat().st_size for path in (self.sources.repo("p") / "objects/pack").glob("*.pack"))

    def whole(self, commit):
        return self.sources.pack("p", commit, []).startswith(b"PACK")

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

        # A week later only the newest ones are left, and those of jobs that wait.
        with mock.patch.object(source, "KEPT_S", -60), mock.patch.object(source, "KEPT_SHORT_S", -60):
            self.sources.tidy({made[0]})
        self.assertEqual(self.sources.have("p"), [*made[:-4:-1], made[0]])
        self.assertTrue(all(map(self.whole, self.sources.have("p"))))
        with self.assertRaises(wire.WireError) as gone:
            self.sources.pack("p", made[1], [])
        self.assertEqual(gone.exception.body["code"], "gone")

        # What only the others had stays a day, then goes. Meanwhile nothing new may lean on it.
        repo = self.sources.repo("p")
        self.assertTrue((repo / "dropped").exists())
        later = self.git("commit-tree", self.git("rev-parse", made[1] + "^{tree}").decode(), "-p", made[1], "-m", "later").decode()
        with self.assertRaises(wire.WireError) as need:
            self.send(later, [made[1]])
        self.assertEqual(need.exception.body["code"], "need-source")
        self.assertNotIn(made[1], need.exception.body["have"])
        self.send(later, need.exception.body["have"][:3])
        self.assertTrue(self.whole(later))
        old = time.time() - 3 * 86400
        for path in (repo / "objects/pack").iterdir():
            os.utime(path, (old, old))
        os.utime(repo / "dropped", (0, 0))
        kept = self.sources.have("p")
        self.sources.tidy(set(kept))
        self.assertTrue(all(map(self.whole, kept)))

    def test_one_that_was_cut_off_comes_again(self):
        self.base = self.state(0)
        pack = self.git("pack-objects", "--revs", "--stdout", "-q", data=self.base.encode() + b"\n")
        with mock.patch.object(source.wire, "sync_dir", side_effect=[None, OSError]), self.assertRaises(OSError):
            self.sources.receive("p", self.base, pack)
        self.assertEqual(self.sources.have("p"), [])
        self.sources.receive("p", self.base, pack)
        self.assertTrue(self.whole(self.base))


if __name__ == "__main__":
    unittest.main()
