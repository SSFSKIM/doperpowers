"""A stand-in for the pool's coordinator as a runner sees it (docs/doperpowers/specs/2026-12-27-devcloud-pool-protocol.md,
Runner), with source states of its own making, and the fixture of the runner's tests: real runners as processes, each in a
directory of its own, that can be killed.

As a program it is a runner, or a supervisor, that kills itself at the n-th boundary of its work:
`pool_runner_standin.py runner <n> <config>`, `… supervisor <n> <attempt's directory> [--detach]`; 0 is never. With PEOPLE in its
environment, a file, the runner takes the number in it for that of the people connected, with REPORT_S it reports that often."""

import contextlib
import http.server
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse

import _path  # noqa: F401
from pool import wire
from pool.runner import record

ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class Coordinator(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, base):
        self.base, self.repo = base, base / "source"
        self.changed = threading.Condition()
        self.generation, self.n, self.token = 1, 1, "runner-token"
        self.grants, self.stops, self.keeps, self.reserved = {}, [], [], []
        self.reports, self.attempts, self.logs, self.facts, self.now, self.spaces = [], {}, {}, {}, {}, []
        self.source_waits, self.away = None, False
        self.leave, self.said = None, []        # what `wait` carries, and every other thing the reports said to it
        self.outputs, self.answers, self.sending, self.slowly = {}, [], 0, 0      # (job, path): (query, its bytes' file); how the next are answered
        self.states = {}           # (job, attempt): every state it was reported in, in order
        self.sources = []
        self.strangers = []        # entries that say only what an attempt no longer known there has not kept
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_address[1]}"
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.repo.mkdir()
        self.git("init", "-q")

    def handle_error(self, request, client_address):
        pass

    def git(self, *args, data=None):
        return subprocess.run(["git", *args], cwd=self.repo, env=ENV, check=True, capture_output=True, input=data).stdout

    def state(self, files, base=None):
        """A source state holding exactly `files` ({path: text, or None for an executable that prints its name})."""
        for entry in self.repo.iterdir():
            if entry.name != ".git":
                shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
        for path, text in files.items():
            at = self.repo / path
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_text(text)
            if text.startswith("#!"):
                at.chmod(0o755)
        self.git("add", "-A")
        tree = self.git("write-tree").decode().strip()
        return self.git("commit-tree", tree, *(["-p", base] if base else []), "-m", "state").decode().strip()

    def change(self):
        with self.changed:
            self.n += 1
            self.changed.notify_all()

    def grant(self, job, command, commit, attempt=1, incarnation=None, workspace=None, inputs=(), gpu=None, generation=None, **more):
        said = {k: more.pop(k) for k in ("reserve_gpu_gb", "again", "elsewhere") if k in more}
        needs = {"cores": 1, "gb": 0.3, "gpu": False, "gpu_gb": None, "alone": False, "risky": False, "os": None, **more.pop("needs", {})}
        submission = {"key": f"k{job}", "project": "test/project", "worktree": "w", "commit": commit, "base": commit, "dirty": False,
                      "command": command, "cwd": "", "name": "", "by": "", "limit_s": None, "background": False, "once": False, "on": None,
                      "after": [], "in": None, "out": [], "env": {}, **more, "needs": needs}
        if incarnation is None:
            incarnation = self.incarnation()
        self.grants[(job, attempt)] = {"job": job, "attempt": attempt, "generation": generation or self.generation, "incarnation": incarnation,
                                       "submission": submission, "workspace": workspace, "gpu": gpu, "inputs": list(inputs), **said}
        self.change()

    def incarnation(self):
        return self.until(lambda: self.reports and self.reports[-1]["incarnation"], "a first report")

    def stop(self, job, attempt=1):
        self.stops.append([job, attempt])
        self.change()

    def ask(self, change, how="delete"):
        """Asks the machine to go, and waits for what it says."""
        self.leave = {"change": change, "how": how}
        self.change()
        return self.until(lambda: self.said and self.said[-1] and self.said[-1]["change"] == change and self.said[-1], "an answer")

    def unask(self):
        self.leave = None
        self.change()
        self.until(lambda: self.said and self.said[-1] is None, "the matter to be over")

    def until(self, what, name, seconds=30):
        end = time.monotonic() + seconds
        with self.changed:
            while not (value := what()):
                if time.monotonic() > end:
                    raise AssertionError(f"waited {seconds} s for {name}; last heard: "
                                         f"{json.dumps(self.reports[-1]['attempts'] if self.reports else None)[:2000]}, of all "
                                         f"{ {key: (a['state'], a.get('why')) for key, a in self.attempts.items()} }")
                self.changed.wait(0.1)
            return value

    def over(self, job, attempt=1, seconds=30):
        """The attempt as reported once it has ended with its whole log here, or was refused."""
        def look():
            a = self.attempts.get((job, attempt))
            return a and (a["state"] == "refused" or a["state"] == "ended" and self.whole(a)) and a
        return self.until(look, f"the end of {job}-{attempt}", seconds)

    def whole(self, a):
        return len(self.logs.get((a["job"], a["attempt"]), b"")) >= a["end"]["log_bytes"]

    def reached(self, job, state, attempt=1, seconds=30):
        return self.until(lambda: (a := self.attempts.get((job, attempt))) and a["state"] == state and a, f"{job}-{attempt} {state}", seconds)

    def log(self, job, attempt=1):
        return self.logs.get((job, attempt), b"").decode()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def answer(self, body, status=200):
        if self.server.away:
            raise ConnectionError
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        c = self.server
        if self.path.startswith("/v1/runner/output?") and not c.away:
            return self.output(c)
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if c.away:
            raise ConnectionError
        if self.headers["Authorization"] != f"Bearer {c.token}" or self.headers["X-Devcloud-Wire"] != "1":
            return self.answer({"error": "who", "code": "token"}, 401)
        parts = urllib.parse.urlsplit(self.path)
        getattr(self, parts.path.rpartition("/")[2])(c, data, dict(urllib.parse.parse_qsl(parts.query)))

    def report(self, c, data, _):
        r = json.loads(data)
        with c.changed:
            same = [x["seq"] for x in c.reports if x["incarnation"] == r["incarnation"]]
            if not same or r["seq"] > max(same):
                c.reports.append(r)
                if [r.get("leaving")] != c.said[-1:]:
                    c.said.append(r.get("leaving"))
                c.facts, c.now, c.spaces = r["facts"], r["now"], r["workspaces"]
                for a in r["attempts"]:
                    key = (a["job"], a["attempt"])
                    if "state" not in a:
                        c.strangers.append(a)
                        continue
                    c.attempts[key] = a
                    c.states.setdefault(key, []).append(a["state"])
                    c.grants.pop(key, None)
                    if a["state"] in ("ended", "refused") and [*key] in c.stops:
                        c.stops.remove([*key])
            c.changed.notify_all()
            acked, gaps = [], []
            for a in (a for a in r["attempts"] if "state" in a):
                if a["state"] == "refused" or a["state"] == "ended" and c.whole(a):
                    acked.append([a["job"], a["attempt"]])
                elif a["state"] == "ended":
                    gaps.append({"job": a["job"], "attempt": a["attempt"], "at": len(c.logs.get((a["job"], a["attempt"]), b""))})
        self.answer({"generation": c.generation, "acked": acked, "gaps": gaps})

    def wait(self, c, data, _):
        asked = json.loads(data)
        with c.changed:
            c.changed.wait_for(lambda: c.n != asked["seen"] or c.away, timeout=min(5, asked["wait"]))
            others = {r["incarnation"] for r in c.reports} - {asked["incarnation"]}
            said = {"generation": c.generation, "n": c.n, "grants": [g for g in c.grants.values() if g["incarnation"] not in others], "stop": list(c.stops), "keep": list(c.keeps),
                    "reserved": list(c.reserved)}
            if c.leave:
                said["leave"] = c.leave
        self.answer(said)

    def output(self, c):
        """An answer that is not a success comes before the body is read, and the connection is closed."""
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query, strict_parsing=True, errors="surrogateescape"))
        self.close_connection = True
        status = c.answers.pop(0) if c.answers else 200
        if self.headers["Authorization"] != f"Bearer {c.token}":
            status = 401
        if status != 200:
            return status and self.answer({"error": "it does not fit" if status == 507 else "no", "code": "no-room" if status == 507 else "no"}, status)
        left = int(self.headers["Content-Length"])
        with tempfile.NamedTemporaryFile(dir=c.base, delete=False) as f:
            while left and (data := self.rfile.read(min(left, 1 << 20))):
                f.write(data)
                left -= len(data)
                c.sending = f.tell()
                if c.slowly:
                    time.sleep(c.slowly)
        if not left:
            with c.changed:
                c.outputs.setdefault((int(query["job"]), query["path"]), []).append((query, pathlib.Path(f.name)))
                c.changed.notify_all()
            self.answer({})

    def source(self, c, data, _):
        asked = json.loads(data)
        c.sources.append(asked)
        if c.source_waits:
            c.source_waits.wait(30)
        try:
            wants = f"{asked['commit']}\n" + "".join(f"^{h}\n" for h in asked["have"])
            self.answer(c.git("pack-objects", "--stdout", "--revs", "--thin", "-q", data=wants.encode()))
        except subprocess.CalledProcessError:
            self.answer({"error": "not known", "code": "unknown"}, 404)

    def log(self, c, data, query):
        key, at = (int(query["job"]), int(query["attempt"])), int(query["at"])
        with c.changed:
            held = c.logs.get(key, b"")
            if at > len(held):
                return self.answer({"error": "a gap", "code": "gap", "at": len(held)}, 409)
            c.logs[key] = held + data[len(held) - at:]
            c.changed.notify_all()
            self.answer({"at": len(c.logs[key])})


class Machine:
    """One runner: its directory and its process."""

    def __init__(self, coordinator, base, name="m", **config):
        self.home, self.coordinator, self.process = base / name, coordinator, None
        self.home.mkdir()
        self.config = self.home / "config.json"
        self.config.write_text(json.dumps({"coordinator": coordinator.url, "name": name, "token": coordinator.token, "serve": "127.0.0.1",
                                           "systemd": False, "reserve_gb": 0.5, **config}))
        self.attempts = self.home / "store/attempts"
        self.env = {**os.environ, "SHELL": "/bin/sh"}       # whoever's login files these are not

    def start(self, *program):
        """`program` instead of the runner itself."""
        with open(self.home / "runner.log", "ab") as out:
            self.process = subprocess.Popen([sys.executable, *(program or ("-m", "pool.runner", "--config")), str(self.config)],
                                            cwd=_path.DEVCLOUD, stdout=out, stderr=out, env=self.env, start_new_session=True)
        return self

    def kill(self):
        self.process.kill()
        self.process.wait()

    def end(self):
        """Nothing of a test runs on, jobs that wait for ever included."""
        if self.process:
            self.kill()
        begun = [at.parent for at in self.attempts.glob("*/began")]
        for at in begun:
            record.stop(at, "cancelled")
        for at in begun:
            with record.when_over(at):
                pass
        for said in map(record.read, self.attempts.glob("*/runtime.json")):
            shutil.rmtree(said["path"], ignore_errors=True)

    def said(self):
        return (self.home / "runner.log").read_text()


class Case(unittest.TestCase):
    """A coordinator, and runners on this machine. `systemd` runs the same tests with units where there are any."""
    systemd = False

    def setUp(self):
        self.base = pathlib.Path(tempfile.mkdtemp(prefix="pool-runner-")).resolve()
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.c = Coordinator(self.base)
        self.addCleanup(self.c.server_close)
        self.addCleanup(self.c.shutdown)
        self.counts = self.base / "counts"

    def machine(self, name="m", start=True, **config):
        m = Machine(self.c, self.base, name, **{"systemd": self.systemd, **config})
        self.addCleanup(m.end)
        return m.start() if start else m

    def alive(self, pid):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 0)
            state = subprocess.run(["ps", "-o", "state=", "-p", str(pid)], capture_output=True, text=True).stdout
            return bool(state.strip()) and not state.strip().startswith("Z")
        return False


# --- a program that dies at a boundary of its work ----------------------------------

def dying(count):
    left = [int(count)]

    def boundary():
        left[0] -= 1
        if left[0] == 0:
            os.kill(os.getpid(), signal.SIGKILL)

    def around(function):
        def wrapped(*given, **named):
            boundary()
            result = function(*given, **named)
            boundary()
            return result
        return wrapped
    return around


def main(what, count, *given):
    from pool.runner import launch, supervise
    around = dying(count)
    wire.REPORT_S = float(os.environ.get("REPORT_S", wire.REPORT_S))
    if os.environ.get("PEOPLE"):
        from pool.runner import machine
        machine.people = lambda: int(pathlib.Path(os.environ["PEOPLE"]).read_text())
    if what == "runner":
        from pool.runner import loop
        wire.write_durably, record.refuse, launch.start = map(around, (wire.write_durably, record.refuse, launch.start))
        loop.Runner(given[0]).run()
    elif what == "runner-of":            # a runner whose supervisors die
        from pool.runner import loop
        launch.SUPERVISE = [sys.executable, __file__, "supervisor", count]
        loop.COME_UP_S = 1
        loop.Runner(given[0]).run()
    else:
        wire.write_durably, record.begin, supervise.subprocess.Popen, record.replace = map(
            around, (wire.write_durably, record.begin, supervise.subprocess.Popen, record.replace))
        os.link = around(os.link)
        supervise.Watched.__init__ = around(supervise.Watched.__init__)
        supervise.main(list(given))


if __name__ == "__main__":
    main(*sys.argv[1:])
