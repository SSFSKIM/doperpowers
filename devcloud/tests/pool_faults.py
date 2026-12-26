#!/usr/bin/env python3
"""The pool's promise under faults (the pool spec's acceptance 10): a real coordinator and real runners on this machine, a
link to each runner that can be cut or lose answers, and jobs that each write one line when they start. Programs are killed and
links are cut at random moments; at the end every job must have run exactly once, with its exit status and its whole log.

    pool_faults.py [--seconds 45] [--seed N] [--jobs 40] [--runners 3] [--restore] [--units] [--keep]

`--restore` also replaces the coordinator's record by an older copy on the way. `--units`: every attempt in a unit of the user's
systemd. Prints one line per fault with --verbose, and
the seed, with which the same schedule of faults comes again (not the same interleaving)."""

import argparse
import json
import os
import pathlib
import random
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pool import wire  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Link:
    """A TCP path to the coordinator. `cut`: nothing passes and what is open breaks. `deaf`: requests arrive and their answers
    are lost, the case in which one side acts on what the other doesn't know."""

    def __init__(self, to):
        self.to, self.cut, self.deaf, self.open = to, False, False, set()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                a, _ = self.listener.accept()
            except OSError:
                return
            if self.cut:
                a.close()
                continue
            try:
                b = socket.create_connection(("127.0.0.1", self.to), timeout=5)
            except OSError:
                a.close()
                continue
            self.open |= {a, b}
            threading.Thread(target=self.pipe, args=(a, b, False), daemon=True).start()
            threading.Thread(target=self.pipe, args=(b, a, True), daemon=True).start()

    def pipe(self, source, sink, answer):
        try:
            while data := source.recv(65536):
                if self.cut or (answer and self.deaf):
                    break
                sink.sendall(data)
        except OSError:
            pass
        for s in (source, sink):
            self.open.discard(s)
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()

    def set(self, cut=False, deaf=False):
        self.cut, self.deaf = cut, deaf
        if cut:
            for s in list(self.open):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class Program:
    def __init__(self, name, argv, log):
        self.name, self.argv, self.log, self.process = name, argv, log, None

    def start(self):
        with open(self.log, "ab") as out:
            self.process = subprocess.Popen(self.argv, cwd=ROOT, stdout=out, stderr=out, start_new_session=True)

    def kill(self):
        self.process.send_signal(signal.SIGKILL)   # the program alone: what it started must do without it
        self.process.wait()


class Pool:
    def __init__(self, base, runners, units):
        self.base, self.port = base, free_port()
        self.state = base / "coord"
        self.state.mkdir()
        self.token = subprocess.run([sys.executable, "-m", "pool.coord", "admin", "--dir", str(self.state), "token", "client",
                                     "faults"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()[-1]
        self.coord = Program("coordinator", [sys.executable, "-m", "pool.coord", "--dir", str(self.state), "--listen",
                                             f"127.0.0.1:{self.port}"], base / "coord.log")
        self.coord.start()
        self.wait_up()
        self.links, self.runners = [], []
        for i in range(runners):
            home = base / f"m{i}"
            home.mkdir()
            link = Link(self.port)
            made = self.call("POST", "/v1/machines", {"name": f"m{i}", "ssh": "none", "projects": "all", "owner": "faults",
                                                      "permissions": {"start": False, "stop": False, "delete": False}})
            (home / "config.json").write_text(json.dumps({"coordinator": f"http://127.0.0.1:{link.port}", "name": f"m{i}",
                                                          "token": made["token"], "serve": "127.0.0.1", "systemd": units}))
            os.chmod(home / "config.json", 0o600)
            runner = Program(f"m{i}", [sys.executable, "-m", "pool.runner", "--config", str(home / "config.json")],
                             base / f"m{i}.log")
            runner.start()
            self.links.append(link)
            self.runners.append(runner)

    def call(self, method, path, body=b"", tries=60):
        for _ in range(tries):
            try:
                return wire.call(f"http://127.0.0.1:{self.port}", self.token, method, path, body, timeout=10)
            except wire.Unreachable:
                time.sleep(0.5)
        raise SystemExit("FAIL the coordinator does not answer")

    def wait_up(self):
        self.call("GET", "/v1/machines")


def repository(base):
    repo = base / "repo"
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def git(*args, data=None):
        return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, input=data, env=env).stdout
    repo.mkdir()
    git("init", "-q")
    (repo / "file").write_text("content\n")
    git("add", ".")
    git("commit", "-qm", "one")
    commit = git("rev-parse", "HEAD").decode().strip()
    return commit, git("pack-objects", "--stdout", "--revs", "-q", data=(commit + "\n").encode())


def submission(name, command, commit, **more):
    return {"key": os.urandom(16).hex(), "project": "test/faults", "worktree": "w", "commit": commit, "base": commit,
            "dirty": False, "command": command, "cwd": "", "name": name, "by": "faults",
            "needs": {"cores": 1, "gb": 0.1, "gpu": False, "gpu_gb": None, "alone": False, "risky": False, "os": None},
            "limit_s": None, "background": False, "once": False, "on": None, "after": [], "in": None, "out": [], "env": {}, **more}


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--seconds", type=int, default=45)
    p.add_argument("--jobs", type=int, default=40)
    p.add_argument("--runners", type=int, default=3)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--restore", action="store_true")
    p.add_argument("--units", action="store_true")
    p.add_argument("--keep", action="store_true")
    p.add_argument("--verbose", action="store_true")
    a = p.parse_args()
    seed = a.seed if a.seed is not None else random.randrange(10**6)
    rng = random.Random(seed)
    base = pathlib.Path(tempfile.mkdtemp(prefix="pool-faults-")).resolve()
    print(f"seed {seed}, {base}", flush=True)
    pool = Pool(base, a.runners, a.units)
    commit, pack = repository(base)
    counts = base / "counts"
    counts.mkdir()
    jobs, begun = {}, time.monotonic()
    say = (lambda text: print(f"{time.monotonic() - begun:6.1f} {text}", flush=True)) if a.verbose else (lambda text: None)
    submit_at = sorted(rng.uniform(0, a.seconds * 0.8) for _ in range(a.jobs))
    fault_at = sorted(rng.uniform(2, a.seconds) for _ in range(a.seconds // 3))
    restore_at = rng.uniform(a.seconds * 0.5, a.seconds * 0.8) if a.restore else None
    copy, heal = None, []
    ok = False
    try:
        while (t := time.monotonic() - begun) < a.seconds:
            for due, undo, what in [h for h in heal if h[0] <= t]:
                undo()
                say(f"{what} back")
                heal.remove((due, undo, what))
            while submit_at and submit_at[0] <= t:
                submit_at.pop(0)
                n = len(jobs)
                code, length = rng.choice([0, 0, 0, 7]), rng.choice([0, 0.2, 1, 3, 6])
                lines = rng.choice([1, 50, 3000])
                s = submission(f"job{n}", f"echo $$ >> {counts}/{n}; seq 1 {lines}; sleep {length}; echo end of {n}; exit {code}",
                               commit)
                line = json.dumps(s).encode() + b"\n"
                if rng.random() < 0.3:      # the answer is lost: the same key again must be the same job
                    try:
                        wire.call(f"http://127.0.0.1:{pool.port}", pool.token, "POST", "/v1/jobs", line + pack, timeout=0.02)
                    except (wire.Unreachable, wire.WireError):
                        pass
                jobs[n] = (pool.call("POST", "/v1/jobs", line + pack)["id"], code, lines, s["key"])
            if a.restore and copy is None and t > a.seconds * 0.3:
                pool.wait_up()      # it may have been killed a moment ago
                _, about, copy = wire.request(f"http://127.0.0.1:{pool.port}", pool.token, "GET", "/v1/backup", timeout=20)
                pool.call("POST", "/v1/backup", {"copy": about["X-Copy"]})
                copied = len(jobs)
                say("record copied")
            if restore_at and t >= restore_at:
                restore_at = None
                pool.coord.kill()
                for f in pool.state.iterdir():
                    if f.name.startswith("record.sqlite") or f.name.startswith("disk"):
                        f.unlink()
                (pool.state / "record.sqlite").write_bytes(copy)
                pool.coord.start()
                pool.wait_up()
                say(f"record restored; {len(jobs) - copied} jobs newer than it")
            if fault_at and fault_at[0] <= t:
                fault_at.pop(0)
                kind, i = rng.choice(["coord", "runner", "runner", "cut", "deaf"]), rng.randrange(a.runners)
                if kind == "coord":
                    pool.coord.kill()
                    time.sleep(rng.choice([0, 0.5, 2]))
                    pool.coord.start()
                    say("coordinator killed, restarted")
                elif kind == "runner":
                    pool.runners[i].kill()
                    time.sleep(rng.choice([0, 0.3, 1.5]))
                    pool.runners[i].start()
                    say(f"m{i} killed, restarted")
                else:
                    pool.links[i].set(cut=kind == "cut", deaf=kind == "deaf")
                    heal.append((t + rng.uniform(0.5, 8), pool.links[i].set, f"m{i}"))
                    say(f"m{i} {kind}")
            time.sleep(0.05)
        for link in pool.links:
            link.set()
        for program in [pool.coord, *pool.runners]:
            if program.process.poll() is not None:
                print(f"FAIL {program.name} ended by itself")
                program.start()
        ok = judge(pool, jobs, counts, a.restore)
    finally:
        for program in [*pool.runners, pool.coord]:
            program.kill()
        if ok and not a.keep:
            shutil.rmtree(base)
    return 0 if ok else 1


def judge(pool, jobs, counts, restored):
    end = time.monotonic() + 90
    bad, open_jobs, gone = [], dict(jobs), 0
    while open_jobs and time.monotonic() < end:
        for n, (jid, *_ ) in list(open_jobs.items()):
            try:
                job = pool.call("GET", f"/v1/jobs/{jid}")
            except wire.WireError as error:
                if restored and error.status == 404:    # accepted after the copy, and never granted
                    del open_jobs[n]
                    gone += 1
                    if (counts / str(n)).exists():
                        bad.append(f"job {n} ran and the record does not know it")
                    continue
                raise
            if job["state"] in wire.FINAL:
                del open_jobs[n]
                bad += verdict(pool, n, jobs[n], job, counts, restored)
        time.sleep(0.5)
    for n, (jid, *_ ) in open_jobs.items():
        bad.append(f"job {n} (id {jid}) never ended: {json.dumps(pool.call('GET', f'/v1/jobs/{jid}'))[:600]}")
    for line in bad:
        print("FAIL", line)
    print(f"{'ok' if not bad else 'FAILED'}: {len(jobs)} jobs" + (f", {gone} not in the restored record" if gone else ""))
    return not bad


def verdict(pool, n, expected, job, counts, restored):
    jid, code, lines, _ = expected
    ran = len((counts / str(n)).read_text().split()) if (counts / str(n)).exists() else 0
    if job["state"] == "lost" and restored and ran == 0:
        return []
    if ran != 1:
        return [f"job {n} (id {jid}) started {ran} times, state {job['state']}"]
    if job["state"] != "finished" or (job["end"] or {}).get("exit") != code:
        return [f"job {n} (id {jid}): {job['state']} {job['end']} {job['why']}, expected exit {code}"]
    want = "".join(f"{i}\n" for i in range(1, lines + 1)) + f"end of {n}\n"
    deadline = time.monotonic() + 15
    while True:
        log = wire.request(f"http://127.0.0.1:{pool.port}", pool.token, "GET", f"/v1/jobs/{jid}/log?from=0&wait=0")[2].decode()
        if log == want:
            return []
        if time.monotonic() > deadline:
            return [f"job {n} (id {jid}): its log has {len(log)} of {len(want)} bytes"]
        time.sleep(0.5)


if __name__ == "__main__":
    sys.exit(main())
