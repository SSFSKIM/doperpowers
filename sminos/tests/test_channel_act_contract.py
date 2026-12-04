#!/usr/bin/env python3
"""The channel door's published set (sminos/types/channel-act/) and the door held to it (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, §1, §2 and §7).

- The set: the generator (channel-act-contract.gen.py --check) reproduces it byte for byte; the manifest is its
  files'; every schema keeps to the sheet's keyword subset.
- Every example validates: each line, and the door's check takes it as it is; each verdict, `--set`'s line among
  them, which is what `sminos channel act --set` prints, byte for byte and exit 0, from a session too.
- Each invalid line fails the schema, and the door refuses a call holding it (exit 2) with nothing applied, a good
  line before it neither; each rejected line (what the schema cannot say: `v` 1.0, a lone surrogate in a name)
  passes the schema and is refused by the door the same way. `--set`'s `acts` is pinned whole.

The verdicts the door prints while it acts are validated in test_channel_act.py.
Run: python3 -B sminos/tests/test_channel_act_contract.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "skills", "sminos", "scripts")
SET = os.path.join(PLUGIN, "types", "channel-act")
GEN = os.path.join(HERE, "channel-act-contract.gen.py")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smcac."))
for var in ("CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "SMINOS_RL10", "MAWS_LANE"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), DAEMON_HOST="testhost")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
import sminos  # noqa: E402
import sheet_schema  # noqa: E402
import sminos_channel_act as door  # noqa: E402
import sminos_doors as doors  # noqa: E402


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


SCHEMA = {n: load(os.path.join(SET, "schema", n + ".schema.json")) for n in ("act-line", "verdict")}


class Stdin:
    def __init__(self, data):
        self.buffer = io.BytesIO(data)

    def isatty(self):
        return False


def run(argv, stdin=b"", session=None):
    """sminos run in this process: (exit, standard output, standard error)."""
    out, err = io.StringIO(), io.StringIO()
    env = {"CLAUDE_CODE_SESSION_ID": session} if session else {}
    with mock.patch.dict(os.environ, env), mock.patch.object(sys, "stdin", Stdin(stdin)), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            sminos.main(argv)
            code = 0
        except SystemExit as e:
            code = e.code or 0
    sminos.forget_caches()
    return code, out.getvalue(), err.getvalue()


class TheSet(unittest.TestCase):
    def test_the_generator_reproduces_the_set_byte_for_byte(self):
        got = subprocess.run([sys.executable, "-B", GEN, "--check"], capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertRegex(got.stdout, r"^channel-act-contract: digest [0-9a-f]{64}\n$")

    def test_the_manifest_is_its_files(self):
        m = load(os.path.join(SET, "MANIFEST.json"))
        have = {}
        for d, _, names in os.walk(SET):
            for n in names:
                p = os.path.relpath(os.path.join(d, n), SET)
                if p != "MANIFEST.json":
                    with open(os.path.join(d, n), "rb") as f:
                        have[p] = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(m["files"], have)
        self.assertEqual((m["v"], m["version"]), (1, door.SET))
        lines = "".join("%s  %s\n" % (h, p) for p, h in sorted(have.items()))
        self.assertEqual(m["digest"], hashlib.sha256(lines.encode()).hexdigest())

    def test_every_schema_keeps_to_the_subset(self):
        allowed = sheet_schema.KEYWORDS | sheet_schema.ANNOTATIONS

        def walk(node, path):
            if isinstance(node, dict):
                for k, v in node.items():
                    if not path.endswith(("properties", "$defs")):
                        self.assertIn(k, allowed, "%s.%s" % (path, k))
                    walk(v, path + "." + k)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, "%s[%d]" % (path, i))
        for name, s in SCHEMA.items():
            walk(s, name)

    def test_every_example_validates_and_the_door_takes_every_line(self):
        lines = load(os.path.join(SET, "examples", "lines.json"))
        self.assertEqual(sorted(x["act"] for x in lines), sorted(door.ACTS), "one line of each act")
        for i, line in enumerate(lines):
            self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], line), [], "lines.json[%d]" % i)
            self.assertEqual(door.check_line(dict(line)), line, "the door takes what the schema takes")
        for i, v in enumerate(load(os.path.join(SET, "examples", "verdicts.json"))):
            self.assertEqual(sheet_schema.errors(SCHEMA["verdict"], v), [], "verdicts.json[%d]" % i)

    def test_set_prints_the_published_line_from_any_caller(self):
        published = load(os.path.join(SET, "examples", "verdicts.json"))[-1]
        self.assertEqual(published, door.set_line())
        for session in (None, "6a1f0c2e-3b4d-4e5f-8a6b-7c8d9e0f1a2b"):
            with self.subTest(session=session):
                code, out, err = run(["channel", "act", "--set"], session=session)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, '{"v":1,"door":"channel-act","set":1,"acts":["add","remove","pin","unpin",'
                                      '"retire","create"]}\n')
        self.assertFalse(os.path.exists(os.path.join(os.environ["SMINOS_HOME"], "doors")), "nothing written")

    def test_each_rejected_line_passes_the_schema_and_the_door_refuses_the_call(self):
        good = json.dumps(load(os.path.join(SET, "examples", "lines.json"))[2])
        vectors = load(os.path.join(SET, "examples", "rejected.json"))
        self.assertEqual(len(vectors), 2)
        for v in vectors:
            with self.subTest(why=v["why"]):
                self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], json.loads(v["line"])), [],
                                 "the schema takes it")
                code, out, _ = run(["channel", "act"], (good + "\n" + v["line"] + "\n").encode())
                self.assertEqual((code, out), (2, ""))
                self.assertFalse(os.path.exists(os.path.join(os.environ["SMINOS_HOME"], "doors", "channel-act",
                                                             "ledger.json")), "nothing applied, no key kept")

    def test_set_lists_exactly_the_published_acts(self):
        published = load(os.path.join(SET, "examples", "verdicts.json"))[-1]
        acts = published["acts"]
        for why, other in (("one act repeated", acts[:5] + acts[:1]), ("two acts reordered", [acts[1], acts[0]] + acts[2:])):
            with self.subTest(why):
                self.assertEqual(len(other), len(acts))
                self.assertNotEqual(sheet_schema.errors(SCHEMA["verdict"], {**published, "acts": other}), [],
                                    "acts is pinned whole, in its order")

    def test_each_invalid_line_fails_the_schema_and_the_door_refuses_the_call(self):
        good = json.dumps(load(os.path.join(SET, "examples", "lines.json"))[2])
        vectors = load(os.path.join(SET, "examples", "invalid.json"))
        self.assertTrue(vectors)
        for v in vectors:
            with self.subTest(why=v["why"]):
                self.assertNotEqual(sheet_schema.errors(SCHEMA["act-line"], json.loads(v["line"])), [],
                                    "the schema refuses it")
                with self.assertRaises(doors.Refused) as got:
                    doors.read_lines((good + "\n" + v["line"] + "\n").encode(), door.check_line)
                self.assertEqual(got.exception.code, doors.EXIT_USAGE)
                code, out, _ = run(["channel", "act"], (good + "\n" + v["line"] + "\n").encode())
                self.assertEqual((code, out), (2, ""))
                self.assertFalse(os.path.exists(os.path.join(os.environ["SMINOS_HOME"], "doors", "channel-act",
                                                             "ledger.json")), "nothing applied, no key kept")


if __name__ == "__main__":
    unittest.main()
