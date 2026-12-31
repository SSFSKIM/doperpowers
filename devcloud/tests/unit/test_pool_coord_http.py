"""Exercise the real HTTP framing and failure boundary, not just the record."""

import http.client
import json
import signal
import subprocess
import sys
import threading
import unittest

import _path
from pool import wire
from pool.coord.server import Server
from test_pool_coord import Pool, attempt, ended


class TestRequests(Pool):
    def setUp(self):
        super().setUp()
        self.token = self.store.token("client", "client")
        self.server = Server(("127.0.0.1", 0), self.store)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.url = "http://%s:%s" % self.server.server_address

    def post(self, submission, pack=b""):
        return wire.call(self.url, self.token, "POST", "/v1/jobs", json.dumps(submission).encode() + b"\n" + pack)

    def test_renewal_fences_a_report_still_arriving_under_the_old_token(self):
        accepted = threading.Event()
        authenticate = self.store.authenticate

        def auth(token, role):
            name = authenticate(token, role)
            accepted.set()
            return name

        self.store.authenticate = auth
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(conn.close)
        m = self.store.machines()[0]
        body = json.dumps(dict(incarnation="boot/store", seq=10, full=True, generation=self.generation,
                               facts=m["facts"], now=m["now"], workspaces=[], attempts=[])).encode()
        conn.putrequest("POST", "/v1/runner/report")
        conn.putheader("Authorization", "Bearer " + self.runner)
        conn.putheader("X-Devcloud-Wire", "1")
        conn.putheader("Content-Length", str(len(body)))
        conn.endheaders()
        self.assertTrue(accepted.wait(2))
        self.store.machine({"state": "out"}, "one")
        self.store.machine(dict(name="one", renew=True))
        conn.send(body)
        answer = conn.getresponse()
        answer.read()
        self.assertEqual(answer.status, 401)
        self.report(incarnation="new/other", seq=1)

    def test_version_token_scope_and_retry_on_one_connection(self):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        self.addCleanup(conn.close)
        body = self.submission()
        for token, version, status in [(self.token, "999", 400), (self.runner, "1", 403),
                                       ("invalid", "1", 401), (self.token, "1", 409)]:
            conn.request("POST", "/v1/jobs", json.dumps(body).encode() + b"\n",
                         {"Authorization": "Bearer " + token, "X-Devcloud-Wire": version})
            answer = conn.getresponse()
            error = json.loads(answer.read())
            self.assertEqual(answer.status, status)
            self.assertTrue(error["error"])
            self.assertIsNotNone(conn.sock)
        self.assertEqual(error["code"], "need-source")
        job = self.post(body, self.pack)
        self.assertEqual(self.post(body), job)
        second = self.post(self.submission())
        self.assertNotEqual(second["id"], job["id"])
        self.assertEqual(len(wire.call(self.url, self.token, "GET", "/v1/jobs?state=queued")), 1)
        with self.assertRaises(wire.WireError):
            wire.call(self.url, self.runner, "GET", "/v1/backup")
        with self.assertRaises(wire.WireError):
            wire.call(self.url, self.token, "POST", "/v1/runner/report", {})

    def test_held_wait_and_log(self):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(conn.close)
        conn.request("POST", "/v1/runner/wait",
                     json.dumps(dict(incarnation="boot/store", seen=self.wait()["n"], wait=10)),
                     {"Authorization": "Bearer " + self.runner, "X-Devcloud-Wire": "1"})
        j = self.post(self.submission(), self.pack)["id"]
        [g] = json.loads(conn.getresponse().read())["grants"]
        self.report(attempt(g))
        log = f"/v1/jobs/{j}/log?from=1&state=running&wait=10"
        conn.request("GET", log, headers={"Authorization": "Bearer " + self.token, "X-Devcloud-Wire": "1"})
        result = wire.call(self.url, self.runner, "POST", f"/v1/runner/log?job={j}&attempt=1&at=0", b"abc")
        self.assertEqual(result, {"at": 3})
        answer = conn.getresponse()
        self.assertEqual((answer.read(), answer.getheader("X-Next"), answer.getheader("X-Machine")), (b"bc", "3", "one"))
        self.report(ended(g, 3))
        _, headers, data = wire.request(self.url, self.token, "GET", log)
        self.assertEqual((headers["X-State"], json.loads(headers["X-End"])["exit"], data), ("finished", 0, b"bc"))

    def test_commit_then_kill_before_any_byte_of_the_answer(self):
        program = """
import os, signal, sys
from pool.coord.server import Server, Handler
from pool.coord.store import Store
def kill(*args):
    os.kill(os.getpid(), signal.SIGKILL)
Handler.send_response = kill
server = Server(('127.0.0.1', 0), Store(sys.argv[1]))
print(server.server_address[1], flush=True)
server.serve_forever()
"""
        p = subprocess.Popen([sys.executable, "-c", program, self.root / "state"], stdout=subprocess.PIPE,
                             cwd=_path.DEVCLOUD, text=True)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait, 3)
        self.addCleanup(p.kill)
        url = f"http://127.0.0.1:{int(p.stdout.readline())}"
        body = self.submission()
        with self.assertRaises(wire.Unreachable):
            wire.call(url, self.token, "POST", "/v1/jobs", json.dumps(body).encode() + b"\n" + self.pack)
        self.assertEqual(p.wait(3), -signal.SIGKILL)
        [first] = self.store.jobs()
        self.assertEqual(self.post(body)["id"], first["id"])
        self.assertEqual(len(self.store.jobs()), 1)

    def test_cli_admin_tokens_recovery_and_lost(self):
        def admin(*args):
            return subprocess.check_output([sys.executable, "-m", "pool.coord", "admin", "--dir",
                                            self.root / "state", *args], text=True, cwd=_path.DEVCLOUD).strip()

        job = self.grant()["job"]
        token = admin("token", "client", "other")
        admin("recover")
        self.assertEqual(wire.call(self.url, token, "GET", "/v1/top")["recover"]["waiting_for"], ["one"])
        admin("lost", "one")
        self.assertEqual(self.states(job), ["lost"])
        self.assertIsNone(self.store.top()["recover"])

    def test_cli_lost_leaves_the_waiting_jobs_to_the_server(self):
        first = self.grant()["job"]
        subprocess.check_call([sys.executable, "-c", """
import sys
from pool.coord import __main__, store
store.Store._plan = lambda self: sys.exit('planned')
__main__.admin(['--dir', sys.argv[1], 'lost', 'one'])
""", self.root / "state"], cwd=_path.DEVCLOUD)
        self.assertEqual(self.states(first), ["lost"])
