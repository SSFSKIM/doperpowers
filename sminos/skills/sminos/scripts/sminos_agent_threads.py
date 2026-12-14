#!/usr/bin/env python3
"""sminos_agent_threads — threads the Agent tool starts, and TaskStop's stop
(the sminos agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-
tools-design.md, B5 and B6).

`sminos spawn <alias> - --thread` is the mod's one call for an Agent call of
the `sminos:thread` type. It is a session's act alone (CLAUDE_CODE_SESSION_ID
names it whole; a call with none is refused, never taken as the operator's),
and it answers on stdout with one JSON line, the call's outcome:

    {"outcome": "started", "alias", "address", "session", "short", "project", "cwd", "worktree"}
    {"outcome": "accepted", "request", "alias"}            the launch not confirmed within the call
    {"outcome": "refused", "reason"}                       nothing was launched
    {"outcome": "unknown", "reason", "where"}              a launch may have happened

A request is accepted before anything is launched: its record
($SMINOS_HOME/spawns/<id>.json, the task kept only until the worker has read
it) and a worker started in a session of its own (`thread-worker <id>`), so
the launch outlives the call that asked for it (a hook's dispatch is aborted
by an Esc, and its process with it). The worker is the one `spawn` that runs
(`spawn_here`: every check, the record, `joined`, the brief); nothing here
launches again, ever. The call waits up to `--within` seconds for its outcome;
a request still pending then is answered `accepted`, and its outcome reaches
the requesting loop by message, sent by the worker once it has one, or by the
sweep (`duty`, the daemon's every tick, and the next `--thread` call) for a
worker that died first.

Who answers, decided once under the store's lock: the call (`answer: "call"`)
when the outcome was there before it gave up waiting, else a message. A
request is owned while it lives by whoever holds its locks: the call holds
`<id>.wait` from before the record is written until it has decided, and
`<id>.lock` is taken by the call before the record too and handed to the
worker at its spawn (the same open file, LOCK_FD), so the worker owns it from
its first instruction to its exit, a worker not yet running included. A worker
whose outcome came while the call was still deciding waits on `.wait` for the
decision. The sweep takes both locks, never waiting, and holds them through
settling, telling and removing: a request it cannot take is someone's, and two
sweeps never act on one. An outcome message that could not be recorded (its
append failed) stays owed, and the next sweep tells it again, the log's mark
read first.

The outcome message is an event of the requesting session (B1: an act named by
its whole id, carried out by another process), addressed to its own loop: the
subagent that asked (`to[].agent`, the label first, B3's path) or its main loop,
marked `spawn_request: <id>` (SPAWN_MARK). Such an event is owed to the
session that wrote it (sminos._owed) and carries no reply line. A message
already in the log (found by its mark) is not told again: a worker or a sweep
cut short between the append and the record's note tells nothing twice.

Where the thread runs (B10): here; `--host <machine>`, a live devcloud VM of the
org, through `spawn --on <vm>` (sminos_on.spawn_on, every check of its own,
run by the worker as `spawn_here` is for a thread here); `--isolation remote`,
a new devcloud VM, through `spawn --on new`. The call refuses what it can tell
from this machine's own files before anything is accepted (route_now: a host
with remote, remote without devcloud, a retired machine, one the org's
directory does not list, this machine not enrolled); what needs devcloud
(locate: `devcloud vm ls`, seconds) is the worker's, so a Mac of the org or a
VM that is not live is refused as the request's outcome, within the call or
by message. The VM driver's own outcome is held apart: a whole success is
`started`, its address pinned to the session (`@<project>/<short>`: the alias
may be another machine's seat too, and it is reachable once the VM's events
arrive), and no address where the driver says the VM's enrollment does not
carry its project; an outcome the driver says is not known (a session may or
may not have started there) is `unknown`; anything else a refusal, in the
VM's own words where its sminos refused. A VM `new` made is named in every
outcome. The thread's report address goes with the request (`thread` in
`--asked-from`'s request), which a VM's sminos older than this ignores (its
thread then reports to the spawner's session).

`sminos halt <@address>` stops a background thread's process under its
lifecycle coordination (the wake lock a launch takes, `launch_hold`), confirmed
as `stop_background_turn` confirms a stop; its seat stays, and its next message
wakes it. `--own` (TaskStop's: the engine's classifier cannot judge a call its
hook answers, measured on 2.1.346) stops only a thread whose record names this
session as its spawner.
"""

import contextlib
import fcntl
import io
import json
import os
import re
import subprocess
import sys
import time
import types

import sminos

STORE = "spawns"
REQUEST_RE = re.compile(r"[0-9a-f]{16}")
SPAWN_MARK = "spawn_request"   # an outcome message's field: the request it answers
WITHIN = 5.0                   # seconds the call answers within by default (--within), from its start
KEPT = 7 * 86400               # a settled request's record is kept this long, then removed by the sweep
LOCK_FD = 3                    # the worker's `.lock`, the call's open file handed down at the spawn
STARTED, ACCEPTED, REFUSED, UNKNOWN = "started", "accepted", "refused", "unknown"
LOOK = ("before trying again, look: `sminos list` shows whether %(alias)s runs, and `sminos chat` its joined; nothing "
        "retries it")
LOOK_ON = ("before trying again, look: devcloud vm ssh %(vm)s -- sminos list shows whether %(alias)s runs there; "
           "nothing retries it")
NEW = "new"                    # `on` for isolation "remote": the VM driver's `spawn --on new`
VM_LIVE = ("running", "online")   # `devcloud vm ls`'s states of a host that answers: a provider's VM, an adopted one
LS_TIMEOUT = 60                # seconds `devcloud vm ls --json` is given (it asks every account's provider)


# ------------------------------------------------------------ the store


def store():
    path = os.path.join(sminos.root(), STORE)
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def path_of(rid, ext="json"):
    return os.path.join(store(), "%s.%s" % (rid, ext))


@contextlib.contextmanager
def transition():
    """The store's one lock: every decision about a request's answer is taken under it."""
    with open(os.path.join(store(), ".lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def read(rid):
    try:
        with open(path_of(rid)) as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def write(rec):
    path = path_of(rec["id"])
    tmp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(rec, f, sort_keys=True)
    os.replace(tmp, path)


def update(rid, fn):
    """fn(record) under the store's lock, the record written after; what fn returned. None for a record gone."""
    with transition():
        rec = read(rid)
        if rec is None:
            return None
        out = fn(rec)
        write(rec)
        return out


def hold(rid, ext):
    """A lock of the request's taken for the life of this process (its fd kept open, never inherited), or None
    when another process holds it."""
    fd = os.open(path_of(rid, ext), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def held(rid, ext):
    """Whether a live process holds that lock of the request."""
    fd = hold(rid, ext)
    if fd is None:
        return True
    os.close(fd)
    return False


def daemon_runs():
    """Whether this machine's `daemon run` holds its run lock."""
    try:
        d = sminos.daemon_module()
        return bool(d.held_by(d.run_lock_path()))
    except OSError:
        return False


def interactive(sid):
    """Whether the session runs as the engine's interactive kind (a terminal, the desk, an app's session), not as
    a background job: what a person attends, or a host keeps."""
    rec = sminos.running_now(sid)
    return isinstance(rec, dict) and str(rec.get("kind") or "") == "interactive"


# ------------------------------------------------------------ the call


def answer(outcome, code=0):
    """The call's one JSON line, and its exit."""
    print(json.dumps(outcome, sort_keys=True), flush=True)
    sys.exit(code)


def refuse(reason):
    answer({"outcome": REFUSED, "reason": reason}, sminos.EXIT_UNKNOWN)


def checked(fn, *args):
    """fn(*args), a die() inside it a refusal: the call answers its JSON line whatever stops it."""
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            return fn(*args)
    except SystemExit as e:
        refuse(said(err.getvalue(), e))


def said(text, e):
    """What a die() said: its `sminos: ` lines, else the exit's own words."""
    lines = [ln[len("sminos: "):] if ln.startswith("sminos: ") else ln for ln in text.strip().splitlines()]
    words = "; ".join(ln for ln in lines if ln.strip())
    return words or (e.code if isinstance(e.code, str) else "exit %s" % e.code)


def derive_alias(description):
    """An alias from a description: its words, lowercased, joined by `-`, at most 40 characters."""
    words = re.findall(r"[a-z0-9]+", (description or "").lower())
    alias = "-".join(words)[:40].strip("-")
    return alias or "thread"


def free_alias(alias, group):
    """`alias`, or the first of alias-2 … alias-9 no filled seat of the group holds (a derived name alone)."""
    taken = {s["alias"] for s in sminos.seats(group) if sminos.state(s) in sminos.FILLED}
    for candidate in [alias] + ["%s-%d" % (alias, n) for n in range(2, 10)]:
        if candidate not in taken:
            return candidate
    return alias


def loop_address(home, sid, agent):
    """The address the requesting loop is reached by: its subagent's agent address, else the session as a reply
    line names it (its short in its project, stable on any machine)."""
    if agent:
        return sminos.agent_address(home.id, sid, agent)
    return "@%s/%s" % (home.id, sid[:8])


def thread_address(home_id, project_id, alias):
    """The thread's address as SendMessage's `to` takes it: `@alias` in the requester's own project, else
    qualified by the thread's project id."""
    return "@%s" % alias if home_id and home_id == project_id else "@%s/%s" % (project_id or "", alias)


def reaching_address(home_id, project_id, alias, session, short):
    """thread_address where it reaches the new session alone (sminos.addresses_session, read as `say --to` reads
    it), else the project-qualified short the listing and the VM path hand out: spawn keeps an alias free among
    this machine's seats alone, while a tag also sees the project's other machines and its channels' members, so
    `@alias` may name two sessions, and a SendMessage or a TaskStop to it would be refused as ambiguous."""
    first = thread_address(home_id, project_id, alias)
    if not (project_id and short):
        return first
    sminos.forget_caches()   # the seat's `joined` was written by this process since its views were read
    return first if sminos.addresses_session(first, session) else "@%s/%s" % (project_id, short)


def devcloud_hosts():
    """devcloud's hosts as `devcloud vm ls --json` lists them ({name lowered: row}: a provider's VMs, adopted
    machines and the tailnet's devcloud nodes), or (None, why) where it could not be asked or did not answer."""
    where, path = sminos.threads_module().find_devcloud()
    if where is None:
        return None, "no devcloud CLI was found here (looked at: %s)" % path
    try:
        done = subprocess.run([path, "vm", "ls", "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=LS_TIMEOUT, env=sminos.sibling_module("sminos_on").child_env())
    except subprocess.TimeoutExpired:
        return None, "devcloud vm ls gave no answer within %d s" % LS_TIMEOUT
    except OSError as e:
        return None, "the devcloud at %s could not be run: %s" % (path, e.strerror or e)
    try:
        rows = json.loads(done.stdout).get("vms")
    except (ValueError, AttributeError):
        rows = None
    if not isinstance(rows, list):
        last = (done.stderr.strip().splitlines() or [""])[-1]
        return None, "devcloud vm ls answered no list (exit %d%s)" % (done.returncode, ": " + last if last else "")
    return {str(r["name"]).lower(): r for r in rows if isinstance(r, dict) and isinstance(r.get("name"), str)}, ""


def org_names():
    """The names (lowered: canonical) of the machines the org's directory lists, or (None, why)."""
    try:
        d = sminos.org_strictly()
    except sminos.PositionsUnread as e:
        return None, "the org's directory could not be read (%s)" % e
    if d is None:
        return None, "this machine holds no org directory yet (the endpoint sends it once the daemon connects)"
    return {m["name"].lower(): m["name"] for m in d["machines"] if isinstance(m, dict) and isinstance(m.get("name"), str)}, ""


def by_hand(machine):
    return ("start it there by hand: from a session on %(m)s (the Agent tool's sminos:thread, or sminos spawn in "
            "Bash), or from the desk's spawn on %(m)s" % {"m": machine})


def route_now(host, isolation):
    """Where the call's thread runs, as far as this machine's own files tell (B10's table): None for here, NEW
    for a new VM, else the machine to locate (locate, the worker's). What they refuse is refused here, before
    anything is accepted."""
    if host and isolation == "remote":
        refuse("a host named in subagent_type (sminos:thread@<machine>) and isolation \"remote\" name different "
               "places, and one of them is a new VM: give one of them")
    if isolation == "remote":
        if sminos.threads_module().find_devcloud()[0] is None:
            refuse("isolation \"remote\" opens a thread on a new devcloud VM, and devcloud is not installed here")
        return NEW
    if not host or sminos.is_self(host) or host.lower() == sminos.host_name().lower():
        return None
    if sminos.machine_retired(host):
        refuse("%s is retired in the org's directory (a deleted VM, or a machine whose enrollment was revoked): no "
               "thread starts there; sminos machines lists the org's machines" % host)
    if sminos.enrollment() is None:
        refuse("this machine is not enrolled in an org, so a thread starts on it alone: drop @%s" % host)
    if host.lower() == NEW:
        # The VM driver reads `--on new` as a VM to make: a machine of that name is never passed to it, and a new VM
        # is asked for by isolation "remote" alone.
        refuse("a machine named %s cannot be reached by name: the VM driver reads it as a new VM to make. A new VM is "
               "isolation \"remote\"" % host)
    names, _ = org_names()
    if names is not None and host.lower() not in names:
        refuse("no machine of the org is named %s: no thread was started; sminos machines lists the org's machines"
               % host)
    return names[host.lower()] if names is not None else host


def locate(host):
    """The worker's half of the route: (the VM's name, "") for a live devcloud VM, else ("", why it is refused):
    a VM that is not live, a machine of the org devcloud has no VM for (another Mac), or one nobody lists."""
    hosts, why = devcloud_hosts()
    row = (hosts or {}).get(host.lower())
    if row is not None:
        state = str(row.get("state") or "")
        if state in VM_LIVE:
            return row["name"], ""
        return "", ("%s is a devcloud VM that is not live (devcloud vm ls: %s), so no thread was started there; ask "
                    "again once devcloud vm ls shows it %s" % (row["name"], state or "no state", " or ".join(VM_LIVE)))
    names, unread = org_names()
    if names is not None and host.lower() in names:
        machine = names[host.lower()]
        if hosts is None:
            return "", ("%s is a machine of the org, and whether it is a devcloud VM could not be asked (%s), so no "
                        "thread was started. If it is a Mac: this version starts no thread on another Mac; %s"
                        % (machine, why, by_hand(machine)))
        return "", ("%s is a machine of the org that devcloud has no VM for, another Mac: this version starts no thread "
                    "on another Mac (a session opened there from here could not open its login keychain, which claude "
                    "needs), so none was started; %s" % (machine, by_hand(machine)))
    return "", ("no devcloud VM is named %s%s, and %s: no thread was started"
                % (host, "" if hosts is not None else " (or devcloud could not say: %s)" % why,
                   unread or "the org's directory does not list it"))


def driver_words(why):
    """A VM driver's refusal as the machine view says it: its own words, less the verb's prefix and its close."""
    why = why[len("spawn --on: "):] if why.startswith("spawn --on: ") else why
    return why.replace(": nothing was spawned", "").replace("; nothing was spawned", "")


def hosts_view(session=""):
    """The listing tool's machine view (B7, B10): ([row], [note]), each row {"machine", "start": whether a thread
    starts there from this session, "how": the Agent call's words for it, or "why" not}, by the routes the call
    takes: `route_now` and `locate` for the host, and the VM driver's own checks of this machine and of `session`
    before it asks devcloud for anything (sminos_on.route_refusal: a devcloud host, no enrollment, a session that is
    no member, whose project the enrollment does not carry or whose reach is not this machine's default, no devcloud
    or an old one). This machine always starts one. A live devcloud VM of the org's directory and a new VM start one
    where the driver would take the session; where it would not, they are listed unavailable in its words. Every other
    machine of the directory (retired, another Mac, a VM not live) and a devcloud host the directory does not list is
    told apart with why. devcloud is asked once (`vm ls`, seconds); where it cannot answer, a machine it might drive is
    said unknown, never guessed."""
    e = sminos.enrollment()
    me = e["machine"] if e else sminos.host_name()
    rows = [{"machine": me, "start": True, "how": 'this machine: subagent_type "sminos:thread"'}]
    barred = driver_words(sminos.sibling_module("sminos_on").route_refusal(session))
    new = {"machine": "(a new VM)", "start": not barred}
    if barred:
        new["why"] = 'isolation "remote" (a new devcloud VM): the VM driver refuses it here: %s' % barred
    else:
        new["how"] = ('isolation "remote": a new devcloud VM with this worktree\'s pushed branch, which costs money and '
                      'is kept until devcloud vm down; its outcome comes by message, minutes later')
    rows.append(new)
    if e is None:
        return rows, ["this machine is not enrolled in an org: a thread starts on it alone"]
    names, unread = org_names()
    where, _ = sminos.threads_module().find_devcloud()
    hosts, why = devcloud_hosts() if where is not None else (None, "devcloud is not installed here")
    notes = [] if names is not None else [unread]
    for low, name in sorted((names or {}).items()):
        if sminos.is_self(name) or low == me.lower():
            continue
        row = (hosts or {}).get(low)
        if sminos.machine_retired(name):
            rows.append({"machine": name, "start": False, "why": "retired in the org's directory"})
        elif low == NEW:
            rows.append({"machine": name, "start": False, "why": "the VM driver reads this name as a new VM to make"})
        elif row is not None and str(row.get("state") or "") in VM_LIVE and barred:
            rows.append({"machine": name, "start": False, "why": "devcloud VM, %s, but the VM driver refuses it here: %s"
                         % (row.get("state"), barred)})
        elif row is not None and str(row.get("state") or "") in VM_LIVE:
            rows.append({"machine": name, "start": True,
                         "how": 'devcloud VM, %s: subagent_type "sminos:thread@%s"' % (row.get("state"), name)})
        elif row is not None:
            rows.append({"machine": name, "start": False,
                         "why": "devcloud VM, not live (%s)" % (row.get("state") or "no state")})
        elif hosts is None:
            rows.append({"machine": name, "start": False,
                         "why": "not known whether it is a devcloud VM (%s); if it is a Mac, %s" % (why, by_hand(name))})
        else:
            rows.append({"machine": name, "start": False, "why": "another Mac: %s" % by_hand(name)})
    for low, row in sorted((hosts or {}).items()):
        if names is not None and low not in names:
            rows.append({"machine": row["name"], "start": False,
                         "why": "a devcloud host the org's directory does not list (%s)" % (row.get("state") or "?")})
    return rows, notes


def cmd_thread(a):
    """`spawn <alias> - --thread` (the module's header): the request accepted, its worker started, its outcome
    awaited until --within seconds from the call's start."""
    begun = time.time()
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sminos.UUID_RE.fullmatch(sid):
        refuse("a thread is a session's to start: name it by its whole id (CLAUDE_CODE_SESSION_ID); a call with no "
               "session is refused, never taken as the operator's")
    if a.host and a.isolation == "remote":
        route_now(a.host, a.isolation)   # refused before anything else is read
    if a.subagent and not sminos.AGENT_ID_RE.fullmatch(a.subagent):
        refuse("--subagent names a subagent by its id: %s" % a.subagent)
    if a.task == "":
        refuse("the thread's task is empty: give it on standard input")
    caller = sminos.caller_seat()
    home = checked(sminos.caller_project, caller)
    if home is None or sminos.member_row(home, sid) is None:
        refuse("this session is no member of a sminos project here, so a thread's messages could not reach it")
    runs = daemon_runs()
    if not runs and not interactive(sid):
        # A background session is reached when it is stopped by a wake, and an outcome told after the call by its
        # worker or, the worker dead, by the sweep: without the daemon a failed push is retried and a dead worker
        # swept by nothing (the next `--thread` call of this session alone).
        refuse("this session runs in the background and no sminos daemon runs on this machine, so an outcome told "
               "after the call, or a message that cannot be pushed at once, would wait for nothing to deliver it: "
               "start the daemon (sminos daemon install), or ask from an interactive session")
    route = route_now(a.host, a.isolation)
    cwd = checked(sminos.cwd_or_die, a.cwd or os.getcwd(), "spawn")
    alias = a.alias or free_alias(derive_alias(a.brief), checked(sminos.derive_group, cwd))
    if not sminos.valid_name(alias):
        refuse("bad alias: %s" % alias)
    if sminos.alias_refused(alias):
        refuse(sminos.alias_refused(alias))
    worktree = alias if a.isolation == "worktree" else a.worktree
    if not runs:
        duty(session=sid)   # this session's own requests alone; with a daemon, its tick sweeps them all
    rid = os.urandom(8).hex()
    rec = {"id": rid, "created": time.time(), "alias": alias, "task": a.task, "brief": a.brief, "model": a.model,
           "effort": a.effort, "worktree": worktree, "cwd": cwd, "session": sid, "agent": a.subagent or "",
           "project": home.id, "report_to": loop_address(home, sid, a.subagent), "answer": None,
           **({"on": NEW} if a.isolation == "remote" else {"host": route} if route is not None else {})}
    # Both locks before the record is there: a sweep never finds it unowned.
    waiting, owning = hold(rid, "wait"), hold(rid, "lock")
    write(rec)
    try:
        pid = start_worker(rid, cwd, owning)
    except OSError as e:
        pid = None
        settle(rid, {"outcome": REFUSED, "reason": "the launch's worker could not be started: %s" % e})
    finally:
        os.close(owning)   # the worker's now, held by its copy of the file
    deadline = begun + (WITHIN if a.within is None else a.within)
    while pid is not None:
        rec = read(rid) or {}
        if rec.get("outcome") is None and worker_ended(pid) and not held(rid, "lock"):
            settle(rid, unknown_outcome(rec, "the launch's process ended with no outcome (its output is in %s)"
                                        % path_of(rid, "log")))
            rec = read(rid) or {}
        if rec.get("outcome") is not None or time.time() >= deadline:
            break
        time.sleep(0.1)

    def decide(r):
        r["answer"] = "call" if r.get("outcome") is not None else "message"
        return r.get("outcome")
    outcome = update(rid, decide)
    os.close(waiting)   # the worker, if it waits on the decision, reads it now
    if outcome is None:
        answer({"outcome": ACCEPTED, "request": rid, "alias": alias})
    answer(outcome, 0 if outcome["outcome"] in (STARTED, UNKNOWN) else sminos.EXIT_UNKNOWN)


def start_worker(rid, cwd, lock):
    """The worker (`thread-worker <id>`), started by spawn_owner; its pid."""
    script = os.path.join(sminos.SCRIPT_DIR, "sminos.py")
    return spawn_owner(rid, cwd, lock, [sys.executable, "-B", script, "thread-worker", rid])


def spawn_owner(rid, cwd, lock, argv):
    """`argv` in a session of its own (so the call's end, or its abort, does not end it), its output to the
    request's log, and `lock` (the request's `.lock`, held) as its LOCK_FD: the lock is the process's from its
    start, before it runs a line; its pid."""
    log = path_of(rid, "log")
    src = fcntl.fcntl(lock, fcntl.F_DUPFD_CLOEXEC, 10)   # never LOCK_FD itself, which a dup2 would leave close-on-exec
    actions = [(os.POSIX_SPAWN_DUP2, src, LOCK_FD),
               (os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
               (os.POSIX_SPAWN_OPEN, 1, log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600),
               (os.POSIX_SPAWN_DUP2, 1, 2)]
    old = os.getcwd()
    os.chdir(cwd)
    try:
        return os.posix_spawn(argv[0], argv, dict(os.environ), file_actions=actions, setsid=True)
    finally:
        os.chdir(old)
        os.close(src)


def worker_ended(pid):
    """Whether the worker this process started has exited (reaped here: no zombie is left)."""
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return True
    return done == pid


# ------------------------------------------------------------ the worker


def cmd_thread_worker(a):
    """`thread-worker <id>`: the one spawn a request makes, its outcome recorded, then told by message unless the
    call answered it."""
    rid = a.request
    if not REQUEST_RE.fullmatch(rid) or owned_lock(rid) is None:
        return
    rec = read(rid)
    if rec is None or rec.get("outcome") is not None:
        return
    settle(rid, launch(rec))
    # The call may still be deciding: its decision is read once it has ended (it holds `.wait` while it lives).
    fd = os.open(path_of(rid, "wait"), os.O_WRONLY | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.close(fd)
    tell_if_owed(rid)


def owned_lock(rid):
    """The request's `.lock` this worker holds: the call's, handed down as LOCK_FD, else (a worker started by
    hand) taken now; None when another process holds it."""
    try:
        have, want = os.fstat(LOCK_FD), os.stat(path_of(rid, "lock"))
        if (have.st_dev, have.st_ino) == (want.st_dev, want.st_ino):
            return LOCK_FD
    except OSError:
        pass
    return hold(rid, "lock")


def report_of(rec):
    """spawn_fresh's `thread` for the request: the address to report to, and the subagent's agent address."""
    return {"by_agent": sminos.agent_address(rec["project"], rec["session"], rec["agent"]) if rec["agent"] else "",
            "report_to": rec["report_to"]}


def report_for(project_id, session, agent):
    """report_of's addresses for the requesting loop as a member of `project_id`: what the VM driver reads again
    before each try (sminos_on.thread_now), since the requester may move while a VM launch waits."""
    return {"by_agent": sminos.agent_address(project_id, session, agent) if agent else "",
            "report_to": sminos.agent_address(project_id, session, agent) if agent
            else "@%s/%s" % (project_id, session[:8])}


def launch(rec):
    """spawn_here for the request, as this session (the environment the call handed down), or the VM driver's
    spawn for one with `on` (launch_on): the outcome."""
    if rec.get("host"):
        vm, why = locate(rec["host"])
        if not why and vm.lower() == NEW:
            why = "a VM named %s cannot be reached by name: the VM driver reads it as a new VM to make" % vm
        if why:
            return {"outcome": REFUSED, "reason": why}
        return launch_on({**rec, "on": vm})
    if rec.get("on"):
        return launch_on(rec)
    a = types.SimpleNamespace(
        alias=rec["alias"], task=rec["task"], cwd=rec["cwd"], worktree=rec.get("worktree") or "", role=None,
        brief=rec.get("brief") or None, model=rec.get("model") or None, effort=rec.get("effort"), settings=None,
        wait=False, stamp=None, permission_mode="auto", channel=None)
    track = {}
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            done = sminos.spawn_here(a, track=track, thread=report_of(rec))
    except SystemExit as e:
        sys.stderr.write(out.getvalue() + err.getvalue())
        why = said(err.getvalue(), e)
        if track.get("launching"):
            return unknown_outcome(rec, why if not track.get("launched")
                                   else "its session was launched (job %s), and then: %s" % (track["launched"], why))
        return {"outcome": REFUSED, "reason": why}
    except Exception as e:  # noqa: BLE001 — whatever stopped it, the requester is told
        sys.stderr.write(out.getvalue() + err.getvalue() + "%s: %s\n" % (type(e).__name__, e))
        if track.get("launching"):
            return unknown_outcome(rec, "the spawn failed once its launch had begun: %s: %s" % (type(e).__name__, e))
        return {"outcome": REFUSED, "reason": "the spawn failed before anything was launched: %s: %s"
                % (type(e).__name__, e)}
    sys.stderr.write(out.getvalue() + err.getvalue())
    return {"outcome": STARTED, "alias": done["alias"],
            "address": reaching_address(rec["project"], done["project"].id if done["project"] is not None else "",
                                        done["alias"], done["session"], done["short"]),
            "session": done["session"], "short": done["short"],
            "project": done["project"].id if done["project"] is not None else "", "cwd": done["cwd"],
            "worktree": rec.get("worktree") or "", **({"note": done["note"]} if done.get("note") else {})}


class Tee(io.StringIO):
    """Standard error kept for the outcome's words and written through as it comes (the worker's log): a VM's
    launch takes minutes, and its log is where to look meanwhile."""

    def __init__(self, through):
        super().__init__()
        self.through = through

    def write(self, text):
        self.through.write(text)
        self.through.flush()
        return super().write(text)


def launch_on(rec):
    """The VM driver's spawn for the request (sminos_on.spawn_on, `--on <vm>` or `--on new`), as this session,
    every check of its own: `started` for a whole success it read, `unknown` for an outcome it says is not known,
    else `refused`, in its own words. The VM a `new` made is named in each."""
    on = sminos.sibling_module("sminos_on")
    a = types.SimpleNamespace(
        alias=rec["alias"], task=rec["task"], cwd="", worktree=rec.get("worktree") or "", role=None,
        brief=rec.get("brief") or None, model=rec.get("model") or None, effort=rec.get("effort"), settings=None,
        wait=False, stamp=None, permission_mode="auto", channel=None, on=rec["on"], vm_project=None,
        vm_confirmed=False, asked_from=None)
    track = {}
    err = Tee(sys.stderr)
    try:
        with contextlib.redirect_stderr(err):
            on.spawn_on(a, track=track, thread=dict(report_of(rec), refresh=lambda pid: report_for(
                pid, rec["session"], rec.get("agent") or "")))
        code = 0
    except SystemExit as e:
        code = e.code
    except Exception as e:  # noqa: BLE001 — whatever stopped it, the requester is told
        sys.stderr.write("%s: %s\n" % (type(e).__name__, e))
        track.setdefault("said", "the spawn failed: %s: %s" % (type(e).__name__, e))
        if track.get("reaching") or track.get("made"):
            track["unknown"] = True
        code = 1
    vm = track.get("made") or track.get("reaching")
    words = track.get("said") or on.said_last(err.getvalue())[1] or "it ended with exit %s" % code
    if track.get("spawned") is not None and code in (0, None):
        d = track["spawned"]
        pid, short, machine = d["project"]["id"], d["session"][:8], d["machine"]
        notes, out = [], {}
        why = d.get("not_carried")
        if why is not None and why != sminos.channels_module().CARRIAGE_UNREAD:
            # The driver's definite word: the VM's enrollment does not carry the project, so nothing it says leaves
            # it and nothing said here reaches it. No address is handed out.
            out["unreachable"] = ("%s filed it in its project %s, which %s's enrollment does not carry%s: it is not "
                                  "listed here, nothing said from here reaches it, and it cannot report to you"
                                  % (machine, d["project"]["name"], machine,
                                     " (%s)" % why if why in sminos.NOT_CARRIED_WORDS else ""))
        else:
            out["address"] = "@%s/%s" % (pid, short)
            notes.append("it is reachable once %s's events arrive here (sminos list --org shows it)" % machine)
            if why is not None:
                notes.append("whether %s's enrollment carries its project %s could not be read: what is said from "
                             "here may not reach it" % (machine, d["project"]["name"]))
        if track.get("made"):
            notes.append("the VM %s was made for it, is kept, and this session owns it: devcloud vm down %s ends it"
                         % (track["made"], track["made"]))
        return {"outcome": STARTED, "alias": d["alias"], "address": out.get("address", ""), "session": d["session"],
                "short": short, "project": pid, "cwd": d["cwd"], "worktree": rec.get("worktree") or "",
                "machine": machine, **({"unreachable": out["unreachable"]} if "unreachable" in out else {}),
                **({"note": "; ".join(notes)} if notes else {})}
    if track.get("unknown"):
        return {"outcome": UNKNOWN, "reason": words, "where": LOOK_ON % {"vm": vm, "alias": rec["alias"]} if vm
                else LOOK % {"alias": rec["alias"]}}
    return {"outcome": REFUSED, "reason": words}


def unknown_outcome(rec, reason):
    return {"outcome": UNKNOWN, "reason": reason, "where": LOOK % {"alias": rec.get("alias") or "the thread"}}


def settle(rid, outcome):
    """The request's outcome, recorded once (a later one is dropped), its task let go."""
    def put(r):
        if r.get("outcome") is None:
            r["outcome"] = outcome
            r["settled"] = time.time()
        r.pop("task", None)
    update(rid, put)


# ------------------------------------------------------------ the message


def outcome_text(rec):
    o = rec["outcome"]
    ref = "[sminos: thread request %s]" % rec["id"]
    if o["outcome"] == STARTED and not o.get("address"):
        return ("sminos: the thread you started with the Agent tool runs on %s (session %s), and %s. %s%s%s"
                % (o.get("machine") or "another machine", o["short"], o.get("unreachable") or "no address reaches it",
                   "Note: %s. " % o["note"] if o.get("note") else "", vm_stop(o) if o.get("machine") else "", ref))
    if o["outcome"] == STARTED:
        return ("sminos: the thread you started with the Agent tool runs: %(address)s (session %(short)s%(on)s). "
                "Reach it with SendMessage to \"%(address)s\". It reports to you by message; no completion notice will "
                "come. " % {**o, "on": " on %s" % o["machine"] if o.get("machine") else ""}) + (
                    "Note: %s. " % o["note"] if o.get("note") else "") + (vm_stop(o) if o.get("machine") else "") + ref
    if o["outcome"] == REFUSED:
        return "sminos: the thread \"%s\" you asked for with the Agent tool was not started: %s %s" % (
            rec["alias"], o["reason"], ref)
    return ("sminos: whether the thread \"%s\" you asked for with the Agent tool started is not known: %s. %s. %s"
            % (rec["alias"], o["reason"], o["where"][0].upper() + o["where"][1:], ref))


def vm_stop(o):
    """How a thread on a VM is stopped and ended there (TaskStop reaches only this machine's), as the call's own
    result says it (thread.tsx)."""
    return ("TaskStop does not reach a thread on %(m)s. To stop its process (its seat stays, and its next message "
            "wakes it): devcloud vm ssh %(m)s -- sminos halt @%(s)s. To end it for good: devcloud vm ssh %(m)s -- "
            "sminos retire %(s)s. " % {"m": o["machine"], "s": o["session"]})


def conversation_now(rec):
    """(project, member) the requesting conversation is in now, or (None, why): the member that is the request's
    session or continues it (its `former`: the same conversation going on in a successor, a /clear's), in the
    request's project or, after a move, in the one this machine holds it in now (sminos.agent_member). A seat
    refilled since holds a fresh session, which is no continuation: none."""
    home = sminos.known_project(rec["project"])
    tiers = ([home] if home is not None else []) + [p for p in sminos.org_scope() if home is None or p.id != home.id]
    got, why = sminos.guarded(sminos.agent_member, tiers, rec["session"])
    return got if got is not None else (None, why)


def told_in_log(rec, logs, sessions):
    """The outcome message already in one of `logs`, by its mark, written by one of `sessions` (the conversation's,
    its predecessors too): a teller cut short after the append, before a move or a /clear included."""
    for p in logs:
        for e in sminos.log_read(p):
            if e.get(SPAWN_MARK) == rec["id"] and sminos.writer_session(e["writer"]) in sessions:
                return e
    return None


def tell_if_owed(rid):
    """The outcome told by message, once, unless the call answered it; by the request's owner (the worker, or
    the sweep holding both locks). What became of it is noted as `told`; an append that failed is noted as
    `tell_error` and left owed, for the next sweep."""
    def claim(r):
        if r.get("outcome") is None or r.get("answer") == "call" or r.get("told") is not None:
            return False
        r["answer"] = "message"
        return True
    if update(rid, claim):
        result = tell(read(rid))

        def note(r):
            if "error" in result:
                r["tell_error"] = result["error"]
            else:
                r["told"] = result
                r.pop("tell_error", None)
        update(rid, note)


def tell(rec):
    """The outcome message appended as the requesting session, to its loop, and delivered: what became of it,
    {"event"} or {"refused"} for good, or {"error"} when it was not recorded (to be told again)."""
    # The conversation is resolved again here, whoever tells it and however late: the requester may have moved to
    # another project or gone on in a successor while the launch ran. It is told as the session that holds it now.
    dest, member = conversation_now(rec)
    home = sminos.known_project(rec["project"])
    sessions = {rec["session"]} | ({member.session, *member.former} if dest is not None else set())
    logs = list({p.id: p for p in (home, dest) if p is not None}.values())   # either may be gone; one log once
    e = told_in_log(rec, logs, sessions)
    if e is not None:
        return {"event": sminos.event_ref(e)}
    if dest is None:
        return {"refused": "the conversation of session %s is no member of any project here now (%s)"
                % (rec["session"][:8], member)}
    to = {"session": member.session, "alias": member.alias}
    text = outcome_text(rec)
    if rec.get("agent"):
        to["agent"] = rec["agent"]
        text = "%s\n%s" % (sminos.agent_label(rec["agent"]), text)
    try:
        [(e, _)] = sminos.say_appends(dest, member.session, "say", [to], text, None, member.alias,
                                      extra={SPAWN_MARK: rec["id"]})
    except Exception as err:  # noqa: BLE001 — not recorded: the sweep tells it again
        return {"error": "not recorded: %s: %s" % (type(err).__name__, err)}
    if e["seq"] is None or not member.local:
        sminos.nudge_daemon()
        return {"event": None, "owed": True}
    try:
        sminos.deliver_next(dest, member, due=True)
    except Exception:  # noqa: BLE001 — recorded: delivery is sminos's to retry, never re-told
        sminos.nudge_daemon()
    return {"event": sminos.event_ref(e)}


# ------------------------------------------------------------ the sweep


def duty(session=None):
    """Each request nobody owns (both its locks taken here, sweep_one): one with no outcome is settled not known
    (its worker died after the request was accepted; nothing launches it again), and one whose outcome is owed a
    message is told; a settled one past KEPT is removed. `session`: that session's requests alone. Never raises."""
    try:
        names = os.listdir(os.path.join(sminos.root(), STORE))   # not made here: a machine that never asked has none
    except OSError:
        return
    for name in names:
        rid, _, ext = name.partition(".")
        if ext != "json" or not REQUEST_RE.fullmatch(rid):
            continue
        try:
            sweep_one(rid, session)
        except Exception as e:  # noqa: BLE001 — one request's failure is not the sweep's
            sminos.daemon_log("spawn request %s: the sweep failed: %r" % (rid, e))


def sweep_one(rid, session=None):
    """One request swept by its owner for the time: both its locks taken without waiting (a request whose call or
    worker lives, or that another sweep holds, is left alone) and held through what is done to it."""
    rec = read(rid)
    if rec is None or (session is not None and rec.get("session") != session):
        return
    owning = hold(rid, "lock")
    if owning is None:
        return
    waiting = hold(rid, "wait")
    try:
        if waiting is None:
            return
        rec = read(rid)
        if rec is None:   # removed by a sweep before this one took the locks: the files this one made go too
            remove(rid)
            return
        if rec.get("outcome") is None:
            settle(rid, unknown_outcome(rec, "the launch was cut short after the request was accepted"))
            rec = read(rid) or rec
        if rec.get("answer") != "call" and rec.get("told") is None:   # else nothing to write: a tick rewrites nothing
            tell_if_owed(rid)
            rec = read(rid) or rec
        if rec.get("outcome") is not None and time.time() - float(rec.get("settled") or rec.get("created") or 0) > KEPT:
            if rec.get("answer") != "call" and rec.get("told") is None:
                sminos.daemon_log("spawn request %s: its outcome was never told (%s); its record removed after %d days"
                                  % (rid, rec.get("tell_error") or "not told", KEPT // 86400))
            remove(rid)
    finally:
        if waiting is not None:
            os.close(waiting)
        os.close(owning)


def remove(rid):
    for ext in ("json", "lock", "wait", "log"):
        with contextlib.suppress(OSError):
            os.unlink(path_of(rid, ext))


# ------------------------------------------------------------ halt


def cmd_halt(a):
    """`halt <@address> [--own]`: a background thread of this machine stopped (the module's header)."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if a.own and not sminos.UUID_RE.fullmatch(sid):
        sminos.die("halt --own is a session's: name it by its whole id (CLAUDE_CODE_SESSION_ID)")
    try:
        toks = sminos.parse_to(a.target)
    except ValueError as err:
        sminos.die("halt: %s" % err)
    tok = toks[0]
    if len(toks) != 1 or tok["kind"] != "tag" or sminos.is_all(tok):
        sminos.die("halt stops one thread: %s names %s" % (a.target, "a scope or the log" if tok["kind"] != "tag"
                                                           else "several sessions"))
    if tok.get("agent"):
        sminos.die("halt stops a thread, and %s names a subagent of a session: a subagent is stopped by its own "
                   "session" % tok["raw"])
    home = sminos.caller_scope()
    (where, _), entry, row = sminos.resolve_to_tag(home, tok)
    if where == "channel" or row is None:
        sminos.die("halt: name the thread by its project's tag (@<alias> or @<project>/<alias>), not a channel's",
                   sminos.EXIT_UNKNOWN)
    project, m = row
    ref = "%s (session %s)" % (m.alias, m.session[:8])
    if not m.local:
        sminos.die("%s runs on %s: a thread on another machine is stopped by that machine's sminos" % (ref, m.machine),
                   sminos.EXIT_UNKNOWN)
    if m.opened == "human" or sminos.opened_by_human(m.session):
        sminos.die("%s is a session its human opened: it is theirs to stop, never sminos's" % ref, sminos.EXIT_UNKNOWN)
    seat = next((s for s in sminos.seats() if s["current"] == m.session), None)
    t = sminos.threads_module().thread_of(m.session)
    if seat is None or t is None:
        sminos.die("%s is no thread sminos started: only a background session a seat holds is stopped" % ref,
                   sminos.EXIT_UNKNOWN)
    if a.own:
        spawner = (sminos.records_module().read(m.session) or {}).get("origin") or {}
        if spawner.get("spawnerSession") != sid:
            sminos.die("TaskStop stops a thread this session or one of its subagents started, and %s was not: stop it "
                       "with `sminos halt %s` in Bash, where the auto-mode classifier judges the call"
                       % (ref, tok["raw"]), sminos.EXIT_UNKNOWN)
    lock, why = sminos.launch_hold(t["thread"])
    if lock is None:
        sminos.die("%s was not stopped: %s" % (ref, sminos.wake_words(why)), sminos.EXIT_UNKNOWN)
    unknown = ("whether %s's process runs is not known: the engine's job list could not be read; %s. Look with "
               "`sminos list`, then ask again")
    try:
        rec = sminos.running_now(m.session)
        if rec is not None and rec.get("kind") and str(rec.get("kind")) != "bg":
            sminos.die("%s runs in a terminal: it is stopped there, never by sminos" % ref, sminos.EXIT_UNKNOWN)
        # E5's evidence, every signal read afresh under the wake lock: a job list that cannot be read is no evidence
        # the process is down, and a live idle job holds the session as a working one does.
        held, readable = sminos.process_holds(m.session)
        if not held:
            if not readable:
                sminos.die(unknown % (ref, "nothing was stopped"), 1)
            print("%s was stopped already: its seat stays, and its next message wakes it" % ref)
            return
        sminos.stop_background_turn(m.session, seat["short"], ref)
        held, readable = sminos.process_holds(m.session)
    except sminos.ResumeRefused as e:
        sminos.die(e.message, e.code)
    finally:
        lock.release()
    if held:
        sminos.die("%s was not confirmed stopped: its process still runs" % ref, 1)
    if not readable:
        sminos.die(unknown % (ref, "it was asked to stop, and whether it did is not known"), 1)
    print("stopped %s: its process is down; its seat stays, and its next message wakes it" % ref)
