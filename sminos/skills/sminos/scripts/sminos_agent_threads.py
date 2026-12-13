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
import shutil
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
NOT_BUILT = ("a thread on another host is not built in this version: start it from a session on that host, or "
             "spawn it here")
LOOK = ("before trying again, look: `sminos list` shows whether %(alias)s runs, and `sminos chat` its joined; nothing "
        "retries it")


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


def thread_address(home, project, alias):
    """The thread's address as SendMessage's `to` takes it: `@alias` in the requester's own project, else
    qualified by the thread's project id."""
    return "@%s" % alias if home is not None and project is not None and home.id == project.id \
        else "@%s/%s" % (project.id if project is not None else "", alias)


def cmd_thread(a):
    """`spawn <alias> - --thread` (the module's header): the request accepted, its worker started, its outcome
    awaited until --within seconds from the call's start."""
    begun = time.time()
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sminos.UUID_RE.fullmatch(sid):
        refuse("a thread is a session's to start: name it by its whole id (CLAUDE_CODE_SESSION_ID); a call with no "
               "session is refused, never taken as the operator's")
    if a.host and a.isolation == "remote":
        refuse("a host named in subagent_type (sminos:thread@<machine>) and isolation \"remote\" name different "
               "places, and one of them is a new VM: give one of them")
    if a.isolation == "remote":
        refuse("isolation \"remote\" opens a thread on a new devcloud VM, %s" % (
            "and devcloud is not installed here" if not shutil.which("devcloud")
            else "which this version does not build yet: start one with sminos spawn --on new"))
    if a.host and not sminos.is_self(a.host):
        refuse("%s: %s" % (a.host, NOT_BUILT))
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
           "project": home.id, "report_to": loop_address(home, sid, a.subagent), "answer": None}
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


def launch(rec):
    """spawn_here for the request, as this session (the environment the call handed down): the outcome."""
    a = types.SimpleNamespace(
        alias=rec["alias"], task=rec["task"], cwd=rec["cwd"], worktree=rec.get("worktree") or "", role=None,
        brief=rec.get("brief") or None, model=rec.get("model") or None, effort=rec.get("effort"), settings=None,
        wait=False, stamp=None, permission_mode="auto", channel=None)
    track = {}
    out, err = io.StringIO(), io.StringIO()
    thread = {"by_agent": sminos.agent_address(rec["project"], rec["session"], rec["agent"]) if rec["agent"] else "",
              "report_to": rec["report_to"]}
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            done = sminos.spawn_here(a, track=track, thread=thread)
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
    home = sminos.known_project(rec["project"])
    return {"outcome": STARTED, "alias": done["alias"], "address": thread_address(home, done["project"], done["alias"]),
            "session": done["session"], "short": done["short"],
            "project": done["project"].id if done["project"] is not None else "", "cwd": done["cwd"],
            "worktree": rec.get("worktree") or "", **({"note": done["note"]} if done.get("note") else {})}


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
    if o["outcome"] == STARTED:
        return ("sminos: the thread you started with the Agent tool runs: %(address)s (session %(short)s). Reach it "
                "with SendMessage to \"%(address)s\". It reports to you by message; no completion notice will come. "
                % o) + ("Note: %s. " % o["note"] if o.get("note") else "") + ref
    if o["outcome"] == REFUSED:
        return "sminos: the thread \"%s\" you asked for with the Agent tool was not started: %s %s" % (
            rec["alias"], o["reason"], ref)
    return ("sminos: whether the thread \"%s\" you asked for with the Agent tool started is not known: %s. %s. %s"
            % (rec["alias"], o["reason"], o["where"][0].upper() + o["where"][1:], ref))


def told_in_log(dest, rec):
    """The outcome message already in the log, by its mark (a teller cut short after the append)."""
    for e in sminos.log_read(dest):
        if e.get(SPAWN_MARK) == rec["id"] and sminos.writer_session(e["writer"]) == rec["session"]:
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
    dest = sminos.known_project(rec["project"])
    if dest is None:
        return {"refused": "its project %s is no longer known here" % rec["project"]}
    e = told_in_log(dest, rec)
    if e is not None:
        return {"event": sminos.event_ref(e)}
    member = sminos.member_row(dest, rec["session"])
    if member is None:
        return {"refused": "session %s is no member of %s now" % (rec["session"][:8], dest.name)}
    to = {"session": rec["session"], "alias": member.alias}
    text = outcome_text(rec)
    if rec.get("agent"):
        to["agent"] = rec["agent"]
        text = "%s\n%s" % (sminos.agent_label(rec["agent"]), text)
    try:
        [(e, _)] = sminos.say_appends(dest, rec["session"], "say", [to], text, None, member.alias,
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
    try:
        rec = sminos.running_now(m.session)
        if rec is not None and rec.get("kind") and str(rec.get("kind")) != "bg":
            sminos.die("%s runs in a terminal: it is stopped there, never by sminos" % ref, sminos.EXIT_UNKNOWN)
        if rec is None and not any(sminos.background_job(r, m.session)
                                   and sminos.normalize_state(r) in ("working", "blocked")
                                   for r in sminos.agents_refresh() or []):
            print("%s was stopped already: its seat stays, and its next message wakes it" % ref)
            return
        sminos.stop_background_turn(m.session, seat["short"], ref)
    except sminos.ResumeRefused as e:
        sminos.die(e.message, e.code)
    finally:
        lock.release()
    if sminos.running_now(m.session) is not None:
        sminos.die("%s was not confirmed stopped: its process still runs" % ref, 1)
    print("stopped %s: its process is down; its seat stays, and its next message wakes it" % ref)
