#!/usr/bin/env python3
"""`sminos list --spawned --json` (sminos_spawned.py): the threads a session spawned, through the real CLI in a
temp home — its spawn requests, a member whose origin names it, and the latest say between the two either way."""
import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), from this file's own directory, -I too
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "skills/sminos/scripts/sminos.py"
CALLER = "5eed0000-0000-4000-8000-0000000000b1"
OTHER = "5eed0000-0000-4000-8000-0000000000b2"
REVIEWER = "5eed0000-0000-4000-8000-0000000000c1"
ORPHAN = "5eed0000-0000-4000-8000-0000000000c2"
STRANGER = "5eed0000-0000-4000-8000-0000000000c3"
BY_ORIGIN = "5eed0000-0000-4000-8000-0000000000c4"


class ListSpawned(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="sminos-spawned-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.home = Path(cls.temp.name)
        cls.cwd = cls.home / "proj"
        cls.cwd.mkdir()
        cls.env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("SMINOS_", "SMNS_", "CLAUDE_CODE_")) or k == "SMINOS_TASK"}
        cls.env.update(HOME=str(cls.home), SMINOS_HOME=str(cls.home / "registry"), DAEMON_HOST="testhost",
                       SMINOS_THIN="0")
        subprocess.run(["git", "init", "-q", str(cls.cwd)], env=cls.env, check=True)
        cls.cli("project", "init", "--name", "proj")
        for alias, sid in (("reviewer", REVIEWER), ("stranger", STRANGER), ("by-origin", BY_ORIGIN)):
            subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("seat_fixture.py")), "proj", alias,
                            "--session", sid], cwd=cls.cwd, env=cls.env, check=True, capture_output=True)
        reg = cls.home / "registry"
        cls.pid = next(p.name for p in (reg / "projects").iterdir() if (p / "project.json").exists())
        spawns = reg / "spawns"
        spawns.mkdir()
        # The caller's two started spawns (one no view holds), another session's, and a refused one of the caller's.
        for rid, session, created, outcome in (
                ("a" * 16, CALLER, 100.0, {"outcome": "started", "alias": "reviewer", "address": "@reviewer",
                                           "session": REVIEWER, "short": REVIEWER[:8], "project": cls.pid}),
                ("b" * 16, CALLER, 200.0, {"outcome": "started", "alias": "far", "address": "@%s/%s" % (cls.pid, ORPHAN[:8]),
                                           "session": ORPHAN, "short": ORPHAN[:8], "project": cls.pid, "machine": "mini"}),
                ("c" * 16, OTHER, 300.0, {"outcome": "started", "alias": "stranger", "session": STRANGER,
                                          "short": STRANGER[:8], "project": cls.pid}),
                ("d" * 16, CALLER, 400.0, {"outcome": "refused", "reason": "no"})):
            (spawns / (rid + ".json")).write_text(json.dumps(
                {"id": rid, "created": created, "session": session, "report_to": "@x/" + session[:8], "outcome": outcome}))
        # A member whose record names the caller as its spawner, with no spawn request.
        records = reg / "session-records"
        records.mkdir(exist_ok=True)
        (records / (BY_ORIGIN + ".json")).write_text(json.dumps(
            {"session": BY_ORIGIN, "source": "launch", "basis": "launch", "origin": {"kind": "sminos-spawn", "spawnerSession": CALLER}, "owners": ["@machine"]}))
        log = reg / "projects" / cls.pid / "log"
        log.mkdir(parents=True, exist_ok=True)

        def say(writer, to, ts, text, seq):
            path = log / ("testhost.%s.jsonl" % writer)
            with open(path, "a") as f:
                f.write(json.dumps({"ts": ts, "writer": "testhost/" + writer, "seq": seq, "kind": "say", "from": "x",
                                    "to": [{"session": to, "alias": "y"}], "text": text}) + "\n")
        say(CALLER, REVIEWER, "2026-12-20T10:00:00.000Z", "@reviewer please review", 1)
        say(REVIEWER, CALLER, "2026-12-20T10:03:00.000Z", "@x/5eed0000 two findings", 1)
        say(REVIEWER, OTHER, "2026-12-20T10:04:00.000Z", "to someone else", 2)
        say(CALLER, ORPHAN, "2026-12-20T09:00:00.000Z", "hello far", 2)

    @classmethod
    def cli(cls, *args, session=None):
        env = dict(cls.env, **({"CLAUDE_CODE_SESSION_ID": session} if session else {}))
        r = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=cls.cwd, env=env, text=True, capture_output=True)
        if r.returncode:
            raise AssertionError(f"{args}: {r.returncode}\n{r.stdout}\n{r.stderr}")
        return r.stdout

    def test_the_callers_threads_only(self):
        out = json.loads(self.cli("list", "--spawned", "--json", session=CALLER))
        self.assertEqual((out["v"], out["session"]), (1, CALLER))
        by = {t["session"]: t for t in out["threads"]}
        self.assertEqual(set(by), {REVIEWER, ORPHAN, BY_ORIGIN})
        # Newest spawn first; a member found by its origin after them.
        self.assertEqual([t["session"] for t in out["threads"]], [ORPHAN, REVIEWER, BY_ORIGIN])
        r = by[REVIEWER]
        self.assertEqual((r["alias"], r["address"], r["project"], r["local"]), ("reviewer", "@reviewer", "proj", True))
        self.assertIsNotNone(r["state"])
        # The latest say between them either way, not the reviewer's say to another session.
        self.assertEqual(r["exchange"], {"dir": "in", "ts": "2026-12-20T10:03:00.000Z", "text": "@x/5eed0000 two findings"})
        far = by[ORPHAN]
        self.assertEqual((far["state"], far["machine"], far["local"], far["project"]), (None, "mini", False, None))
        self.assertEqual(far["exchange"]["dir"], "out")
        self.assertEqual(by[BY_ORIGIN]["address"], "@" + BY_ORIGIN[:8])

    def test_another_session_sees_its_own(self):
        out = json.loads(self.cli("list", "--spawned", "--json", session=OTHER))
        self.assertEqual([t["session"] for t in out["threads"]], [STRANGER])

    def test_outside_a_session_refused(self):
        env = dict(self.env)
        r = subprocess.run([sys.executable, "-B", str(CLI), "list", "--spawned", "--json"], cwd=self.cwd, env=env,
                           text=True, capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("inside a session", r.stderr)


if __name__ == "__main__":
    unittest.main()
