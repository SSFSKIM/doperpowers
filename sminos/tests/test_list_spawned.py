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
import unittest.mock
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "skills/sminos/scripts/sminos.py"
CALLER = "5eed0000-0000-4000-8000-0000000000b1"
OTHER = "5eed0000-0000-4000-8000-0000000000b2"
REVIEWER = "5eed0000-0000-4000-8000-0000000000c1"
ORPHAN = "5eed0000-0000-4000-8000-0000000000c2"
STRANGER = "5eed0000-0000-4000-8000-0000000000c3"
BY_ORIGIN = "5eed0000-0000-4000-8000-0000000000c4"
CUT_OFF = "5eed0000-0000-4000-8000-0000000000c5"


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
                ("d" * 16, CALLER, 400.0, {"outcome": "refused", "reason": "no"}),
                # Started where nothing said from here reaches it (remote_started's `unreachable`): no address.
                ("e" * 16, CALLER, 50.0, {"outcome": "started", "alias": "cut", "address": "", "session": CUT_OFF,
                                          "short": CUT_OFF[:8], "project": cls.pid, "machine": "mini",
                                          "unreachable": "not carried"})):
            (spawns / (rid + ".json")).write_text(json.dumps(
                {"id": rid, "created": created, "session": session, "report_to": "@x/" + session[:8], "outcome": outcome}))
        # A member whose record names the caller as its spawner, with no spawn request.
        records = reg / "session-records"
        records.mkdir(exist_ok=True)
        (records / (BY_ORIGIN + ".json")).write_text(json.dumps(
            {"session": BY_ORIGIN, "source": "launch", "basis": "launch", "origin": {"kind": "sminos-spawn", "spawnerSession": CALLER}, "owners": ["@machine"]}))
        log = reg / "projects" / cls.pid / "log"
        log.mkdir(parents=True, exist_ok=True)

        def say(writer, to, ts, text, seq, stream=""):
            path = log / ("testhost.%s%s.jsonl" % (writer, stream))
            with open(path, "a") as f:
                f.write(json.dumps({"ts": ts, "writer": "testhost/" + writer, "seq": seq, "kind": "say", "from": "x",
                                    "to": [{"session": to, "alias": "y"}], "text": text}) + "\n")
        say(CALLER, REVIEWER, "2026-12-20T10:00:00.000Z", "@reviewer please review", 1)
        say(REVIEWER, CALLER, "2026-12-20T10:03:00.000Z", "@x/5eed0000 two findings", 1)
        say(REVIEWER, OTHER, "2026-12-20T10:04:00.000Z", "to someone else", 2)
        say(CALLER, ORPHAN, "2026-12-20T09:00:00.000Z", "hello far", 2)
        # A hub project's audience stream of the caller's: the latest to the reviewer is there.
        say(CALLER, REVIEWER, "2026-12-20T10:06:00.000Z", "@alice approved this", 3, stream="~d1g35t")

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
        self.assertEqual(set(by), {REVIEWER, ORPHAN, CUT_OFF, BY_ORIGIN})
        # Newest spawn first; a member found by its origin after them.
        self.assertEqual([t["session"] for t in out["threads"]], [ORPHAN, REVIEWER, CUT_OFF, BY_ORIGIN])
        self.assertEqual((by[CUT_OFF]["address"], by[CUT_OFF]["target"]), ("", ""))
        r = by[REVIEWER]
        self.assertEqual((r["alias"], r["address"], r["target"], r["project"], r["local"]),
                         ("reviewer", "@reviewer", "@" + REVIEWER, "proj", True))
        self.assertIsNotNone(r["state"])
        self.assertNotIn("state_age", r)
        # The latest say between them either way, an audience stream's included; not the reviewer's to another.
        self.assertEqual(r["exchange"], {"dir": "out", "ts": "2026-12-20T10:06:00.000Z", "text": "@alice approved this"})
        far = by[ORPHAN]
        self.assertEqual((far["state"], far["machine"], far["local"], far["project"]), (None, "mini", False, None))
        self.assertEqual((far["exchange"]["dir"], far["target"]), ("out", "@" + ORPHAN))
        self.assertEqual(by[BY_ORIGIN]["address"], "@" + BY_ORIGIN[:8])

    def test_a_read_reconciles_nothing(self):
        """A display's read writes no event: every log file is as it was."""
        log = self.home / "registry" / "projects" / self.pid / "log"
        before = {p.name: p.stat().st_size for p in log.iterdir()}
        self.cli("list", "--spawned", "--json", session=CALLER)
        self.assertEqual({p.name: p.stat().st_size for p in log.iterdir()}, before)

    def test_another_session_sees_its_own(self):
        out = json.loads(self.cli("list", "--spawned", "--json", session=OTHER))
        self.assertEqual([t["session"] for t in out["threads"]], [STRANGER])

    def test_outside_a_session_refused(self):
        env = dict(self.env)
        r = subprocess.run([sys.executable, "-B", str(CLI), "list", "--spawned", "--json"], cwd=self.cwd, env=env,
                           text=True, capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("inside a session", r.stderr)


class Memos(unittest.TestCase):
    """In one process, as `daemon run` asks for every spawner's rows at each beat (sminos_threads_status): what
    sminos_spawned keeps between calls is answered again once its file moved, and stays bounded by what is there."""

    def setUp(self):
        sys.path.insert(0, str(CLI.parent))
        import sminos_spawned
        self.S = sminos_spawned
        self.home = Path(tempfile.mkdtemp(prefix="sminos-memo-"))
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.home)]))
        env = unittest.mock.patch.dict(os.environ, {"SMINOS_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        self.S._REQUESTS.clear()
        self.S._SAYS.clear()

    def say(self, path, to, text, seq):
        with open(path, "a") as f:
            f.write(json.dumps({"ts": "2026-12-20T10:00:%02d.000Z" % seq, "writer": "h/" + CALLER, "seq": seq,
                                "kind": "say", "to": [{"session": to}], "text": text}) + "\n")

    def test_a_say_appended_after_a_kept_answer_is_the_next_answer(self):
        path = self.home / "w.jsonl"
        with open(path, "w") as f:
            f.write(json.dumps({"ts": "2026-12-20T09:00:00.000Z", "writer": "h/" + CALLER, "seq": 1,
                                "kind": "state", "state": "idle"}) + "\n")
        self.assertIsNone(self.S._says_to(str(path), CALLER, REVIEWER), "none yet, and that kept")
        self.say(path, REVIEWER, "first", 2)
        self.assertEqual(self.S._says_to(str(path), CALLER, REVIEWER)["text"], "first")
        self.say(path, OTHER, "to another", 3)
        self.assertEqual(self.S._says_to(str(path), CALLER, REVIEWER)["text"], "first")
        self.say(path, REVIEWER, "second", 4)
        self.assertEqual(self.S._says_to(str(path), CALLER, REVIEWER)["text"], "second")

    def test_the_requests_kept_are_the_store_as_it_is(self):
        store = self.home / "spawns"
        store.mkdir()
        for cycle in range(20):
            rids = ["%016x" % (cycle * 10 + i) for i in range(5)]
            for rid in rids:
                (store / (rid + ".json")).write_text(json.dumps(
                    {"id": rid, "created": cycle, "session": CALLER,
                     "outcome": {"outcome": "started", "session": REVIEWER}}))
            self.assertEqual(len(self.S.spawn_requests(CALLER)), 5)
            for rid in rids:
                (store / (rid + ".json")).unlink()   # pruned
        self.assertEqual(self.S.spawn_requests(CALLER), [])
        self.assertEqual(self.S._REQUESTS, {}, "nothing kept of a pruned request")

    def test_a_request_rewritten_is_read_again(self):
        store = self.home / "spawns"
        store.mkdir()
        path = store / "aaaaaaaaaaaaaaaa.json"
        path.write_text(json.dumps({"id": "a", "created": 1, "session": CALLER, "outcome": None}))
        self.assertEqual(self.S.spawn_requests(CALLER), [])
        tmp = store / ".tmp-x"
        tmp.write_text(json.dumps({"id": "a", "created": 1, "session": CALLER,
                                   "outcome": {"outcome": "started", "session": REVIEWER}}))
        os.replace(tmp, path)   # settled, as write_json settles one
        self.assertEqual([o["session"] for _, o in self.S.spawn_requests(CALLER)], [REVIEWER])

    def test_a_listing_is_taken_once_a_call_and_a_stream_made_since_is_seen_by_the_next(self):
        log = self.home / "log"
        log.mkdir()
        project = unittest.mock.Mock(id="p")
        with unittest.mock.patch.object(self.S.sminos, "writer_path",
                                        lambda p, w: str(log / (w.replace("/", ".") + ".jsonl"))):
            self.say(log / ("h.%s.jsonl" % CALLER), REVIEWER, "plain", 1)
            listed = self.S.log_listings([project])
            self.assertEqual(self.S.exchange(CALLER, "h", REVIEWER, "h", [project], listed)["text"], "plain")
            self.assertEqual(self.S.exchange(CALLER, "h", REVIEWER, "h", [project]),
                             self.S.exchange(CALLER, "h", REVIEWER, "h", [project], listed), "the same answer")
            self.say(log / ("h.%s~d1g35t.jsonl" % CALLER), REVIEWER, "through the audience stream", 2)
            self.assertEqual(self.S.exchange(CALLER, "h", REVIEWER, "h", [project], self.S.log_listings([project]))
                             ["text"], "through the audience stream")

    def test_the_says_kept_are_bounded(self):
        path = self.home / "w.jsonl"
        self.say(path, REVIEWER, "x", 1)
        with unittest.mock.patch.object(self.S, "SAYS_KEPT", 8):
            for i in range(50):
                self.S._says_to(str(path), CALLER, "5eed0000-0000-4000-8000-%012d" % i)
            self.assertLessEqual(len(self.S._SAYS), 8)


if __name__ == "__main__":
    unittest.main()
