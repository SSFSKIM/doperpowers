"""What the rig does on one machine, run there (common.Machine.local). Each verb prints one line of JSON last.

    disk <GB> | disk-fill <MB left> | disk-free | undisk     the root as a small disk of its own (a container has made it)
    init                       the root's folders, settings, identity and programs, from me.json and seed.tar
    plugin                     the plugin tree under tree/ installed as the rig's sminos
    start | stop | status      endpoint stand-in and `sminos daemon run`; stop ends the rig's sessions too
    exec <JSON> | shell <cmd>  a program in the rig's environment
    fault <point:act> | kill-reviving <session> [middle|reported]    what is broken during a move (run.py)
    kill-commands <session>    its commands ended as its process ends, as an engine with a lifeline to them ends them
    shift-tab <session> | options <session>        its permission mode changed at its screen; its options in effect
    age-move <op> <days>       a move that was made so long ago
    cut-ssh on|off             the rig's ssh from this machine
    mcp on|off                 real MCP servers in the sessions of this machine
    trees make|snapshot <run>  trees.py
    writer start|stop <run> …  writers.py's half on this machine
    big <session> <older> <MB> <agents> <MB>   that session made as large as the real ones (big.py)
    look <session>             that session as this machine's files show it (look.py)
    sampler | sampler-stop     which process holds which session, every second
"""
import contextlib
import fcntl
import json
import os
import pty
import select
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time

import common as C

ROOT = os.environ["RIG_ROOT"]
IMAGE = os.path.join(C.LIVE, "disk.sparseimage")
SMINOS = os.path.join(ROOT, "tree", "sminos")
EP = os.path.join(ROOT, "m", "mawsd", "endpoint")


def call(argv, **kw):
    p = subprocess.run(argv, capture_output=True, text=True, **kw)
    if p.returncode:
        raise RuntimeError("%s: %s" % (" ".join(argv[:4]), (p.stderr or p.stdout)[-1200:]))
    return p.stdout


# ------------------------------------------------------------ the disk


def disk(gb):
    """The root is the mount point of a sparse disk image, so that this end's disk can be filled for real while the
    machine's own is untouched, and `undisk` leaves one file."""
    os.makedirs(ROOT, exist_ok=True)
    if not os.path.ismount(ROOT):
        if not os.path.exists(IMAGE):
            call(["/usr/bin/hdiutil", "create", "-quiet", "-size", "%dg" % float(gb), "-type", "SPARSE", "-fs", "APFS",
                  "-volname", "session-move-rig", IMAGE])
        call(["/usr/bin/hdiutil", "attach", "-nobrowse", "-mountpoint", ROOT, IMAGE])
    return free()


def free():
    st = os.statvfs(ROOT)
    return {"free_mb": st.f_bavail * st.f_frsize >> 20, "disk": os.path.ismount(ROOT)}


def disk_fill(left):
    """All but `left` MB of the root's disk taken by one file: held, never written, so the image under it does not grow
    and the machine's own disk is not touched."""
    if not os.path.ismount(ROOT):
        raise RuntimeError("the root is no disk of its own here")
    want = free()["free_mb"] - int(left)
    fd = os.open(os.path.join(ROOT, "ballast"), os.O_RDWR | os.O_CREAT, 0o600)
    step, had = 64, os.fstat(fd).st_size >> 20
    while want > 0 and step:
        step = min(step, want)
        try:
            if C.LINUX:
                os.posix_fallocate(fd, had << 20, step << 20)
            else:
                fcntl.fcntl(fd, 42, struct.pack("=Iiqqq", 4, 3, 0, step << 20, 0))   # F_PREALLOCATE, all of it, past the end
            want, had = want - step, had + step
        except OSError:      # what the file system calls free is not all to be had
            step //= 2
    os.close(fd)
    return free()


def disk_free():
    if os.path.exists(os.path.join(ROOT, "ballast")):
        os.unlink(os.path.join(ROOT, "ballast"))
    return free()


def undisk():
    if os.path.ismount(ROOT):
        call(["/usr/bin/hdiutil", "detach", ROOT])
    return {"disk": os.path.ismount(ROOT)}


# ------------------------------------------------------------ the root


def init():
    me = C.me(ROOT)
    for d in ("h/.claude", "s/daemon", "m/mawsd/endpoint", "w", "acts", "run", "bin", "out"):
        os.makedirs(os.path.join(ROOT, d), mode=0o700, exist_ok=True)
    os.chmod(os.path.join(ROOT, "s"), 0o700)
    shutil.copytree(os.path.join(ROOT, "rig", "bin"), os.path.join(ROOT, "bin"), dirs_exist_ok=True)
    for name, argv in (("python3", [os.path.expanduser(me["python"])]), ("claude", [os.path.expanduser(me["claude"])]),
                       ("sminos", [os.path.join(ROOT, "bin", "python3"),
                                   os.path.join(SMINOS, "skills/sminos/scripts/sminos_cli.py")])):
        p = os.path.join(ROOT, "bin", name)
        with open(p + ".new", "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\nexec %s \"$@\"\n" % shlex.join(argv))
        os.chmod(p + ".new", 0o755)
        os.replace(p + ".new", p)
    with open(os.path.join(ROOT, "h", ".gitconfig"), "w", encoding="utf-8") as f:
        f.write("[user]\n\tname = Rig\n\temail = rig@example.invalid\n[init]\n\tdefaultBranch = main\n"
                "[advice]\n\tdetachedHead = false\n")
    cfg = C.config(ROOT)
    state = C.read(os.path.join(cfg, ".claude.json"), {})
    state.update({"hasCompletedOnboarding": True})
    for d in [os.path.join(ROOT, "w")] + [os.path.join(ROOT, "w", n) for n in ("app", "side")]:
        state.setdefault("projects", {}).setdefault(d, {})["hasTrustDialogAccepted"] = True
    C.write(os.path.join(cfg, ".claude.json"), state)
    # The config dir is named, so that the engine keeps its hands off the person's keychain item; what looks for the
    # file where it is without a named one finds it too.
    if not os.path.lexists(os.path.join(ROOT, "h", ".claude.json")):
        os.symlink(os.path.join(cfg, ".claude.json"), os.path.join(ROOT, "h", ".claude.json"))
    settings = C.read(os.path.join(cfg, "settings.json"), {})
    settings.update({
        "prependPlugins": ["sminos@doperpowers"], "enableWorkflows": True, "skipWorkflowUsageWarning": True,
        "skipDangerousModePermissionPrompt": True, "skipAutoPermissionPrompt": True, "autoMemoryEnabled": False,
        "awaySummaryEnabled": False, "includeCoAuthoredBy": False,
        # the owner's own instructions lie above the root; a rig session is not to read them
        "claudeMdExcludes": [os.path.join(C.REAL_HOME, ".claude", "CLAUDE.md"),
                             os.path.join(C.REAL_HOME, ".claude", "rules", "**")],
        "permissions": {"defaultMode": "auto", "allow": [
            "Bash", "Agent", "Read", "Write", "Edit", "Monitor", "TaskOutput", "TaskStop", "SendMessage",
            "SubagentHandback", "MessageAgent", "ToolSearch", "CronCreate", "CronList", "CronDelete", "Skill",
            "mcp__sminos__AskUserQuestion"]}})
    C.write(os.path.join(cfg, "settings.json"), settings)
    # for a scenario that wants the engine's own dialog: a settings file its launch names, which a move has to bring
    C.write(os.path.join(ROOT, "h", "no-sheet.json"), {"env": {"SMINOS_QUESTION_SHEET": "0"}})
    ident = {"org": C.ORG, "hub": "http://127.0.0.1:9", "name": me["name"], "former": {}, "ref": "ref-%s" % me["name"],
             "enrolled": "2026-11-05T00:00:00.000Z", "cutover": "2026-11-05T00:00:01.000Z", "build": "b"}
    C.write(os.path.join(ROOT, "s", "daemon", "identity.json"), ident)
    if not os.path.isdir(os.path.join(ROOT, "w", "app")):
        call(["/usr/bin/tar", "-xf", os.path.join(ROOT, "seed.tar"), "-C", os.path.join(ROOT, "w")])
    return {"init": me["name"], **free()}


def plugin():
    """The rig's sminos: installed from tree/ as a marketplace of its own, as a person installs it, so a session of a
    machine finds the plugin of that machine without a flag that would go with it."""
    env = C.environment(ROOT)
    cfg = C.config(ROOT)
    shutil.rmtree(os.path.join(cfg, "plugins"), ignore_errors=True)
    settings = C.read(os.path.join(cfg, "settings.json"), {})
    settings.pop("enabledPlugins", None)
    settings.pop("extraKnownMarketplaces", None)
    C.write(os.path.join(cfg, "settings.json"), settings)
    call(["claude", "plugin", "marketplace", "add", os.path.join(ROOT, "tree")], env=env, cwd=ROOT, timeout=300)
    call(["claude", "plugin", "install", "sminos@doperpowers"], env=env, cwd=ROOT, timeout=300)
    return {"sminos": C.read(os.path.join(SMINOS, ".claude-plugin", "plugin.json"), {}).get("version"),
            "installed": C.read(os.path.join(cfg, "settings.json"), {}).get("enabledPlugins")}


# ------------------------------------------------------------ up and down


def start():
    env, me, py = C.environment(ROOT), C.me(ROOT), os.path.join(ROOT, "bin", "python3")
    if not C.running(ROOT, "endpoint"):
        fields = {"identity": {"org": C.ORG, "hub": "http://127.0.0.1:9", "name": me["name"], "former": [],
                               "ref": "ref-%s" % me["name"], "enrolled": "2026-11-05T00:00:00.000Z"},
                  "verdict": "words", "reach_verdict": "deliver", "ask_legacy": False,
                  "capabilities": ["channels", "reach", "moved"], "org": me["org"], **(me.get("endpoint") or {})}
        C.spawn(ROOT, "endpoint", [py, "-B", os.path.join(SMINOS, "tests", "endpoint_standin.py"), "serve", EP,
                                   json.dumps(fields)], env)
        if not C.until(lambda: os.path.exists(os.path.join(EP, "ctl.sock")), 60, 0.1):
            raise RuntimeError("the endpoint stand-in did not come up")
    if not C.running(ROOT, "daemon"):
        C.spawn(ROOT, "daemon", [os.path.join(ROOT, "bin", "sminos"), "daemon", "run", "--interval", "1"], env)
    if not C.running(ROOT, "surface"):
        C.spawn(ROOT, "surface", [py, "-B", os.path.join(SMINOS, "tests", "sheet_surface.py")], env)
    sampler()
    return status()


def fault(point):
    """`daemon run` started again with a fault of the mover's set (sminos_move_journal's `SMINOS_MOVE_FAULT`), which acts
    once; "" for none. The workers it starts have it."""
    C.stop(ROOT, "daemon")
    fired = os.path.join(ROOT, "s", "moves", ".fault-fired")
    was = os.path.exists(fired)
    if was:
        os.unlink(fired)
    C.spawn(ROOT, "daemon", [os.path.join(ROOT, "bin", "sminos"), "daemon", "run", "--interval", "1"],
            C.environment(ROOT, **({"SMINOS_MOVE_FAULT": point} if point else {})))
    return {"fired": was}


def cut_ssh(on):
    """The rig's ssh here: a flag stops new connections (shim.py), and those that are open are ended, each by the pid and
    start the shim noted for it."""
    flag, notes = os.path.join(ROOT, "cut-ssh"), os.path.join(ROOT, "run", "ssh")
    if on != "on":
        with contextlib.suppress(FileNotFoundError):
            os.unlink(flag)
        return {"cut_ssh": False}
    with open(flag, "w", encoding="utf-8"):
        pass
    ended = 0
    for n in os.listdir(notes) if os.path.isdir(notes) else []:
        rec = C.read(os.path.join(notes, n)) or {}
        if rec.get("start"):
            ended += C.end(rec["pid"], rec["start"], 3) != "gone"
        os.unlink(os.path.join(notes, n))
    kept = "/tmp/sminos-move-%d" % os.getuid()     # the mover's kept connections (sminos_move_link.short), whose processes nobody noted
    for n in os.listdir(kept) if os.path.isdir(kept) else []:
        ended += subprocess.run(["/usr/bin/ssh", "-o", "ControlPath=" + os.path.join(kept, n), "-O", "exit", "x"],
                                capture_output=True).returncode == 0
    return {"cut_ssh": True, "ended": ended}


def kill_reviving(sid, when="", bound=1500):
    """The session's process here ended by SIGKILL while it brings a moved session's loops back to work: once its word
    on them (sminos_move_gate's revival.json) is there and not yet done (`middle`: and says something of an
    agent already), or with `reported` as soon as it is. What was
    killed, and how far it was."""
    path, over = os.path.join(ROOT, "s", "gate", sid, "revival.json"), os.path.join(ROOT, "run", "over-" + sid)

    def ask():
        if os.path.exists(over):
            return (0, {})
        now = C.read(path) or {}
        rec = next((r for r, alive in C.sessions(ROOT) if alive and r["sessionId"] == sid), None)
        return (C.P.name(rec["pid"]), now) if rec and now.get("pid") == rec["pid"] and bool(now.get("done")) == (when == "reported") \
            and (when != "middle" or now.get("agents")) else None
    got = C.until(ask, float(bound), 0.05)
    if not got or not got[0] or not C.P.send(got[0], signal.SIGKILL):
        return {"killed": None}
    return {"killed": got[0]["pid"], "at": time.time(), "agents": {k: v.get("state") for k, v in (got[1].get("agents") or {}).items()},
            "main": got[1].get("main")}


def kill_commands(sid, bound=400):
    """The session's commands here ended the moment its process is gone: an engine that ties them to itself by a pipe (its
    "lifeline", off on this one) leaves none behind. How many, and when."""
    pid = next(r["pid"] for r, alive in C.sessions(ROOT) if alive and r["sessionId"] == sid)
    engine, below, end = C.P.name(pid), {}, time.time() + float(bound)
    while engine and C.P.runs(engine):
        if time.time() > end:
            return {"killed": None}
        below = descendants([pid]) or below     # an engine that is just gone has none
        time.sleep(0.1)
    hit = []
    for q, at in below:
        if C.P.send({"pid": q, "start": at}, signal.SIGKILL):
            hit.append(q)
    return {"killed": hit, "at": time.time()}


def shift_tab(sid):
    """The person at the session's own screen presses shift-tab once: its next permission mode."""
    pid, fd = pty.fork()
    if pid == 0:
        env = C.environment(ROOT)
        os.execve(os.path.join(ROOT, "bin", "claude"), ["claude", "attach", sid[:8]], env)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 200, 0, 0))
    seen, start = b"", time.time()     # a working session's screen is never quiet
    pressed = 0
    while time.time() < (pressed or start + 40) + 5:
        if select.select([fd], [], [], 0.5)[0]:
            try:
                seen += os.read(fd, 65536)
            except OSError:
                break
        if not pressed and len(seen) > 500 and time.time() > start + 6:
            os.write(fd, b"\x1b[Z")
            pressed = time.time()
    os.kill(pid, signal.SIGHUP)
    os.close(fd)
    os.waitpid(pid, 0)
    return {"pressed": bool(pressed), "screen": len(seen), **options(sid)}


def options(sid):
    """What the mover takes for the session's options in effect."""
    code = "import json,sys; sys.path.insert(0, sys.argv[1]); import sminos_move_parts as p; print(json.dumps(p.rest.options(sys.argv[2])))"
    return json.loads(call([os.path.join(ROOT, "bin", "python3"), "-B", "-c", code, os.path.join(SMINOS, "skills/sminos/scripts"), sid],
                           env=C.environment(ROOT)).splitlines()[-1])


def age_move(op, days):
    """A move's journal here as if it had committed so many days earlier: what may be cleaned is a week old."""
    path = os.path.join(ROOT, "s", "moves", op + ".json")
    rec = C.read(path)
    rec["at"] = {k: v - float(days) * 86400 for k, v in rec["at"].items()}
    C.write(path, rec)
    return {"at": rec["at"]}


def mcp(on):
    """Real MCP servers in every session of this machine, or none: a person's session has some, and their processes are
    the engine's children beside its commands."""
    path = os.path.join(C.config(ROOT), ".claude.json")
    d = C.read(path, {})
    d["mcpServers"] = {"everything": {"type": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-everything"]},
                       "memory": {"type": "stdio", "command": "/bin/sh", "args": ["-c", "npx -y @modelcontextprotocol/server-memory"]},
                       } if on == "on" else {}
    C.write(path, d)
    return {"mcp": sorted(d["mcpServers"])}


def status():
    out = {"machine": C.me(ROOT).get("name"), **free(), "cut_ssh": os.path.exists(os.path.join(ROOT, "cut-ssh"))}
    for name in ("endpoint", "daemon", "surface", "sampler"):
        out[name] = C.running(ROOT, name)
    out["sessions"] = [{k: r.get(k) for k in ("sessionId", "pid", "name", "kind", "status")}
                       for r, alive in C.sessions(ROOT) if alive]
    return out


def stop():
    """Everything of the rig on this machine ended: its sessions, the engine's supervisor, the daemon, the stand-in,
    and what a session left running. Each by the pid it was seen under, and only while it is that process."""
    env, said = C.environment(ROOT), {}
    procs = [(r["pid"], C.started(r["pid"])) for r, alive in C.sessions(ROOT) if alive]
    below = descendants([p for p, _ in procs])
    if os.path.exists(os.path.join(ROOT, "bin", "claude")):
        try:
            p = subprocess.run(["claude", "daemon", "stop", "--any"], env=env, cwd=ROOT, capture_output=True, text=True,
                               timeout=90)
            said["engine"] = (p.stdout or p.stderr).strip()[-200:]
        except subprocess.TimeoutExpired:
            said["engine"] = "no answer"
    ends = {(pid, start_): C.end(pid, start_, 5) for pid, start_ in procs + below + left_over()}
    for name in ("sampler", "daemon", "endpoint"):
        said[name] = C.stop(ROOT, name)
    for f in os.listdir(os.path.join(ROOT, "run")) if os.path.isdir(os.path.join(ROOT, "run")) else []:
        if f.endswith(".pid"):
            said[f[:-4]] = C.stop(ROOT, f[:-4])
    ends.update({(pid, start_): C.end(pid, start_, 3) for pid, start_ in left_over()})
    unsure = ["%s (%s)" % (n, x) for n, x in said.items() if n != "engine" and x not in C.ENDED] + \
        ["process %d (%s)" % (pid, x) for (pid, _), x in ends.items() if x not in C.ENDED]
    if unsure:
        said["failed"] = unsure
    t = table()
    said["left"] = [t[p][2][:120] for p, _ in left_over() if p in t]
    return said


def table():
    """{pid: (ppid, start, command)} of every process that has a name."""
    out = {}
    for ln in call(["/bin/ps", "-axo", "pid=,ppid=,command="]).splitlines():
        w = ln.split(None, 2)
        if len(w) == 3 and (start := C.started(int(w[0]))):
            out[int(w[0])] = (int(w[1]), start, w[2])
    return out


def descendants(pids):
    t, out, todo = table(), [], list(pids)
    while todo:
        p = todo.pop()
        for q, (pp, at, _) in t.items():
            if pp == p and (q, at) not in out:
                out.append((q, at))
                todo.append(q)
    return out


def left_over():
    """What the rig started here and nothing above it holds any more: processes that carry its environment (RIG_ROOT, as
    ps or /proc has it), the shells in which its engine runs a session's commands (a system binary shows no environment; the
    engine's snapshot of this root's config is on its line), and everything below either. A process that only names
    the root, someone's look at a log of it, is not the rig's; nor is this command, nor the controlling machine's calls
    to the others, whose roots have the same name."""
    t, mine, p = table(), set(), os.getpid()
    while p in t and p > 1:
        mine.add(p)
        p = t[p][0]
    env, shells = carrying(t), "source %s/h/.claude/shell-snapshots/" % ROOT
    ours = {q for q, (_, _, cmd) in t.items() if q not in mine and "/rig/local.py" not in cmd
            and (q in env or shells in cmd.replace("'", ""))}
    kids = {q for q, _ in descendants(list(ours))} - mine
    return [(q, t[q][1]) for q in sorted(ours | kids) if q in t]


def carrying(t):
    """The processes of `t` whose environment names this root."""
    if C.LINUX:
        out = set()
        for q in t:
            with contextlib.suppress(OSError):
                with open("/proc/%d/environ" % q, "rb") as f:
                    if os.fsencode("RIG_ROOT=" + ROOT) in f.read().split(b"\0"):
                        out.add(q)
        return out
    whole, env = {}, " RIG_ROOT=%s " % ROOT
    for ln in call(["/bin/ps", "-axEww", "-o", "pid=,command="], env={**os.environ, "LC_ALL": "C"}).splitlines():
        pid, _, cmd = ln.strip().partition(" ")
        whole[int(pid)] = cmd.strip()
    return {q for q, (_, _, cmd) in t.items() if env in whole.get(q, "")[len(cmd):] + " " and whole[q].startswith(cmd)}


# ------------------------------------------------------------ programs


def run(spec):
    env = C.environment(ROOT)
    if spec.get("session"):
        env["CLAUDE_CODE_SESSION_ID"] = spec["session"]
    p = subprocess.run(spec["argv"], env=env, cwd=spec.get("cwd") or os.path.join(ROOT, "w", "app"),
                       stdin=sys.stdin if not sys.stdin.isatty() else subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, errors="replace", timeout=spec.get("timeout") or 300)
    return {"code": p.returncode, "out": p.stdout}


def shell(cmd):
    env = C.environment(ROOT)
    for k in ("SSH_CONNECTION", "SSH_CLIENT", "SSH_TTY", "TZ"):     # TZ: container.py's `back_timezone`
        if k in os.environ:
            env[k] = os.environ[k]
    os.chdir(env["HOME"])
    os.execve("/bin/sh", ["sh", "-c", cmd], env)


def sampler():
    """One row a second and session: the processes that hold it here, and what its bridge says of itself, so that two
    machines' samples show whether two copies were ever open at once."""
    if not C.running(ROOT, "sampler"):
        C.spawn(ROOT, "sampler", [os.path.join(ROOT, "bin", "python3"), "-B", os.path.realpath(__file__), "sample"],
                {**C.environment(ROOT)})
    return {"sampler": C.running(ROOT, "sampler")}


def sample():
    import http.client
    import socket
    path, last = os.path.join(ROOT, "run", "samples.jsonl"), {}
    while True:
        now, held = time.time(), {}
        try:
            for rec, alive in C.sessions(ROOT, 2):
                sid, pid = rec.get("sessionId"), rec["pid"]
                if alive and sid and (start := C.started(pid)):
                    held.setdefault(sid, []).append({"pid": pid, "start": start, "status": rec.get("status")})
            C.append(path, {"at": now, "session": None, "round": len(held)})     # what was seen in it is all there was
        except (C.P.Refused, OSError):
            time.sleep(0.2)
            continue     # the judge misses the round (judge.GAP_S)
        for sid, procs in held.items():
            said = {}
            try:
                c = http.client.HTTPConnection("x", timeout=2)
                c.sock = socket.socket(socket.AF_UNIX)
                c.sock.settimeout(2)
                c.sock.connect(os.path.join(ROOT, "s", "bridge", sid + ".sock"))
                c.request("GET", "/status")
                got = json.loads(c.getresponse().read())
                said = {k: v for k, v in got.items() if k in ("status", "move", "gate", "gated")}
            except (OSError, ValueError, http.client.HTTPException):
                pass
            C.append(path, {"at": now, "session": sid, "procs": procs, "bridge": said})
        for sid in set(last) - set(held):
            C.append(path, {"at": now, "session": sid, "procs": [], "bridge": {}})
        last = held
        time.sleep(max(0.1, 1 - (time.time() - now)))


def main():
    verb, args = sys.argv[1], sys.argv[2:]
    if verb == "shell":
        shell(args[0])
    if verb == "sample":
        sample()
    out = {"disk": lambda: disk(args[0]), "disk-fill": lambda: disk_fill(args[0]), "disk-free": disk_free,
           "undisk": undisk, "init": init, "plugin": plugin, "start": start, "stop": stop, "status": status,
           "fault": lambda: fault(args[0] if args else ""),
           "cut-ssh": lambda: cut_ssh(args[0]), "kill-reviving": lambda: kill_reviving(*args), "mcp": lambda: mcp(args[0]),
           "kill-commands": lambda: kill_commands(args[0]),
           "shift-tab": lambda: shift_tab(args[0]), "options": lambda: options(args[0]), "age-move": lambda: age_move(*args),
           "exec": lambda: run(json.loads(args[0])), "sampler": sampler,
           "trees": lambda: __import__("trees").main(ROOT, args),
           "big": lambda: __import__("big").main(ROOT, args),
           "writer": lambda: __import__("writers").here(ROOT, args),
           "look": lambda: __import__("look").look(ROOT, args[0]),
           "sampler-stop": lambda: {"sampler": C.stop(ROOT, "sampler")}}[verb]()
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
