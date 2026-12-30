#!/usr/bin/env python3
"""sminos_agent_threads — detached worker for `SpawnThread` (`sminos spawn --thread`),
fast-return two-phase acknowledgment (`sminos thread-ack`), recovery sweep (`duty`),
and environment listing (`sminos env`, backing `ListEnv`).

Design: docs/doperpowers/specs/2026-12-18-sminos-mod-tools-design.md (C1, C5, C10).

`sminos spawn --thread` accepts a thread launch before anything starts: it writes
`$SMINOS_HOME/spawns/<rid>.json` while holding both `<rid>.wait` and `<rid>.lock`,
hands `<rid>.lock` to a detached worker (`sminos thread-worker <rid>`, `setsid=True`,
`LOCK_FD = 3`) so tool cancellation or Esc never kills the launch, and waits up to
`--within` seconds (default 5s) for the outcome.

Two-phase fast-return settlement (prevents silent outcome loss on Esc/abort):
- If the launch fails with a definite pre-launch refusal inside `--within`, `answer`
  becomes `"call"` and the call prints `{"outcome": "refused", "reason": ...}` (exit 4).
- If the launch settles `started` or `unknown` inside `--within`, `answer` becomes
  `"pending-ack"` with `ack_deadline = now + ACK_GRACE_S`, and the call prints
  `{"outcome": "started"|"unknown", ..., "request": rid}` (exit 0). The mod immediately
  runs `sminos thread-ack <rid>` right before returning `{ result }`, flipping `answer`
  to `"call"`. If the tool call was aborted before `thread-ack`, the worker (or `duty()`
  in the daemon) observes `answer == "pending-ack"` past `ack_deadline`, transitions
  `answer` to `"message"`, and delivers the outcome once via `SPAWN_MARK`.
- If the launch does not settle inside `--within`, `answer` becomes `"message"`, the
  call prints `{"outcome": "accepted", "request": rid, "alias": alias}` (exit 0), and
  the worker (or `duty()` if the worker died) delivers the outcome once via `SPAWN_MARK`.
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
DIRECT_RE = re.compile(r"op-[a-zA-Z0-9_-]{16,128}")
SPAWN_MARK = sminos.SPAWN_MARK
WITHIN = 5.0                  # default --within wait in seconds
ACK_GRACE_S = 15.0            # seconds before unacknowledged pending-ack falls back to SPAWN_MARK message
KEPT = 7 * 86400              # settled records pruned after 7 days
LOCK_FD = 3                   # inherited lock fd for worker
STARTED, ACCEPTED, REFUSED, UNKNOWN = "started", "accepted", "refused", "unknown"
LOOK = ("before trying again, look: AgentRegistry (or `sminos list`) shows whether %(alias)s runs; nothing retries it")
LOOK_ON = 'AgentRegistry({ scope: "org" }) lists threads, not the outcome of this request'
LS_TIMEOUT = 60


def ack_grace():
    raw = os.environ.get("SMINOS_THREAD_ACK_GRACE")
    if not raw:
        return ACK_GRACE_S
    try:
        val = float(raw)
        return val if val > 0 else ACK_GRACE_S
    except ValueError:
        return ACK_GRACE_S


# ------------------------------------------------------------ the store


def store():
    path = os.path.join(sminos.root(), STORE)
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def path_of(rid, ext="json"):
    return os.path.join(store(), "%s.%s" % (rid, ext))


@contextlib.contextmanager
def transition():
    """The store's single lock serializing state transitions on request records."""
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
    sminos.write_json(path_of(rec["id"]), rec, durable=bool(rec.get("peer_op")))


def update(rid, fn):
    """Run fn(record) under the store lock and atomically persist the record."""
    with transition():
        rec = read(rid)
        if rec is None:
            return None
        out = fn(rec)
        write(rec)
        return out


def hold(rid, ext):
    """Acquire an exclusive non-blocking lock on `<rid>.<ext>`, or return None if held."""
    fd = os.open(path_of(rid, ext), os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def held(rid, ext):
    fd = hold(rid, ext)
    if fd is None:
        return True
    os.close(fd)
    return False


def daemon_runs():
    try:
        # daemon.held_by opens with a+: ListEnv must not create a daemon directory or lock.
        with open(os.path.join(sminos.root(), "daemon", "run.lock")) as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            return False
    except OSError:
        return False


def interactive(sid):
    rec = sminos.running_now(sid)
    return isinstance(rec, dict) and str(rec.get("kind") or "") == "interactive"


# ------------------------------------------------------------ formatting / helpers


def answer(outcome, code=0):
    print(json.dumps(outcome, sort_keys=True), flush=True)
    sys.exit(code)


def refuse(reason):
    answer({"outcome": REFUSED, "reason": reason}, sminos.EXIT_UNKNOWN)


def checked(fn, *args):
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            return fn(*args)
    except SystemExit as e:
        refuse(said(err.getvalue(), e))


def said(text, e):
    lines = [ln[len("sminos: "):] if ln.startswith("sminos: ") else ln for ln in text.strip().splitlines()]
    words = "; ".join(ln for ln in lines if ln.strip())
    return words or (e.code if isinstance(e.code, str) else "exit %s" % e.code)


def loop_address(home, sid, agent):
    """The unambiguous address that reaches the requesting loop."""
    if agent:
        return sminos.agent_address(home.id, sid, agent)
    return "@%s/%s" % (home.id, sid[:8])


def reaching_address(home_id, project_id, alias, session, short):
    """Use an alias when it reaches just this session, never a launcher's job id."""
    prefix = "@%s/" % project_id if project_id else "@"
    reserved = alias.lower() in sminos.RESERVED_MOD_ALIASES
    qual_reserved = alias.lower() in sminos.QUALIFIED_RESERVED_MOD_ALIASES
    sminos.forget_caches()
    if not qual_reserved and (project_id or not reserved):
        first = "@" + alias if home_id == project_id and not reserved else prefix + alias
        if sminos.addresses_session(first, session):
            return first
    brief = prefix + session[:8]
    return brief if sminos.addresses_session(brief, session) else prefix + session


# ------------------------------------------------------------ host routing & ListEnv (hub-only, Phase 3)


def org_names():
    """Return ({lower_name: canonical_name}, "") from the org directory, or (None, why)."""
    try:
        d = sminos.org_strictly()
    except sminos.PositionsUnread as e:
        return None, "the org's directory could not be read (%s)" % e
    if d is None:
        return None, "this machine holds no org directory yet (the endpoint sends it once the daemon connects)"
    return {m["name"].lower(): m["name"] for m in d["machines"] if isinstance(m, dict) and isinstance(m.get("name"), str)}, ""


def _peer_readiness(entry):
    """Evaluate whether an enriched `org.json` machine entry can accept `SpawnThread` over peer RL2 RPC.
    Returns (spawnable_bool, reason_or_empty)."""
    if entry.get("online") is not True:
        seen = entry.get("seen")
        return False, "offline%s" % (" (last seen %s)" % seen if seen else "")
    if entry.get("endpoint_peer_rpc") is not True:
        return False, "online — mawsd endpoint needs upgrade for peer RPC"
    if entry.get("sminos_peer_rpc") is not True:
        return False, "online — sminos daemon not connected or needs upgrade for peer RPC"
    if any(type(entry.get(k)) is not bool for k in ("read_only", "allow_peer_rpc", "owner_eligible")):
        return False, "online — peer RPC policy or owner eligibility is unknown"
    if entry.get("read_only") is not False:
        return False, "online — read-only policy"
    if entry.get("allow_peer_rpc") is not True:
        return False, "online — peer-rpc disabled by policy (`--peer-rpc off`)"
    if entry.get("owner_eligible") is not True:
        return False, "online — not owner-eligible"
    ceiling = entry.get("ceiling")
    modes = sminos.PERMISSION_MODES
    if not isinstance(ceiling, str) or ceiling not in modes or modes.index(ceiling) < modes.index("auto"):
        return False, "online — permission ceiling (%s) is below auto" % (ceiling or "unknown")
    ref = entry.get("ref")
    if not isinstance(ref, str) or not sminos.sibling_module("sminos_peer").PEER_REF_RE.fullmatch(ref):
        return False, "online — no machine ref in the org directory"
    return True, ""


def route_now(host):
    """Pre-worker host routing validation using local files only.
    Returns None for local spawn, or the canonical remote machine name."""
    if not host or sminos.is_self(host) or host.lower() == sminos.host_name().lower():
        return None
    if host.lower() == "new":
        refuse("SpawnThread does not create VMs: create and enroll a VM with `devcloud vm up --enroll` in Bash, "
               "then pass its name as `host`")
    if sminos.machine_retired(host):
        refuse("%s is retired in the org's directory (deleted VM or revoked enrollment): no thread starts there; "
               "call ListEnv to see available hosts" % host)
    if sminos.enrollment() is None:
        refuse("this machine is not enrolled in an org, so threads can only start locally: drop host \"%s\"" % host)
    names, unread = org_names()
    if names is None:
        refuse(unread)
    if host.lower() not in names:
        refuse("no machine in the org is named %s: no thread was started; call ListEnv to see available hosts" % host)
    return names[host.lower()]


def locate(host):
    """Recheck live hub presence & peer-RPC readiness in the worker before dialing."""
    peer = sminos.sibling_module("sminos_peer")
    org, stale = peer.local_org_fresh()
    if org is None:
        return "", stale
    low = host.lower()
    entry = next((m for m in org["machines"] if isinstance(m, dict) and str(m.get("name") or "").lower() == low), None)
    if entry is None:
        return "", "the org's directory does not list %s" % host
    if entry.get("retired") or sminos.machine_retired(entry["name"]):
        return "", "%s is retired in the org's directory" % entry["name"]
    ok, why = _peer_readiness(entry)
    if not ok:
        return "", "%s: %s; no thread was started" % (entry["name"], why)
    return entry["name"], ""


def driver_words(why):
    why = why[len("spawn --on: "):] if why.startswith("spawn --on: ") else why
    return why.replace(": nothing was spawned", "").replace("; nothing was spawned", "")


def caller_spawn_refusal(sid, *, home=..., runs=None):
    """Whether a spawn outcome could reach its caller. Reuse the launcher's own snapshot when provided."""
    if not sminos.UUID_RE.fullmatch(sid):
        return "SpawnThread requires a valid session (CLAUDE_CODE_SESSION_ID)"
    if home is ...:
        home = sminos.caller_project(sminos.caller_seat())
    member = sminos.member_row(home, sid) if home is not None else None
    if member is None:
        return "this session is not a member of a sminos project here, so spawn outcomes and replies could not reach it"
    _, refusal = sminos.stream_choice(home, sid, [{"session": sid, "alias": member.alias}], "spawn outcome")
    if refusal is not None:
        return refusal[0]
    if not (daemon_runs() if runs is None else runs) and not interactive(sid):
        return ("this session runs in the background and no sminos daemon runs on this machine, so an async spawn "
                "outcome could not be delivered: start the daemon (`sminos daemon install`), or spawn from an interactive session")
    return ""


def _usable_checkouts(entry):
    """The checkouts a machine's directory record lists that a spawn there
    could run in: none `missing` or `replaced`, and none under an engine
    config dir's `plugins/` (sminos_policy.install_shaped), which that
    machine's own known_checkouts never offers, whatever its endpoint still
    lists."""
    raw = entry.get("checkouts")
    if not isinstance(raw, list):
        return []
    install = sminos.sibling_module("sminos_policy").install_shaped
    out = []
    for item in raw:
        if isinstance(item, dict) and not item.get("state") and isinstance(item.get("path"), str) and item["path"] \
                and not install(item["path"]):
            out.append({
                "id": str(item.get("id") or item.get("project") or ""),
                "name": str(item.get("name") or ""),
                "path": item["path"],
            })
    return out


def hosts_view(session="", include_retired=False):
    """Build the environment & host availability table for `ListEnv` (`sminos env`)
    from live hub/endpoint presence alone (no `devcloud vm ls` subprocess, Spec C1).
    Returns (caller_info, rows, notes). Never includes a `(a new VM)` row."""
    peer = sminos.sibling_module("sminos_peer")
    e = sminos.enrollment()
    me = e["machine"] if e else sminos.host_name()
    cwd = os.getcwd()
    proj = sminos.caller_project(sminos.caller_seat()) if session else sminos.caller_project()
    chans = []
    if session and sminos.UUID_RE.fullmatch(session):
        chans = sminos.sibling_module("sminos_registry").active_channels(session)
    caller_info = {
        "machine": me,
        "org": e["org"] if e else "",
        "enrolled": e is not None,
        "project": proj.name if proj is not None else "",
        "project_id": proj.id if proj is not None else "",
        "cwd": cwd,
        "channels": chans,
    }
    caller_refused = caller_spawn_refusal(session, home=proj)
    rows = [{"machine": me, "start": not caller_refused, "local": True, "online": True,
             **({"why": caller_refused} if caller_refused else {"how": "this machine (SpawnThread without host)"})}]
    if e is None:
        return caller_info, rows, ["this machine is not enrolled in an org: threads can only start locally"]
    org, stale = peer.local_org_fresh()
    if org is None:
        try:
            org = sminos.org_strictly()
        except sminos.PositionsUnread:
            org = None
        if org is None:
            return caller_info, rows, [stale]
    barred = caller_refused or driver_words(peer.route_refusal(session))
    machines = sorted(
        (m for m in org["machines"] if isinstance(m, dict) and isinstance(m.get("name"), str)),
        key=lambda m: m["name"].lower(),
    )
    for m in machines:
        name = m["name"]
        if sminos.is_self(name) or name.lower() == me.lower():
            continue
        if m.get("retired") or sminos.machine_retired(name):
            if include_retired:
                rows.append({"machine": name, "start": False, "retired": True, "online": False,
                             "why": "retired in the org's directory"})
            continue
        checkouts = _usable_checkouts(m)
        ok, reason = (False, stale) if stale else _peer_readiness(m)
        match = next((c for c in checkouts if c["id"] == caller_info["project_id"]), None)
        checkout = ("declared checkout for %s: %s" % (proj.name, match["path"]) if match else
                    "no declared checkout for %s (checks ~/Developer/GitHub or pass explicit cwd)" % proj.name
                    ) if proj else ""
        base = {
            "machine": name,
            "ref": m.get("ref"),
            "online": not stale and bool(m.get("online")),
            "seen": m.get("seen"),
            "ceiling": m.get("ceiling"),
            "checkouts": checkouts, "checkout": checkout,
        }
        if not ok:
            rows.append({**base, "start": False, "why": reason})
        elif barred:
            rows.append({**base, "start": False,
                         "why": "online (peer-rpc ready), but remote spawn is refused for this session: %s" % barred})
        else:
            rows.append({**base, "start": True,
                         "how": 'online (peer-rpc ready, ceiling=%s): SpawnThread with host: "%s"' % (m["ceiling"], name)
                                + ("; " + checkout if checkout else "")})
    return caller_info, rows, [stale] if stale else []


def env_text(session="", include_retired=False):
    caller_info, rows, notes = hosts_view(session, include_retired=include_retired)
    out = []
    here_bits = ["machine: %s" % caller_info["machine"]]
    if caller_info["project"]:
        here_bits.append("project: %s" % caller_info["project"])
    if caller_info["org"]:
        here_bits.append("org: %s" % caller_info["org"])
    else:
        here_bits.append("not enrolled")
    if caller_info["channels"]:
        here_bits.append("channels: %s" % ", ".join("@" + c for c in caller_info["channels"]))
    out.append("Environment: " + " | ".join(here_bits))
    out.append("Spawnable hosts (SpawnThread):")
    width = max(len(r["machine"]) for r in rows)
    for r in rows:
        if r["start"]:
            out.append("  %s  %s" % (r["machine"].ljust(width), r["how"]))
            others = [c for c in r.get("checkouts", []) if c["id"] != caller_info["project_id"]]
            if others:
                summary = ", ".join("%s (%s)" % (c["name"] or c["id"], c["path"]) for c in others[:4])
                out.append("  %s    other declared checkouts: %s" % (" " * width, summary))
    rest = [r for r in rows if not r["start"]]
    if rest:
        out.append("Unavailable hosts:")
        for r in rest:
            out.append("  %s  %s" % (r["machine"].ljust(width), r["why"]))
    for n in notes:
        out.append("note: " + n)
    out.append("Cloud VMs: run `devcloud vm ls` to see stopped or un-enrolled VMs, or `devcloud vm up --enroll` to create one.")
    return "\n".join(out)


def cmd_env(a):
    """`sminos env [--include-retired] [--json]`: environment and host availability for ListEnv."""
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sminos.UUID_RE.fullmatch(sid):
        sminos.die("env: invalid CLAUDE_CODE_SESSION_ID", sminos.EXIT_USAGE)
    include_retired = bool(getattr(a, "include_retired", False))
    with sminos.no_reconcile():
        if getattr(a, "json", False):
            caller_info, rows, notes = hosts_view(sid, include_retired=include_retired)
            print(json.dumps({"caller": caller_info, "hosts": rows, "notes": notes}, indent=2))
            return
        print(env_text(sid, include_retired=include_retired))


# ------------------------------------------------------------ cmd_thread & thread-ack


def cmd_thread(a):
    """`sminos spawn --thread ...`: accept request, launch detached worker, wait up to --within."""
    begun = time.time()
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    home = checked(sminos.caller_project, sminos.caller_seat())
    runs = daemon_runs()
    refused = caller_spawn_refusal(sid, home=home, runs=runs)
    if refused:
        refuse(refused)
    if getattr(a, "subagent", None) and not sminos.AGENT_ID_RE.fullmatch(a.subagent):
        refuse("--subagent names a subagent by its id: %s" % a.subagent)
    if not (a.task or "").strip():
        refuse("the thread's prompt is empty")
    if getattr(a, "no_channel", False) and getattr(a, "channel", None):
        refuse("--channel and --no-channel cannot be combined")
    if getattr(a, "agent", None) and not sminos.valid_agent_name(a.agent):
        refuse("invalid agent %r (must start with a letter or digit; no spaces or leading '-')" % a.agent)
    route = route_now(getattr(a, "host", None))
    if route is not None:
        cwd = os.getcwd()
        remote_cwd = a.cwd or ""
        if remote_cwd and not (os.path.isabs(remote_cwd) or remote_cwd.startswith("~/")):
            refuse("--cwd for a remote host must be an absolute path or start with ~/")
    else:
        cwd = checked(sminos.cwd_or_die, a.cwd or os.getcwd(), "spawn")
        remote_cwd = ""
    group = checked(sminos.derive_group, cwd)
    alias = a.alias or sminos.auto_alias(a.brief, group=group, cwd=cwd)
    if not sminos.valid_name(alias):
        refuse("bad alias: %s" % alias)
    if sminos.alias_refused(alias):
        refuse(sminos.alias_refused(alias))
    if a.channel:
        # Validate explicit channel names up front so typos fail cleanly before accepting.
        checked(sminos.channels_module().for_spawn, list(a.channel), route is None)
    if not runs:
        duty()
    rid = os.urandom(8).hex()
    rec = {
        "id": rid,
        "created": time.time(),
        "alias": alias,
        "task": a.task,
        "brief": a.brief or "",
        "model": a.model or "",
        "effort": a.effort,
        "worktree": (alias if getattr(a, "worktree_auto", False) else (a.worktree or "")),
        "agent_type": a.agent or "",
        "channel": list(a.channel) if a.channel else None,
        "no_channel": bool(getattr(a, "no_channel", False)),
        "cwd": cwd,
        "remote_cwd": remote_cwd,
        "session": sid,
        "agent": getattr(a, "subagent", None) or "",
        "project": home.id,
        "report_to": loop_address(home, sid, getattr(a, "subagent", None) or ""),
        "answer": None,
        **({"host": route} if route is not None else {}),
    }
    waiting, owning = hold(rid, "wait"), hold(rid, "lock")
    write(rec)
    try:
        pid = start_worker(rid, cwd, owning)
    except OSError as e:
        pid = None
        settle(rid, {"outcome": REFUSED, "reason": "the launch worker could not be started: %s" % e})
    finally:
        os.close(owning)
    within = WITHIN if getattr(a, "within", None) is None else max(0.0, float(a.within))
    deadline = begun + within
    while pid is not None:
        rec = read(rid) or {}
        if rec.get("outcome") is None and worker_ended(pid) and not held(rid, "lock"):
            # Re-read under lock after worker exit + lock release so a peer_op persisted right before exit is never missed.
            rec = read(rid) or {}
            if rec.get("outcome") is not None:
                break
            if rec.get("peer_op"):
                break
            settle(rid, unknown_outcome(rec, "the launch process ended with no outcome (its output is in %s)"
                                        % path_of(rid, "log")))
            rec = read(rid) or {}
        if rec.get("outcome") is not None or time.time() >= deadline:
            break
        time.sleep(0.05)

    def decide(r):
        out = r.get("outcome")
        if out is None:
            r["answer"] = "message"
            return None
        if out.get("outcome") in (STARTED, UNKNOWN):
            r["answer"] = "pending-ack"
            r["ack_deadline"] = time.time() + ack_grace()
        else:
            r["answer"] = "call"
        return out

    outcome = update(rid, decide)
    os.close(waiting)
    if outcome is None:
        if (read(rid) or {}).get("peer_op"):
            sminos.nudge_daemon()
        answer({"outcome": ACCEPTED, "request": rid, "alias": alias})
    if outcome["outcome"] in (STARTED, UNKNOWN):
        answer({**outcome, "request": rid}, 0)
    answer(outcome, sminos.EXIT_UNKNOWN)


def cmd_thread_ack(a):
    """`sminos thread-ack <rid>`: confirm synchronous fast-return delivery from the mod."""
    rid = a.request
    if not REQUEST_RE.fullmatch(rid):
        sys.exit(sminos.EXIT_USAGE)

    def confirm(r):
        ans = r.get("answer")
        if ans == "pending-ack":
            r["answer"] = "call"
            r.pop("ack_deadline", None)
            return True
        return ans == "call"

    ok = update(rid, confirm)
    sys.exit(0 if ok else 1)


def start_worker(rid, cwd, lock):
    script = os.path.join(sminos.SCRIPT_DIR, "sminos.py")
    return spawn_owner(rid, cwd, lock, [sys.executable, "-B", script, "thread-worker", rid])


def spawn_owner(rid, cwd, lock, argv):
    """Spawn `argv` in its own session (`setsid=True`) inheriting `lock` on LOCK_FD."""
    log = path_of(rid, "log")
    src = fcntl.fcntl(lock, fcntl.F_DUPFD_CLOEXEC, 10)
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
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        return True
    return done == pid


# ------------------------------------------------------------ the worker


def cmd_thread_worker(a):
    """`sminos thread-worker <rid>`: run the launch, settle once, wait for decision/ack, deliver if owed."""
    rid = a.request
    if not REQUEST_RE.fullmatch(rid) or owned_lock(rid) is None:
        return
    rec = read(rid)
    if rec is None or rec.get("outcome") is not None:
        return
    settle(rid, launch(rec))
    fd = os.open(path_of(rid, "wait"), os.O_WRONLY | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.close(fd)
    # If the caller took fast-return `pending-ack`, wait briefly for `thread-ack` so an aborted
    # call falls back to SPAWN_MARK promptly even without a 60s daemon sweep (normal ack completes in <100ms).
    while True:
        cur = read(rid)
        if cur is None or cur.get("answer") != "pending-ack":
            break
        dl = float(cur.get("ack_deadline") or 0)
        if time.time() >= dl:
            break
        time.sleep(min(0.25, max(0.02, dl - time.time())))
    tell_if_owed(rid)


def owned_lock(rid):
    try:
        have, want = os.fstat(LOCK_FD), os.stat(path_of(rid, "lock"))
        if (have.st_dev, have.st_ino) == (want.st_dev, want.st_ino):
            return LOCK_FD
    except OSError:
        pass
    return hold(rid, "lock")


def report_of(rec):
    return {"by_agent": sminos.agent_address(rec["project"], rec["session"], rec["agent"]) if rec.get("agent") else "",
            "report_to": rec["report_to"]}


def placement_summary(placements, notes):
    names = []
    for placement in placements or ():
        name = sminos.sibling_module("sminos_registry").channel_name(placement["id"])
        state = placement["state"]
        if state == "applied":
            names.append(name)
        else:
            why = sminos.channels_module().placement_words(state, placement["why"])
            notes.append("channel placement in @%s %s: %s" % (name, state, why))
    return names


def launch(rec):
    if rec.get("peer_op"):
        return recover_launch(rec)
    if rec.get("host"):
        vm, why = locate(rec["host"])
        if why:
            return {"outcome": REFUSED, "reason": why}
        return launch_on({**rec, "on": vm})
    a = types.SimpleNamespace(
        alias=rec["alias"], task=rec["task"], cwd=rec["cwd"], worktree=rec.get("worktree") or "",
        brief=rec.get("brief") or None, model=rec.get("model") or None, effort=rec.get("effort"),
        settings=None, stamp=None, permission_mode="auto",
        channel=rec.get("channel") or None, no_channel=bool(rec.get("no_channel")),
        agent=rec.get("agent_type") or None)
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
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(out.getvalue() + err.getvalue() + "%s: %s\n" % (type(e).__name__, e))
        if track.get("launching"):
            return unknown_outcome(rec, "the spawn failed once its launch had begun: %s: %s" % (type(e).__name__, e))
        return {"outcome": REFUSED, "reason": "the spawn failed before anything was launched: %s: %s"
                % (type(e).__name__, e)}
    sys.stderr.write(out.getvalue() + err.getvalue())
    pid = done["project"].id if done["project"] is not None else ""
    notes = [done["note"]] if done.get("note") else []
    placed_names = placement_summary(done.get("channels"), notes)
    return {
        "outcome": STARTED,
        "alias": done["alias"],
        "address": reaching_address(rec["project"], pid, done["alias"], done["session"], done["short"]),
        "session": done["session"],
        "short": done["session"][:8],
        "project": pid,
        "cwd": done["cwd"],
        "worktree": rec.get("worktree") or "",
        **({"channels": placed_names} if placed_names else {}),
        **({"note": "; ".join(notes)} if notes else {}),
    }


class Tee(io.StringIO):
    def __init__(self, through):
        super().__init__()
        self.through = through

    def write(self, text):
        self.through.write(text)
        self.through.flush()
        return super().write(text)


def dispatched(rec, identity):
    # The sender pin belongs inside peer_op. Older sweepers call recover_peer_op(**peer_op);
    # the unknown keyword leaves the dispatch intact instead of querying as a new enrollment.
    return dict(rec, peer_op=dict(identity))


def direct_peer(name, args, project, session, identity, timeout):
    """The same journal and lock as SpawnThread, but no worker, prompt, ack or delivery.
    A separate name keeps older sweepers from taking a stop for a dead spawn worker."""
    peer = sminos.sibling_module("sminos_peer")
    rid = "op-" + identity["op_id"]
    if not DIRECT_RE.fullmatch(rid):
        sminos.die("invalid peer operation id", 1)
    lock = hold(rid, "lock")
    if lock is None:
        sminos.die("peer operation is already in progress", 1)
    try:
        if os.path.exists(path_of(rid)):
            sminos.die("operation already dispatched: sminos peer-result " + identity["op_id"], 1)
        rec = dispatched(dict(id=rid, created=time.time(), session=session, answer="call",
                              alias=args.get("alias", ""), project=project), identity)
        if name == "peer.stop":
            rec["stop"] = dict(session=args["session"], thread=args["thread"], project=project,
                               action="purge" if args.get("purge") else args["mode"])
        write(rec)
        answer = checked_answer(rec, peer._dispatch(name, args, project, session, identity, timeout))
        settle(rid, peer_outcome(rec, *answer))
        return answer
    finally:
        os.close(lock)


def checked_answer(rec, answer):
    ok, _, value = answer
    if not ok:
        return answer
    stop = rec.get("stop")
    if stop:
        purge = stop["action"] == "purge"
        if (value.get("mode") != ("retire" if purge else stop["action"]) or value.get("purged") is not purge
                or any(value.get(k) != stop[k] for k in ("session", "thread"))):
            return False, UNKNOWN, "the answer does not match the requested stop"
    elif not (isinstance(value.get("project"), dict) and value["project"].get("id")
              and all(isinstance(value.get(k), str) for k in ("alias", "session", "machine", "cwd"))
              and sminos.UUID_RE.fullmatch(value["session"])):
        return False, UNKNOWN, "the answer does not identify a spawned session"
    return answer


def peer_outcome(rec, ok, code, value):
    peer = sminos.sibling_module("sminos_peer")
    identity = rec["peer_op"]
    if ok:
        if rec.get("stop"):
            return {"outcome": "stopped"}
        return remote_started(rec, value)
    if code not in ("unknown", "interrupted"):
        return {"outcome": REFUSED, "reason": value}
    words = peer.unknown_words(identity["op_id"], identity["target_ref"], value)
    return {"outcome": UNKNOWN, "reason": words, "where": LOOK_ON}


def source_of(rec, local):
    if "source_ref" in rec["peer_op"]:
        return rec["peer_op"]["source_ref"]
    if "source_ref" in rec:
        return rec["source_ref"]
    # A pre-upgrade SpawnThread pinned only the target. If this machine enrolled since,
    # absence in the new sender's ledger could never prove that the old sender's op did not run.
    enrolled = sminos._ts_epoch(local.get("enrolled"))
    created = sminos._ts_epoch(rec["peer_op"].get("op_created"))
    return local.get("ref") if enrolled is not None and created is not None and enrolled <= created else None


def recover_launch(rec, *, wait=True):
    """A request with a durable dispatch identity can only be queried, never sent again."""
    peer = sminos.sibling_module("sminos_peer")
    source = source_of(rec, sminos.sibling_module("sminos_rl10").cutover() or {})
    if not source:
        return peer_outcome(rec, False, UNKNOWN, "the sending machine cannot be verified")
    answer = peer.recover_result(dict(rec["peer_op"], source_ref=source), rec["session"], wait=wait)
    return peer_outcome(rec, *checked_answer(rec, answer))


def launch_on(rec):
    if rec.get("peer_op"):
        return recover_launch(rec)

    def persist(identity):
        with transition():
            current = read(rec["id"])
            if not current or current.get("outcome") or current.get("peer_op"):
                raise RuntimeError("spawn request is absent, settled or already dispatched")
            write(dispatched(current, identity))

    peer = sminos.sibling_module("sminos_peer")
    implicit_channel = None
    if not rec.get("channel") and not rec.get("no_channel"):
        implicit_channel = sminos.resolve_default_channels(
            types.SimpleNamespace(channel=None, no_channel=False), rec["session"], here=False)
    a = types.SimpleNamespace(
        alias=rec["alias"], task=rec["task"], cwd=rec.get("remote_cwd") or "", worktree=rec.get("worktree") or "",
        brief=rec.get("brief") or None, model=rec.get("model") or None, effort=rec.get("effort"),
        settings=None, stamp=None, permission_mode="auto",
        channel=rec.get("channel") or None, no_channel=bool(rec.get("no_channel")),
        implicit_channel=implicit_channel, agent=rec.get("agent_type") or None,
        on=rec["on"])
    track = {}
    err = Tee(sys.stderr)
    try:
        with contextlib.redirect_stderr(err):
            peer.spawn_on(a, track=track, thread=report_of(rec), op_id="thread-" + rec["id"], on_dispatch=persist)
        code = 0
    except SystemExit as e:
        code = e.code
    except Exception as e:  # noqa: BLE001
        sys.stderr.write("%s: %s\n" % (type(e).__name__, e))
        track.setdefault("said", "the spawn failed: %s: %s" % (type(e).__name__, e))
        if track.get("reaching"):
            return recover_launch(read(rec["id"]))
        code = 1
    words = track.get("said") or peer.said_last(err.getvalue())[1] or "it ended with exit %s" % code
    if track.get("spawned") is not None and code in (0, None):
        return remote_started(rec, track["spawned"], track.get("target_ref"))
    if track.get("unknown"):
        return {"outcome": UNKNOWN, "reason": words, "where": LOOK_ON}
    return {"outcome": REFUSED, "reason": words}


def remote_started(rec, d, target_ref=None):
    pid, short, machine = d["project"]["id"], d["session"][:8], d["machine"]
    notes, out = [], {}
    placed_names = placement_summary(d.get("channels"), notes)
    if rec.get("channel") and d.get("channels") is None:
        notes.append("%s's sminos predates --channel placement; the requested channels were not applied" % machine)
    why = d.get("not_carried")
    if why is not None and why != sminos.channels_module().CARRIAGE_UNREAD:
        out["unreachable"] = ("%s filed it in its project %s, which %s's enrollment does not carry%s: it is not "
                              "listed here, nothing said from here reaches it, and it cannot report to you"
                              % (machine, d["project"]["name"], machine,
                                 " (%s)" % why if why in sminos.NOT_CARRIED_WORDS else ""))
    else:
        out["address"] = "@%s/%s" % (pid, short)
        notes.append("it is reachable once %s's events arrive here (AgentRegistry({ scope: \"org\" }) shows it)" % machine)
        if why is not None:
            notes.append("whether %s's enrollment carries its project %s could not be read: what is said from "
                         "here may not reach it" % (machine, d["project"]["name"]))
    return {
        "outcome": STARTED,
        "alias": d["alias"],
        "address": out.get("address", ""),
        "session": d["session"],
        "short": short,
        "project": pid,
        "cwd": d["cwd"],
        "worktree": rec.get("worktree") or "",
        "machine": machine,
        "machineRef": target_ref or (rec.get("peer_op") or {}).get("target_ref"),
        "thread": d.get("seat"),
        **({"channels": placed_names} if placed_names else {}),
        **({"unreachable": out["unreachable"]} if "unreachable" in out else {}),
        **({"note": "; ".join(notes)} if notes else {}),
    }


def unknown_outcome(rec, reason):
    return {"outcome": UNKNOWN, "reason": reason, "where": LOOK % {"alias": rec.get("alias") or "the thread"}}


def settle(rid, outcome):
    def put(r):
        if r.get("outcome") is None or (r.get("peer_op") and r["outcome"]["outcome"] == UNKNOWN
                                       and outcome["outcome"] != UNKNOWN):
            r["outcome"] = outcome
            r["settled"] = time.time()
        r.pop("task", None)
    update(rid, put)


def cmd_peer_result(a):
    """List this sender's own dispatches. Only a named one asks the target.
    A reader never races a live send to a tombstone or redelivers an earlier notice."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    local = sminos.sibling_module("sminos_rl10").cutover() or {}
    rows = []
    ids = ([a.op.removeprefix("thread-"), "op-" + a.op] if a.op else
           [n[:-5] for n in os.listdir(store()) if n.endswith(".json")])
    for rid in ids:
        if not (REQUEST_RE.fullmatch(rid) or DIRECT_RE.fullmatch(rid)):
            continue
        rec = read(rid)
        if not rec or rec.get("session") != session or not local.get("ref"):
            continue
        op = rec.get("peer_op")
        if not op or (a.op and op["op_id"] != a.op) or source_of(rec, local) != local["ref"]:
            continue
        if a.op and (rec.get("outcome") or {}).get("outcome") in (None, UNKNOWN):
            rec = refresh_peer(rid, rec)
        rows.append({"id": op["op_id"], "created": op["op_created"], "targetRef": op["target_ref"],
                     "action": "spawn", "alias": rec.get("alias", ""), "outcome": UNKNOWN,
                     **rec.get("stop", {}), **(rec.get("outcome") or {})})
    rows.sort(key=lambda r: r["created"], reverse=True)
    if a.json:
        print(json.dumps({"v": 1, "operations": rows}))
        return
    if not rows:
        print("No known result." if a.op else "No recent remote spawns or stops here.")
    for r in rows:
        detail = r.get("reason") or r.get("address") or r.get("unreachable")
        print("%s %s  %s %s on %s: %s%s" % (r["created"], r["id"], r["action"],
              r.get("alias") or r.get("session", ""), r.get("machine") or r["targetRef"], r["outcome"],
              " — " + detail if detail else ""))


def refresh_peer(rid, rec):
    lock = hold(rid, "lock")
    if lock is None:
        return rec
    try:
        current = read(rid)
        if not current or current.get("peer_op") != rec["peer_op"]:
            return rec
        if (current.get("outcome") or {}).get("outcome") not in (None, UNKNOWN):
            return current   # the sender settled just before we took its lock
        answer = recover_launch(current, wait=False)
        settle(rid, answer)
        return dict(current, outcome=answer)
    finally:
        os.close(lock)


# ------------------------------------------------------------ outcome message delivery


def outcome_text(rec):
    o = rec["outcome"]
    ref = "[sminos: thread request %s]" % rec["id"]
    if o["outcome"] == STARTED and o.get("address") and o.get("machineRef"):
        ref += "\n[sminos: started %s/%s]" % (o["machineRef"], o["session"])
    if o["outcome"] == STARTED and not o.get("address"):
        return ("sminos: the thread you started with SpawnThread runs on %s (session %s), and %s. %s%s%s"
                % (o.get("machine") or "another machine", o["short"], o.get("unreachable") or "no address reaches it",
                   "Note: %s. " % o["note"] if o.get("note") else "", vm_stop(o) if o.get("machine") else "", ref))
    if o["outcome"] == STARTED:
        return ("sminos: the thread you started with SpawnThread runs: %(address)s (session %(short)s%(on)s). "
                "Reach it with MessageAgent to \"%(address)s\". It reports to you by message; no completion notice will "
                "come. " % {**o, "on": " on %s" % o["machine"] if o.get("machine") else ""}) + (
                    "Note: %s. " % o["note"] if o.get("note") else "") + (vm_stop(o) if o.get("machine") else "") + ref
    if o["outcome"] == REFUSED:
        return "sminos: the thread \"%s\" you asked for with SpawnThread was not started: %s %s" % (
            rec["alias"], o["reason"], ref)
    return ("sminos: whether the thread \"%s\" you asked for with SpawnThread started is not known: %s. %s. %s"
            % (rec["alias"], o["reason"], o["where"][0].upper() + o["where"][1:], ref))


def vm_stop(o):
    addr = o.get("address") or ("@" + o["session"][:8])
    return ('StopThread reaches threads on %(m)s too: StopThread({ target: "%(a)s", mode: "halt" | "retire" }). '
            % {"m": o["machine"], "a": addr})


def conversation_now(rec, chain=None):
    """Resolve the requester and collect continuation ids for outcome recovery.

    A move can strand a continuation in the old project's log: the new
    project's member has no former ids from before the move. Follow only
    projected hand-offs (a session's own, unless it rejoined), never a
    thread replacement, and never follow one for a subagent.
    """
    home = sminos.known_project(rec["project"])
    tiers = ([home] if home is not None else []) + [p for p in sminos.org_scope() if home is None or p.id != home.id]
    follow = not rec.get("agent")
    if chain is None:
        chain = set()
    chain.add(rec["session"])
    pending = [rec["session"]]
    reason = "not listed in any local project"
    for sid in pending:
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err):
                got = sminos.agent_member(tiers, sid, follow_former=follow)
        except SystemExit as e:
            reason = said(err.getvalue(), e)
        else:
            if got is not None:
                return got
        if follow:
            for p in tiers:
                successor = sminos.view_of(p).info.get(sid, {}).get("to")
                if successor and successor not in chain:
                    chain.add(successor)
                    pending.append(successor)
    return None, reason


def outcome_logs(rec, dest):
    """Every possible append site, including a project the caller moved through between sweeps."""
    logs = {}
    event = rec.get("tell_event")
    recorded = [event["project"]] if event else []
    recorded.extend(rec.get("tell_logs", ()))
    for pid in dict.fromkeys(recorded):
        project = sminos.known_project(pid)
        if project is None:
            raise sminos.PositionsUnread("cannot check spawn outcome in project %s" % pid)
        logs[pid] = project
    home = sminos.known_project(rec["project"])
    if home is not None:
        logs[home.id] = home
    logs[dest.id] = dest
    return logs.values()


def told_in_log_strict(rec, logs, sessions):
    """An unread writer may hide an append. Unlike log_read, never infer absence from a partial read."""
    matches = []
    saved_writer = (rec.get("tell_event") or {}).get("writer", "").replace("/", ".") + ".jsonl"
    for p in logs:
        directory = os.path.join(p.home, "log")
        try:
            names = os.listdir(directory)
        except FileNotFoundError:
            continue
        except OSError as err:
            raise sminos.PositionsUnread("cannot list %s: %s" % (directory, err)) from err
        for name in sorted(names):
            if name.startswith(".") or not name.endswith(".jsonl"):
                continue
            # Reverse store_path's last separator; writer_session also recognizes
            # private audience streams (session~digest) before tell_event was saved.
            writer = "/".join(name[:-len(".jsonl")].rsplit(".", 1))
            if name != saved_writer and sminos.writer_session(writer) not in sessions:
                continue
            path = os.path.join(directory, name)
            try:
                with open(path, "rb") as f:
                    for n, line in enumerate(f, 1):
                        if not line.strip():
                            continue
                        e = sminos.parse_event(line)
                        if e is None:
                            raise sminos.PositionsUnread("invalid event in %s:%d" % (path, n))
                        if e.get(SPAWN_MARK) == rec["id"] and sminos.writer_session(e["writer"]) in sessions:
                            matches.append((p, e))
            except OSError as err:
                raise sminos.PositionsUnread("cannot read %s: %s" % (path, err)) from err
    return sorted(matches, key=lambda pair: pair[1]["ts"])


def append_outcome(rec, dest, member):
    """Persist the log before the append: a worker can die before it learns the event's sequence."""
    def save(**fields):
        def note(r):
            r.update(fields)
            return True
        if not update(rec["id"], note):
            raise sminos.PositionsUnread("cannot update spawn request %s" % rec["id"])
        rec.update(fields)

    to = {"session": member.session, "alias": member.alias}
    text = outcome_text(rec)
    if rec.get("agent"):
        to["agent"] = rec["agent"]
        text = "%s\n%s" % (sminos.agent_label(rec["agent"]), text)
    fields = {"from": member.alias, "to": [to], "text": text, SPAWN_MARK: rec["id"]}
    save(tell_logs=list(dict.fromkeys([*rec.get("tell_logs", ()), dest.id])))
    sminos.note_transcripts([member.session])
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            e = sminos.addressed_append(dest, member.session, [to], "say", fields, "spawn outcome")
    except SystemExit as exc:
        raise sminos.PositionsUnread(said(err.getvalue(), exc)) from exc
    save(tell_event={"project": dest.id, "writer": e["writer"], "seq": e["seq"]})
    return e


def tell_if_owed(rid):
    """Deliver the outcome via SPAWN_MARK once when owed (including expired pending-ack)."""
    def claim(r):
        if r.get("outcome") is None or r.get("told") is not None:
            return False
        ans = r.get("answer")
        if ans == "call":
            return False
        if ans == "pending-ack":
            if time.time() < float(r.get("ack_deadline") or 0):
                return False
        r["answer"] = "message"
        r.pop("ack_deadline", None)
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
    sessions = set()
    dest, member = conversation_now(rec, sessions)
    if dest is None:
        return {"error": "the conversation of session %s is not currently in a local project (%s)"
                % (rec["session"][:8], member)}
    sid = member.session
    sessions.add(sid)
    if not rec.get("agent"):
        sessions.update(member.former)
    try:
        saved = rec.get("tell_event")
        # append_outcome always persists its log before writing a message.
        matches = []
        if saved or rec.get("tell_logs"):
            matches = told_in_log_strict(rec, outcome_logs(rec, dest), sessions)
        if saved and not any(p.id == saved["project"] and e["writer"] == saved["writer"]
                             and (saved["seq"] is None or e["seq"] == saved["seq"]) for p, e in matches):
            if saved["seq"] is None:  # accepted into the writer's queue, not yet in the log
                sminos.nudge_daemon()
                return {"event": None, "owed": True}
            return {"error": "cannot find recorded spawn outcome in project %s" % saved["project"]}

        # Prefer the successor's own event if a previous sweep already transferred the outcome.
        for project, event in matches:
            if sminos.writer_session(event["writer"]) == sid:
                return deliver_outcome(project, member, event)
        for project, event in matches:
            # A continuation can settle without pushing; a crash can leave a push
            # unsettled. The transcript, not the old delivery prefix, proves arrival.
            old = sminos.writer_session(event["writer"])
            record = sminos.delivered_load_strict(project, sid)
            if sminos.carry_slot(old, event) in record:
                return deliver_outcome(project, member, event)
            if sminos.frame_landed(project, old, event):
                with contextlib.suppress(OSError, ValueError, sminos.PositionsUnread):
                    with sminos.flocked(sminos.project_path(project, "delivered", sminos.reader_key(old) + ".lock")):
                        record = sminos.delivered_load_strict(project, old)
                        first = sminos._first_owed(old, event["writer"], sminos.log_read(project), record)
                        if first and first["seq"] == event["seq"]:
                            sminos.delivered_settle(project, old, event["writer"], event["seq"])
                return {"event": sminos.event_ref(event)}
        event = append_outcome(rec, dest, member)
    except sminos.PositionsUnread as err:
        return {"error": str(err)}
    except OSError as err:
        return {"error": "cannot record spawn outcome: %s" % err}
    return deliver_outcome(dest, member, event)


def deliver_outcome(project, member, e):
    """Writer sequences and their settlements belong to the append log even after the requester moves."""
    if e["seq"] is None:
        sminos.nudge_daemon()
        return {"event": None, "owed": True}
    sid = member.session

    def owed():
        return sminos._owed([e], sid, sminos.delivered_load_strict(project, sid))

    try:
        outcome = None
        pending = owed()
        if pending:
            recipient = sminos.member_row(project, sid) or member
            if not recipient.local:
                sminos.nudge_daemon()
                return {"event": None, "owed": True}
            result = sminos.deliver_next(project, recipient, due=True)
            outcome = next((status for event, status in result.get("outcomes", [])
                            if (event["writer"], event["seq"]) == (e["writer"], e["seq"])), None)
            pending = owed()
        if not pending:
            # Another pass can settle it first; a retirement, unlike a move, can discard it instead.
            settled_elsewhere = outcome is None and not sminos.retired_for_push(project, sid, e)
            if outcome in sminos.PUSHED or settled_elsewhere or sminos.frame_landed(project, sid, e):
                return {"event": sminos.event_ref(e)}
    except sminos.PositionsUnread as err:
        return {"error": str(err)}
    except Exception:  # noqa: BLE001
        pass  # The sweep retries from the same log.
    sminos.nudge_daemon()
    return {"error": "outcome recorded as %s but delivery still pending" % sminos.event_ref(e)}


# ------------------------------------------------------------ recovery sweep


def duty(session=None):
    """Sweep unowned requests: recover dispatched peer operations, deliver owed messages
    (including unacknowledged `pending-ack` past `ack_deadline`), and prune after KEPT."""
    try:
        names = os.listdir(os.path.join(sminos.root(), STORE))
    except OSError:
        return
    for name in names:
        rid, _, ext = name.partition(".")
        if ext != "json" or not (REQUEST_RE.fullmatch(rid) or DIRECT_RE.fullmatch(rid)):
            continue
        try:
            sweep_one(rid, session)
        except Exception as e:  # noqa: BLE001
            sminos.daemon_log("spawn request %s: the sweep failed: %r" % (rid, e))


def sweep_one(rid, session=None):
    rec = read(rid)
    if rec is None or (session is not None and rec.get("session") != session):
        return
    if DIRECT_RE.fullmatch(rid):
        # These have no delivery duty, even when the sender died before a result.
        if time.time() - rec["created"] > KEPT and not held(rid, "lock"):
            remove(rid)
        return
    owning = hold(rid, "lock")
    if owning is None:
        return
    waiting = hold(rid, "wait")
    try:
        if waiting is None:
            return
        rec = read(rid)
        if rec is None:
            remove(rid)
            return
        if rec.get("outcome") is None:
            settle(rid, recover_launch(rec) if rec.get("peer_op") else
                   unknown_outcome(rec, "the launch was cut short after the request was accepted"))
            rec = read(rid) or rec
        ans = rec.get("answer")
        if ans != "call" and rec.get("told") is None:
            if ans != "pending-ack" or time.time() >= float(rec.get("ack_deadline") or 0):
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
