"""The client against the coordinator itself (pool/coord), with a machine that reports and takes nothing: what the
stand-in of the client's other tests assumes of it."""

import contextlib
import io
import json
import threading
import time

import _path  # noqa: F401
from pool_standin import ClientBase, git
from pool import wire
from pool.client import run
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
        self.assertRegex(err, rf"^job {first} on blue: exit 5; used 5 of 8 cores, 9\.5 of 16 GB; waited \S+, prepared a fresh "
                              r"tree \S+, ran 30s\n$")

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
        self.client("run", "--detach", "--key", "a" * 32, "--", "x")
        code, _, err = self.client("run", "--detach", "--key", "a" * 32, "--", "y")
        self.assertEqual(code, 240)
        self.assertRegex(err, r"belongs to job \d+")
        self.assertEqual(self.client("first", "1h", "--why", "a demo")[0], 0)
        code, _, err = self.client("first", "1h", "--why", "another")
        self.assertEqual(code, 240)
        self.assertIn("a demo", self.client("top")[1])
        self.assertEqual(self.client("machines", "blue", "--state", "draining")[0], 0)
        self.assertIn("draining", self.client("machines")[1])
