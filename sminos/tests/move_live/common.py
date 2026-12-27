"""What every file of the live rig shares (README.md): where a machine of the rig keeps its things, the environment
its processes run in, processes named by pid and start, and the machines as the controlling one reaches them.

A machine's root (ROOT) is at the same absolute path on both ends, so a moved session finds everything where it was.
Below it:  h HOME (h/.claude the engine's config)   s SMINOS_HOME   m the endpoint stand-in's MAWS_USER_DATA
           w work repositories   acts the agents' own logs   run pids and logs   bin what stands first on PATH
           tree the plugin tree of the commit under test   rig this directory   me.json this machine
Names are short because a Unix socket's path is at most 104 bytes.
"""
import json
import os
import pwd
import shlex
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
REAL_HOME = pwd.getpwuid(os.getuid()).pw_dir     # HOME is the rig's in most processes here
LIVE = os.environ.get("RIG_LIVE") or os.path.join(REAL_HOME, ".local/share/session-move/live")
APP = "7a11ce00-0000-4000-8000-000000000001"     # the hub project the subjects work in
ORG = "org-1"
# What the owner's own settings say of the model route, read on each machine when a process starts and never written
# down: a rig session signs in as any session of that machine does.
ROUTE = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
         "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL",
         "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY")
MEMORY = "/run/rig-user"     # of a machine that is a container (container.py): what it is told and no disk is to have
ROUTE_IN_MEMORY = os.path.join(MEMORY, "route.json")
LINUX = sys.platform.startswith("linux")


def read(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, value, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = "%s.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=1)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def lines(path):
    """A JSONL file's objects; a torn last line is left out."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for ln in f:
                try:
                    yield json.loads(ln)
                except ValueError:
                    continue
    except OSError:
        return


def append(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(value, ensure_ascii=False) + "\n").encode())
    finally:
        os.close(fd)


def until(pred, bound, every=0.5):
    end = time.time() + bound
    while True:
        got = pred()
        if got:
            return got
        if time.time() >= end:
            return got
        time.sleep(every)


# ------------------------------------------------------------ processes


def _who():
    """The mover's own word for which process one is: beside this file on a machine (rig.put_rig), in its place in the repository here."""
    sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "skills", "sminos", "scripts")]
    import sminos_move_process
    return sminos_move_process


P = _who()


def started(pid):
    """What names one process together with its pid (sminos_move_process); "" for none, and for one that ended and is not collected."""
    return (P.name(pid) or {"start": ""})["start"]


def as_engine(pid):
    """The process's start as the engine writes it in its record."""
    if LINUX:
        return started(pid).rpartition("-")[2]
    return time.strftime("%a %b %d %H:%M:%S %Y", time.gmtime(int(started(pid).partition(".")[0])))


def spawn(root, name, argv, env, cwd=None):
    """A process of the rig, outliving its starter, noted under run/ by pid and start: one that could not be named would not be found again, and is
    ended by whoever started it."""
    os.makedirs(os.path.join(root, "run"), exist_ok=True)
    with open(os.path.join(root, "run", name + ".log"), "ab") as log:
        p = subprocess.Popen(argv, env=env, cwd=cwd or root, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                             start_new_session=True)
    try:
        start = started(p.pid)
        if start:   # else it has ended already
            write(os.path.join(root, "run", name + ".pid"), {"pid": p.pid, "start": start, "argv": argv[:3]})
    except BaseException:
        p.kill()
        p.wait()
        raise
    return p.pid


def running(root, name):
    rec = read(os.path.join(root, "run", name + ".pid"))
    return rec["pid"] if rec and rec["start"] and P.runs(rec) else None


ENDED = ("gone", "killed", "not up")     # stop's and end's words for what surely runs no more; any other is a failure of whoever takes the rig down


def stop(root, name, wait=10):
    """Ended if it still is the process noted, else left alone; its note goes once it surely runs no more."""
    path = os.path.join(root, "run", name + ".pid")
    rec = read(path)
    if rec is None:
        return "not up"
    said = end(rec["pid"], rec["start"], wait)
    if said in ENDED and os.path.exists(path):
        os.unlink(path)
    return said


def end(pid, start, wait=10):
    """What became of it. A signal goes to that process alone, and what cannot be looked at is said to be that."""
    p = {"pid": pid, "start": start}
    try:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if not P.send(p, sig):
                return "gone"
            until(lambda: not P.runs(p), wait if sig == signal.SIGTERM else 5, 0.1)
        return "still there" if P.runs(p) else "killed"
    except P.Unknown as e:
        return str(e)


# ------------------------------------------------------------ one machine, from inside


def me(root):
    return read(os.path.join(root, "me.json")) or {}


def environment(root, **more):
    """The whole environment of anything the rig runs on this machine: nothing of the caller's, so that no session,
    config directory or sminos store of a person's is ever in reach."""
    m = me(root)
    settings = read(ROUTE_IN_MEMORY if os.path.exists(ROUTE_IN_MEMORY) else os.path.join(REAL_HOME, ".claude", "settings.json"), {}).get("env") or {}
    env = {"PATH": ":".join([os.path.join(root, "bin"), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin",
                             "/usr/sbin", "/sbin"]),
           "HOME": os.path.join(root, "h"), "CLAUDE_CONFIG_DIR": os.path.join(root, "h", ".claude"),
           "SMINOS_HOME": os.path.join(root, "s"), "MAWS_USER_DATA": os.path.join(root, "m"),
           "DAEMON_HOST": m.get("name", ""), "RIG_ROOT": root, "RIG_LIVE": LIVE,
           "USER": pwd.getpwuid(os.getuid()).pw_name, "LOGNAME": pwd.getpwuid(os.getuid()).pw_name,
           "SHELL": "/bin/zsh", "TERM": "xterm-256color", "LANG": "en_US.UTF-8",
           "TMPDIR": subprocess.run(["/usr/bin/getconf", "DARWIN_USER_TEMP_DIR"], capture_output=True,
                                    text=True).stdout.strip() or "/tmp",
           "CLAUDE_CODE_ENABLE_FUNCTION_HOOKS": "1", "DISABLE_AUTOUPDATER": "1", "ENABLE_TOOL_SEARCH": "true",
           "CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH": "5", "CLAUDE_ASYNC_AGENT_STALL_TIMEOUT_MS": "605100000",
           "SMINOS_DERIVE_EVERY": "0", "SMINOS_MOVE_PREVIEW": "1"}
    env.update({k: settings[k] for k in ROUTE if isinstance(settings.get(k), str)})
    env.update(m.get("env") or {})
    env.update(more)
    return env


def config(root):
    return os.path.join(root, "h", ".claude")


def sessions(root, wait=P.WAIT_S):
    """[(engine record, alive)] of every process the rig's engine registered here. P.Unknown where one cannot be told of for `wait`."""
    out, d = [], os.path.join(config(root), "sessions")
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        path = os.path.join(d, name)
        rec = read(path) if name.endswith(".json") else None
        if rec and rec.get("pid"):   # read again while it cannot be told: the engine may be writing it
            out.append((rec, bool(P.asked(lambda: P.of_record(read(path) or rec), wait))))
    return out


def transcript(root, sid):
    """The session's transcript here, the newest where there are two; None."""
    base, found = os.path.join(config(root), "projects"), []
    for slug in os.listdir(base) if os.path.isdir(base) else []:
        p = os.path.join(base, slug, sid + ".jsonl")
        if os.path.exists(p):
            found.append((os.stat(p).st_mtime, p))
    return max(found)[1] if found else None


# ------------------------------------------------------------ the machines, from the controlling one


def ssh():
    """ssh as the rig calls it: with its own names and keys on a machine where it has some (container.py)."""
    names = os.path.join(LIVE, "ssh", "config")
    return ["/usr/bin/ssh", *(["-F", names] if os.path.exists(names) else [])]


class Machine:
    """One machine of machines.json. `run` executes there: `local` (this file's neighbour, by verb), or any argv in the
    rig's environment. The rig's own ssh is a kept connection outside the shim, so cutting the rig's ssh cuts only what
    the mover and the sessions use."""

    def __init__(self, key, rec, live=LIVE):
        self.key, self.rec, self.name = key, rec, rec["name"]
        self.host = rec.get("ssh")
        self.live = live
        self.root = os.path.join(live, rec.get("dir", "r"))
        self.python = os.path.expanduser(rec["python"])

    def argv(self, command):
        if not self.host:
            return ["/bin/sh", "-c", command]
        return [*ssh(), "-o", "BatchMode=yes", "-o", "ConnectTimeout=40", "-o", "ControlMaster=auto",
                "-o", "ControlPath=%s" % os.path.join(self.live, "cm-%s" % self.key), "-o", "ControlPersist=2h",
                self.host, "/bin/sh -c " + shlex.quote(command)]     # its login shell may be zsh, whose globs fail

    def sh(self, command, stdin=None, timeout=300, check=True, binary=False):
        p = subprocess.run(self.argv(command), input=stdin, capture_output=True, timeout=timeout,
                           text=not binary)
        if check and p.returncode:
            raise RuntimeError("%s (exit %d): %s\n%s" % (self.name, p.returncode, command[:200], (p.stderr or p.stdout or b"")[-1500:]))
        return p if not check else p.stdout

    def local(self, *args, stdin=None, timeout=300):
        """A verb of local.py on that machine: its last line, as JSON when it is."""
        out = self.sh("RIG_ROOT=%s RIG_LIVE=%s %s -B %s/rig/local.py %s" % (
            shlex.quote(self.root), shlex.quote(self.live), shlex.quote(self.python), shlex.quote(self.root),
            " ".join(shlex.quote(str(a)) for a in args)), stdin=stdin, timeout=timeout)
        last = out.strip().splitlines()[-1] if out.strip() else "null"
        try:
            return json.loads(last)
        except ValueError:
            return out

    def run(self, argv, cwd=None, timeout=300, session=None, stdin=None):
        """(exit code, output) of argv there in the rig's environment, as `session` when one is named."""
        got = self.local("exec", json.dumps({"argv": argv, "cwd": cwd, "session": session, "timeout": timeout}),
                         stdin=stdin, timeout=timeout + 60)
        return got["code"], got["out"]

    def fetch(self, paths, dest):
        """Files or folders below the root there, brought to `dest` here under the same relative names."""
        os.makedirs(dest, exist_ok=True)
        have = [p for p in paths if p]
        if not have:
            return
        for again in range(3):   # a busy machine drops a connection now and then, and tar takes nothing for an archive
            p = subprocess.run(self.argv("cd %s && /usr/bin/tar -czf - %s" % (
                shlex.quote(self.root), " ".join(shlex.quote(os.path.relpath(p, self.root)) for p in have))),
                capture_output=True, timeout=3600)
            if p.returncode != 255 and p.stdout:
                break
            time.sleep(10)
        else:
            raise RuntimeError("%s: nothing of %s was read: %s" % (self.name, have[0], p.stderr.decode()[-500:]))
        subprocess.run(["/usr/bin/tar", "-xzf", "-", "-C", dest], input=p.stdout, check=True)


def machines():
    d = read(os.path.join(LIVE, "machines.json"))
    if not d:
        sys.exit("no %s/machines.json: README.md says what it holds" % LIVE)
    return {k: Machine(k, v) for k, v in d.items() if isinstance(v, dict) and v.get("name")}
