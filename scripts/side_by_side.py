#!/usr/bin/env python3
"""Runs a list of test suites side by side, or one CI gate's share of it.

    side_by_side.py LIST [--shard K/N] [--seconds FILE] [--jobs J] [--root DIR]
                         [--env NAME=VALUE]... [--mkdir DIR]...
    side_by_side.py --retime FILE < logs

LIST has a line for each suite, its four fields separated by tabs: the directory it runs in, the number of parts it is
cut into, its label, and its command quoted for a shell. A suite of more than one part is a unittest file
(`python3 [-B] <file>.py`, or `python3 [-B] -m unittest <module>`), each part run by unittest_part.py.

A suite mostly waits, so as many run at once as there are processors (--jobs): more than that starves the tests that
hold a real deadline. The longest start first. --shard K/N runs the K-th of N shares, cut to take about the same time;
every suite is in exactly one. How long each takes is read from --seconds, a JSON object by the suite's key (its
command without the interpreter or directories). A key it lacks counts as UNKNOWN: a wrong figure costs balance, never
a test. --retime writes that file from the logs of a whole run, whose lines carry each suite's key and seconds; of
several runs' together, which is better, since one runner is faster than another, the middle of each suite's:

    gh run view <run> --log | grep 'ci / sminos-' | scripts/side_by_side.py --retime sminos/tests/suite-seconds.json

Each suite has a directory of its own under --root. `{own}` in an --env value names it, and each --mkdir is made in it.
A suite still running after LIMIT seconds is killed and fails with what it said so far.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time

UNKNOWN = 30
LIMIT = 900
PART = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unittest_part.py")


class Suite:
    def __init__(self, cwd, label, argv, part="1/1"):
        self.cwd, self.label = cwd, label
        words = [os.path.basename(a) for a in argv if a not in ("python3", "-B", "-m", "unittest", "env", "bash")]
        self.argv = argv
        if not part.endswith("/1"):
            at = argv.index("-m") if "-m" in argv else next(i for i, a in enumerate(argv) if a.endswith(".py"))
            self.argv = argv[:at] + [PART, part] + [a for a in argv[at:] if a not in ("-m", "unittest")]
            words.append(part)
        self.key = " ".join(words)


def read(path):
    suites = []
    with open(path) as f:
        for line in f:
            cwd, parts, label, command = line.rstrip("\n").split("\t")
            argv = shlex.split(command)
            suites += [Suite(cwd, label, argv, "%d/%d" % (k + 1, int(parts))) for k in range(int(parts))]
    keys = [s.key for s in suites]
    twice = sorted({k for k in keys if keys.count(k) > 1})
    if twice:
        raise SystemExit("side_by_side: listed twice: " + ", ".join(twice))
    return suites


def shares(suites, seconds, n):
    """The suites in n shares of about the same time: the longest first, each into the share with the least so far."""
    took = [[0, i, []] for i in range(n)]
    for s in sorted(suites, key=lambda s: (-seconds.get(s.key, UNKNOWN), s.key)):
        least = min(took)
        least[0] += seconds.get(s.key, UNKNOWN)
        least[2].append(s)
    return [t[2] for t in took]


def run(suites, jobs, root, env, mkdir):
    """Runs them, printing each as it ends; the failed ones."""
    waiting, running, failed = list(suites), [], []

    def stop(proc):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        proc.wait()

    try:
        while waiting or running:
            while waiting and len(running) < jobs:
                s = waiting.pop(0)
                own = tempfile.mkdtemp(prefix="s", dir=root)
                for d in mkdir:
                    os.makedirs(os.path.join(own, d))
                said = open(os.path.join(own, "said"), "w+", errors="replace")
                proc = subprocess.Popen(s.argv, cwd=s.cwd, env=dict(os.environ, **{k: v.replace("{own}", own) for k, v in env}),
                                        stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT,
                                        start_new_session=True)
                running.append((s, proc, said, time.monotonic()))
            time.sleep(0.05)
            for item in list(running):
                s, proc, said, began = item
                took = time.monotonic() - began
                late = took > LIMIT
                if proc.poll() is None and not late:
                    continue
                stop(proc)   # and whatever it left running
                running.remove(item)
                said.seek(0)
                shutil.copyfileobj(said, sys.stdout)
                said.close()
                if late:
                    print("side_by_side: killed after %d s" % LIMIT)
                if late or proc.returncode:
                    failed.append(s)
                print("  %s %.1f s  %s: %s" % ("FAIL" if late or proc.returncode else "ok  ", took, s.key, s.label),
                      flush=True)
    finally:
        for _, proc, _, _ in running:
            stop(proc)
    return failed


def retime(path, log):
    took = {}
    for s, k in re.findall(r"  (?:ok  |FAIL) ([\d.]+) s  (.+?): ", log):
        took.setdefault(k, []).append(float(s))
    if not took:
        raise SystemExit("side_by_side: no suite's line in what was read")
    with open(path, "w") as f:
        json.dump({k: round(statistics.median(s)) for k, s in took.items()}, f, indent=0, sort_keys=True)
        f.write("\n")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("list", nargs="?")
    p.add_argument("--shard", default="1/1")
    p.add_argument("--seconds")
    p.add_argument("--jobs", type=int, default=os.cpu_count())
    p.add_argument("--root")
    p.add_argument("--env", action="append", default=[], type=lambda e: e.split("=", 1))
    p.add_argument("--mkdir", action="append", default=[])
    p.add_argument("--retime")
    a = p.parse_args()
    if a.retime:
        return retime(a.retime, sys.stdin.read())
    k, n = map(int, a.shard.split("/"))
    if not 1 <= k <= n:
        p.error("--shard is K/N, K from 1 to N")
    if a.jobs < 1:
        p.error("--jobs is at least 1")
    seconds = {}
    if a.seconds:
        with open(a.seconds) as f:
            seconds = json.load(f)
    every = read(a.list)
    mine = shares(every, seconds, n)[k - 1]
    print("%d of %d suites, %d at once" % (len(mine), len(every), a.jobs), flush=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    root = a.root or tempfile.mkdtemp(prefix="sbs-")
    try:
        failed = run(mine, a.jobs, root, a.env, a.mkdir)
    finally:
        if not a.root:
            shutil.rmtree(root, ignore_errors=True)
    if failed:
        print("%d of %d suites FAILED:" % (len(failed), len(mine)))
        for s in failed:
            print("  %s: %s" % (s.key, s.label))
        return 1
    print("all %d suites passed" % len(mine))


if __name__ == "__main__":
    sys.exit(main())
