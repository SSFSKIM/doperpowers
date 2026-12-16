#!/usr/bin/env python3
"""The fleet benchmark (sminos on events, M0; acceptance item 1 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md): a synthetic
machine of hundreds of live sessions over about a thousand projects, built
the same way on every run, measured against any copy of the scripts, so each
milestone's claim is a measurement against today's.

    python3 bench_fleet.py <scripts-dir> [--live N] [--scenarios a,b,...] [--window S]
                                         [--measures-out FILE] [scale flags]

The machine is bench_scale.py's (its Env, which `--help` there describes),
at fleet scale (FLEET: about 1,000 projects: hub projects with a checkout
here, hub projects followed without one, which the uplink opens; retired hub
projects, known and not opened; local-only ones; every tenth followed
project's history long, the rest short; one log of BIG_LOG events), with
what bench_scale's machine has none of: each live session is a stand-in
engine (fleet_session.py) running the session's real sminos parts, its
bridge child (`sminos bridge`) and the Task Board and name mods' timers and
the processes they start. `daemon run --interval 5` and its uplink run
against the endpoint stand-in (endpoint_standin.py, in a process of this
file's, `_endpoint`, timestamping every frame it receives), the machine cut
over by its welcome as bench_scale's `run` cuts it over.

Each scenario is a window of --window seconds, after the fleet has come up
(the sessions' parts started over --ramp seconds, every bridge child up) and
a --warmup:

- `quiet`: the fleet alone.
- `active`: steady traffic, a peer `say` every --rate seconds between two live
  sessions of one hub checkout, over the --active-projects busiest, and the
  latency probes of item 4 (below) through the window.
- `longlog`: one long log (BIG_LOG events) appended by its writer, another
  machine's session, one event every --rate seconds arriving from the
  endpoint, as manim-master's title loop did; then the same against a short
  log, the control.
- `churn`: unrelated headless runs (`claude -p`: an engine record of
  entrypoint `sdk-cli` under a process that lives --churn-life seconds), one
  every 1/--churn-rate seconds.
- `blocked`: one recipient's inbox stops accepting (a hung engine: a sender
  connects into the backlog and waits out its own timeout), one `say` to it,
  and the other probes meanwhile.
- `saturation`: the endpoint stops reading for --stall seconds while more
  than an upload window (UPLOAD_AHEAD) of events is written to cold
  writers, then reads again, and the backlog is timed until all of it is
  up; then it drops the connection, and the uplink reconnects. An uplink
  on the projection (the events spec's M4) says in
  daemon/uplink-status.json when it deferred an upload at its window and
  when the window drained: the scenario reports both (`window`), so it
  shows the window filled and drained; an older uplink says neither, and
  the scenario is then a backlog test only.
- `overflow`: writes no writer announces: an event appended to a cold
  writer file directly, as an older copy writes one (no nudge, no poke), one
  alone and then --burst at once across as many writers, each timed to the
  endpoint. Today nothing watches and nothing pokes, so this is today's
  discovery latency. Against scripts with M1's waiter, each write is also
  timed to the waiter's fact for its file (its trace, SMINOS_WAITER_TRACE),
  and the scenario then injects an overflow and drops every poke through
  the waiter's hook (SMINOS_WAITER_INJECT) and times the same writes again
  over other cold writers (`injected`).
- `upload`: the uplink's share of item 3 (M4): the `_writer` helper
  appends a `say` to a member of another machine every --rate seconds and
  nudges as `sminos say` then does; each event timed to the endpoint, the
  uplink's CPU per event up against quiet windows either side, and its
  nudges and fan-outs in the window (daemon/uplink-status.json).
- `deliver`: `daemon run`'s own cost and latency per delivered change
  (items 3 and 4's local leg on the daemon's path), no CLI in it: a
  helper process of the bench's (`_writer`, its CPU and launches its own
  role, not sminos's) appends an addressed `say` one every --rate seconds
  as sminos's own `_append` does (the write and its poke), from a live
  session to another, so `daemon run` is the only deliverer. Once the
  daemon and uplink have settled from their start (their CPU no longer
  falling), quiet windows bracket two placements' windows of writes:
  `short`, the recipient's project its ordinary short log (the first hub
  pair's);
  `long`, a project with --hot-log events (default --big-log's) more, from
  another machine's writer (the recipient a live session of that project,
  written only when this scenario is chosen). Each reports the write (the
  event's `ts`) → inbox latency, p50/p95/max and misses (`local`), the
  changes written and delivered in the window, and `daemon run`'s CPU per
  delivered change: its CPU in the window less the mean of the quiet
  windows on either side (each waited for until the backlog arrived), over
  the delivered count, in ms (`daemon_ms_per_change`; the uplink's
  beside it, for information), with the raw figures. Two pairs need
  --live 4; at --live 3 the long placement's sender is a live session of
  another checkout (a cross-project say, written into the recipient's
  log, as sminos writes one), which `same_project` says. A --window of a
  multiple of 60 s holds whole rounds of the daemon's periodic work (the
  projection's coverage pass, SWEEP_EVERY 60 s; twelve 5 s ticks), which
  a shorter window catches in some windows and not others. Against
  scripts with M3's loop it also reports the loop's figures at its start
  (daemon/waiter.json's `loop`: startMs, whole, turns, ...; every window
  keeps them at its end, `loop`). Both starts of `daemon run` are timed
  to their first local delivery, a probe `say` written every 0.2 s from
  just before the start until one lands (first_delivery): the machine's
  first (`cold_start`, beside the scenarios) and, last, a restart in
  place over the same home (`restart`, with the loop's figures at the
  stop), so run it last.

**What each window reports** (`--measures-out` keeps every figure as JSON):
every process the bench started, sampled at the window's ends, by role —
`daemon run`, the uplink, the bridge children, the mods (the processes the
stand-ins start: their CPU is the stand-ins' reaped children's), other
sminos children — and in sum, sminos's whole-machine incremental cost:
CPU (% of one core), context switches a second (the wakeups figure on
both platforms; macOS's package-idle and interrupt wakeups beside it),
process launches a second (every Python process logs its start through the
bench's sitecustomize, every `ps`, `git`, `task`, ... through a shim on
PATH), RSS, threads, open descriptors, and kernel watch use (kqueues and
vnode descriptors on macOS; inotify instances and watches, epoll and pidfd
descriptors on Linux). The stand-ins' own CPU (the engine's share, and the
mods' in-process stats) and the endpoint stand-in's are reported apart and
are not sminos's. The sends the bench makes are sminos CLI runs: their CPU
is reported as `cli`.

**Latency** (item 4), each leg timed from its write to its consumer, p50,
p95 and max, with misses (none within --probe-timeout):
- `say`: `sminos say` invoked → the recipient's inbox frame;
- `local`: that say's event written (its `ts`) → the inbox frame;
- `own-event`: the same event written → its upload at the endpoint;
- `presence`: an engine record's status rewritten → a `member` frame with
  the new state at the endpoint;
- `transcript`: a row appended to a subscribed session's transcript → its
  `session` frame at the endpoint;
- `prompt`: a permission prompt posted to the bridge child → its frame at
  the endpoint;
- `inbound`: an event sent by the endpoint → the recipient's inbox frame;
- `channel` (--channel-legs): a member's `say --in` a channel written → its
  upload at the endpoint, whose sender the uplink asks of its project
  first (member_project_now); `channel-say` from the invocation.

**Safety, on a working machine.** It refuses to start while the one-minute
load average is above --max-load (20) or free swap is under --min-swap-free
(15%), and watches both for the run's whole length: past either, it aborts
through its normal cleanup and says why (`aborted` in --measures-out, exit 4).
The machine lives under its own
temporary HOME and SMINOS_HOME, under /tmp; every process it starts is in one
process group, every Python process it starts logs its pid, and at the end,
on SIGTERM or SIGINT, or when this process dies by any means (a reaper
process watches a pipe from it), every one is killed and the run checks
that none is left (`swept:` says so). It never touches the live daemon or
~/.claude.

The runs the spec's Outcomes record, two a fleet size (N 30, 100, 300), each
bounded to a few minutes; 300 on a devcloud Linux VM, or on the owner's
MacBook only in a quiet window the owner agrees to (the spec's Acceptance
preamble: one such run took that machine from load 20 to 245). Linux needs
Python 3.11 or newer (Popen's process_group), no root:

    python3 -B sminos/tests/bench_fleet.py sminos/skills/sminos/scripts --live N \
        --scenarios quiet,active --measures-out fleet-N-a.json
    python3 -B sminos/tests/bench_fleet.py sminos/skills/sminos/scripts --live N \
        --scenarios longlog,churn,blocked,saturation,overflow --window 30 --measures-out fleet-N-b.json

Item 3's grid (fleet size and hot-log length each grown 10×): `--projects`
builds a machine of N projects, FLEET's project counts scaled (100 or
1,000; the sessions, seats and engine history as they are), and
`--daemon-loop tick` runs today's tick loop in `daemon run`
(SMINOS_DAEMON_LOOP; the bench passes none of the caller's SMINOS_*):

    python3 -B sminos/tests/bench_fleet.py sminos/skills/sminos/scripts --live N --projects P \
        --scenarios deliver --window 30 --measures-out deliver-N-P.json

The bench raises its own descriptor limit (to the hard limit, at most 65,536)
and its children inherit it: launchd gives a daemon 256, so the `fds`
figures say whether today's processes would fit there.
"""

import os.path, runpy  # noqa: E401 — devcloud kept out first (T1's M5), as bench_scale does
runpy.run_path(os.path.join(os.path.dirname(os.path.realpath(__file__)), "devcloud_isolation.py"))
import argparse
import ctypes
import glob
import json
import os
import random
import re
import resource
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench_scale as B  # noqa: E402

SCENARIOS = ("quiet", "active", "longlog", "churn", "blocked", "saturation", "overflow", "deliver", "upload")
# The fleet's machine: about 1,000 projects (rooted + followed + 2 machine projects + retired + local).
# The rest is the MacBook's shape (bench_scale's PRESETS["macbook"], 2026-11-12), seats and records grown
# with the fleet.
FLEET = dict(dirs=1650, per_dir=4, seats=150, live=300, gone=27, local=298, rooted=100, followed=500, retired=100,
             remote=4, says=20, mini=40, own=20, refused=26, seat_members=42, records=600, bridges=0, answering=0,
             host_projects=8, host_files=78, host_events=3900, former="oldbook", former_sessions=17,
             big_log=100000, seat_brief=3000, age=3.0, working=30.0, tcc=True, subs=0, human_threads=166,
             missing=6, channels=None, held=None, mode="fleet", poll=0, presence_every=0, pycalls=0)
CHANNEL_MEMBERS = 10   # --channel-legs: the channel's members (live senders in hub checkouts, one a project)
LONG_EVERY, LONG_SAYS = 10, 2000    # every tenth followed project's history long, LONG_SAYS says of its members
HOT_WRITER = str(uuid.uuid5(uuid.NAMESPACE_URL, "fleet-hot-log"))   # deliver's long log: its writer's session
MARK = "FLEET-%s"
MARKER = re.compile(r"FLEET-[0-9a-f]{8,32}")
# Each logs its launch: what sminos starts (ps, git, task, ...) and what its launcher does before Python (readlink,
# dirname).
SHIMS = ("ps", "git", "task", "tmux", "gh", "open", "sysctl", "lsof", "readlink", "dirname")


def marker():
    return MARK % uuid.uuid4().hex[:16]


# ------------------------------------------------------------- the machine

class Fleet(B.Env):
    """bench_scale's machine, its live sessions stand-in engines
    (fleet_session.py) started now and waiting for the go, its long and
    short histories."""

    def __init__(self, root, a):
        self.kdir = os.path.join(root, "k")
        os.makedirs(self.kdir)
        self.go = os.path.join(root, "go")
        self.envfile = os.path.join(root, "session-env.json")
        self.slog = os.path.join(root, "sessions.jsonl")
        self.followed_seen = 0
        self.long_ids = []
        self.ctls = {}
        self.hot_project, self.hot_events, self.own_events = None, 0, 0
        super().__init__(root, a)
        if "deliver" in (a.scenarios or "").split(","):
            self.hot_log()

    def hot_log(self):
        """deliver's long placement: the first hub checkout with a live
        session past the first pair's, its log grown by --hot-log events of
        another machine's title loop (big_log's shape), written after the
        build so the rest of the machine is the same as without it, and aged
        as the build ages the history."""
        first = self.live_sessions[0]["project"] if self.live_sessions else None
        pid = next((s["project"] for s in self.live_sessions
                    if s["project"] in self.rooted_ids and s["project"] != first), None)
        n = self.a.big_log if self.a.hot_log is None else self.a.hot_log
        if pid is None or not n:
            return
        writer = "%s/%s" % (B.OTHER, HOT_WRITER)
        path = os.path.join(self.sh, "projects", pid, "log", writer.replace("/", ".") + ".jsonl")
        t0 = 1792281600   # 2026-10-18, the build's own clock (bench_scale's EPOCH)
        with open(path, "w") as f:
            for k in range(n):
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t0 + k)),
                                    "writer": writer, "seq": k + 1, "kind": "titled", "session": HOT_WRITER,
                                    "title": "loop %d" % k}) + "\n")
        # The recipients' own writers grown too (--own-log, default the hot log's length: M8 of the events spec),
        # so a push's read of its recipient's own events (holder_push, own_membership) is measured at that history:
        # their own title loop, before anything the daemon writes for them (its join's seq follows the last line).
        own = n if self.a.own_log is None else self.a.own_log
        paths = [path]
        for s in (s for s in self.live_sessions if s["project"] == pid and own):
            w = "%s/%s" % (B.MACHINE, s["sid"])
            p = os.path.join(self.sh, "projects", pid, "log", w.replace("/", ".") + ".jsonl")
            last = 0
            try:
                with open(p) as f:
                    for line in f:
                        last = max(last, int((json.loads(line) if line.strip() else {}).get("seq") or 0))
            except (OSError, ValueError):
                pass
            with open(p, "a") as f:
                for k in range(own):
                    f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(t0 + k)),
                                        "writer": w, "seq": last + k + 1, "kind": "titled", "session": s["sid"],
                                        "title": "own loop %d" % k}) + "\n")
            paths.append(p)
        if self.a.age:
            then = time.time() - self.a.age * 86400
            for p in paths:
                os.utime(p, (then, then))
            os.utime(os.path.dirname(path), (then, then))
        self.hot_project, self.hot_events, self.own_events = pid, n, own

    def live_process(self, i, sid, cwd):
        inbox, ctl = os.path.join(self.kdir, "%d.sock" % i), os.path.join(self.kdir, "%d.ctl" % i)
        c = {"cli": os.path.join(os.path.abspath(self.a.scripts), "sminos"), "session": sid, "cwd": cwd,
             "inbox": inbox, "ctl": ctl, "go": self.go, "delay": self.a.ramp * i / max(1, self.a.live),
             "env": self.envfile, "home": self.sh, "log": self.slog, "beat_post": self.a.beat_post}
        self.ctls[sid] = ctl
        started = time.time()
        p = B.spawn([sys.executable, "-I", os.path.join(HERE, "fleet_session.py"), json.dumps(c)], cwd=cwd,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": self.home})
        deadline = time.time() + 10
        while not os.path.exists(inbox) and time.time() < deadline and p.poll() is None:
            time.sleep(0.01)
        return p, {"messagingSocketPath": inbox, "procStart": time.strftime("%a %b %e %H:%M:%S %Y",
                                                                            time.gmtime(started)),
                   "startedAt": int(started * 1000), "statusUpdatedAt": int(started * 1000), "peerProtocol": 1,
                   "pidDomain": sys.platform, "version": "2.1.330"}

    def live_cwd(self, i, cwds):
        """The first 2 * --active-projects live sessions two to a hub checkout, the pairs that say to each
        other; the rest across the checkouts in turn."""
        pairs = 2 * self.a.active_projects
        return cwds[i // 2] if i < pairs else cwds[(i - pairs // 2) % len(cwds)]

    def remote_members(self, pid, n, says):
        if says and n == self.a.remote:
            self.followed_seen += 1
            if self.followed_seen % LONG_EVERY == 0:
                self.long_ids.append(pid)
                says = LONG_SAYS
        super().remote_members(pid, n, says)


def finish_env(env, a, scripts):
    """The environment every sminos process of the machine runs in, made
    final: shims first on PATH (each logs its launch), the launch log, the
    session file the stand-ins read at the go."""
    shim = os.path.join(env.root, "shim")
    os.makedirs(shim, exist_ok=True)
    launches = os.path.join(env.root, "launches.log")
    path = env.env["PATH"].split(os.pathsep)
    for name in SHIMS:
        real = shutil.which(name, path=os.pathsep.join(path[1:]))
        if real is None:
            continue
        with open(os.path.join(shim, name), "w") as f:
            f.write('#!/bin/sh\necho "S:$FLEET_ROLE $$ $PPID %s" >> "$FLEET_LAUNCHES"\nexec %s "$@"\n' % (name, real))
        os.chmod(os.path.join(shim, name), 0o755)
    with open(os.path.join(env.root, "bin", "claude"), "w") as f:
        f.write('#!/bin/sh\necho "S:$FLEET_ROLE $$ $PPID claude" >> "$FLEET_LAUNCHES"\n'
                'case "$1" in agents) echo "[]";; esac\nexit 0\n')
    with open(os.path.join(env.root, "site", "sitecustomize.py"), "a") as f:
        f.write(LAUNCH_HOOK)
    env.env.update(PATH=shim + os.pathsep + env.env["PATH"], FLEET_LAUNCHES=launches)
    env.env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.launches = launches
    B.write(env.envfile, env.env)


# Appended to bench_scale's hook (a sitecustomize on every sminos process's PYTHONPATH): each Python process's
# start, one line, as its first act.
LAUNCH_HOOK = r'''

def _fleet_launch():
    path = os.environ.get("FLEET_LAUNCHES")
    if not path:
        return
    try:
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, ("P:%s %d %d %s\n" % (os.environ.get("FLEET_ROLE", ""), os.getpid(), os.getppid(),
                                                " ".join(sys.argv[:4]).replace("\n", " "))).encode())
        finally:
            os.close(fd)
    except OSError:
        pass


_fleet_launch()
'''


# ------------------------------------------------------------- the processes

def ps_table():
    """{pid: (ppid, pgid, command)} of every process but the exited ones
    waiting to be reaped (state Z), from ps."""
    out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,ppid=,pgid=,stat=,command="], capture_output=True, text=True,
                         env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout
    table = {}
    for line in out.splitlines():
        parts = line.split(None, 4)
        if len(parts) >= 4 and parts[0].isdigit() and not parts[3].startswith("Z"):
            table[int(parts[0])] = (int(parts[1]), int(parts[2]), parts[4] if len(parts) > 4 else "")
    return table


def descendants(table, roots):
    """Every pid under `roots` in `table`, the roots included."""
    kids = {}
    for pid, (ppid, _, _) in table.items():
        kids.setdefault(ppid, []).append(pid)
    out, todo = set(), [r for r in roots if r in table]
    while todo:
        pid = todo.pop()
        if pid in out:
            continue
        out.add(pid)
        todo += kids.get(pid, [])
    return out


def role(pid, command, roles):
    """The role a process of the fleet plays: by pid for the ones the bench
    knows (daemon run, the endpoint stand-in, the reaper), else by its
    command line."""
    if pid in roles:
        return roles[pid]
    if " daemon uplink" in command:
        return "uplink"
    if " bridge --session " in command:
        return "bridges"
    if "sminos_executor.py serve" in command:
        return "executor"   # daemon run's thin-CLI executor and the children it forks per call (M6)
    if "fleet_session.py" in command:
        return "stand-ins"
    if "sleep 86398" in command:
        return "churn"
    if " task status " in command or " name-due " in command or " who --session " in command:
        return "mods"
    return "other"


SMINOS_ROLES = ("daemon run", "uplink", "executor", "bridges", "mods", "other")


class _Darwin:
    """libproc's per-process figures, for processes of this user."""

    class RU(ctypes.Structure):
        _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(n, ctypes.c_uint64) for n in (
            "user", "system", "idle_w", "int_w", "pageins", "wired", "resident", "phys", "start", "exit",
            "c_user", "c_system", "c_idle_w", "c_int_w", "c_pageins", "c_elapsed", "rd", "wr")]

    class TI(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ("vsz", "rss", "tu", "ts", "thu", "ths")] + [
            (n, ctypes.c_int32) for n in ("policy", "faults", "pageins", "cow", "msent", "mrecv", "smach", "sunix",
                                          "csw", "threads", "running", "prio")]

    class FD(ctypes.Structure):
        _fields_ = [("fd", ctypes.c_int32), ("type", ctypes.c_uint32)]

    class TB(ctypes.Structure):
        _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]

    FDTYPES = {1: "vnode", 2: "socket", 5: "kqueue", 6: "pipe", 7: "fsevents"}

    def __init__(self):
        self.lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        tb = self.TB()
        ctypes.CDLL(None).mach_timebase_info(ctypes.byref(tb))
        self.ns = tb.numer / tb.denom
        self.fds = (self.FD * 8192)()

    def sample(self, pid):
        ru, ti = self.RU(), self.TI()
        if self.lib.proc_pid_rusage(pid, 2, ctypes.byref(ru)) != 0:
            return None
        if self.lib.proc_pidinfo(pid, 4, 0, ctypes.byref(ti), ctypes.sizeof(ti)) != ctypes.sizeof(ti):
            return None
        n = self.lib.proc_pidinfo(pid, 1, 0, self.fds, ctypes.sizeof(self.fds)) // ctypes.sizeof(self.FD)
        kinds = {}
        for i in range(max(0, n)):
            k = self.FDTYPES.get(self.fds[i].type, "other")
            kinds[k] = kinds.get(k, 0) + 1
        return {"cpu": (ru.user + ru.system) * self.ns / 1e9, "child_cpu": (ru.c_user + ru.c_system) * self.ns / 1e9,
                "csw": ti.csw, "wakeups": ru.idle_w + ru.int_w, "child_wakeups": ru.c_idle_w + ru.c_int_w,
                "rss": ru.resident, "threads": ti.threads,
                "fds": max(0, n), "kqueues": kinds.get("kqueue", 0), "vnodes": kinds.get("vnode", 0),
                "fsevents": kinds.get("fsevents", 0)}


class _Linux:
    """/proc's per-process figures."""

    def __init__(self):
        self.tck = os.sysconf("SC_CLK_TCK")

    def sample(self, pid):
        d = "/proc/%d" % pid
        try:
            with open(d + "/stat") as f:
                fields = f.read().rpartition(")")[2].split()
            status = {}
            with open(d + "/status") as f:
                for line in f:
                    k, _, v = line.partition(":")
                    status[k] = v.strip()
            csw = 0
            for t in os.listdir(d + "/task"):
                try:
                    with open("%s/task/%s/status" % (d, t)) as f:
                        for line in f:
                            if line.startswith(("voluntary_ctxt_switches", "nonvoluntary_ctxt_switches")):
                                csw += int(line.split()[1])
                except OSError:
                    pass
            kinds, watches = {}, 0
            for fd in os.listdir(d + "/fd"):
                try:
                    link = os.readlink("%s/fd/%s" % (d, fd))
                except OSError:
                    continue
                k = "inotify" if "inotify" in link else "epoll" if "eventpoll" in link else \
                    "pidfd" if "pidfd" in link else "other"
                kinds[k] = kinds.get(k, 0) + 1
                if k == "inotify":
                    try:
                        with open("%s/fdinfo/%s" % (d, fd)) as f:
                            watches += sum(1 for line in f if line.startswith("inotify wd:"))
                    except OSError:
                        pass
        except (OSError, ValueError, IndexError):
            return None
        return {"cpu": (int(fields[11]) + int(fields[12])) / self.tck,
                "child_cpu": (int(fields[13]) + int(fields[14])) / self.tck, "csw": csw, "wakeups": None,
                "child_wakeups": None,
                "rss": int(status.get("VmRSS", "0 kB").split()[0]) * 1024, "threads": int(status.get("Threads", 0)),
                "fds": sum(kinds.values()), "inotify": kinds.get("inotify", 0), "inotify_watches": watches,
                "epoll": kinds.get("epoll", 0), "pidfd": kinds.get("pidfd", 0)}


def sampler():
    return _Darwin() if sys.platform == "darwin" else _Linux()


def snapshot(probe, table, pids, roles):
    """{pid: (role, figures)} of `pids` now."""
    out = {}
    for pid in pids:
        cmd = table.get(pid, (0, 0, ""))[2]
        r = role(pid, cmd, roles)
        if r == "reaper":
            continue
        s = probe.sample(pid)
        if s is not None:
            out[pid] = (r, s)
    return out


def window_figures(before, after, seconds):
    """Each role's figures over a window, from the snapshots at its ends:
    CPU (% of a core: its processes' own, where a process was there at both
    ends, plus what each reaped of its children meanwhile), context switches
    and wakeups a second, and at the window's end the processes, their RSS,
    threads, descriptors and watch figures. A process at one end only adds
    its count, never a delta it cannot have."""
    roles = {}
    for pid, (r, s1) in after.items():
        f = roles.setdefault(r, {"cpu": 0.0, "child_cpu": 0.0, "csw": 0.0, "wakeups": 0.0, "child_wakeups": 0.0,
                                 "procs": 0, "rss": 0, "threads": 0, "fds": 0, "watch": {}})
        f["procs"] += 1
        f["rss"] += s1["rss"]
        f["threads"] += s1["threads"]
        f["fds"] += s1["fds"]
        for k in ("kqueues", "vnodes", "fsevents", "inotify", "inotify_watches", "epoll", "pidfd"):
            if k in s1:
                f["watch"][k] = f["watch"].get(k, 0) + s1[k]
        if pid in before and before[pid][0] == r:
            s0 = before[pid][1]
            f["cpu"] += max(0.0, s1["cpu"] - s0["cpu"])
            f["child_cpu"] += max(0.0, s1["child_cpu"] - s0["child_cpu"])
            f["csw"] += max(0, s1["csw"] - s0["csw"])
            if s1.get("wakeups") is not None:
                f["wakeups"] += max(0, s1["wakeups"] - s0["wakeups"])
            if s1.get("child_wakeups") is not None:
                f["child_wakeups"] += max(0, s1["child_wakeups"] - s0["child_wakeups"])
    for f in roles.values():
        for k in ("cpu", "child_cpu"):
            f[k] = 100 * f[k] / seconds
        f["csw"] /= seconds
        f["wakeups"] /= seconds
        f["child_wakeups"] /= seconds
    return roles


def launches_since(path, offset):
    """[(kind, pid, ppid, command, role)] appended to the launch log since
    `offset` (P: a Python process, S: a shim's command; role: FLEET_ROLE in
    its environment, the role that started its tree, or ""), and the new
    offset."""
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read()
    except OSError:
        return [], offset
    end = data.rfind(b"\n") + 1
    rows = []
    for line in data[:end].decode(errors="replace").splitlines():
        parts = line.split(" ", 3)
        if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
            kind, _, who = parts[0].partition(":")
            rows.append((kind, int(parts[1]), int(parts[2]), parts[3] if len(parts) > 3 else "", who))
    return rows, offset + end


def launch_role(row, roles, seen=None):
    """Whose launch a row of the launch log is: by its parent where the bench
    knows it (daemon run, the uplink, a stand-in: the mods), else by its
    parent's own launch earlier in `seen` ({pid: role}: the launcher's
    readlink is the launch of the `task status` it becomes), else by its
    command."""
    kind, pid, ppid, cmd = row[:4]
    if ppid in roles:
        return {"stand-ins": "mods"}.get(roles[ppid], roles[ppid])
    if len(row) > 4 and row[4]:
        return {"daemon": "daemon run"}.get(row[4], row[4])   # its tree's role (FLEET_ROLE, one word): a launcher's
                                                                # nested helpers too
    if seen and ppid in seen:
        return seen[ppid]
    if " bridge --session " in cmd:
        return "bridges"
    if " task status " in cmd or " name-due " in cmd or " who --session " in cmd:
        return "mods"
    return "other"


def launch_roles(rows, roles):
    """launch_role of each row, a parent's launch row naming its children's
    role. The bash launcher execs Python under its own pid, so its readlink
    may be logged before the Python start that names the pid: those rows
    are resolved after."""
    seen = {}
    for r in rows:
        if r[0] == "P":
            seen[r[1]] = launch_role(r, roles)
    out = []
    for r in rows:
        if r[0] == "P":
            out.append(seen[r[1]])
        else:
            out.append(launch_role(r, roles, seen))
    return out


def summarize(fig, launches, seconds):
    """sminos's whole-machine figures over a window: the sum over SMINOS_ROLES,
    the mods' CPU being the stand-ins' reaped children's, and the launches a
    second by whose they were."""
    by = {}
    for r in launches:
        by[r] = by.get(r, 0) + 1
    rows = {}
    for r in SMINOS_ROLES:
        f = fig.get(r, {})
        # The executor ignores SIGCHLD (its children reap themselves), and under that disposition what a parent
        # is charged for them is no measure: Linux discards it, Darwin was measured charging about twice the
        # child's own. Its per-call children count only as the processes a snapshot found (a call that began
        # and ended between two is not counted): the thin calls' own cost is not measured by this figure.
        reaped = r not in ("mods", "executor")
        cpu = f.get("cpu", 0.0) + (f.get("child_cpu", 0.0) if reaped else 0.0)
        wakeups = f.get("wakeups", 0.0) + (f.get("child_wakeups", 0.0) if reaped else 0.0)
        if r == "mods":
            cpu += fig.get("stand-ins", {}).get("child_cpu", 0.0)
            wakeups += fig.get("stand-ins", {}).get("child_wakeups", 0.0)
        rows[r] = {"cpu": cpu, "csw": f.get("csw", 0.0), "wakeups": wakeups,
                   "launches": by.get(r, 0) / seconds, "procs": f.get("procs", 0), "rss": f.get("rss", 0),
                   "threads": f.get("threads", 0), "fds": f.get("fds", 0), "watch": f.get("watch", {})}
    total = {"cpu": sum(x["cpu"] for x in rows.values()), "csw": sum(x["csw"] for x in rows.values()),
             "wakeups": sum(x["wakeups"] for x in rows.values()), "launches": sum(x["launches"] for x in rows.values()),
             "procs": sum(x["procs"] for x in rows.values()), "rss": sum(x["rss"] for x in rows.values()),
             "threads": sum(x["threads"] for x in rows.values()), "fds": sum(x["fds"] for x in rows.values()),
             "watch": {}}
    for x in rows.values():
        for k, v in x["watch"].items():
            total["watch"][k] = total["watch"].get(k, 0) + v
    rows["sminos"] = total
    return rows


def spread(xs):
    """{n, p50, p95, max} of a list of numbers ({n: 0} for none)."""
    return B.spread(xs)


# ------------------------------------------------------------- the endpoint stand-in

def endpoint_main(directory, config, frames_log):
    """`_endpoint`: endpoint_standin's Endpoint, every frame it receives
    timestamped into `frames_log` (its type, a `member` frame's session and
    state, a `session` frame's kind and session, and the probe markers in
    it), every `reach?` answered `deliver`; its ctl ops endpoint_standin's,
    and `stall` {on}: while on, the live connection is not read."""
    import endpoint_standin as E
    stalled = threading.Event()
    real_read = E.Conn.read_line

    def read_line(self, timeout=None):
        if self.number:
            while stalled.is_set():
                time.sleep(0.05)
        return real_read(self, timeout)

    E.Conn.read_line = read_line
    out = open(frames_log, "a", buffering=1)
    lock = threading.Lock()

    def handler(frame):
        at = time.time()
        text = json.dumps(frame)
        row = {"at": at, "t": frame.get("t")}
        if frame.get("t") == "member":
            row.update(session=frame.get("session"), state=frame.get("state"), gone=frame.get("gone"))
        elif frame.get("t") == "events":
            row["project"] = frame.get("project")
        elif frame.get("t") == "session":
            m = frame.get("message") or {}
            row.update(kind=m.get("kind"), session=frame.get("session") or m.get("session"))
        marks = sorted(set(MARKER.findall(text)))
        if marks:
            row["markers"] = marks
        with lock:
            out.write(json.dumps(row) + "\n")
        return []

    ep = E.Endpoint(directory, **config)
    ep.handler = handler
    ep.reach_verdict = lambda frame: "deliver"
    ep.start()
    ctl_path = os.path.join(directory, "ctl.sock")
    ctl = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ctl.bind(ctl_path + ".tmp")
    ctl.listen(8)
    os.replace(ctl_path + ".tmp", ctl_path)
    while not ep.stopping:
        sock, _ = ctl.accept()
        with sock:
            conn = E.Conn(0, sock)
            try:
                req = json.loads(conn.read_line(30) or "{}")
                if req.get("op") == "stall":
                    (stalled.set if req.get("arg", {}).get("on") else stalled.clear)()
                    answer = {"ok": True}
                else:
                    answer = E.control(ep, req)
            except Exception as e:  # noqa: BLE001 — said to the bench
                answer = {"error": repr(e)}
            try:
                sock.sendall((json.dumps(answer) + "\n").encode("utf-8"))
            except OSError:
                pass


class Endpoint(B.EndpointStandin):
    """The endpoint stand-in in a process of this file's (endpoint_main)."""

    def __init__(self, env):
        self.dir = os.path.join(env.root, "ep")
        self.frames = os.path.join(env.root, "frames.jsonl")
        identity = {**self.IDENTITY, "former": [env.a.former] if env.a.former else []}
        self.proc = B.spawn([sys.executable, os.path.abspath(__file__), "_endpoint", self.dir,
                             json.dumps({"identity": identity,
                                         "capabilities": ["reach"] + (["channels"] if env.a.channel_legs else [])}),
                             self.frames],
                            stdout=subprocess.DEVNULL, stderr=open(os.path.join(env.root, "endpoint.err"), "w"))
        deadline = time.time() + 10
        while not os.path.exists(os.path.join(self.dir, "ctl.sock")):
            if time.time() > deadline or self.proc.poll() is not None:
                self.stop()
                raise RuntimeError("the endpoint stand-in did not start in 10 s")
            time.sleep(0.05)
        env.env["SMINOS_RL10"] = os.path.join(self.dir, "rl10.json")
        env.env.pop("MAWS_USER_DATA", None)


class Frames:
    """The endpoint's frames log, read as it grows."""

    def __init__(self, path):
        self.path, self.offset, self.rows = path, 0, []

    def read(self):
        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                data = f.read()
        except OSError:
            return
        end = data.rfind(b"\n") + 1
        self.offset += end
        for line in data[:end].splitlines():
            try:
                self.rows.append(json.loads(line))
            except ValueError:
                pass

    def first(self, pred, after=0.0):
        self.read()
        return next((r for r in self.rows if r["at"] >= after and pred(r)), None)


class SessionLog:
    """The stand-ins' shared log (fleet_session.py), read as it grows."""

    def __init__(self, path):
        self.f = Frames(path)

    def first(self, pred, after=0.0):
        return self.f.first(pred, after)

    def count(self, pred):
        self.f.read()
        return sum(1 for r in self.f.rows if pred(r))


# ------------------------------------------------------------- the run

class Run:
    def __init__(self, a, env, ep):
        self.a, self.env, self.ep = a, env, ep
        # The daemon as its service runs it (sminos.py); the sends as a session's Bash runs them, through the
        # launcher, whose sminos_cli.py imports sminos.py from its cached bytecode.
        self.cli = [sys.executable, os.path.join(os.path.abspath(a.scripts), "sminos.py")]
        self.launcher = [os.path.join(os.path.abspath(a.scripts), "sminos")]
        self.inflight = threading.Semaphore(a.inflight)
        self.sent = {"ok": 0, "failed": 0}
        self.frames = Frames(ep.frames)
        self.slog = SessionLog(env.slog)
        self.probe = sampler()
        self.rnd = random.Random(11)
        self.daemon = None
        self.roles = {os.getpid(): "bench", ep.proc.pid: "endpoint"}
        self.cli_cpu = 0.0
        self.cli_calls = 0
        self.stop_traffic = threading.Event()
        self.offset = 0
        self.channel = None   # --channel-legs: (channel id, name, its members)

    # The sends the bench makes: each its own wall and CPU (wait4), summed into `cli` while a window counts.
    def sminos(self, argv, session=None, timeout=120):
        env = dict(self.env.env, FLEET_ROLE="cli")
        cwd = None
        if session is not None:
            env["CLAUDE_CODE_SESSION_ID"] = session["sid"]
            cwd = session["cwd"]
        t0 = time.time()
        p = B.spawn(self.launcher + argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT)
        self.roles[p.pid] = "cli"   # the bench's own send: its CPU is counted once, by wait4, as `cli`
        timer = threading.Timer(timeout, p.kill)
        timer.start()
        try:
            out = p.stdout.read()
            _, status, ru = os.wait4(p.pid, 0)
            p.returncode = os.waitstatus_to_exitcode(status)
        finally:
            timer.cancel()
            p.stdout.close()
        self.cli_cpu += ru.ru_utime + ru.ru_stime
        self.cli_calls += 1   # its pid stays the bench's send's: the launches its launcher made are read after
        return p.returncode, out.decode(errors="replace"), t0, time.time() - t0, ru.ru_utime + ru.ru_stime

    def start_daemon(self):
        """`daemon run` as its service runs it, with the waiter's hook and trace (M1) and --daemon-loop's
        SMINOS_DAEMON_LOOP."""
        a = self.a
        self.daemon = B.spawn(self.cli + ["daemon", "run", "--interval", "5"],
                              env=dict(self.env.env, FLEET_ROLE="daemon", SMINOS_WAITER_INJECT="1",
                                       SMINOS_WAITER_TRACE=self.trace,
                                       **({"SMINOS_DAEMON_LOOP": a.daemon_loop} if a.daemon_loop else {}),
                                       **dict(x.split("=", 1) for x in a.daemon_env)),
                              stdout=self.log, stderr=subprocess.STDOUT)
        self.roles[self.daemon.pid] = "daemon run"
        return time.time()

    def loop_figures(self):
        """The projection loop's figures (M3) as daemon/waiter.json last said them, with the file's pid and its
        age (s): the file is rewritten when what it means changes, at a pass and at a stop, so its counters can
        lag. None where the scripts write none."""
        try:
            with open(os.path.join(self.env.sh, "daemon", "waiter.json")) as f:
                d = json.load(f)
        except (OSError, ValueError):
            return None
        loop = d.get("loop") or {}
        if not loop:
            return None
        keep = ("readyMs", "aheadMs", "ahead", "drainMs", "inputsMs", "firstMs", "firstDeliveryMs", "startMs",
                "resolvedAgain", "whole", "turns", "full", "facts", "nudges", "writerPasses", "batches", "pending",
                "thin")
        return {"pid": d.get("pid"), "age_s": time.time() - d["updated"] if d.get("updated") else None,
                **{k: loop.get(k) for k in keep}}

    def pids(self):
        table = ps_table()
        mine = descendants(table, [os.getpid()])
        up = self.uplink_pid()
        if up:
            self.roles[up] = "uplink"
        return table, mine

    def uplink_pid(self):
        try:
            with open(os.path.join(self.env.sh, "daemon", "uplink.lock")) as f:
                return int(f.read().split()[1])
        except (OSError, ValueError, IndexError):
            return None

    def measure(self, seconds, during=None):
        """One window: the fleet's figures at both ends, `during` (a function
        given the window's end time) run through it, and the launches in it."""
        table, mine = self.pids()
        before = snapshot(self.probe, table, mine, self.roles)
        _, offset = launches_since(self.env.launches, self.offset)
        cli0, calls0, load0 = self.cli_cpu, self.cli_calls, os.getloadavg()[0]
        loop0 = self.loop_figures()
        up0 = uplink_figures(self)
        t0 = time.time()
        extra = during(t0 + seconds) if during else None
        time.sleep(max(0.0, t0 + seconds - time.time()))
        t1 = time.time()
        table, mine = self.pids()
        after = snapshot(self.probe, table, mine, self.roles)
        rows, self.offset = launches_since(self.env.launches, offset)
        fig = window_figures(before, after, t1 - t0)
        launched = [x for x in launch_roles([r for r in rows if r[2] != os.getpid()], self.roles) if x != "cli"]
        s = summarize(fig, launched, t1 - t0)
        s["cli"] = {"cpu": 100 * (self.cli_cpu - cli0) / (t1 - t0), "calls": self.cli_calls - calls0}
        s["stand-ins"] = fig.get("stand-ins", {})
        s["endpoint"] = fig.get("endpoint", {})
        s["churn"] = fig.get("churn", {})
        ticks = B.tick_rows(self.env, self.daemon.pid, t0, t1) if self.daemon else []
        # A window is a sample of the whole fleet only: daemon run alive, one uplink, every bridge child, at both ends.
        why = [w for w, bad in (
            ("daemon run gone", self.daemon is None or self.daemon.poll() is not None),
            ("no uplink", not any(r == "uplink" for r, _ in after.values())
             or not any(r == "uplink" for r, _ in before.values())),
            ("bridges %d of %d" % (sum(1 for r, _ in after.values() if r == "bridges"), self.a.live),
             sum(1 for r, _ in after.values() if r == "bridges") < self.a.live)) if bad]
        up1 = uplink_figures(self)
        upd = {k: up1.get(k, 0) - up0.get(k, 0) for k in set(up0) | set(up1)
               if isinstance(up1.get(k, 0), (int, float)) and isinstance(up0.get(k, 0), (int, float))
               and not k.endswith("MaxMs")}   # a running maximum is no counter: its value at the end, beside
        upd.update({k + " (since start)": v for k, v in up1.items() if k.endswith("MaxMs")})
        loop1 = self.loop_figures()
        # What the loop did in the window (its counters' moves; waiter.json is rewritten at a pass, so they lag).
        loopd = {k: loop1[k] - loop0[k] for k in ("turns", "full", "facts", "nudges", "writerPasses", "batches")
                 if loop0 and loop1 and isinstance(loop0.get(k), int) and isinstance(loop1.get(k), int)}
        return {"valid": not why, "invalid_why": why, "end": t1, "loop_start": loop0, "loop": loop1,
                "loop_moved": loopd, "uplink_figures": upd, "window": t1 - t0, "load1": [load0, os.getloadavg()[0]], "figures": s, "extra": extra,
                "ticks": {"wall": spread([r["wall"] for r in ticks]), "cpu": spread([r["cpu"] for r in ticks])}}

    # ----------------------------------------------------------- the sessions

    def hub_pairs(self):
        """Pairs (sender, recipient) of live sessions in one hub checkout,
        each checkout's first two."""
        by = {}
        for s in self.env.live_sessions:
            if s["project"] in self.env.rooted_ids:
                by.setdefault(s["cwd"], []).append(s)
        return [(v[0], v[1]) for v in by.values() if len(v) >= 2]

    def alias(self, s):
        return "@%s#%s" % (s.get("alias") or s["rec"]["name"], s["sid"][:8])

    # ----------------------------------------------------------- the legs

    def qualified(self, s):
        """`@<project>/<alias>`: a qualified address, which a served say resolves through the daemon's name
        index (its seats' directories checked, E7), where `alias` (`@alias#short`) takes neither ask."""
        try:
            with open(os.path.join(self.env.sh, "projects", s["project"], "project.json")) as f:
                name = json.load(f).get("name") or s["project"]
        except (OSError, ValueError):
            name = s["project"]
        return "@%s/%s" % (name, s.get("alias") or s["rec"]["name"])

    def say_probe(self, sender, recipient, timeout, qualified=False):
        """`say` and `local`, and `own-event` for a hub project: (legs, ok).
        `qualified`: addressed `@project/alias`, its legs `say-q` and
        `local-q` (the events spec's M8)."""
        m = marker()
        to = self.qualified(recipient) if qualified else self.alias(recipient)
        rc, out, t0, _, _ = self.sminos(["say", "%s %s probe" % (to, m)], session=sender)
        legs = {}
        inbox = self.wait(lambda: self.slog.first(lambda r: r.get("ev") == "inbox" and r.get("marker") == m
                                                  and r.get("sid") == recipient["sid"], t0), t0 + timeout)
        written = self.event_ts(recipient["project"], sender["sid"], m)
        legs["say"] = inbox["at"] - t0 if inbox else None
        legs["local"] = inbox["at"] - written if inbox and written else None   # no write found: a miss
        if qualified:
            legs = {"say-q": legs["say"], "local-q": legs["local"]}
            if not inbox:
                legs["_said"] = out.strip()[-300:]
            return legs
        if recipient["project"] in self.env.hub_ids:
            up = self.wait(lambda: self.frames.first(lambda r: r.get("t") == "events" and m in r.get("markers", ())
                                                     and r.get("project") == recipient["project"], t0), t0 + timeout)
            legs["own-event"] = up["at"] - written if up and written else None
        if not inbox:
            legs["_said"] = out.strip()[-300:]
        return legs

    def channel_probe(self, k, timeout):
        """`channel` (--channel-legs): one member's untagged `say --in` the channel, from its write in the
        channel's log to its upload at the endpoint, whose sender's frame the uplink makes sure of first
        (senders_before, member_project_now: every project's files read); `channel-say` from the invocation."""
        cid, name, sids = self.channel
        sid = sids[k % len(sids)]
        sender = next(s for s in self.env.live_sessions if s["sid"] == sid)
        m = marker()
        rc, out, t0, _, _ = self.sminos(["say", "--in", name, "%s channel probe" % m], session=sender)
        up = self.wait(lambda: self.frames.first(lambda r: r.get("t") == "events" and m in r.get("markers", ())
                                                 and r.get("project") == cid, t0), t0 + timeout)
        written = self.event_ts(cid, sid, m)
        legs = {"channel": up["at"] - written if up and written else None,
                "channel-say": up["at"] - t0 if up else None}
        if not up:
            legs["_said"] = out.strip()[-300:]
        return legs

    def event_ts(self, project, sid, m):
        """The `ts` (s) of the event carrying `m` in `sid`'s writer file of `project`."""
        path = os.path.join(self.env.sh, "projects", project, "log", "%s.%s.jsonl" % (B.MACHINE, sid))
        try:
            with open(path) as f:
                for line in f:
                    if m in line:
                        return ts_seconds(json.loads(line)["ts"])
        except (OSError, ValueError, KeyError):
            pass
        return None

    def presence_probe(self, s, timeout):
        """`presence`: s's engine record rewritten busy or idle, to a member frame with a new state."""
        self.frames.read()
        last = next((r.get("state") for r in reversed(self.frames.rows)
                     if r.get("t") == "member" and r.get("session") == s["sid"]), None)
        rec = dict(s["rec"])
        rec["status"] = "idle" if rec.get("status") == "busy" else "busy"
        rec["updatedAt"] = rec["statusUpdatedAt"] = int(time.time() * 1000)
        t0 = time.time()
        B.write(s["engine"] + ".tmp", rec)
        os.replace(s["engine"] + ".tmp", s["engine"])
        s["rec"] = rec
        got = self.wait(lambda: self.frames.first(lambda r: r.get("t") == "member" and r.get("session") == s["sid"]
                                                  and not r.get("gone") and r.get("state") != last, t0),
                        t0 + timeout)
        return {"presence": got["at"] - t0 if got else None}

    def transcript_probe(self, s, timeout):
        """`transcript`: a row appended to s's transcript (subscribed), to a session frame carrying it."""
        m = marker()
        path = os.path.join(self.env.projects, re.sub(r"[^A-Za-z0-9]", "-", s["cwd"]), s["sid"] + ".jsonl")
        row = {"type": "user", "cwd": s["cwd"], "sessionId": s["sid"], "uuid": str(uuid.uuid4()),
               "message": {"role": "user", "content": "probe %s" % m}}
        t0 = time.time()
        with open(path, "a") as f:
            f.write(json.dumps(row) + "\n")
        # The mod's notice of the row, as the engine's append gives it (a desk subscription draws a row no notice
        # named only after UNNAMED_WAIT, 2 s: the bench's first runs at M8 timed that wait, not the path).
        self.ctl(s, {"op": "seen", "uuid": row["uuid"]})
        got = self.wait(lambda: self.frames.first(lambda r: r.get("t") == "session" and r.get("session") == s["sid"]
                                                  and m in r.get("markers", ()), t0), t0 + timeout)
        return {"transcript": got["at"] - t0 if got else None}

    def prompt_probe(self, s, timeout):
        """`prompt`: a permission prompt posted to s's bridge child, to its frame at the endpoint."""
        m = marker()
        rid = "toolu_" + m.split("-")[1]
        t0 = time.time()
        if not self.ctl(s, {"op": "raise", "request": rid, "marker": m}):
            return {"prompt": None}
        got = self.wait(lambda: self.frames.first(lambda r: r.get("t") == "session" and r.get("kind") == "raised"
                                                  and m in r.get("markers", ()), t0), t0 + timeout)
        self.ctl(s, {"op": "settle", "request": rid})
        return {"prompt": got["at"] - t0 if got else None}

    def inbound_probe(self, s, timeout):
        """`inbound`: a say of the other machine's to s, sent by the endpoint, to s's inbox."""
        m = marker()
        sid = str(uuid.uuid4())
        writer = "%s/%s" % (B.OTHER, sid)
        signer = {"kind": "machine", "ref": "ref-" + B.OTHER, "name": B.OTHER, "keyId": "k-" + B.OTHER}
        ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        joined = {"ts": ts, "writer": writer, "seq": 1, "kind": "joined", "session": sid, "alias": "far",
                  "name_source": "derived", "machine": B.OTHER, "cwd": "/Users/mini/far", "session_kind": "interactive"}
        say = {"ts": ts, "writer": writer, "seq": 2, "kind": "say", "session": sid,
               "to": [{"session": s["sid"], "alias": s.get("alias") or s["rec"]["name"]}], "text": "inbound %s" % m}
        t0 = time.time()
        try:
            self.ep.ctl("send", {"frames": [{"t": "events", "project": s["project"],
                                             "events": [{"event": joined, "signer": signer},
                                                        {"event": say, "signer": signer}]}]})
        except RuntimeError:
            return {"inbound": None}
        got = self.wait(lambda: self.slog.first(lambda r: r.get("ev") == "inbox" and r.get("marker") == m
                                                and r.get("sid") == s["sid"], t0), t0 + timeout)
        return {"inbound": got["at"] - t0 if got else None}

    def ctl(self, s, req):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(10)
        try:
            sock.connect(self.env.ctls[s["sid"]])
            sock.sendall(json.dumps(req).encode())
            return json.loads(sock.recv(65536).decode() or "{}").get("ok")
        except (OSError, ValueError):
            return False
        finally:
            sock.close()

    def wait(self, fn, deadline, every=0.01):
        while True:
            got = fn()
            if got or time.time() > deadline:
                return got
            time.sleep(every)

    def probes(self, end, pairs, subs, only=None):
        """The legs, one round after another, until `end`: each leg's
        latencies (None for a miss)."""
        out = {}
        t = self.a.probe_timeout
        k = 0
        while time.time() < end and pairs:
            sender, recipient = pairs[k % len(pairs)]
            k += 1
            got = {}
            legs = [lambda: self.say_probe(sender, recipient, t), lambda: self.say_probe(sender, recipient, t, True),
                    lambda: self.presence_probe(recipient, t),
                    lambda: self.prompt_probe(recipient, t), lambda: self.inbound_probe(recipient, t)]
            if subs:
                legs.insert(2, lambda: self.transcript_probe(subs[k % len(subs)], t))
            if self.channel:
                legs.insert(1, lambda: self.channel_probe(k, t))
            for leg in legs:
                if time.time() < end:   # no leg begun past the window's end
                    got.update(leg())
            for leg, v in got.items():
                if not leg.startswith("_") and (only is None or leg in only):
                    out.setdefault(leg, []).append(v)
                elif leg == "_said" and v:
                    out.setdefault("_said", []).append(v)
        return out

    def traffic(self, pairs, every):
        """A peer say due every `every` seconds over `pairs`, each on its own
        thread whatever the last one's length (a say takes seconds today), at
        most --inflight at once: a due send that finds them all busy is
        skipped and counted. Runs until stop_traffic; `self.sent` counts the
        sends that exited 0, those that did not, and those skipped."""
        self.sent = {"admitted": 0, "ok": 0, "failed": 0, "skipped": 0, "cpu": 0.0, "done_at": []}

        def one(sender, recipient):
            try:
                rc, _, _, _, cpu = self.sminos(["say", "%s %s traffic" % (self.alias(recipient), marker())],
                                               session=sender)
                self.sent["ok" if rc == 0 else "failed"] += 1
                self.sent["cpu"] += cpu
                self.sent["done_at"].append(time.time())
            finally:
                self.inflight.release()

        def go():
            k, threads = 0, []
            while not self.stop_traffic.wait(every):
                if not self.inflight.acquire(blocking=False):
                    self.sent["skipped"] += 1
                    continue
                sender, recipient = pairs[k % len(pairs)]
                k += 1
                self.sent["admitted"] += 1
                th = threading.Thread(target=one, args=(sender, recipient), daemon=True)
                th.start()
                threads.append(th)
            for th in threads:
                th.join(120)
        self.stop_traffic.clear()
        th = threading.Thread(target=go, daemon=True)
        th.start()
        return th


def ts_seconds(ts):
    """An event's `ts` (2026-12-14T01:02:03.456Z) in seconds since the epoch."""
    import calendar
    base, _, frac = ts.rstrip("Z").partition(".")
    return calendar.timegm(time.strptime(base, "%Y-%m-%dT%H:%M:%S")) + float("0." + (frac or "0"))


def latency_summary(legs):
    out = {}
    for leg, xs in legs.items():
        if leg.startswith("_"):
            continue
        got = [x for x in xs if x is not None]
        out[leg] = {**spread([x * 1000 for x in got]), "missed": len(xs) - len(got)}
    return out


# ------------------------------------------------------------- the scenarios

def profiled(run, measure):
    """--profile: `daemon run` and the uplink each profile themselves through
    most of `measure`'s window (`sminos daemon profile`, sminos_profile), what
    has the most time of its own kept as the verb prints it. The profiler's
    own cost is in the window's figures: a profiled window is for where the
    time goes, not for how much there is (nor how long a leg takes). Profiled
    once the loop's start has ended (startMs) and both have settled: a
    profile that catches the start's backlog of full turns says where the
    start's time goes, not the window's."""
    until = time.time() + 300
    while time.time() < until and (run.loop_figures() or {}).get("startMs") is None:
        time.sleep(2)
    out = {"settle": settle(run)}

    def prof(of):
        r = subprocess.run(run.cli + ["daemon", "profile", "--of", of, "--seconds", "%d" % max(10, run.a.window - 15)],
                           env=run.env.env, capture_output=True, text=True, timeout=run.a.window + 120)
        out[of] = (r.stdout + r.stderr)[-12000:]

    threads = [threading.Thread(target=prof, args=(of,)) for of in ("run", "uplink")]
    for t in threads:
        t.start()
    m = measure()
    for t in threads:
        t.join()
    m["profile"] = out
    for of, text in out.items():
        if of != "settle":
            print("profile of %s:\n%s" % (of, text), flush=True)
    if run.a.measures_out:
        # The pstats dumps (function names and counts: no file's contents) beside the figures, for their callers.
        for path in glob.glob(os.path.join(glob.escape(run.env.sh), "daemon", "profile-*.prof")):
            shutil.copy(path, os.path.dirname(os.path.abspath(run.a.measures_out)))
    return m


def sc_quiet(run):
    if run.a.profile:
        return profiled(run, lambda: run.measure(run.a.window))
    return run.measure(run.a.window)


def sc_active(run):
    pairs = run.hub_pairs()[:run.a.active_projects]
    if not pairs:
        raise SystemExit("active: no two live sessions share a hub checkout")
    subs = [r for _, r in pairs][:4]
    run.subscribe(subs)
    th = run.traffic(pairs, run.a.rate)
    try:
        if run.a.profile:
            m = profiled(run, lambda: run.measure(run.a.window, lambda end: run.probes(end, pairs, subs)))
        else:
            m = run.measure(run.a.window, lambda end: run.probes(end, pairs, subs))
    finally:
        run.stop_traffic.set()
        th.join()
    m["latency"] = latency_summary(m.pop("extra") or {})
    sent = dict(run.sent)
    done = sent.pop("done_at")
    # Throughput is sends completed inside the window; CPU per send is the whole drained cohort's (every admitted
    # send waited for), so a send still running at the window's end is counted once, whole.
    sent.update(every=run.a.rate, inflight=run.a.inflight, completed_in_window=sum(1 for t in done if t <= m["end"]),
                completed_per_s=sum(1 for t in done if t <= m["end"]) / m["window"])
    m["traffic"] = sent
    m["cpu_per_send_s"] = sent["cpu"] / max(1, sent["ok"] + sent["failed"])
    return m


def biggest_writer(env, pid):
    """The other machine's longest writer file in `pid`'s log: (writer, its last seq, its session, events, path)."""
    d = os.path.join(env.sh, "projects", pid, "log")
    files = [f for f in os.listdir(d) if f.startswith(B.OTHER + ".")]
    path = max((os.path.join(d, f) for f in files), key=os.path.getsize)
    with open(path) as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return rows[-1]["writer"], rows[-1]["seq"], rows[-1]["session"], len(rows), path


def last_seq(path):
    """The last seq written to a writer file (0 for none)."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 65536))
            lines = [x for x in f.read().splitlines() if x.strip()]
        return json.loads(lines[-1])["seq"] if lines else 0
    except (OSError, ValueError, KeyError, IndexError):
        return 0


def sc_longlog(run):
    """The longest log's writer appended to, through the endpoint, one event
    every --rate s, as another machine's title loop appends; then a short
    log's writer the same way, the control: sminos's CPU per append the
    machine applied (the writer file's seq advanced in the window, not the
    frames sent), each log's backlog drained, at most --probe-timeout,
    before the next begins. A window that applied none is no sample."""
    out = {}
    long_pid = run.env.followed_ids[0]
    short_pid = next(p for p in run.env.followed_ids[1:] if p not in run.env.long_ids)
    signer = {"kind": "machine", "ref": "ref-" + B.OTHER, "name": B.OTHER, "keyId": "k-" + B.OTHER}
    for name, pid in (("long", long_pid), ("short", short_pid)):
        writer, last, sid, events, path = biggest_writer(run.env, pid)

        def append(end, pid=pid, sid=sid, writer=writer, last=last):
            seq, n = last, 0
            while time.time() < end:
                seq += 1
                ts = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
                e = {"ts": ts, "writer": writer, "seq": seq, "kind": "titled", "session": sid, "title": "loop %d" % seq}
                try:
                    run.ep.ctl("send", {"frames": [{"t": "events", "project": pid,
                                                    "events": [{"event": e, "signer": signer}]}]})
                    n += 1
                except RuntimeError:
                    pass
                time.sleep(run.a.rate)
            return n
        m = run.measure(run.a.window, append)
        n = m.pop("extra") or 0
        applied = last_seq(path) - last
        m.update(appended=n, applied=applied, writer_events=events,
                 cpu_per_append_ms=(10 * m["figures"]["sminos"]["cpu"] * m["window"] / applied) if applied else None)
        if not applied:
            m["valid"] = False
        run.wait(lambda: last_seq(path) >= last + n, time.time() + run.a.probe_timeout, 0.2)
        m["backlog_after_drain"] = last + n - last_seq(path)
        out[name] = m
    return out


def sc_churn(run):
    rate, life = run.a.churn_rate, run.a.churn_life

    def churn(end):
        live, n = [], 0
        cwd = os.path.join(run.env.root, "unrelated")
        os.makedirs(cwd, exist_ok=True)
        while time.time() < end:
            p = B.spawn(["sleep", "86398"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
            path = os.path.join(run.env.home, ".claude", "sessions", "%d.json" % p.pid)
            B.write(path, {"pid": p.pid, "sessionId": str(uuid.uuid4()), "cwd": cwd, "kind": "interactive",
                           "entrypoint": "sdk-cli", "status": "busy", "name": "", "startedAt": int(time.time() * 1000),
                           "procStart": time.strftime("%a %b %e %H:%M:%S %Y", time.gmtime()),
                           "updatedAt": int(time.time() * 1000)})
            live.append((time.time() + life, p, path))
            n += 1
            now = time.time()
            for item in [x for x in live if x[0] <= now]:
                live.remove(item)
                os.unlink(item[2])
                item[1].kill()
                item[1].wait()
            time.sleep(1.0 / rate)
        for _, p, path in live:
            os.unlink(path)
            p.kill()
            p.wait()
        return n
    m = run.measure(run.a.window, churn)
    m["churned"] = m.pop("extra")
    return m


def sc_blocked(run):
    pairs = run.hub_pairs()
    victim = pairs[-1][1]
    run.ctl(victim, {"op": "block"})
    th = threading.Thread(target=run.sminos, args=(["say", "%s %s to the blocked" % (run.alias(victim), marker())],),
                          kwargs={"session": pairs[-1][0]}, daemon=True)
    try:
        def during(end):
            th.start()
            return run.probes(end, pairs[:-1][:run.a.active_projects], [])
        m = run.measure(run.a.window, during)
    finally:
        run.ctl(victim, {"op": "unblock"})
        th.join(60)
    m["latency"] = latency_summary(m.pop("extra") or {})
    return m


UPLOAD_AHEAD = 4 << 20     # sminos_uplink.UPLOAD_AHEAD: an upload pass queues no more while the lane holds this much
SATURATE_EVENT = 60000     # bytes of text an event the saturation scenario appends


def raw_append(run, pid, sid, text):
    """One event appended to this machine's writer of `sid` in `pid`'s log
    directly, as an older copy appends one (no nudge, no poke); its marker."""
    writer = "%s/%s" % (B.MACHINE, sid)
    run.env.seqs[(pid, writer)] = seq = run.env.seqs.get((pid, writer), 0) + 1
    m = marker()
    e = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()), "writer": writer, "seq": seq,
         "kind": "say", "session": sid, "to": [], "text": "%s %s" % (m, text)}
    with open(os.path.join(run.env.sh, "projects", pid, "log", writer.replace("/", ".") + ".jsonl"), "a") as f:
        f.write(json.dumps(e) + "\n")
    return m


def writer_file(run, pid, sid):
    """The file raw_append appends `sid`'s event in `pid`'s log to."""
    return os.path.join(run.env.sh, "projects", pid, "log", ("%s/%s" % (B.MACHINE, sid)).replace("/", ".") + ".jsonl")


def inject(run, what, seconds=None):
    """The waiter's test hook (M1: sminos_projection's `inject` poke, honoured by a `daemon run` started with
    SMINOS_WAITER_INJECT=1), as a datagram to every listener under daemon/poke/: the bench needs no module of
    the scripts it measures, which may predate the hook. Whether any listener took it."""
    d = os.path.join(run.env.sh, "daemon", "poke")
    body = {"v": 1, "kind": "inject", "what": what}
    if seconds is not None:
        body["seconds"] = seconds
    sent = False
    try:
        names = [n for n in os.listdir(d) if n.endswith(".sock")]
    except OSError:
        return False
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        for n in names:
            try:
                s.sendto(json.dumps(body).encode(), os.path.join(d, n))
                sent = True
            except OSError:
                pass
    finally:
        s.close()
    return sent


def cold_writers(run):
    cold = [(pid, sid) for pid in run.env.rooted_ids for sid in run.env.own_sids.get(pid, [])]
    run.rnd.shuffle(cold)
    return cold


def sc_saturation(run):
    """The endpoint stops reading for --stall s while more than an upload
    window (UPLOAD_AHEAD) of events is written to cold writers, then reads
    again: how many were up before it read again (a frame in flight when it
    stopped), and how long after until every one is up. A backlog test, not
    proof the window filled: see the module docstring. Then it drops the connection: how
    long until the uplink's next hello, and an event written after the drop,
    from its write to its upload."""
    pairs = run.hub_pairs()[:run.a.active_projects]

    def window():
        try:
            with open(os.path.join(run.env.sh, "daemon", "uplink-status.json")) as f:
                return json.load(f).get("window")
        except (OSError, ValueError):
            return None

    def during(end):
        cold = cold_writers(run)
        n = UPLOAD_AHEAD // SATURATE_EVENT + 8
        w0 = window()
        run.ep.ctl("stall", {"on": True})
        t_stall = time.time()
        said = [raw_append(run, *cold[k % len(cold)], "x" * SATURATE_EVENT) for k in range(n)]
        time.sleep(max(0.0, t_stall + run.a.stall - time.time()))
        up_before = sum(1 for m in said if run.frames.first(lambda r, m=m: m in r.get("markers", ()), 0))
        t_release = time.time()
        run.ep.ctl("stall", {"on": False})
        drained = run.wait(lambda: all(run.frames.first(lambda r, m=m: m in r.get("markers", ()), 0) for m in said),
                           t_release + run.a.probe_timeout, 0.1)
        t_drained = time.time()
        time.sleep(1.5)   # the status file is written at most every second
        w1 = window()
        t_drop = time.time()
        run.ep.ctl("drop")
        m = marker()
        sender, recipient = pairs[0]
        run.sminos(["say", "%s %s after the drop" % (run.alias(recipient), m)], session=sender)
        written = run.event_ts(recipient["project"], sender["sid"], m)
        up = run.wait(lambda: run.frames.first(lambda r: m in r.get("markers", ()), t_drop),
                      t_drop + run.a.probe_timeout, 0.05)
        hello = run.frames.first(lambda r: r.get("t") == "hello", t_drop)
        return {"stalled_s": t_release - t_stall, "stalled_events": n, "stalled_bytes": n * SATURATE_EVENT,
                "upload_window_bytes": UPLOAD_AHEAD, "up_before_release": up_before,
                "window": None if w1 is None else {
                    "deferrals": w1.get("deferrals", 0) - ((w0 or {}).get("deferrals") or 0),
                    "filled_after_stall_s": (w1["lastDeferred"] - t_stall) if w1.get("lastDeferred")
                    and w1["lastDeferred"] >= t_stall else None,
                    "drained_after_release_s": (w1["lastDrained"] - t_release) if w1.get("lastDrained")
                    and w1["lastDrained"] >= t_release else None,
                    "waiting_at_end": w1.get("waiting")},
                "drained_after_release_s": (t_drained - t_release) if drained else None,
                "reconnect_hello_s": (hello["at"] - t_drop) if hello else None,
                "after_drop_own_event_s": (up["at"] - written) if up and written else None}
    m = run.measure(run.a.window, during)
    m["saturation"] = m.pop("extra")
    return m


def sc_overflow(run):
    """Unannounced appends to cold writers: one, then a burst across writers,
    each timed to the endpoint and, where the daemon has a waiter (M1), to
    the waiter's fact for its file (`waiter_*`), waited for on its own up to
    one coverage pass and a margin (on macOS a cold writer's append is the
    pass's to find). Then, through the waiter's hook, an injected overflow
    and every poke dropped, and the same writes again over other writers
    (`injected`)."""
    trace = Frames(run.trace)
    try:
        with open(os.path.join(run.env.sh, "daemon", "waiter.json")) as f:
            sweep = float(json.load(f).get("sweepEvery") or 60)
        waiter = True
    except (OSError, ValueError):
        sweep, waiter = 0.0, False

    def timed(writers, label):
        out = {}
        t0 = time.time()
        m = raw_append(run, *writers[0], label)
        got = run.wait(lambda: run.frames.first(lambda r: m in r.get("markers", ()), t0), t0 + run.a.probe_timeout)
        out["one"] = (got["at"] - t0) if got else None
        t1 = time.time()
        burst = writers[1:1 + run.a.burst]
        marks = [raw_append(run, *c, label) for c in burst]
        lat = []
        for m in marks:
            got = run.wait(lambda m=m: run.frames.first(lambda r: m in r.get("markers", ()), t1),
                           t1 + run.a.probe_timeout, 0.05)
            lat.append((got["at"] - t1) if got else None)
        out["burst"] = {**spread([x * 1000 for x in lat if x is not None]),
                        "missed": sum(1 for x in lat if x is None), "writers": len(marks)}
        if waiter:
            def seen(c, since):
                path = writer_file(run, *c)
                r = run.wait(lambda: trace.first(lambda r: r["path"] == path, since), since + sweep + 10, 0.1)
                return (r["at"] - since) if r else None
            out["waiter_one"] = seen(writers[0], t0)
            wl = [seen(c, t1) for c in burst]
            out["waiter_burst"] = {**spread([x * 1000 for x in wl if x is not None]),
                                   "missed": sum(1 for x in wl if x is None), "writers": len(wl)}
        return out

    def during(end):
        cold = cold_writers(run)
        out = timed(cold, "unannounced")
        rest = cold[1 + run.a.burst:]
        if waiter and len(rest) > 1 and inject(run, "overflow"):
            inject(run, "drop-pokes", run.a.window + sweep + 30)
            out["injected"] = timed(rest, "injected")
        return out
    m = run.measure(run.a.window, during)
    m["unannounced"] = m.pop("extra")
    return m


def writer_main(scripts):
    """`_writer`: deliver's appender. Each line of stdin ({project, sender,
    from, to, alias, text}) one addressed `say` appended through the
    measured scripts' own `_append` under the sender's writer (the write
    and its poke, as `sminos say` writes it, nothing delivered); each
    answered on stdout with the event's `ts` (s), writer and seq."""
    sys.path.insert(0, scripts)
    import sminos
    for line in sys.stdin:
        req = json.loads(line)
        try:
            e = sminos._append(sminos.known_project(req["project"]), sminos.writer_id(req["sender"]), [
                {"kind": "say", "session": req["sender"], "from": req["from"],
                 "to": [{"session": req["to"], "alias": req["alias"]}], "text": req["text"]}])
            if req.get("nudge"):
                sminos.nudge_daemon()   # as `sminos say` nudges after a say to a member of another machine
            out = {"ts": ts_seconds(e[0]["ts"]), "writer": e[0]["writer"], "seq": e[0]["seq"]}
        except Exception as ex:  # noqa: BLE001 — said to the bench, a write that missed
            out = {"error": repr(ex)}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


class Writer:
    """The `_writer` process, its CPU and launches the role `writer` (not sminos's)."""

    def __init__(self, run):
        self.p = B.spawn([sys.executable, os.path.abspath(__file__), "_writer", os.path.abspath(run.a.scripts)],
                         env=dict(run.env.env, FLEET_ROLE="writer"), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=open(os.path.join(run.env.root, "writer.err"), "a"), text=True)
        run.roles[self.p.pid] = "writer"

    def say(self, project, sender, recipient, text, alias_from, alias_to, nudge=False):
        try:
            self.p.stdin.write(json.dumps({"project": project, "sender": sender, "from": alias_from, "to": recipient,
                                           "alias": alias_to, "text": text, "nudge": nudge}) + "\n")
            self.p.stdin.flush()
            line = self.p.stdout.readline()
        except OSError as e:   # the helper gone (writer.err says why): a write that missed, not the run's end
            return {"error": repr(e)}
        return json.loads(line) if line else {"error": "the writer is gone"}

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()
            self.p.wait()


def log_events(env, pid):
    """The events in `pid`'s log (its lines, every writer file)."""
    d = os.path.join(env.sh, "projects", pid, "log")
    n = 0
    for name in os.listdir(d):
        if name.endswith(".jsonl"):
            with open(os.path.join(d, name), "rb") as f:
                n += sum(1 for line in f if line.strip())
    return n


def arrivals(rows, sid, marks):
    """{marker: its first inbox arrival at `sid`'s stand-in (s)}, of `marks`, from the stand-ins' log rows."""
    want, out = set(marks), {}
    for r in rows:
        m = r.get("marker")
        if r.get("ev") == "inbox" and r.get("sid") == sid and m in want and m not in out:
            out[m] = r["at"]
    return out


def cpu_per_change(active, quiets, role, delivered):
    """A role's CPU over the active window (CPU-s, the summarized figure: its own and its reaped children's), the
    quiet windows' mean rate over the same length, and their difference per delivered change in ms (None for
    none)."""
    def rate(m):
        return m["figures"].get(role, {}).get("cpu", 0.0) / 100
    a = rate(active) * active["window"]
    q = sum(rate(m) for m in quiets) / len(quiets) * active["window"]
    return {"active_s": a, "quiet_s": q, "quiet_each_s": [rate(m) * active["window"] for m in quiets],
            "ms_per_change": 1000 * (a - q) / delivered if delivered else None}


SETTLED_BELOW = 50.0   # % of a core: `daemon run` and its uplink each quiet under this once started (M0's quiet
                       # tick loop: 24-32 % daemon, 15-23 % uplink at 30-300 sessions); their start runs 65-150 %


def settle(run, step=20.0, most=240.0):
    """Waits for `daemon run` and its uplink to settle after their start
    (their first passes over every project outlast --warmup at fleet scale,
    and the projection's start holds a plateau, so "no longer falling" is
    no test; nor is a steady slice, the coverage pass landing in one slice
    of three): their CPU in successive `step` s slices until each one's is
    under SETTLED_BELOW in two slices running, at most `most` s. The
    slices ({role: % of a core})."""
    def cpu():
        out = {}
        for r, pid in (("daemon run", run.daemon.pid), ("uplink", run.uplink_pid())):
            g = run.probe.sample(pid) if pid else None
            out[r] = (g["cpu"] + g["child_cpu"]) if g else None
        return out
    slices, t0 = [], time.time()
    c, t = cpu(), time.time()
    while time.time() - t0 < most:
        time.sleep(step)
        c1, t1 = cpu(), time.time()
        slices.append({r: (100 * (c1[r] - c[r]) / (t1 - t)) if c1[r] is not None and c[r] is not None else None
                       for r in c1})
        c, t = c1, t1
        if len(slices) >= 2 and all(x[r] is not None and x[r] < SETTLED_BELOW
                                    for x in slices[-2:] for r in x):
            break
    return slices


def deliver_placements(run):
    """[(name, sender, recipient)]: `short` the first hub pair; `long` the recipient a live session of the
    long-log project (Fleet.hot_log), its sender another live session there, else the first pair's sender."""
    pairs = run.hub_pairs()
    if not pairs or run.env.hot_project is None:
        raise SystemExit("deliver: needs a hub pair and a live session in a second hub checkout (--live 3 or more)")
    hot = [s for s in run.env.live_sessions if s["project"] == run.env.hot_project]
    return [("short",) + pairs[0], ("long",) + ((hot[0], hot[1]) if len(hot) >= 2 else (pairs[0][0], hot[0]))]


def sc_deliver(run):
    """`daemon run`'s CPU and latency per delivered change, no CLI in it.
    Once the daemon has settled (`settle`), quiet windows bracket each
    placement's window of writes (quiet, short, quiet, long, quiet: the
    middle one shared), an addressed `say` appended every --rate s by the
    `_writer` helper; each write timed from its event's `ts` to the
    recipient's inbox (a miss: none by --probe-timeout after it), the
    backlog waited out before the next quiet window; and `daemon run`'s CPU
    in the window less the mean of the quiet windows on either side, over
    the changes delivered in the window."""
    out = {"settle": settle(run)}
    out["loop_start"] = run.loop_figures()
    w = Writer(run)

    def quiet():
        q = run.measure(run.a.window)
        q.pop("extra", None)
        return q
    try:
        placements = deliver_placements(run)
        quiets = [quiet()]
        for name, sender, recipient in placements:
            waited = calm(run.a.max_load, run.a.load_wait) if name != placements[0][0] else 0.0
            pid = recipient["project"]
            events = log_events(run.env, pid)

            def during(end, sender=sender, recipient=recipient, pid=pid):
                writes, t = [], time.time()
                while t < end:
                    m = marker()
                    r = w.say(pid, sender["sid"], recipient["sid"], "%s %s deliver" % (run.alias(recipient), m),
                              sender.get("alias") or sender["rec"]["name"],
                              recipient.get("alias") or recipient["rec"]["name"])
                    writes.append((m, r))
                    t += run.a.rate
                    time.sleep(max(0.0, t - time.time()))
                return writes
            m = run.measure(run.a.window, during)
            writes = m.pop("extra") or []
            ok = [(mk, r["ts"]) for mk, r in writes if "ts" in r]
            last = max((ts for _, ts in ok), default=time.time())

            def seen(ok=ok, recipient=recipient):
                run.slog.f.read()
                return arrivals(run.slog.f.rows, recipient["sid"], [mk for mk, _ in ok])
            run.wait(lambda: len(seen()) >= len(ok), last + run.a.probe_timeout, 0.1)
            got = seen()
            quiets.append(quiet())
            around = quiets[-2:]
            lat = [got[mk] - ts if mk in got else None for mk, ts in ok]
            delivered = sum(1 for mk, _ in ok if mk in got and got[mk] <= m["end"])
            m["latency"] = latency_summary({"local": lat})
            m["quiet"] = around
            m.update(waited_for_load_s=waited, written=len(ok),
                     write_errors=[r["error"] for _, r in writes if "error" in r][:5],
                     delivered=len(got), delivered_in_window=delivered, log_events=events, project=pid,
                     recipient=recipient["sid"], sender=sender["sid"],
                     same_project=sender["project"] == recipient["project"],
                     cpu={r: cpu_per_change(m, around, r, delivered) for r in ("daemon run", "uplink", "sminos")})
            m["daemon_ms_per_change"] = m["cpu"]["daemon run"]["ms_per_change"]
            m["uplink_ms_per_change"] = m["cpu"]["uplink"]["ms_per_change"]
            why = ["quiet: " + x for q in around for x in q["invalid_why"]] + ([] if delivered else
                                                                                 ["none delivered in the window"])
            if why:
                m["valid"] = False
                m["invalid_why"] = m["invalid_why"] + why
            out[name] = m
    finally:
        w.close()
    out["restart"] = restart_in_place(run)
    return out


REMOTE = "6f0000ff-0000-4000-8000-0000000000ff"   # the upload scenario's recipient: a member of another machine


def uplink_figures(run):
    """The uplink's daemon/uplink-status.json `figures` (an uplink on the projection, M4), or {}."""
    try:
        with open(os.path.join(run.env.sh, "daemon", "uplink-status.json")) as f:
            return json.load(f).get("figures") or {}
    except (OSError, ValueError):
        return {}


def sc_upload(run):
    """The uplink's share of item 3 (M4): a `say` to a member of another
    machine appended every --rate s by the `_writer` helper in a hub
    checkout, then nudged as `sminos say` nudges after such a send (a
    nudge naming no project); each timed from its event's `ts` to the
    endpoint, and the uplink's CPU in the window less the mean of the quiet
    windows on either side, over the events up in the window. With the
    uplink's nudges and fan-outs in the window (its status file): a nudge a
    specific fact accounts for is no fan-out."""
    out = {"settle": settle(run)}
    w = Writer(run)

    def quiet():
        q = run.measure(run.a.window)
        q.pop("extra", None)
        return q
    try:
        sender, _ = run.hub_pairs()[0]
        pid = sender["project"]
        quiets = [quiet()]
        f0 = uplink_figures(run)

        def during(end):
            writes, t = [], time.time()
            while t < end:
                m = marker()
                r = w.say(pid, sender["sid"], REMOTE, "@far %s upload" % m,
                          sender.get("alias") or sender["rec"]["name"], "far", nudge=True)
                writes.append((m, r))
                t += run.a.rate
                time.sleep(max(0.0, t - time.time()))
            return writes
        if run.a.profile:
            m = profiled(run, lambda: run.measure(run.a.window, during))
        else:
            m = run.measure(run.a.window, during)
        writes = m.pop("extra") or []
        ok = [(mk, r["ts"]) for mk, r in writes if "ts" in r]
        last = max((ts for _, ts in ok), default=time.time())

        def up(mk):
            return run.frames.first(lambda r, mk=mk: mk in r.get("markers", ()), 0)
        run.wait(lambda: all(up(mk) for mk, _ in ok), last + run.a.probe_timeout, 0.1)
        f1 = uplink_figures(run)
        quiets.append(quiet())
        got = {mk: up(mk) for mk, _ in ok}
        lat = [got[mk]["at"] - ts if got[mk] else None for mk, ts in ok]
        uploaded = sum(1 for mk, _ in ok if got[mk] and got[mk]["at"] <= m["end"])
        m["latency"] = latency_summary({"own-event": lat})
        m["quiet"] = quiets
        m["uplink_figures"] = {k: f1.get(k, 0) - f0.get(k, 0) for k in set(f0) | set(f1) if not k.endswith("MaxMs")}
        m["uplink_figures"].update({k + " (since start)": v for k, v in f1.items() if k.endswith("MaxMs")})
        m.update(written=len(ok), uploaded=sum(1 for v in got.values() if v), uploaded_in_window=uploaded,
                 project=pid, cpu={r: cpu_per_change(m, quiets, r, uploaded) for r in ("daemon run", "uplink")})
        m["uplink_ms_per_change"] = m["cpu"]["uplink"]["ms_per_change"]
        out["upload"] = m
    finally:
        w.close()
    return out


def restart_in_place(run):
    """`daemon run` stopped (SIGTERM, as its service stops it) and started
    again over the same home, timed by first_delivery: its loop's figures
    at the stop (written then, so current) and the new start's."""
    sender, recipient = run.hub_pairs()[0]
    run.daemon.send_signal(signal.SIGTERM)
    t_stop = time.time()
    try:
        run.daemon.wait(60)
    except subprocess.TimeoutExpired:
        run.daemon.kill()
        run.daemon.wait()
    out = {"stop_s": time.time() - t_stop, "at_stop": run.loop_figures()}
    out.update(first_delivery(run, run.start_daemon, sender, recipient))
    return out


def first_delivery(run, start, sender, recipient, every=0.2, most=300.0, before=30.0):
    """A start of `daemon run` (`start()`, which starts it and returns when
    it spawned the process; no `daemon run` runs before it, or one would
    deliver the probes) timed to its first local delivery: an addressed
    say from `sender` to `recipient` written every `every` s by the
    `_writer` helper from just before the start until one reaches the
    recipient's inbox (at most `most` s). The spawn to that first arrival
    (`spawn_to_first_s`), that probe's own write to it, and where the
    loop's start (M3) says it ended: waiter.json's firstMs (its first slice)
    and startMs (the whole backlog), and the wall from the spawn until the
    file said startMs (at most `most` s; none for the tick loop). A writer
    that has written no probe `before` s after it began fails the sample
    with its last error (`error`); `daemon run` is started all the same, for
    the run that goes on after it."""
    w = Writer(run)
    writes, errors, lock, stop = [], [], threading.Lock(), threading.Event()

    def write():
        while not stop.is_set():
            m = marker()
            r = w.say(recipient["project"], sender["sid"], recipient["sid"],
                      "%s %s start" % (run.alias(recipient), m), sender.get("alias") or sender["rec"]["name"],
                      recipient.get("alias") or recipient["rec"]["name"])
            with lock:
                if "ts" in r:
                    writes.append((m, r["ts"]))
                else:
                    errors.append(r.get("error") or json.dumps(r)[:300])
            stop.wait(every)
    th = threading.Thread(target=write, daemon=True)
    th.start()
    out = {}
    try:
        until = time.time() + before
        while not writes and th.is_alive() and time.time() < until:
            time.sleep(0.01)
        if not writes:
            with lock:
                why = errors[-1] if errors else ("the writer's thread ended" if not th.is_alive() else "no answer")
            t_spawn = start()
            return {"probes_written": 0, "spawn_to_first_s": None,
                    "error": "no probe written in %gs before the start: %s" % (before, why)}
        t_spawn = start()

        def landed():
            with lock:
                marks = dict(writes)
            run.slog.f.read()
            got = arrivals(run.slog.f.rows, recipient["sid"], list(marks))
            return (got, marks) if got else None
        got = run.wait(landed, t_spawn + most, 0.02)
    finally:
        stop.set()
        th.join(30)
        w.close()
    with lock:
        out["probes_written"] = len(writes)
    if got:
        arrived, marks = got
        m, at = min(arrived.items(), key=lambda x: x[1])
        out.update(spawn_to_first_s=at - t_spawn, first_probe_write_to_inbox_s=at - marks[m],
                   first_probe_written_after_spawn_s=marks[m] - t_spawn)
    else:
        out["spawn_to_first_s"] = None

    def said():
        f = run.loop_figures()
        return f if f and f["pid"] == run.daemon.pid and f.get("startMs") is not None else None
    loop = run.wait(said, t_spawn + most, 0.5) if run.a.daemon_loop != "tick" else None
    out.update({k: (loop or {}).get(k) for k in ("readyMs", "aheadMs", "ahead", "drainMs", "inputsMs", "firstMs",
                                                 "firstDeliveryMs", "startMs")},
               start_said_s=(time.time() - t_spawn) if loop else None)
    return out


def subscribe(run, sessions):
    """Desk subscriptions to `sessions`' transcripts, as bench_scale's hold_subscriptions sends them."""
    import base64
    by = time.time() + 120
    pids = {s["project"] for s in sessions}
    while time.time() < by:
        o = run.ep.ctl("opened")
        if o.get("conn") is not None and pids <= set(o.get("projects") or ()):
            break
        time.sleep(0.5)
    for s in sessions:
        if s.get("sub"):
            continue
        s["sub"] = base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode()
        run.ep.ctl("send", {"frames": [{"t": "subscribe", "project": s["project"], "session": s["sid"],
                                        "agentId": None, "sub": s["sub"]}]})
    t0 = time.time()
    run.wait(lambda: all(run.frames.first(lambda r, s=s: r.get("t") == "session" and r.get("kind") == "snapshot"
                                          and r.get("session") == s["sid"], 0) for s in sessions), t0 + 60, 0.2)


Run.subscribe = subscribe
RUNNERS = {"quiet": sc_quiet, "active": sc_active, "longlog": sc_longlog, "churn": sc_churn, "blocked": sc_blocked,
           "saturation": sc_saturation, "overflow": sc_overflow, "deliver": sc_deliver,
           "upload": sc_upload}


# ------------------------------------------------------------- reporting

def fmt_role(name, r):
    w = r.get("watch") or {}
    watch = " ".join("%s %d" % (k, v) for k, v in sorted(w.items()) if v)
    return ("  %-10s cpu %6.2f%%  csw %8.1f/s  wakeups %7.1f/s  launches %5.2f/s  procs %4d  rss %6.0f MB  "
            "threads %5d  fds %5d%s" % (name, r.get("cpu", 0), r.get("csw", 0), r.get("wakeups", 0) or 0,
                                         r.get("launches", 0), r.get("procs", 0), r.get("rss", 0) / 2**20,
                                         r.get("threads", 0), r.get("fds", 0), ("  " + watch) if watch else ""))


def report(name, m, live):
    lines = ["%s: window %.0f s, load %.1f -> %.1f%s" % (name, m["window"], *m["load1"], " (waited %.0f s for it)"
                                                        % m["waited_for_load_s"] if m.get("waited_for_load_s") else "")]
    f = m["figures"]
    for r in SMINOS_ROLES + ("sminos",):
        lines.append(fmt_role(r, f[r]))
    lines.append("  per session: bridge cpu %.3f%%, csw %.1f/s, rss %.1f MB, threads %.1f; mods cpu %.3f%%, "
                 "launches %.3f/s" % (f["bridges"]["cpu"] / max(1, live), f["bridges"]["csw"] / max(1, live),
                                      f["bridges"]["rss"] / max(1, live) / 2**20,
                                      f["bridges"]["threads"] / max(1, live), f["mods"]["cpu"] / max(1, live),
                                      f["mods"]["launches"] / max(1, live)))
    t = m.get("ticks") or {}
    if t.get("wall", {}).get("n"):
        lines.append("  daemon run ticks: %d; wall p50 %.2f s, max %.2f s; cpu p50 %.2f s, max %.2f s" % (
            t["wall"]["n"], t["wall"]["p50"], t["wall"]["max"], t["cpu"]["p50"], t["cpu"]["max"]))
    lines.append("  (not sminos) stand-ins cpu %.2f%% (+ the mods' reaped %.2f%%), endpoint %.2f%%; the bench's "
                 "sminos CLI calls %d, cpu %.2f%%" % (
                     f["stand-ins"].get("cpu", 0), f["stand-ins"].get("child_cpu", 0), f["endpoint"].get("cpu", 0),
                     f["cli"]["calls"], f["cli"]["cpu"]))
    for leg, s in (m.get("latency") or {}).items():
        lines.append("  latency %-10s n %3d  p50 %8.1f ms  p95 %8.1f ms  max %8.1f ms  missed %d" % (
            leg, s["n"], s.get("p50", float("nan")), s.get("p95", float("nan")), s.get("max", float("nan")),
            s["missed"]))
    for k in ("traffic", "cpu_per_send_s", "appended", "applied", "cpu_per_append_ms", "churned", "saturation",
              "unannounced", "log_events", "same_project", "written", "delivered_in_window", "delivered",
              "write_errors", "daemon_ms_per_change", "uplink_ms_per_change", "cpu", "loop", "loop_moved",
              "uplink_figures", "valid"):
        if k in m:
            lines.append("  %s: %s" % (k, json.dumps(m[k])))
    return "\n".join(lines)


# ------------------------------------------------------------- safety

def ages():
    """{pid: seconds since it started}, from ps's etime ([[dd-]hh:]mm:ss)."""
    out = {}
    for line in subprocess.run(["ps", "-A", "-o", "pid=,etime="], capture_output=True, text=True,
                               env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"}).stdout.splitlines():
        parts = line.split()
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        days, _, rest = parts[1].rpartition("-")
        secs = 0
        for x in rest.split(":"):
            secs = secs * 60 + int(x)
        out[int(parts[0])] = secs + int(days or 0) * 86400
    return out


def owned(row, table, age, since):
    """Whether a launch-log row's pid is still that process: a Python
    process, started no earlier than the run (`since`), running the script
    the row logged, by the path it was given (the measured scripts' path,
    which a live session's own sminos does not share). A shim's command is
    never taken: a pid reused by an unrelated `git` would pass any check by
    name. Shimmed commands are short-lived, and inside the group unless
    their parent left it."""
    kind, pid, _, cmd = row[:4]
    if kind != "P" or pid not in table or pid not in age or age[pid] > time.time() - since + 2:
        return False
    first = cmd.split(" ")[0] if cmd else ""
    return bool(first) and first in table[pid][2]


def sweep(pgid, launches, keep_pids=(), since=0.0):
    """Every process of the run killed and checked gone: the process group's
    (but this process and `keep_pids`), and every process the launch log
    names that is still the one it logged (owned): the daemon starts some
    in sessions of their own, outside the group. The pids left, if any."""
    def targets():
        table = ps_table()
        out = {pid for pid, (_, g, _) in table.items() if g == pgid}
        rows, _ = launches_since(launches, 0) if launches else ([], 0)
        age = ages() if rows else {}
        out |= {r[1] for r in rows if owned(r, table, age, since)}
        return out - {os.getpid(), *keep_pids}
    for sig, pause in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 1.0), (signal.SIGKILL, 1.0)):
        left = targets()
        if not left:
            return []
        for pid in left:
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        time.sleep(pause)
    return sorted(targets())


def reaper_main(launches, root, keep, since):
    """`_reaper`: waits for its stdin to close (the bench gone, however it
    went), then sweeps the run and removes its machine."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    sys.stdin.buffer.read()
    sweep(os.getpgrp(), launches, keep_pids=(), since=float(since))
    if keep != "1":
        shutil.rmtree(root, ignore_errors=True)


# ------------------------------------------------------------- main

def main():
    if sys.argv[1:2] == ["_endpoint"]:
        return endpoint_main(sys.argv[2], json.loads(sys.argv[3]), sys.argv[4])
    if sys.argv[1:2] == ["_reaper"]:
        return reaper_main(*sys.argv[2:6])
    if sys.argv[1:2] == ["_writer"]:
        return writer_main(sys.argv[2])
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("scripts")
    B.scale(p)
    p.set_defaults(**FLEET)
    p.add_argument("--scenarios", default="quiet,active", help="of: " + ",".join(SCENARIOS))
    p.add_argument("--window", type=float, default=60.0,
                   help="seconds; 60 holds a whole forced round of the Task Board mod (FORCED * TICK)")
    p.add_argument("--warmup", type=float, default=30.0, help="after every bridge child is up")
    p.add_argument("--ramp", type=float, default=60.0, help="the sessions' parts started over this many seconds")
    p.add_argument("--rate", type=float, default=1.0,
                   help="active traffic: a send due every RATE seconds; deliver: a change written every RATE seconds")
    p.add_argument("--inflight", type=int, default=8, help="active traffic: at most this many sends at once")
    p.add_argument("--active-projects", type=int, default=8)
    p.add_argument("--probe-timeout", type=float, default=30.0)
    p.add_argument("--churn-rate", type=float, default=1.0, help="headless runs a second")
    p.add_argument("--churn-life", type=float, default=4.0)
    p.add_argument("--stall", type=float, default=10.0)
    p.add_argument("--burst", type=int, default=50)
    p.add_argument("--max-load", type=float, default=20.0,
                   help="refuse to start above this 1-minute load, and abort the run (its cleanup run) once it is "
                        "above it at any time")
    p.add_argument("--min-swap-free", type=float, default=0.15, metavar="F",
                   help="likewise for free swap under this fraction of its total (none configured: not judged)")
    p.add_argument("--load-wait", type=float, default=120.0, metavar="S",
                   help="before each scenario, wait at most S seconds for the load to fall to --max-load")
    p.add_argument("--measures-out", metavar="FILE")
    p.add_argument("--projects", type=int, metavar="N",
                   help="N projects, FLEET's project counts scaled (100 or more; a count flag given beside it wins)")
    p.add_argument("--hot-log", type=int, metavar="N", help="deliver's long log: N events (default: --big-log's)")
    p.add_argument("--beat-post", type=float, default=25.0, metavar="S",
                   help="the stand-ins' mod posts a heartbeat whose state did not move every S s (bridge.tsx's "
                        "HEARTBEAT_POST_MS; 5: every beat, as before the events spec's M8)")
    p.add_argument("--profile", action="store_true",
                   help="quiet, active, upload: daemon run and the uplink profile themselves through the window (sminos daemon "
                        "profile)")
    p.add_argument("--bridge-profile", metavar="DIR",
                   help="each bridge child profiles itself whole and writes its pstats into DIR at its end "
                        "(a live-3 diagnosis: the profiler's cost is in every figure)")
    p.add_argument("--channel-legs", action="store_true",
                   help="active: one channel of the hub checkouts' senders (bench_scale's channel_plan), and a "
                        "`channel` leg each round: a member's `say --in` it, timed from the write to its upload, "
                        "each upload's sender asked of its project (member_project_now) on the uplink's thread")
    p.add_argument("--own-log", type=int, metavar="N",
                   help="deliver's long placement: each of its live sessions' own writer N events long before the "
                        "run (default: the hot log's)")
    p.add_argument("--daemon-loop", choices=("tick", "projection"),
                   help="SMINOS_DAEMON_LOOP for `daemon run` (default: none set, the scripts' own default)")
    p.add_argument("--daemon-env", action="append", default=[], metavar="NAME=VALUE",
                   help="set in `daemon run`'s environment (repeatable; e.g. SMINOS_SWEEP_EVERY=20)")
    first, _ = p.parse_known_args()
    if first.projects:
        p.set_defaults(**fleet_projects(first.projects))
    a = p.parse_args()
    # bench_scale's `run` machine: cut over by the endpoint's welcome, no words owed.
    a.mode, a.words = "run", 0
    scenarios = [s for s in a.scenarios.split(",") if s]
    bad = [s for s in scenarios if s not in SCENARIOS]
    if bad:
        p.error("no scenario %s (of %s)" % (", ".join(bad), ", ".join(SCENARIOS)))
    why = over_bars(a.max_load, a.min_swap_free)
    if why:
        print("%s: not starting" % why)
        return 3
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(65536, resource.getrlimit(resource.RLIMIT_NOFILE)[1]),
                                                resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
    B.stop_on_signals()
    root = tempfile.mkdtemp(prefix="smf-", dir="/tmp")
    launches = os.path.join(root, "launches.log")
    # The reaper leads the run's process group; everything the bench starts joins it.
    since = time.time()
    reaper = subprocess.Popen([sys.executable, os.path.abspath(__file__), "_reaper", launches, root,
                               "1" if a.keep else "0", repr(since)], stdin=subprocess.PIPE, process_group=0)
    pgid = reaper.pid
    real_spawn = B.spawn
    B.spawn = lambda argv, **kw: real_spawn(argv, **{**kw, "process_group": pgid}
                                           if not kw.get("start_new_session") else kw)
    env = run = None
    measures = {"scripts": os.path.abspath(a.scripts), "platform": sys.platform, "live": a.live,
                "projects": {"rooted": a.rooted, "followed": a.followed, "machine": 2, "retired": a.retired,
                             "local": a.local}, "daemon_loop": a.daemon_loop,
                "daemon_env": a.daemon_env, "scenarios": {}}
    status = 0
    watch = Watch(a.max_load, a.min_swap_free)
    watch.start()
    try:
        t = time.perf_counter()
        env = Fleet(root, a)
        if a.bridge_profile:
            os.makedirs(a.bridge_profile, exist_ok=True)
            env.env["BENCH_BRIDGE_PROFILE"] = os.path.abspath(a.bridge_profile)
            B.write(env.envfile, env.env)
        env.followed_ids = [x for x in env.hub_ids if x not in env.rooted_ids][2:]
        print("built %s in %.0f s: %d live sessions, %d projects (%d hub with a checkout, %d followed, %d retired, "
              "%d local, 2 machine), %d long histories, a log of %d events" % (
                  root, time.perf_counter() - t, a.live, a.rooted + a.followed + a.retired + a.local + 2, a.rooted,
                  a.followed, a.retired, a.local, len(env.long_ids), a.big_log), flush=True)
        if env.hot_project:
            measures["hot_log"] = {"project": env.hot_project, "events": env.hot_events, "own": env.own_events}
            print("deliver's long log: %d events more in %s" % (env.hot_events, env.hot_project), flush=True)
        ep = Endpoint(env)
        run = Run(a, env, ep)
        finish_env(env, a, a.scripts)
        B.run_child(run.cli + ["daemon", "probe"], env=env.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not B.cut_over(env):
            print("the endpoint stand-in's welcome did not cut the machine over")
            return 1
        if a.channel_legs:
            # One channel of CHANNEL_MEMBERS hub senders (a working channel's size, not a fan-out to the fleet),
            # joined by a tick first, each placed by its own change.
            B.joined(env, a.scripts)
            live = [s["sid"] for s in B.senders(env)][:CHANNEL_MEMBERS]
            run.channel = B.named(B.channel_plan(B.channel_ids(1), 1, live))[0]   # (id, name, its members)
            B.stage_channels(env, a.scripts, [run.channel])
            where = {s["project"] for s in env.live_sessions if s["sid"] in run.channel[2]}
            print("channels: 1, of %d members across %d hub projects" % (len(run.channel[2]), len(where)),
                  flush=True)
        log = open(os.path.join(root, "run.out"), "w")
        # The waiter's hook and its trace (M1): read by the overflow scenario; a daemon of earlier code ignores both.
        run.trace = os.path.join(root, "waiter-trace.jsonl")
        run.log = log
        if "deliver" in scenarios and run.hub_pairs():
            # deliver's cold start: the machine's first `daemon run`, timed to its first local delivery.
            measures["cold_start"] = first_delivery(run, run.start_daemon, *run.hub_pairs()[0])
            print("deliver: cold start %s" % json.dumps(measures["cold_start"]), flush=True)
        else:
            run.start_daemon()
        run.roles[reaper.pid] = "reaper"
        for s in env.live_sessions:
            run.roles[s["pid"]] = "stand-ins"
        open(env.go, "w").close()
        t = time.time()
        up = run.wait(lambda: run.slog.count(lambda r: r.get("ev") == "bridge") >= a.live, t + a.ramp + 120, 1.0)
        bridges = run.slog.count(lambda r: r.get("ev") == "bridge" and r.get("ok"))
        print("the fleet up in %.0f s: %d of %d bridge children answering%s" % (
            time.time() - t, bridges, a.live, "" if up else " (gave up waiting)"), flush=True)
        measures["bridges_up"] = bridges
        if bridges < a.live:
            print("not measured: %d of %d bridge children answer" % (bridges, a.live))
            status = 1
            return 1
        time.sleep(a.warmup)
        aliases(run)
        for name in scenarios:
            waited = calm(a.max_load, a.load_wait)
            m = RUNNERS[name](run)
            m["waited_for_load_s"] = waited
            measures["scenarios"][name] = m
            if name == "deliver":
                print("deliver: settled over %d s, %% of a core (daemon run, uplink): %s" % (
                    20 * len(m["settle"]), " ".join("%s/%s" % tuple("%.1f" % x[r] if x[r] is not None else "-"
                                                                    for r in ("daemon run", "uplink"))
                                                   for x in m["settle"])), flush=True)
                print("deliver: the loop at its start %s; restarted in place %s" % (
                    json.dumps(m["loop_start"]), json.dumps(m.get("restart"))), flush=True)
            if name in ("longlog", "deliver"):
                for k in ("long", "short") if name == "longlog" else ("short", "long"):
                    print(report("%s (%s log)" % (name, k), m[k], a.live), flush=True)
            elif name == "upload":
                print(report(name, m["upload"], a.live), flush=True)   # its window, beside the settling
                print("upload: %s" % json.dumps({k: v for k, v in m["upload"].items()
                                                  if k in ("uplink_ms_per_change", "written", "uploaded", "uploaded_in_window", "uplink_figures")},
                                                 default=str), flush=True)
            else:
                print(report(name, m, a.live), flush=True)
    except B.Stopped:
        status = 128 + (B._SIGNAL["got"] or 0)
    finally:
        watch.done.set()
        measures["aborted"] = watch.why
        B._SIGNAL["shield"] += 1
        if run is not None and run.daemon is not None:
            run.daemon.send_signal(signal.SIGTERM)
            try:
                run.daemon.wait(30)
            except subprocess.TimeoutExpired:
                run.daemon.kill()
        if env is not None:
            for p_ in env.sleepers:
                if p_.poll() is None:
                    p_.terminate()
            for p_ in env.sleepers:
                try:
                    p_.wait(10)
                except subprocess.TimeoutExpired:
                    pass
            env.close()
        B.end_started()
        left = sweep(pgid, launches, keep_pids=(reaper.pid,), since=since)
        print("swept: %s" % ("every process the run started is gone" if not left else
                             "STILL RUNNING: %s" % left), flush=True)
        measures["left_running"] = left
        if a.measures_out:
            B.write(a.measures_out, measures)
        reaper.stdin.close()
        reaper.wait(60)
        if a.keep:
            print("kept %s" % root)
    invalid = [n for n, m in measures["scenarios"].items()
               if not all(x.get("valid", True) for x in ([m["long"], m["short"]] if n in ("longlog", "deliver")
                                                         else [m]))]
    if invalid:
        print("invalid windows (not a sample of the whole fleet): %s" % ", ".join(invalid))
    if measures.get("aborted"):
        print("aborted: %s; the windows measured before it are in the output" % measures["aborted"])
        return 4 if not measures.get("left_running") else 2
    return status or (2 if measures.get("left_running") else 1 if invalid else 0)


def fleet_projects(n):
    """FLEET's project counts scaled to `n` projects in all (2 of them the machine projects), the rest local."""
    rooted, followed, retired = max(2, round(n * 0.1)), max(3, round(n * 0.5)), round(n * 0.1)
    return dict(rooted=rooted, followed=followed, retired=retired, local=max(0, n - 2 - rooted - followed - retired))


def swap_free():
    """Free swap as a fraction of its total; None where the system tells none
    (no swap configured, or a reading that failed)."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True,
                                 timeout=5).stdout
            got = dict(re.findall(r"(total|free) = ([\d.]+)M", out))
            total, free = float(got["total"]), float(got["free"])
        else:
            mem = {}
            with open("/proc/meminfo") as f:
                for line in f:
                    k, _, v = line.partition(":")
                    if k in ("SwapTotal", "SwapFree"):
                        mem[k] = float(v.split()[0])
            total, free = mem["SwapTotal"], mem["SwapFree"]
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None
    return free / total if total > 0 else None


def over_bars(max_load, min_swap):
    """Why the machine is past a bar now (the 1-minute load above
    `max_load`, or free swap under `min_swap` of its total); None when it is
    not."""
    load = os.getloadavg()[0]
    if load > max_load:
        return "the 1-minute load is %.1f, above --max-load %.1f" % (load, max_load)
    free = swap_free()
    if free is not None and free < min_swap:
        return "swap is %.0f%% free, under --min-swap-free %.0f%%" % (100 * free, 100 * min_swap)
    return None


class Watch(threading.Thread):
    """The machine watched for the run's whole length, not only at its start:
    the MacBook is a working machine, and a run started under the bar can
    still take its load from 27 to 86 under memory pressure (the spec's
    Acceptance preamble). Every `every` seconds it asks over_bars; the first
    time a bar is passed it keeps the reason (`why`) and sends this process
    `sig`, which unwinds the run through its normal cleanup."""

    def __init__(self, max_load, min_swap, every=2.0, sig=signal.SIGTERM):
        super().__init__(name="machine-watch", daemon=True)
        self.max_load, self.min_swap, self.every, self.sig = max_load, min_swap, every, sig
        self.why = None
        self.done = threading.Event()

    def run(self):
        while not self.done.wait(self.every):
            why = over_bars(self.max_load, self.min_swap)
            if why:
                self.why = why
                print("aborting the run: %s" % why, flush=True)
                os.kill(os.getpid(), self.sig)
                return


def calm(limit, most):
    """Waits, at most `most` seconds, for the 1-minute load to fall to
    `limit`: the machine is shared, and a window another program loads
    measures its contention, in latency above all (CPU seconds hold). How
    long it waited; a window that begins above the limit says so in its
    load figures."""
    t0 = time.time()
    while os.getloadavg()[0] > limit and time.time() - t0 < most:
        time.sleep(5)
    return time.time() - t0


def aliases(run):
    """Each live session's alias, as the daemon joined it."""
    for s in run.env.live_sessions:
        path = os.path.join(run.env.sh, "projects", s["project"], "log", "%s.%s.jsonl" % (B.MACHINE, s["sid"]))
        try:
            with open(path) as f:
                for line in f:
                    e = json.loads(line)
                    if e.get("kind") in ("joined", "renamed") and e.get("alias"):
                        s["alias"] = e["alias"]
        except (OSError, ValueError):
            pass


if __name__ == "__main__":
    sys.exit(main())
