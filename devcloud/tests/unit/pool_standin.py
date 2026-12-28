"""A stand-in for the pool's coordinator and one worker's output server, from the contract
(docs/doperpowers/specs/2026-12-27-devcloud-pool-protocol.md, Transport and Client): it takes submissions with their
packs into bare repositories, plays jobs a test scripts, and can go away at any point of an exchange.

And the fixture of the client's tests: a repository with an origin, settings and a cache of its own, and the client run
in this process or as the real command."""

import contextlib
import http.server
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock

import _path  # noqa: F401
from pool import wire
from pool.client import cli

TOKEN = "client-token"
SOURCE = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
          "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
OVER = ("finished", "cancelled", "lost")


def git(cwd, *args, input=None, check=True):
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **SOURCE}, check=check, capture_output=True,
                          input=input).stdout


class Coordinator(http.server.ThreadingHTTPServer):
    """`cut`: {(<method>, <word in the path>): how many more such requests get no answer}; `after` cuts let the request
    take effect first. `play(job)` is called with every new job, in a thread of its own."""
    daemon_threads = True

    def __init__(self, root):
        super().__init__(("127.0.0.1", 0), Handler)
        self.root = pathlib.Path(root)
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        self.changed = threading.Condition()
        self.jobs, self.logs, self.keys, self.machines, self.outputs = {}, {}, {}, {}, {}
        self.windows, self.hosts = [], None       # None: a coordinator that knows of no hosts
        self.one = threading.Lock()
        self.cut, self.cut_after, self.asked, self.packs, self.connections = {}, {}, [], [], 0
        self.answer_id_alone = False
        self.play = lambda job: None
        self.cap = 1 << 20
        self.keeping = 0
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)

    def close(self):
        self.shutdown()
        self.server_close()

    # --- the record ---

    def repo(self, project):
        path = self.root / (project + ".git")
        with self.one:
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "init", "-q", "--bare", str(path)], check=True)
        return path

    def have(self, project):
        return git(self.repo(project), "for-each-ref", "--sort=-creatordate", "--format=%(objectname)").decode().split()

    def take(self, asked, pack):
        """The commit whole in the project's repository, or need-source."""
        repo = self.repo(asked["project"])
        if pack:
            done = subprocess.run(["git", "index-pack", "--stdin", "--fix-thin"], cwd=repo, input=pack, capture_output=True)
            if done.returncode:
                return False
        done = subprocess.run(["git", "rev-list", "--objects", "--quiet", asked["commit"], "--not", "--all"], cwd=repo,
                              capture_output=True)
        if done.returncode:
            return False
        git(repo, "update-ref", f"refs/jobs/{asked['commit']}", asked["commit"])
        return True

    def change(self, number, log=b"", **fields):
        with self.changed:
            self.jobs[number].update(fields)
            self.logs[number] += log
            self.changed.notify_all()

    def finish(self, number, log=b"", exit=0, why="exit", signal=None, **end):
        with self.changed:
            job, now = self.jobs[number], time.time()
            self.logs[number] += log
            job.update(state="finished", ended=now, end={"exit": exit, "signal": signal, "why": why, "began": job["began"] or now,
                       "ended": now, "peak_gb": 1.5, "cpu_s": 4.0, "gpu_gb": 0, "log_bytes": len(self.logs[number]), **end})
            self.changed.notify_all()

    def run_all(self, log=b"hello\n", exit=0, machine="blue"):
        """Every job is granted, runs and ends at once."""
        def play(job):
            self.change(job["id"], state="granted", machine=machine, granted=time.time())
            self.change(job["id"], state="running", began=time.time())
            self.finish(job["id"], log=log, exit=exit)
        self.play = play


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.server.connections += 1

    def answer(self, body, status=200, **headers):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), str(value))
        self.end_headers()
        self.wfile.write(data)

    def no(self, status, code, error="no.", **more):
        self.answer({"error": error, "code": code, **more}, status)

    def due(self, cuts):
        for (method, word), left in cuts.items():
            if left and method == self.command and word in self.path:
                cuts[method, word] = left - 1
                self.close_connection = True
                return True
        return False

    def do_GET(self):
        parts = urllib.parse.urlsplit(self.path)
        if parts.path.startswith("/out/"):
            return self.output(urllib.parse.unquote(parts.path[5:]))
        self.serve(parts.path, dict(urllib.parse.parse_qsl(parts.query)), b"")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.serve(urllib.parse.urlsplit(self.path).path, {}, body)

    def serve(self, path, query, body):
        server = self.server
        server.asked.append((self.command, self.path))
        if self.due(server.cut):
            return None
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self.no(401, "token", "the token is not known")
        if self.headers.get("X-Devcloud-Wire") != "1":
            return self.no(400, "version", "this coordinator speaks wire 1")
        words = path.strip("/").split("/")[1:]
        if self.command == "POST" and words == ["jobs"]:
            return self.submit(body)
        if words[0] == "jobs" and len(words) > 1:
            number = int(words[1])
            if number not in server.jobs:
                return self.no(404, "unknown", f"job {number} is not known")
            job = server.jobs[number]
            if words[2:] == ["log"]:
                return self.log(job, query)
            if words[2:] == ["cancel"]:
                if job["state"] == "queued":
                    server.change(number, state="cancelled", ended=time.time())
                return self.answer(job)
            if words[2:] == ["ticket"]:
                return self.ticket(job, json.loads(body)["path"])
            return self.answer(job)
        if words == ["jobs"]:
            found = [job for job in reversed(server.jobs.values()) if query.get("project") in (None, job["project"])
                     and query.get("state") in (None, job["state"])]
            return self.answer(found[:int(query.get("limit", 100))])
        if words == ["hosts"] and server.hosts is not None:
            return self.answer(server.hosts)
        if words == ["machines"]:
            if self.command == "GET":
                return self.answer(list(server.machines.values()))
            asked = json.loads(body)
            new = asked["name"] not in server.machines
            held = server.machines.get(asked["name"], {})
            if asked.pop("holds", None) == wire.digest("runner-token"):
                asked["renew"] = False
            if asked.get("renew") and held.get("state") != "out" and time.time() - (held.get("heard") or 0) < 45:
                return self.no(409, "machine-in-use", f"{asked['name']} was heard a moment ago.")
            server.machines.setdefault(asked["name"], {"state": "open", "heard": None}).update(asked)
            return self.answer({"token": "runner-token"} if new or asked.get("renew") else {})
        if words[0] == "machines":
            server.machines[words[1]].update(json.loads(body))
            return self.answer(server.machines[words[1]])
        if words == ["first"]:
            asked = json.loads(body)
            if server.windows:
                return self.no(409, "taken", f"{asked['project']} goes first already until 15:00, for a demo (by a#1)")
            server.windows.append({**asked, "until": time.time() + asked["seconds"]})
            return self.answer(server.windows[0])
        if words == ["top"]:
            return self.answer({"now": time.time(), "generation": 1, "recover": None, "machines": list(server.machines.values()),
                                "jobs": [job for job in server.jobs.values() if job["state"] not in OVER],
                                "first": server.windows, "recent": []})
        return self.no(404, "path")

    def submit(self, body):
        server = self.server
        line, _, pack = body.partition(b"\n")
        asked = json.loads(line)
        with server.changed:
            known = server.keys.get(asked["key"])
            if known:
                if server.jobs[known]["submission"] != asked:
                    return self.no(409, "key-reused", "another job has this key", id=known)
                return self.answer(server.jobs[known])
        server.packs.append(pack)
        if asked["commit"] and not server.take(asked, pack):
            return self.no(409, "need-source", have=server.have(asked["project"]))
        with server.changed:
            number = 412 + len(server.jobs)
            job = {"id": number, "submission": asked, "state": "queued", "unknown": False, "attempt": 0, "machine": None,
                   "submitted": time.time(), "granted": None, "began": None, "ended": None, "end": None, "why": "", "use": {},
                   "outputs": [], "workspace": None, "estimate": None, "asked": asked["needs"],
                   "needs": {**asked["needs"], "cores": asked["needs"]["cores"] or 4, "gb": asked["needs"]["gb"] or 8},
                   "reason": {"kind": "cores", "machine": "blue", "holders": [398], "until": None,
                              "text": "blue's cores are held by job 398"},
                   **{name: asked[name] for name in ("project", "worktree", "commit", "dirty", "name", "command", "by",
                                                     "limit_s")}}
            server.jobs[number], server.logs[number], server.keys[asked["key"]] = job, b"", number
        threading.Thread(target=server.play, args=(job,), daemon=True).start()
        if self.due(server.cut_after):
            return None
        return self.answer({"id": number} if server.answer_id_alone else job)

    def log(self, job, query):
        server, at, until = self.server, int(query.get("from", 0)), time.time() + float(query.get("wait", 0))
        with server.changed:
            while not (len(server.logs[job["id"]]) > at or job["state"] in OVER or query.get("state") != job["state"]) \
                    and time.time() < until:
                server.changed.wait(until - time.time())
            data = server.logs[job["id"]][at:at + server.cap]
            headers = {"X_Next": at + len(data), "X_State": job["state"]}
            if job["state"] == "queued":
                headers["X_Reason"] = json.dumps(job["reason"])
            if job["machine"]:
                headers["X_Machine"] = job["machine"]
            if job["state"] in OVER:
                headers["X_End"] = json.dumps(job["end"])
        if self.due(server.cut_after):      # the headers and half of what they promise
            self.send_response(200)
            self.send_header("Content-Length", str(len(data) + 10))
            self.end_headers()
            self.wfile.write(data[:len(data) // 2])
            return None
        return self.answer(data, **headers)

    def ticket(self, job, path):
        server = self.server
        if server.keeping:
            server.keeping -= 1
            return self.answer({"code": "keeping"}, 202)
        if (job["id"], path) not in server.outputs:
            return self.no(410, "gone", f"{path} of job {job['id']} is no longer on blue")
        return self.answer({"url": f"{server.url}/out/{job['id']}-1/{urllib.parse.quote(path)}", "ticket": "leave"})

    def output(self, name):
        attempt, _, path = name.partition("/")
        kept = self.server.outputs.get((int(attempt.split("-")[0]), path))
        if self.headers.get("X-Ticket") != "leave" or kept is None:
            return self.no(403, "ticket", "the ticket is over")
        data, mode = kept
        if self.due(self.server.cut_after):
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Mode", mode or "644") if mode else None
            self.end_headers()
            self.wfile.write(data[:len(data) // 2])
            return None
        return self.answer(data, **({"X_Mode": mode} if mode else {}))


class ClientBase(unittest.TestCase):
    """A Mac with one worktree and a pool."""

    def setUp(self):
        self.tmp = pathlib.Path(os.path.realpath(tempfile.mkdtemp(prefix="devcloud-pool-")))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.pool = Coordinator(self.tmp / "coord")
        self.addCleanup(self.pool.close)
        self.settings = self.tmp / "pool.json"
        self.settings.write_text(json.dumps({"url": self.pool.url, "token": TOKEN}))
        self.work = self.tmp / "work"
        self.env = {**SOURCE, "DEVCLOUD_POOL_FILE": str(self.settings), "XDG_CACHE_HOME": str(self.tmp / "cache"),
                    "SMINOS_HOME": str(self.tmp / "sminos"), "CLAUDE_CODE_SESSION_ID": "0123abcd-0000-4000-8000-000000000000"}
        patch = mock.patch.dict(os.environ, self.env)
        patch.start()
        self.addCleanup(patch.stop)
        self.work.mkdir()
        git(self.work, "init", "-q", "-b", "main")
        git(self.work, "config", "maintenance.auto", "false")   # which would write into .git while a test compares it
        git(self.work, "remote", "add", "origin", "git@example.com:someone/thing.git")
        (self.work / ".gitignore").write_text("build/\n")
        (self.work / "main.c").write_text("int main() {}\n")
        self.commit("first")

    def commit(self, message="more"):
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", message)

    def client(self, *argv, cwd=None):
        """(status, stdout, stderr) of the command, run in this process."""
        out, err = io.TextIOWrapper(io.BytesIO(), write_through=True), io.StringIO()
        before = os.getcwd()
        os.chdir(cwd or self.work)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                    mock.patch("pool.client.run.interruptible"):
                code = cli.main(list(argv))
        finally:
            os.chdir(before)
        return code, out.buffer.getvalue().decode(), err.getvalue()

    def command(self, *argv, **popen):
        """The real command, as a session starts it."""
        env = {**os.environ, "PATH": f"{pathlib.Path(sys.executable).parent}:{os.environ['PATH']}"}
        return subprocess.Popen([str(_path.DEVCLOUD / "bin/devcloud"), *argv], cwd=self.work, env=env, text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, **popen)

    def job(self, number=None):
        return self.pool.jobs[number or max(self.pool.jobs)]
