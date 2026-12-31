#!/usr/bin/env python3
"""The words door's published set (sminos/types/words/) and sminos held to it (the hosted store's H6, gate G-words:
docs/doperpowers/plans/2026-12-04-hosted-store-h6-words-gate.md, §1 to §4, G10 and §7).

- The set: the generator (words-contract.gen.py --check) reproduces it byte for byte; the manifest is its files';
  every schema keeps to the sheet's keyword subset.
- Every example validates: each line, and the door's check takes it as it is; each verdict, `--set`'s line among
  them, which is what `sminos words act --set` prints, byte for byte and exit 0, from a session too; each ask and
  answer (the uplink's own `press?` frames are validated in test_words_act.py).
- Each invalid line fails the schema, and the door refuses a call holding it (exit 2) with nothing applied, a good
  line before it neither; what the schema cannot say (`v` 1.0, a lone surrogate in the text, a date that names no
  day) is refused by the door the same way.
- Each closing note of examples/note.json is what sminos composes from what it was made from (sminos.reply_note).

The verdicts the door prints while it acts are validated in test_words_act.py.
Run: python3 -B sminos/tests/test_words_act_contract.py
"""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.dirname(HERE)
SCRIPTS = os.path.join(PLUGIN, "skills", "sminos", "scripts")
SET = os.path.join(PLUGIN, "types", "words")
GEN = os.path.join(HERE, "words-contract.gen.py")
BASE = os.path.realpath(tempfile.mkdtemp(prefix="smwac."))
for var in ("CLAUDE_CODE_SESSION_ID", "DAEMON_HOME", "AGORA_HOME", "SMINOS_RL10", "MAWS_LANE"):
    os.environ.pop(var, None)
os.environ.update(HOME=os.path.join(BASE, "home"), SMINOS_HOME=os.path.join(BASE, "s"), DAEMON_HOST="testhost")
sys.path.insert(0, HERE)
sys.path.insert(0, SCRIPTS)
import sminos  # noqa: E402
import sheet_schema  # noqa: E402
import sminos_doors as doors  # noqa: E402
import sminos_words_act as door  # noqa: E402


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


SCHEMA = {n: load(os.path.join(SET, "schema", n + ".schema.json")) for n in ("act-line", "verdict", "ask")}
LEDGER = os.path.join(os.environ["SMINOS_HOME"], "doors", "words", "ledger.json")


def no_doors():
    """The doors' directory gone, so each case's "nothing applied" is its own."""
    shutil.rmtree(os.path.join(os.environ["SMINOS_HOME"], "doors"), True)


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
        self.assertRegex(got.stdout, r"^words-contract: digest [0-9a-f]{64}\n$")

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


class Examples(unittest.TestCase):
    def test_every_example_validates_and_the_door_takes_every_line(self):
        for i, line in enumerate(load(os.path.join(SET, "examples", "lines.json"))):
            self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], line), [], "lines.json[%d]" % i)
            self.assertEqual(door.check_line(json.loads(json.dumps(line))), line, "the door takes what the schema takes")
        verdicts = load(os.path.join(SET, "examples", "verdicts.json"))
        for i, v in enumerate(verdicts):
            self.assertEqual(sheet_schema.errors(SCHEMA["verdict"], v), [], "verdicts.json[%d]" % i)
        self.assertEqual({v.get("delivery") for v in verdicts if v.get("verdict") == "applied"},
                         {"running", "waking", "held"}, "one of each delivery")
        for i, a in enumerate(load(os.path.join(SET, "examples", "asks.json"))):
            self.assertEqual(sheet_schema.errors(SCHEMA["ask"], a), [], "asks.json[%d]" % i)

    def test_the_verdicts_words_are_sminos_words(self):
        verdicts = load(os.path.join(SET, "examples", "verdicts.json"))
        said = {(v.get("delivery"), v.get("hold")): v["words"] for v in verdicts if v.get("verdict") == "applied"}
        words = sminos.sibling_module("sminos_words")
        self.assertEqual(said[("running", None)], words.RUNNING_WORDS)
        self.assertEqual(said[("waking", None)], words.WAKING_WORDS)
        for why in ("lane", *sminos.APP_HOLDS):
            self.assertEqual(said[("held", why)], sminos.held_line(why))
        self.assertEqual(said[("held", "cwd")], sminos.held_line("cwd", ending="else it is not delivered"))
        self.assertIn(doors.KEY_REUSED, [v.get("words") for v in verdicts])

    def test_set_prints_the_published_line_from_any_caller(self):
        no_doors()
        published = load(os.path.join(SET, "examples", "verdicts.json"))[-1]
        self.assertEqual(published, door.set_line())
        for session in (None, "6a1f0c2e-3b4d-4e5f-8a6b-7c8d9e0f1a2b"):
            with self.subTest(session=session):
                code, out, err = run(["words", "act", "--set"], session=session)
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out, '{"v":1,"door":"words","set":2,"acts":["reply"]}\n')
        self.assertFalse(os.path.exists(os.path.join(os.environ["SMINOS_HOME"], "doors")), "nothing written")

    def test_each_invalid_line_fails_the_schema_and_the_door_refuses_the_call(self):
        good = json.dumps(load(os.path.join(SET, "examples", "lines.json"))[0])
        vectors = load(os.path.join(SET, "examples", "invalid.json"))
        self.assertTrue(vectors)
        for v in vectors:
            no_doors()
            with self.subTest(why=v["why"]):
                self.assertNotEqual(sheet_schema.errors(SCHEMA["act-line"], json.loads(v["line"])), [],
                                    "the schema refuses it")
                code, out, _ = run(["words", "act"], (good + "\n" + v["line"] + "\n").encode())
                self.assertEqual((code, out), (2, ""))
                self.assertFalse(os.path.exists(LEDGER), "nothing applied, no key kept")

    def test_what_the_schema_cannot_say_the_door_refuses(self):
        good = load(os.path.join(SET, "examples", "lines.json"))[0]
        rest = json.dumps({k: v for k, v in good.items() if k != "v"}, separators=(",", ":"))
        for why, line in (("v written 1.0", '{"v":1.0,' + rest[1:]),
                          ("a lone surrogate in the text", json.dumps({**good, "text": "go \ud800 on"})),
                          ("a date that names no day", json.dumps({**good, "press": {**good["press"],
                                                                                     "at": "2026-02-30T09:00:00.000Z"}}))):
            no_doors()
            with self.subTest(why):
                self.assertEqual(sheet_schema.errors(SCHEMA["act-line"], json.loads(line)), [], "the schema takes it")
                code, out, _ = run(["words", "act"], (line + "\n").encode())
                self.assertEqual((code, out), (2, ""))
                self.assertFalse(os.path.exists(LEDGER))

    def test_set_lists_exactly_reply(self):
        published = load(os.path.join(SET, "examples", "verdicts.json"))[-1]
        self.assertNotEqual(sheet_schema.errors(SCHEMA["verdict"], {**published, "acts": ["reply", "reply"]}), [])

    def test_each_note_is_what_sminos_composes(self):
        for n in load(os.path.join(SET, "examples", "note.json")):
            with self.subTest(n["why"]):
                e = {"ts": n["recorded"], "press": {"key": "k", "at": n["press_at"]}}
                self.assertEqual(sminos.reply_note(e, n["wake_line"]), n["note"])
                self.assertEqual(n["note"].count(sminos.LINE_START), 1, "one paragraph of sminos's")


if __name__ == "__main__":
    unittest.main()
