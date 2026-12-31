#!/usr/bin/env python3
"""scripts/side_by_side.py and unittest_part.py: nothing listed is left out of the shares, no test out of the parts, and
a failure is one. And each share a gate names in .github/ci-kit.yml has its gate."""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import side_by_side  # noqa: E402

FILE = """import unittest
class A(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.ready = True
    def test_a(self): print("RAN A.a"); self.assertTrue(self.ready)
    def test_b(self): print("RAN A.b"); self.assertTrue(self.ready)
    def test_c(self): print("RAN A.c"); self.assertTrue(self.ready)
class B(unittest.TestCase):
    def test_a(self): print("RAN B.a")
    def test_b(self): print("RAN B.b")
if __name__ == "__main__":
    unittest.main()
"""


class SideBySide(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name

    def list(self, *lines):
        path = os.path.join(self.dir, "list")
        with open(path, "w") as f:
            for parts, command in lines:
                f.write("%s\t%d\ta label\t%s\n" % (self.dir, parts, command))
        return path

    def run_it(self, *args):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "side_by_side.py"), *args],
                           capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_every_suite_is_in_one_share_whatever_its_seconds_say(self):
        suites = side_by_side.read(self.list(*[(1 + i % 3, "python3 test_%d.py" % i) for i in range(40)]))
        self.assertEqual(len(suites), 79)
        for seconds in ({}, {s.key: i * 7 % 50 for i, s in enumerate(suites)}, {suites[0].key: 9999}):
            for n in (1, 3, 7):
                shares = side_by_side.shares(suites, seconds, n)
                self.assertEqual(len(shares), n)
                self.assertCountEqual([s.key for share in shares for s in share], [s.key for s in suites])

    def test_the_shares_take_about_the_same_time(self):
        suites = side_by_side.read(self.list(*[(1, "python3 test_%d.py" % i) for i in range(60)]))
        seconds = {s.key: 5 + i for i, s in enumerate(suites)}
        took = [sum(seconds[s.key] for s in share) for share in side_by_side.shares(suites, seconds, 5)]
        self.assertLess(max(took) - min(took), 20)

    def test_a_file_in_parts_runs_each_test_once_as_itself_and_as_a_module(self):
        with open(os.path.join(self.dir, "test_x.py"), "w") as f:
            f.write(FILE)
        for command in ("python3 test_x.py", "python3 -B -m unittest test_x"):
            code, out = self.run_it(self.list((2, command)))
            self.assertEqual(code, 0, out)
            self.assertCountEqual(re.findall(r"RAN (\S+)", out), ["A.a", "A.b", "A.c", "B.a", "B.b"])

    def test_a_failure_fails_the_run_and_is_named_last_with_what_it_said(self):
        code, out = self.run_it(self.list((1, "true"), (1, "sh -c 'echo why; exit 3'")))
        self.assertEqual(code, 1, out)
        self.assertIn("why\n  FAIL", out)
        self.assertRegex(out, r"1 of 2 suites FAILED:\n  sh -c .*: a label\n$")

    def test_a_suite_that_never_ends_is_killed_and_fails(self):
        path = self.list((1, "sh -c 'echo so far; sleep 60'"))
        said = io.StringIO()
        with unittest.mock.patch.object(side_by_side, "LIMIT", 0.5), contextlib.redirect_stdout(said):
            failed = side_by_side.run(side_by_side.read(path), 1, self.dir, [], [])
        self.assertEqual(len(failed), 1)
        self.assertIn("so far\nside_by_side: killed", said.getvalue())

    def test_its_seconds_are_read_back_from_its_own_lines(self):
        _, out = self.run_it(self.list((1, "true"), (1, "sh -c 'sleep 1.2'")))
        path = os.path.join(self.dir, "seconds.json")
        side_by_side.retime(path, "".join("ci / x\tstep\t2027-01-01T00:00:00.0Z %s\n" % x for x in out.splitlines()))
        with open(path) as f:
            self.assertRegex(f.read(), r'(?s)"sh -c sleep 1\.2": 1.*"true": 0')

    def test_each_share_of_the_sminos_suite_has_its_gate(self):
        with open(os.path.join(ROOT, ".github", "ci-kit.yml")) as f:
            parts = re.findall(r"SMINOS_PART=(\d)/(\d) ", f.read())
        n = len(parts)
        self.assertGreater(n, 0)
        self.assertEqual(parts, [(str(k), str(n)) for k in range(1, n + 1)])


if __name__ == "__main__":
    unittest.main()
