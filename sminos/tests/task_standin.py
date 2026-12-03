#!/usr/bin/env python3
"""A stand-in for the task plugin's CLI, the two verbs sminos calls (the
ticket board spec's §9: `task held` and `task settle`), so that no test
reaches a real plugin, its index or GitHub: the suite's shared setup points
SMINOS_TASK here (devcloud_isolation.py, devcloud-isolation.sh).

It answers as the test sets it in $HOME/task-standin.json (HOME is each
test's own), and with an empty answer of §9's shape when there is no such
file:

  held, settle  the object printed for that verb
  stdout        printed instead of the answer
  stderr        printed to stderr
  exit          the exit code (0)
  sleep         seconds to wait before answering
  gate          a path: no answer until it exists (at most WAIT_BOUND)
  probe         run `<TASK_SMINOS> who --thread=<the --thread given>` first,
                as the plugin asks sminos while it settles, and keep what it
                answered in the call's line

Each call appends a line to $HOME/task-standin.calls before it waits: its
arguments, its pid, its working directory, the TASK_SMINOS it was given,
when (epoch seconds) and the probe's answer ({code, out})."""
import json
import os
import subprocess
import sys
import time

WAIT_BOUND = 60
EMPTY = {"held": {"v": 1, "held": [], "lapsed": [], "offered": []},
         "settle": {"v": 1, "released": [], "closed": [], "lapsed": [], "owed": 0, "unknown": [],
                    "unreachable": []}}

home = os.environ.get("HOME") or "/nonexistent"
try:
    with open(os.path.join(home, "task-standin.json")) as f:
        cfg = json.load(f)
except (OSError, ValueError):
    cfg = {}
argv = sys.argv[1:]
verb = argv[0] if argv else ""
probe = None
if cfg.get("probe") and "--thread" in argv:
    thread = argv[argv.index("--thread") + 1]
    done = subprocess.run([os.environ.get("TASK_SMINOS", "sminos"), "who", "--thread=%s" % thread],
                          capture_output=True, text=True, timeout=30)
    probe = {"code": done.returncode, "out": done.stdout + done.stderr}
with open(os.path.join(home, "task-standin.calls"), "a") as f:
    f.write(json.dumps({"argv": argv, "pid": os.getpid(), "cwd": os.getcwd(),
                        "task_sminos": os.environ.get("TASK_SMINOS"), "at": time.time(), "probe": probe}) + "\n")
if cfg.get("sleep"):
    time.sleep(float(cfg["sleep"]))
if cfg.get("gate"):
    end = time.monotonic() + WAIT_BOUND
    while not os.path.exists(cfg["gate"]) and time.monotonic() < end:
        time.sleep(0.05)
if cfg.get("stderr"):
    sys.stderr.write(cfg["stderr"] + "\n")
if "stdout" in cfg:
    sys.stdout.write(cfg["stdout"])
elif verb in EMPTY:
    print(json.dumps(cfg.get(verb, EMPTY[verb])))
sys.exit(int(cfg.get("exit", 0)))
