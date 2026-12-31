#!/usr/bin/env python3
"""What .github/ci-kit.yml promises of the suites it cuts: each share a runner can be asked for has its gate, and the gates
that build devcloud's image run on a change of whatever they read of the plugin."""
import os
import re
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Under devcloud/, what neither the image nor an integration case reads, so a change there alone builds no image. A
# directory or a test file that comes new belongs here or in the paths of the three gates (`&devcloud-host`).
NOT_READ = {
    ".claude-plugin": "the marketplace's case installs it, but every shipped change moves the version in it",
    "CLAUDE.md": "a document", "README.md": "a document",
    "bin": "a session's PATH on the person's machine; the image has boot/devcloud",
    "pool": "the queue in front of the pool's machines, tested by the unit tests; no host runs it from the image",
    "skills": "what a session is told",
    "types": "for the type check (the mods-types gate)",
    "tests/mods": "the devcloud-mods gate", "tests/unit": "the devcloud-unit gates",
    "tests/unit-seconds.json": "the devcloud-unit gates",
    "tests/pool_cloud_live.py": "the pool's", "tests/pool_faults.py": "the pool's",
    "tests/pool_growth.py": "the pool's", "tests/pool_sim.py": "the pool's",
}


def gates():
    with open(os.path.join(ROOT, ".github", "ci-kit.yml")) as f:
        return f.read()


class Shares(unittest.TestCase):
    def test_each_share_of_a_suite_has_its_gate(self):
        for part in ("SMINOS_PART=", "DEVCLOUD_PART=unit-", "TASK_PART="):
            with self.subTest(part=part):
                shares = re.findall(re.escape(part) + r"(\d+)/(\d+) ", gates())
                n = len(shares)
                self.assertGreater(n, 0)
                self.assertEqual(shares, [(str(k), str(n)) for k in range(1, n + 1)])


class DevcloudImage(unittest.TestCase):
    def test_every_part_of_devcloud_is_in_its_paths_or_named_as_not_read(self):
        listed = re.search(r"paths: &devcloud-host\n((?: +- \".*\"\n)+)", gates()).group(1)
        read = {p.removesuffix("/**") for p in re.findall(r'"devcloud/(.*)"', listed)}
        files = subprocess.run(["git", "-C", ROOT, "ls-files", "devcloud"], capture_output=True, text=True, check=True).stdout
        parts = {re.match(r"devcloud/((?:tests/)?[^/]+)", f).group(1) for f in files.splitlines()}
        self.assertEqual(parts - read - set(NOT_READ), set(), "say whether the image's gates read it (NOT_READ)")
        self.assertEqual((read | set(NOT_READ)) - parts, set(), "named, and no longer there")
        self.assertEqual(read & set(NOT_READ), set())


if __name__ == "__main__":
    unittest.main()
