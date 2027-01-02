"""The client against the coordinator itself (pool/coord), with a machine that reports and takes nothing: what the
stand-in of the client's other tests assumes of it."""

import contextlib
import io
import json
import os
import plistlib
import sqlite3
import stat
import threading
import time
import zlib
from unittest import mock

import _path  # noqa: F401
from pool_standin import ClientBase, git
from pool import wire
from pool.client import backup, run
from pool.client.common import ClientError
from pool.client.link import Link
from pool.coord.server import Server
from pool.coord.store import Store


class CoordinatorTest(ClientBase):
    def setUp(self):
        super().setUp()
        store = self.store = Store(self.tmp / "state")
        self.addCleanup(store.close)
        server = Server(("127.0.0.1", 0), store)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}"
        token = store.token("client", "mac")
        self.settings.write_text(json.dumps({"url": self.url, "token": token}))
        self.runner = wire.call(self.url, token, "POST", "/v1/machines", {
            "name": "blue", "ssh": "dev@blue", "projects": "all", "owner": "",
            "permissions": {"start": False, "stop": False, "delete": False}})["token"]
        self.seq = self.generation = 0
        self.report()       # learns the generation, which the next one states
        self.report()

    def report(self, *attempts):
        self.seq += 1
        self.generation = wire.call(self.url, self.runner, "POST", "/v1/runner/report", {
            "incarnation": "boot/store", "seq": self.seq, "full": True, "generation": self.generation,
            "facts": {"os": "linux", "arch": "x86_64", "cores": 16, "gb": 64, "reserve_gb": 4, "disk_gb": 300, "gpus": [],
                      "serve": "http://127.0.0.1:1"},
            "now": {"open": True, "why": "", "busy_cores": 0, "pool_cores": 0, "free_gb": 60, "disk_free_gb": 200, "gpus": [],
                    "people": 0},
            "workspaces": [], "attempts": list(attempts)})["generation"]

    def test_a_jobs_life(self):
        (self.work / "main.c").write_text("edited\n")
        code, out, err = self.client("run", "--detach", "--cores", "8", "--gb", "16", "--", "make")
        self.assertEqual((code, err), (0, f"job {out.strip()} goes to blue\n"))
        first = int(out)
        source = json.loads(self.client("ps", "--json", str(first))[1])[0]["commit"]
        kept = next(path.parent for path in (self.tmp / "state").rglob("HEAD"))
        self.assertEqual(git(kept, "show", f"{source}:main.c"), b"edited\n")
        code, out, err = self.client("run", "--detach", "--alone", "--", "time ./a")
        second = int(out)
        self.assertIn(f"job {second} waits: ", err)
        self.assertNotIn("not said why", err)
        self.assertIn("waiting: 1", self.client("top")[1])
        self.assertEqual(len(self.client("ps")[1].splitlines()), 4)
        self.assertEqual(self.client("cancel", str(second))[1], f"job {second}: cancelled\n")
        # Its machine takes the first and ends it.
        grant = wire.call(self.url, self.runner, "POST", "/v1/runner/wait", {"incarnation": "boot/store", "seen": -1,
                                                                              "wait": 0})["grants"][0]
        now = time.time()
        attempt = {"job": first, "attempt": grant["attempt"], "state": "running", "doing": "", "began": now, "use": {}, "why": "",
                   "job_fault": False, "end": None, "outputs": [], "not_kept": {}, "log_bytes": 0, "grant": grant,
                   "workspace": {"id": "ws1", "fresh": True, "from": None}}
        self.report(attempt)
        wire.request(self.url, self.runner, "POST", f"/v1/runner/log?job={first}&attempt={grant['attempt']}&at=0", b"built\n")
        self.report({**attempt, "state": "ended", "log_bytes": 6, "end": {
            "exit": 5, "signal": None, "why": "exit", "began": now, "ended": now + 30, "peak_gb": 9.5, "cpu_s": 150, "gpu_gb": 0,
            "log_bytes": 6}})
        code, out, err = self.client("logs", "-f", str(first))
        self.assertEqual((code, out), (5, "built\n"), err)
        self.assertRegex(err, rf"^job {first} on blue: exit 5; used 5 of 8 cores, 9\.5 of 16 GB; waited \S+, prepared a new checkout "
                              r"in \S+, ran 30s\n$")

    def test_source_larger_than_memory_has_a_way_in_and_out(self):
        """A large source goes by way of the disk, one there is no room for is refused with what to do, and a pack ends with whoever waited for it."""
        (self.work / "film.bin").write_bytes(big := os.urandom(12_000_000))
        with mock.patch("pool.coord.server.SOURCE_ROOM_GB", 1e9):
            code, _, err = self.client("run", "--detach", "--", "make")
        self.assertEqual(code, 240)
        self.assertRegex(err, r"no room for this source.*--after")
        number = int(self.client("run", "--detach", "--key", "b" * 32, "--", "make")[1])
        link = Link(self.url, json.loads(self.settings.read_text())["token"])
        self.addCleanup(link.close)
        was = self.store._row(number)["submission"]
        again = json.dumps({**was, "needs": was["asked"]}).encode() + b"\n" + bytes(12_000_000)
        with mock.patch("pool.coord.server.SOURCE_ROOM_GB", 1e9):       # one that is here already is told so, room or not
            self.assertEqual(json.loads(link.ask("POST", "/v1/jobs", again)[1])["id"], number)
        commit = self.store.job(number)["commit"]
        kept = next(path.parent for path in (self.tmp / "state").rglob("HEAD"))
        self.assertEqual(git(kept, "show", f"{commit}:film.bin"), big)
        wire.call(self.url, self.runner, "POST", "/v1/runner/wait", {"incarnation": "boot/store", "seen": -1, "wait": 0})
        asked = {"project": self.store.job(number)["project"], "commit": commit, "have": []}
        self.assertGreater(len(wire.request(self.url, self.runner, "POST", "/v1/runner/source", asked)[2]), len(big))
        left, stuck = threading.Event(), threading.Event()

        def pack(project, commit, have, gone):
            stuck.set()
            while not gone():
                time.sleep(.02)
            left.set()
            raise ConnectionAbortedError
        with mock.patch.object(self.store.sources, "pack", pack):
            with self.assertRaises(wire.Unreachable):
                wire.request(self.url, self.runner, "POST", "/v1/runner/source", asked, timeout=.5)
            self.assertTrue(stuck.is_set() and left.wait(5))
        self.assertEqual(os.listdir(self.store.sources.root), [kept.name])

    def test_a_machine_that_is_not_heard_from(self):
        """What the client reads of one, and that its name isn't given away while it may be at work."""
        number = self.client("run", "--detach", "--cores", "1", "--gb", "1", "--", "x")[1].strip()
        link = Link(self.url, json.loads(self.settings.read_text())["token"])
        self.addCleanup(link.close)
        renew = {"name": "blue", "ssh": "dev@green", "renew": True}
        with self.assertRaises(ClientError) as no:
            link.call("POST", "/v1/machines", renew)
        self.assertEqual(no.exception.code, 240)
        self.assertIn("devcloud machines <name> --state out", str(no.exception))
        self.store.clock = lambda: time.time() + 60
        code, out, _ = self.client("ps", "--state", "unknown")
        self.assertEqual((code, out.splitlines()[1].split()[:3]), (0, [number, "unknown", "blue"]))
        said, stream = io.StringIO(), run.Follow(link, int(number), out=io.BytesIO())
        with contextlib.redirect_stderr(said):
            stream.once(0)
        self.assertIn(f"job {number} is on blue, which has not been heard from", said.getvalue())

    def test_its_refusals(self):
        code, _, err = self.client("run", "--detach", "--cores", "99", "--", "x")
        self.assertEqual(code, 240)
        self.assertIn("See what there is with: devcloud machines", err)
        self.assertEqual(self.client("logs", "7")[0], 240)
        number = self.client("run", "--detach", "--key", "a" * 32, "--", "x")[1].strip()
        code, _, err = self.client("run", "--detach", "--key", "a" * 32, "--", "y")
        self.assertEqual(code, 240)
        self.assertRegex(err, r"belongs to job \d+")
        self.assertEqual(self.client("first", "1h", "2", "--why", "a demo")[0], 240)
        code, out, err = self.client("first", number, "--why", "a landing")
        self.assertEqual((code, out), (0, f"{number} goes before all others\n"), err)
        self.assertRegex(self.client("top")[1], r"(?m)^first: \d+: a landing \(")
        self.assertIn(f"put first: {number}, a landing (", self.client("report")[1])
        self.assertEqual(self.client("first", "1h", "--why", "a demo")[0], 0)
        code, _, err = self.client("first", "1h", "--why", "another")
        self.assertEqual(code, 240)
        self.assertIn("a demo", self.client("top")[1])
        self.assertEqual(self.client("machines", "blue", "--state", "draining")[0], 0)
        self.assertIn("draining", self.client("machines")[1])

    def test_the_record_is_copied_here(self):
        home = self.tmp / "home"
        home.mkdir()
        with mock.patch.dict(os.environ, {"HOME": str(home), "XDG_DATA_HOME": str(home / "data")}):
            self.assertIn("has no copy anywhere", self.client("top")[1])
            at = home / "data/devcloud-pool-record"
            code, _, err = self.client("pool", "backup")
            self.assertEqual(code, 0, err)
            self.assertNotIn("copy", self.client("top")[1])
            self.assertEqual((at / "record.sqlite").stat().st_mode & 0o777, 0o600)
            # A copy of an earlier day is kept beside the new one, seven of them at most; what is broken replaces nothing.
            for day in range(1, 9):
                (at / f"record-2020-01-0{day}.sqlite").write_text("")
            os.utime(at / "record.sqlite", (time.time() - 2 * 86400,) * 2)
            self.assertEqual(self.client("pool", "backup")[0], 0)
            names = sorted(path.name for path in at.glob("*record*"))
            self.assertEqual((len(names), names[0]), (8, "record-2020-01-03.sqlite"))
            whole, fetch = (at / "record.sqlite").read_bytes(), Link.fetch

            def older(link, path, method="GET", body=b"", timeout=0):       # a coordinator that sends only the whole record
                if method == "POST":
                    raise ClientError(240, "No such request.")
                headers, data = fetch(link, path)
                return headers, data[:cut]

            about = {"X-Copy": "x", "X-Size": len(whole), "X-Whole": "0"}
            cut = 5000
            for answer in (dict(side_effect=older, autospec=True), dict(return_value=(about, b"x")), dict(return_value=(about, zlib.compress(b"")))):
                with mock.patch.object(Link, "fetch", **answer):
                    code, _, err = self.client("pool", "backup")
                self.assertEqual((code, (at / "record.sqlite").read_bytes()), (241, whole))
                self.assertIn("not a whole record", err)
                self.assertEqual(sorted(path.name for path in at.glob("*record*")), names)
            cut = None
            with mock.patch.object(Link, "fetch", side_effect=older, autospec=True):
                self.assertEqual(self.client("pool", "backup")[0], 0)
            # Of a record that grew only what changed comes.
            with self.store._tx():
                self.store._run("CREATE TABLE more(x)")
                self.store._run("INSERT INTO more VALUES(randomblob(3000000))")
            for least, most in ((3000000, 3200000), (0, 100000)):
                came = int(self.client("pool", "backup")[1].split()[-2])
                self.assertTrue(least <= came < most, came)
            with contextlib.closing(sqlite3.connect(at / "record.sqlite")) as record:
                self.assertEqual(record.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(stat.S_IMODE((at / "record.sqlite").stat().st_mode), 0o600)
            whole = (at / "record.sqlite").read_bytes()
            # The copy serves as the record of a coordinator elsewhere, which first waits for the machine.
            other = self.tmp / "other"
            other.mkdir()
            (other / "record.sqlite").write_bytes(whole)
            store = Store(other)
            self.addCleanup(store.close)
            self.assertEqual(store.top()["recover"], {"waiting_for": ["blue"]})
            with mock.patch("sys.platform", "darwin"), mock.patch.object(backup.subprocess, "run") as ran:
                ran.return_value.returncode = 0
                backup.install(run=ran)
            plist = plistlib.loads((home / "Library/LaunchAgents" / f"{backup.LABEL}backup.plist").read_bytes())
            self.assertEqual((plist["ProgramArguments"][1:], plist["StartInterval"]), (["pool", "backup"], 60))
            self.assertEqual(plist["EnvironmentVariables"]["DEVCLOUD_POOL_FILE"], str(self.settings))

    def test_what_stands_in_for_a_file_a_checkout_lacks(self):
        file = self.tmp / "pool.toml"
        file.write_text("wrap = \"tools/env\"\n")
        self.assertEqual(self.client("pool", "project", "someone/thing", "--toml", str(file))[0], 0)
        self.client("run", "--detach", "--", "make")
        wait = {"incarnation": "boot/store", "seen": -1, "wait": 0}
        [grant] = wire.call(self.url, self.runner, "POST", "/v1/runner/wait", wait)["grants"]
        self.assertEqual(grant["pool_toml"], file.read_text())
        file.write_text("wrap = [")
        self.assertEqual(self.client("pool", "project", "someone/thing", "--toml", str(file))[0], 240)
        self.assertEqual(self.client("pool", "project", "someone/thing", "--toml", "none")[0], 0)

    def test_another_clone_sends_only_what_is_new(self):
        for n in range(6):
            (self.work / "main.c").write_text(f"{n}\n")
            git(self.work, "commit", "-qam", str(n))
        line = git(self.work, "rev-list", "HEAD").decode().split()
        # What was only behind another source state is one itself, though no byte of it goes out.
        (self.work / "main.c").write_text("first\n")
        self.assertEqual(self.client("run", "--detach", "--", "make")[0], 0)
        (self.work / "main.c").write_text("5\n")
        code, out, err = self.client("run", "--detach", "--", "make")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(self.client("ps", "--json", out.strip())[1])[0]["commit"], line[0])
        offered = self.store.sources.offer("someone/thing")
        self.assertEqual((offered[:1], set(line[:3]) - set(offered)), ([line[0]], set()))
        (self.work / "main.c").write_text("edited\n")
        self.assertEqual(self.client("run", "--detach", "--", "make")[0], 0)
        offered = self.store.sources.offer("someone/thing")
        self.assertNotIn(offered[0], line)                  # that worktree's own state,
        self.assertEqual(offered[1], line[0])               # and what everybody can have
        self.assertEqual(self.store.sources.offer("some/other"), [])
