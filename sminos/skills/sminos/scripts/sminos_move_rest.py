"""A working session brought to rest and stopped for its move, from outside it (docs/doperpowers/specs/2026-12-26-session-move-design.md,
D3; contract X3, the running session's half). The mover (sminos_move_worker) calls these; what holds the loops is the
session's own module (hooks/mods/move.tsx), asked over its bridge.

    facts(session)                      what the session is, and whether it can be brought to rest
    hold(session, op, to, ...)          the hold begun, answered at once
    state(session, op, seal_s=None)     how far it is; at rest: each loop, its commands and monitors
    release(session, op)                the hold let go
    stop(session, op, seal)             the engine ended, once at rest, without its own shutdown
    thaw(session, op)                   after a mover that died during `stop`: the session runs again, or the stop is finished

Each may be called again with the same answer, and raises Refused with one sentence where it cannot do its part.

Why the engine is not simply stopped (measured on 2.1.358): `claude stop` lets the engine shut down, which kills the
background commands of subagents and names them nowhere, and writes interruptions no one made. So the process is frozen
(SIGSTOP), the rows on disk are compared once more, the supervisor is told to stop the job, so that nothing starts it
again, and the process is ended (SIGKILL) before it can act on that. Its commands run on. What it would have ended itself
(monitors, MCP servers) is ended here, each by its name (sminos_move_process).
"""
import contextlib
import glob
import json
import os
import re
import shlex
import signal
import subprocess
import time

import sminos as S
import sminos_bridge as B
import sminos_control as C
import sminos_jobs as jobs
import sminos_move_process as P
import sminos_subagents as A
from sminos_move_process import Refused

MAIN = "main"
LEASE_S = 60
LIMIT_S = 600
SEAL_S = 90              # a stop: the freeze, the look at the rows, `claude stop` (STOP_S), the end
STOP_S = 30
TOLD_TRIES = 3           # how often the supervisor is told where its answer does not say
DRAWN_S = 3              # how long main's last rows get to reach the disk once the session is made to draw
HELPERS_S = 4            # how long what the engine started gets to end by itself, its pipes closed
# How the engine starts a shell command, a background one and a monitor's alike (2.1.358): what else is under it is a helper.
SHELL = "shell-snapshots/snapshot-"
AWAKE = "caffeinate -i -t "   # the engine's own, which says nothing to anybody
# The stand-in of a move for a child's report (sminos_move_gate.compose): nothing writes that report where it waits once the session left.
REPORT_WAIT = re.compile(r"sminos_move_follow\.py.{0,1000}?/commands/report-")
NOT_KNOWN = "No session matching"   # what `claude stop` says of a job the supervisor has not (2.1.358)
OUTPUT = re.compile(r"/tasks/([A-Za-z0-9_-]+)\.output$")
TAIL = 1 << 22
LOOK_S = 60              # how long one that has much to do is asked how it stands, or to go on: at a load of 200 more than 20 s went by without its word
TREE_S = 20              # how long a child that cannot be named is looked at again: one between two programs is another at the next look
MODEL_ROWS = ("user", "assistant")
SAID_ROWS = (*MODEL_ROWS, "queued_command", "compact_boundary")   # with what a loop was given on the way to its next request
# What a slash command leaves as rows of the person's: its output, before that its name, or nothing where a plugin ran it, and first one marked as meta.
DRAWN_ROW = re.compile(rb'"subtype":\s*"informational"[^\n]*this session is being moved to ')   # what move-state's `unwritten` writes (move.tsx)
OUTPUT_ROW = re.compile(r"\s*<local-command-(stdout|stderr)>.*</local-command-\1>\s*", re.S)
COMMAND_ROW = re.compile(r"\s*(\(no content\)|<local-command-caveat>.*</local-command-caveat>|<command-name>[^<]*</command-name>\s*"
                         r"<command-message>.*?</command-message>\s*(<command-args>.*</command-args>)?)?\s*", re.S)


# ------------------------------------------------------------------ the bridge

_DRAWN = {}   # {session: (its hold, how long its transcript was before the engine was made to write, None once it has)}


class Late(Refused):
    """The session gave no answer in time. It may have too much to do just now, and may yet do what it was asked."""


def ask(session, op, body, wait_ms=20000):
    """The answer (`result`) of a move op of the session's bridge."""
    try:
        r = C.post_command(B.endpoint(session), {"op": op, **body}, wait_ms=wait_ms)
    except C.Unanswered as e:
        raise Late("the session's bridge gave no answer to %s (%s)" % (op, e))
    if r is None:
        raise Refused("the session has no bridge: its sminos plugin or its function hooks are not loaded")
    status, out = r
    if status == 200 and isinstance(out, dict) and out.get("ok"):
        return out.get("result") or {}
    error = out.get("error") if isinstance(out, dict) else None
    if status == 504:
        raise Late("the session is too busy to answer: %s" % (error or "no answer in time"))
    if isinstance(error, str) and error.startswith("unknown op"):
        raise Refused("the session runs a sminos that cannot move it: it was started before the update")
    raise Refused("the session's bridge refused %s: %s" % (op, error or "status %s" % status))


def _asked(session, op, body):
    """An answer that says how each loop stands. A module loaded again in a session has seen nothing of main until its next
    step, and there is none for as long as it waits for its agents. Main's own record says then whether its turn is over: read
    anew each time, since the module keeps nothing of it, and of a held session only once it is all on disk."""
    got = ask(session, op, body, wait_ms=int(LOOK_S * 1000))
    main = next((v for v in got.get("loops") or () if v["id"] == MAIN), {})
    if main.get("state") != "unknown":
        return got
    path = _transcript(session)
    if op == "move-state" and not _is_drawn(session, (body["move"], got.get("since")), path) or not _is_over(path):
        return got
    return ask(session, op, {**body, "mainOver": True}, wait_ms=int(LOOK_S * 1000))


def _is_drawn(session, hold, path):
    """Whether what the engine kept back of main's rows has reached the disk since the hold began: the module makes it write a line,
    and that line comes after them."""
    if _DRAWN.get(session, ("", 0))[0] != hold:
        _DRAWN[session] = (hold, os.path.getsize(path))
    since = _DRAWN[session][1]
    if since is None:
        return True

    def is_there():
        with open(path, "rb") as f:
            f.seek(since)
            return DRAWN_ROW.search(f.read()) is not None
    if not is_there():
        ask(session, "move-state", {"move": hold[0], "unwritten": True}, wait_ms=int(LOOK_S * 1000))
        if not _until(is_there, DRAWN_S, 0.1):
            return False
    _DRAWN[session] = (hold, None)
    return True


def spoken(mm):
    """A transcript's rows, last first, without those a slash command left, which are nobody's words to the model: its output,
    and what stands right before that, its name and the engine's caveat, or the empty prompts of one that a plugin ran (2.1.358)."""
    ran = False
    for row, _ in A._rows_back(mm):
        kind = _kind(row)
        text = (row.get("message") or {}).get("content") if kind == "user" else None
        if kind == "local_command" or isinstance(text, str) and OUTPUT_ROW.fullmatch(text):
            ran = True
        elif ran and isinstance(text, str) and COMMAND_ROW.fullmatch(text):
            ran = not row.get("isMeta")   # its first row
        else:
            ran = ran and kind not in SAID_ROWS
            yield row


def _is_over(transcript):
    """Whether the last turn of a transcript is over: whole to its end, and nothing said after the row that the engine ends each
    turn with (2.1.358)."""
    mm = A._open_map(transcript)
    if mm is None:
        return False
    with contextlib.closing(mm):
        return mm[-1:] == b"\n" and next((k for k in map(_kind, spoken(mm)) if k == "turn_duration" or k in SAID_ROWS), None) == "turn_duration"


def look(session):
    """How the session stands (move-who), which changes nothing there: so one that is late is waited for longer, and asked again."""
    for n in (2, 1, 0):
        try:
            return _asked(session, "move-who", {})
        except Late:
            if not n:
                raise


# ------------------------------------------------------------------ processes


def _table():
    """{pid: (ppid, command)} of every process; the command None where one is there and its command could not be read."""
    if P.is_linux():
        return _proc_table()
    out = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,command="], capture_output=True, text=True, errors="replace").stdout
    table = {}
    for line in out.splitlines():
        f = line.split(None, 2)
        if len(f) >= 2 and f[0].isdigit() and f[1].isdigit():
            table[int(f[0])] = (int(f[1]), f[2] if len(f) > 2 else "")
    if os.getpid() not in table:
        raise Refused("the machine's processes could not be listed")
    return table


def _proc_table():
    """_table on Linux, where ps writes a command's line breaks, and in some locales its letters, as `?`. One that ended meanwhile is
    left out, and nothing else: of one of this user's whose parent cannot be read, it cannot be told whose child it is."""
    table = {}
    try:
        pids = [int(name) for name in os.listdir(P.PROC) if name.isdigit()]
    except OSError:
        pids = []
    for pid in pids:
        at = os.path.join(P.PROC, str(pid))
        try:
            with open(os.path.join(at, "stat"), errors="replace") as f:
                name, _, rest = f.read().partition("(")[2].rpartition(")")
            parent = int(rest.split()[1])
        except (FileNotFoundError, ProcessLookupError):
            continue
        except (OSError, ValueError, IndexError) as e:
            with contextlib.suppress(FileNotFoundError, ProcessLookupError):
                if os.stat(at).st_uid == os.getuid():
                    raise Refused("process %d could not be looked at (%s)" % (pid, e))
            continue
        try:
            with open(os.path.join(at, "cmdline"), "rb") as f:
                said = f.read().rstrip(b"\0").replace(b"\0", b" ").decode(errors="replace") or "[%s]" % name
        except (FileNotFoundError, ProcessLookupError):
            continue
        except OSError:
            said = None
        table[pid] = (parent, said)
    if os.getpid() not in table:
        raise Refused("the machine's processes could not be listed")
    return table


def _under(table, pid):
    """Every descendant of a process, nearest first."""
    kids = {}
    for p, (parent, _) in table.items():
        kids.setdefault(parent, []).append(p)
    out, line = [], list(kids.get(pid, ()))
    while line:
        p = line.pop(0)
        out.append(p)
        line += kids.get(p, ())
    return out


def _there(p, wait=0):
    """Whether a process runs, None where that cannot be told: for one that is then left alone, and named."""
    try:
        return P.runs(p, wait)
    except P.Unknown:
        return None


def _tree(engine):
    """(_table, {pid: start} of what runs under a process) for what is decided on that. Each child of its own is in it, by its name and its
    command, or this is Refused: one left out unseen would run on with nobody told. Further down a build starts and ends some all
    the time, and what cannot be named there is left out."""
    until, pause = time.monotonic() + TREE_S, 0.05
    while True:
        table, start, odd = _table(), {}, []
        names = {}
        for p in _under(table, engine["pid"]):
            with contextlib.suppress(P.Unknown):
                names[p] = P.name(p, 0)
        again = _table()   # a pid is named after its line was read, and may be another process's by then
        for p in _under(table, engine["pid"]):
            named, is_child = names.get(p, {}), table[p][0] == engine["pid"]
            if named and table[p][1] is not None and again.get(p) == table[p]:
                start[p] = named["start"]
            elif is_child and named is not None and not (named and _there(named) is False):
                odd.append(p)
        if not odd:
            break
        if time.monotonic() > until:
            raise Refused("a process of the session's (%d) could not be looked at" % odd[0])
        time.sleep(pause)
        pause = min(pause * 2, 1)
    if not P.runs(engine):   # what it left has another parent by now
        raise Refused("the session's process ended while it was looked at")
    return table, start


def _stdio(pids):
    """{pid: {0, 1, 2: (whether it is a unix socket, name)}}: what each process reads from and writes to."""
    found = {}
    if not pids:
        return found
    if P.is_linux():
        with contextlib.suppress(OSError):
            with open(os.path.join(P.PROC, "net", "unix")) as f:   # one to another machine, or a port, is no engine's
                local = {"socket:[%s]" % x[6] for x in map(str.split, f) if len(x) > 6}
            for pid in pids:
                for fd in (0, 1, 2):
                    with contextlib.suppress(OSError):
                        path = os.readlink(os.path.join(P.PROC, str(pid), "fd", str(fd))).removesuffix(" (deleted)")
                        found.setdefault(pid, {})[fd] = (path in local, path)
        return _seen(found, pids)
    out = subprocess.run(["lsof", "-nP", "-a", "-p", ",".join(map(str, pids)), "-d", "0,1,2", "-Fpftn"],
                         capture_output=True, text=True, errors="replace").stdout
    pid = fd = None
    kind = ""
    for line in out.splitlines():
        if line[:1] == "p":
            pid = int(line[1:])
        elif line[:1] == "f":
            fd, kind = int(line[1:]) if line[1:].isdigit() else None, ""
        elif line[:1] == "t":
            kind = line[1:]
        elif line[:1] == "n" and fd is not None:
            found.setdefault(pid, {})[fd] = (kind == "unix", line[1:])
    return _seen(found, pids)


def _seen(found, pids):
    """What the processes read from and write to, unless none of it could be seen of any that is there."""
    if not found and any(S.pid_alive(p) for p in pids):
        raise Refused("what the session's processes write to could not be looked at")
    return found


def _outputs(stdio):
    """{task: (pid, output path)} of the engine's background commands, told by what their output, or their errors, go to: a
    command may send either elsewhere."""
    found = {}
    for pid, fds in stdio.items():
        for fd in (1, 2):
            if fd in fds and (m := OUTPUT.search(fds[fd][1])):
                found.setdefault(m.group(1), (pid, fds[fd][1]))
    return found


def _engine_reads(fds):
    """Whether what a process says goes to the engine itself: a monitor's shell, an MCP server, the plugins' own processes. No
    background command's does (2.1.358: they write to files, and each such end is a socket)."""
    return any(fds.get(fd, (False, ""))[0] for fd in (1, 2))


# ------------------------------------------------------------------ the session


def who(session, wait=P.WAIT_S):
    """(the engine's record, the name of its process) of the process that has the session; None where it is established that none has it.
    Anything between is looked at again and then Unknown: a record that is being written, or that may mean another process."""
    def ask():
        rec = S.running_now(session)
        if rec is None and S.absent_now(session):
            return None
        named = P.of_record(rec) if rec else None
        if named is None:
            raise P.Unknown("whether a process has the session open cannot be told yet")
        return rec, named
    return P.asked(ask, wait)


def _job(session, rec):
    """(the job's short id, its state file, what it says) of a session the engine's supervisor runs, or (None, None, {})."""
    short = str(rec.get("jobId") or "") if rec else ""
    path = os.path.join(S.session_config_dir(session), "jobs", short or session[:8], "state.json")
    try:
        with open(path) as f:
            state = json.load(f)
    except (OSError, ValueError):
        return None, None, {}
    if not isinstance(state, dict) or session not in (state.get("sessionId"), state.get("resumeSessionId")):
        return None, None, {}
    return short or session[:8], path, state


class Unreadable(Refused):
    """Something is there and says nothing: to be asked for again, and never answered with what was known before."""


def _read(path):
    """A file of JSON; None where there is none. One that is there and cannot be read is asked for again, then
    Unreadable: it is no word that there was nothing."""
    for pause in (0.2, 1, 0):
        try:
            return S.json_at(path)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            why = e
        time.sleep(pause)
    raise Unreadable("%s cannot be read: %s" % (path, why))


def running(session):
    """What a stop now would leave running, and end, looked at while the session works, nothing held: {commands: [{task, loop,
    description, command, since (epoch seconds), pid}], monitors: [{task, loop, description, command}] (which end with the process), unknown:
    [{pid, command}] (which stay, followed by nothing)}. A call under way is in none. Refused where it cannot be told."""
    if who(session) is None:
        raise Refused("the session does not run")
    transcript, seen = _transcript(session), look(session).get("loops") or []
    agents = Agents(transcript)
    loops = [{"id": v["id"], "transcript": transcript if v["id"] == MAIN else agents.paths.get(v["id"])} for v in seen]
    got = _work(session, transcript, loops, agents, calls=[c.get("what") for v in seen for c in v.get("calls") or () if c.get("begun") and c.get("tool") == "Bash"])

    def since(pid):
        at = S._parse_lstart(S.read_proc_start(pid))
        return time.mktime(at) if at else None
    return {"commands": [{**{k: c[k] for k in ("task", "loop", "description", "command", "pid")}, "since": since(c["pid"])} for c in got["commands"]],
            "monitors": got["monitors"], "unknown": [{k: p[k] for k in ("pid", "command")} for p in got["unknown"]]}


def facts(session):
    """What a move needs to know of the session beforehand: {running, transcript, config, cwd, job: the supervisor's word on it (flags, provider env, name, state), who: what its bridge says (model, mode,
    override, launch), can_rest, why}. `can_rest` False says in `why` what is missing."""
    rec = (who(session) or [None])[0]
    transcript = S.transcript_now(session) or ""
    out = {"session": session, "running": bool(rec), "transcript": transcript, "config": S.session_config_dir(session),
           "cwd": (rec or {}).get("cwd") or "", "job": None, "who": None, "can_rest": False, "why": ""}
    if not rec:
        out["why"] = "the session does not run"
        return out
    short, _, state = _job(session, rec)
    if short:
        out["job"] = {"short": short, "state": state.get("state"), "flags": state.get("respawnFlags") or [],
                      "env": sorted((state.get("providerEnv") or {}).keys()), "name": state.get("name"),
                      "name_source": state.get("nameSource"), "cwd": state.get("cwd"), "engine": state.get("cliVersion")}
    try:
        out["who"] = look(session)
    except Refused as e:
        out["why"] = str(e)
        return out
    out["cwd"] = out["who"].get("cwd") or out["cwd"]
    out["transcript"] = out["who"].get("transcript") or out["transcript"]
    if not short:
        out["why"] = "the session is open in a terminal: send it to the background first"
    else:
        out["can_rest"] = True
    return out


def hold(session, op, to, limit_s=LIMIT_S, lease_s=LEASE_S):
    """The hold begun, or its lease renewed: a session nobody asks about for `lease_s` lets go by itself; a call that has
    begun is ended after `limit_s`. `to` is the machine's name, as the session reads it. Answers as state() does."""
    answer = ask(session, "move-rest", {"move": op, "to": to, "leaseMs": int(lease_s * 1000), "limitMs": int(limit_s * 1000)})
    return _shown(session, op, answer)


def state(session, op, lease_s=None, seal_s=None):
    """How far the session is on its way to rest, its lease renewed: {at_rest, waits_for, since, limit_at, stall_at, unread,
    caught, loops}; at rest also {commands, monitors, workflows, sealed_until}, `scheduled` (what stop() asks: each prompt the session has scheduled, `at` its next run), and `at_rest` holds only once every loop's
    last row is on disk. `seal_s`: the hold then stands that long whatever becomes of the lease (stop asks for it).

    A loop: {id, parent, depth, type, description, state, role: "work" (held in a turn) | "wait" (its turn is over, work of
    its own goes on) | "idle", last_row, on_disk, transcript, calls, unread, workflow?}. `unread`: what the loop was
    given and has not read, with its text. `scripts`: the code tool's that stand open and end with the process (move-rest.tsx)."""
    body = {"move": op}
    if lease_s is not None:
        body["leaseMs"] = int(lease_s * 1000)
    if seal_s is not None:
        body["sealMs"] = int(seal_s * 1000)
    out = _shown(session, op, _asked(session, "move-state", body))
    main = next((x for x in out["loops"] if x["id"] == MAIN), None)
    if main is None or main["on_disk"] or main["state"] not in ("held", "idle"):
        return out
    # The engine keeps main's last rows to itself until it draws the conversation again (2.1.358), which one held in the
    # middle of a turn may not do for as long as it is held: the module makes it.
    answer = ask(session, "move-state", {**body, "unwritten": True}, wait_ms=LOOK_S * 1000)
    _until(lambda: _holds(main["transcript"], main["last_row"]), DRAWN_S, 0.1)
    return _shown(session, op, answer)


def release(session, op):
    """Every loop goes on, and what was caught is given: {released}; a session that is not held, or gone, says False."""
    try:
        return {"released": bool(ask(session, "move-release", {"move": op}, wait_ms=LOOK_S * 1000).get("released"))}
    except Refused:
        if who(session) is None:
            return {"released": False}
        raise


def _transcript(session):
    path = S.transcript_now(session)
    if not path:
        raise Refused("the session's transcript was not found")
    return path


class Agents:
    """The subagents a transcript's folder holds, a workflow's included: each one's transcript, and its meta, read when
    asked for (a long session has thousands)."""

    def __init__(self, transcript):
        folder = glob.escape(os.path.join(transcript[:-len(".jsonl")], "subagents"))
        self.paths = {os.path.basename(p)[len("agent-"):-len(".jsonl")]: p
                      for p in glob.glob(os.path.join(folder, "agent-*.jsonl"))
                      + glob.glob(os.path.join(folder, "workflows", "*", "agent-*.jsonl"))}
        self._metas = {}

    def meta(self, agent):
        if agent not in self._metas:
            path = self.paths.get(agent)
            self._metas[agent] = (A.read_meta(path[:-len(".jsonl")] + ".meta.json") if path else None) or {}
        return self._metas[agent]

    def depth(self, agent, parent):
        depth = self.meta(agent).get("spawnDepth")
        if isinstance(depth, int) and depth > 0:
            return depth
        depth = 1
        while parent and parent != MAIN and depth < 32:
            depth, parent = depth + 1, self.meta(parent).get("parentAgentId")
        return depth


def _last(path):
    """The uuid of the last conversation row a transcript holds, None for none."""
    return next(_talk(path, MODEL_ROWS), None)


def _talk(path, kinds):
    """The uuids of a transcript's rows of these types, last first."""
    mm = A._open_map(path)
    if mm is not None:
        with contextlib.closing(mm):
            yield from (row["uuid"] for row, _ in A._rows_back(mm) if _kind(row) in kinds)


def _kind(row):
    """What a row is; of the engine's own additions, what it brings the loop and what a compaction left count beside what was said."""
    kind = row.get("type")
    return (row.get("attachment") or {}).get("type") if kind == "attachment" else row.get("subtype") if kind == "system" else kind


def _holds(path, uuid):
    """Whether a row of a transcript's end carries the uuid."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - TAIL))
            return b'"uuid":"%s"' % uuid.encode() in f.read()
    except OSError:
        return False


def _scheduled(session, jobs):
    """The prompts the session has scheduled, without the wakeup of a /loop: the mover puts that one back where the engine looks
    for it, and the engine says itself where its time has passed."""
    if not jobs:
        return []
    short, path, _ = _job(session, (who(session) or [None])[0])
    try:
        wakeup = S.json_at(os.path.join(os.path.dirname(path), ".pending-wakeup")).get("scheduledFor") if short else None
    except (OSError, ValueError, AttributeError):
        wakeup = None
    return [j for j in jobs if j["at"] != wakeup]


_SEEN = {}    # by session: the last row that says anything of each loop, as of the last answer that found it at rest


def _shown_rows(rest):
    return {x["id"]: next(_talk(x["transcript"], SAID_ROWS), None) for x in rest["loops"] if x["transcript"]}


def _shown(session, op, answer):
    transcript = _transcript(session)
    agents = Agents(transcript)
    loops, late = [], []
    for v in answer.get("loops") or []:
        meta, path = (agents.meta(v["id"]), agents.paths.get(v["id"])) if v["id"] != MAIN else ({}, transcript)
        parent = v.get("parent") or meta.get("parentAgentId")
        loop = {"id": v["id"], "parent": None if v["id"] == MAIN else parent or MAIN,
                "depth": 0 if v["id"] == MAIN else agents.depth(v["id"], parent), "type": v.get("type") or meta.get("agentType"),
                "description": v.get("description") or meta.get("description"), "state": v["state"],
                "role": {"held": "work", "waiting": "wait", "idle": "idle"}.get(v["state"], "work"),
                "calls": v.get("calls") or [], "unread": v.get("unread") or [], "transcript": path,
                "last_row": v.get("lastRow"), "named": v.get("lastRow")}
        if v.get("scripts"):
            loop["scripts"] = v["scripts"]
        if v.get("workflow"):
            loop["workflow"] = v["workflow"]
        if path is None:
            loop["on_disk"] = False
        elif loop["last_row"]:
            loop["on_disk"] = _holds(path, loop["last_row"])
        else:   # none kept since the module loaded: what is on disk is all there is
            loop["last_row"], loop["on_disk"] = _last(path), True
        if not loop["on_disk"]:
            late.append(v["id"])
        loops.append(loop)
    at_rest = bool(answer.get("isAtRest")) and not late
    _SEEN[session] = _shown_rows({"loops": loops}) if at_rest else None
    out = {"op": op, "session": session, "at_rest": at_rest, "now": answer.get("now"), "since": answer.get("since"),
           "limit_at": answer.get("limitAt"), "stall_at": answer.get("stallAt"), "sealed_until": answer.get("sealedUntil"),
           "waits_for": answer.get("waitsFor") or [], "unread": answer.get("unread") or [], "caught": answer.get("caught") or [],
           "scheduled": _scheduled(session, answer.get("scheduled") or []),
           "transcript": transcript, "loops": sorted(loops, key=lambda x: (x["depth"], x["id"]))}
    if late:
        out["waits_for"] = out["waits_for"] + [{"id": i, "state": "writing", "calls": []} for i in late]
    if at_rest:
        out.update(_work(session, transcript, out["loops"], agents, since=answer.get("since"), owners=answer.get("owners")))
        told = {(u["loop"], u.get("from")) for u in out["unread"] if u["kind"] == "notice"}
        out["unread"] += [u for u in out.pop("queued") if (u["loop"], u["from"]) not in told]
        out["finished"] = sorted(set(agents.paths) - {x["id"] for x in loops if x["state"] != "idle"})
    return out


def _work(session, transcript, loops, agents, since=None, calls=(), owners=None):
    """What the loops started that runs beside them: `commands` (left to run at the stop), `monitors` and `workflows`
    (which end with the process), and `queued`: a command's end the engine has queued and the loop has not read. And, of the
    engine's own children, `helpers`: those that are surely a monitor's or the engine's, ended at the stop; and `unknown`,
    those that are neither, which are left and named, with `lost`: the commands said to run that one of those may be.

    A command that stands for one an earlier move left on another machine goes by that one's task, and carries its order as
    `stands_for`. Which command runs is the process table's word, whose is the loops' transcripts'. One started from inside another
    tool's call, by a script, is no Bash call of any row's: it is the loop's that the module saw start it (`owners`: {task: loop}), else the
    one's whose result named its task (_named_in). A shell of the
    engine's that no output names is known by its text, and one that not even that tells is left to run as main's. `since` (ms): a command that ended after it
    and whose end no row of its loop shows is `queued` too. `calls`: how the commands of the calls under way begin, which are none of these."""
    got = who(session)
    if got is None:
        raise Refused("the session's process is gone")
    rec, engine = got
    table, start = _tree(engine)
    kids = [p for p in start if table[p][0] == engine["pid"]]
    stdio = _stdio(kids)
    running = _outputs({p: stdio.get(p, {}) for p in kids})
    told = {pid for pid, _ in running.values()}
    # `helpers`: surely the engine's own, or a monitor's: what it says goes to the engine, or it is known by name.
    helpers = [p for p in kids if p not in told and (_engine_reads(stdio.get(p, {})) or table[p][1].startswith(AWAKE))]
    shells = [p for p in kids if SHELL in table[p][1] and p not in told and p not in helpers]
    each = list(shells)
    main = A.LoopStops(transcript).reach(0)
    commands, monitors, queued, owned, lost = [], [], [], set(), []
    for task, (loop, order) in _stand_ins(session).items():   # no row of the agent's tells of these: the module started them
        if task in running:
            owned.add(task)
            pid, output = running[task]
            if order.get("kind") != "command":
                helpers.append(pid)
            else:   # known to the agent as the command it stands for
                commands.append({"task": order["task"], "loop": loop, "description": order.get("description") or "", "command": order.get("command") or "",
                                 "output": output, "pid": pid, "start": start[pid], "stands_for": order})

    def shell_of(command, alone=False):
        """The shell among those no output names that runs this text and no more, taken from them; `alone`: only where one does."""
        found = [p for p in shells if _runs_text(table[p][1], command)]
        if not found or alone and sum(_runs_text(table[p][1], command) for p in each) > 1:
            return None
        shells.remove(found[0])
        return found[0]

    def look(agent, path):
        ledger = A.LoopLedger(path).read()
        for j in ledger.jobs_body(True) if ledger is not None else ():
            task = j["taskId"]
            about = {"task": task, "loop": agent, "description": j["description"] or "", "command": j.get("command") or ""}
            if REPORT_WAIT.search(about["command"]):   # an earlier move's: the next taking up makes those that are needed
                if task in running or j["status"] == "running":
                    if task not in owned:
                        helpers.append(running[task][0] if task in running else shell_of(about["command"]))
                    owned.add(task)
                continue
            if j["kind"] == "monitor":
                if j["status"] == "running" and not main.ended(task, True) and task not in owned:
                    owned.add(task)
                    monitors.append(about)
                    # One that sends its own output elsewhere: where it might be a command of the same text, neither is ended.
                    if task in running:
                        helpers.append(running[task][0])
                    elif not any(_runs_text(table[p][1], about["command"]) for p in helpers if p):
                        helpers.append(shell_of(about["command"], alone=True))
            elif task in running and task not in owned:
                owned.add(task)
                pid, output = running[task]
                commands.append({**about, "output": output, "pid": pid, "start": start[pid]})
            elif task not in owned and (j["status"] == "running" or since is not None and (A._epoch(j.get("endedAt")) or 0) * 1000 >= since) \
                    and (said := _ended_unread(transcript, task, path)):
                owned.add(task)
                queued.append({"loop": agent, "kind": "notice", "text": said, "from": task})
            elif j["status"] == "running" and task not in owned and (pid := shell_of(about["command"])):
                owned.add(task)
                commands.append({**about, "output": "", "pid": pid, "start": start[pid]})
            elif j["status"] == "running" and task not in owned:
                owned.add(task)
                lost.append(about)
    alive = {x["id"]: x["transcript"] for x in loops if x["transcript"]}
    for agent, path in alive.items():
        look(agent, path)
    ended = {}
    if set(running) - owned:   # one a finished agent left running
        born = S.process_started(rec) or 0
        for agent, path in agents.paths.items():
            with contextlib.suppress(OSError):
                if agent not in alive and os.stat(path).st_mtime >= born:
                    ended[agent] = path
                    look(agent, path)
    whose = {t: loop for t, loop in (owners or {}).items() if loop == MAIN or loop in agents.paths}
    whose = {**_named_in(set(running) - owned - set(whose), {**alive, **ended}), **whose}
    called = {p for p in told | set(shells) if any(_runs_text(table[p][1], c, True) for c in calls)}
    for task in set(running) - owned:
        pid, output = running[task]
        if pid in called:
            continue
        if REPORT_WAIT.search(table[pid][1]):
            helpers.append(pid)
            continue
        commands.append({"task": task, "loop": whose.get(task, MAIN), "description": "", "command": _ran(table[pid][1]),
                         "output": output, "pid": pid, "start": start[pid]})
    for pid in set(shells) - called:
        commands.append({"task": "pid-%d" % pid, "loop": MAIN, "description": "", "command": _ran(table[pid][1]),
                         "output": "", "pid": pid, "start": start[pid]})
    def brief(pids):
        return [{"pid": p, "start": start[p], "command": _name(table[p][1])} for p in sorted(p for p in pids if p)]
    known = {c["pid"] for c in commands} | set(helpers) | called
    unknown = brief(set(kids) - known)
    runs_ = {}
    for x in loops:
        if x.get("workflow"):
            runs_.setdefault(x["workflow"], []).append(x["id"])
    return {"commands": sorted(commands, key=lambda c: c["task"]), "monitors": monitors, "queued": queued,
            "helpers": brief(set(helpers)), "unknown": unknown, "lost": lost if unknown else [],
            "workflows": [{"run": r, "agents": sorted(a)} for r, a in sorted(runs_.items())]}


def _named_in(tasks, paths):
    """{task: loop} of the loops (`paths`: {loop: transcript}) one of whose calls was answered with the task's id, the first to be where
    several were: the id is made as the command starts, so whoever read of it later was told of it, or listed it."""
    found = {}
    for loop, path in paths.items() if tasks else ():
        mm = A._open_map(path)
        if mm is None:
            continue
        with contextlib.closing(mm):
            for task in tasks:
                word = re.compile(r"(?<![\w-])%s(?![\w-])" % re.escape(task))
                for span in A._lines_holding(mm, task.encode()):
                    row = A._row(mm, span) or {}
                    content = (row.get("message") or {}).get("content") if row.get("type") == "user" else None
                    if any(isinstance(b, dict) and b.get("type") == "tool_result" and word.search(jobs._text(b.get("content")))
                           for b in (content if isinstance(content, list) else ())):
                        found[task] = min(found.get(task, ("~", "")), (row.get("timestamp") or "~", loop))
                        break
    return {task: loop for task, (_, loop) in found.items()}


def _stand_ins(session):
    """{the engine's id: (loop, order)} of what an earlier move of the session started for its loops here (sminos_move_gate); the order's
    `end` is where its stand-in leaves how the command ended."""
    folder, out = os.path.join(S.root(), "gate", session), {}
    for task, c in ((_read(os.path.join(folder, "revival.json")) or {}).get("commands") or {}).items():
        order = _read(os.path.join(folder, "commands", task + ".json")) if c.get("id") else None
        if order:
            out[c["id"]] = (c.get("loop") or MAIN, {**order, "end": os.path.join(folder, "ends", task + ".json")})
    return out


def _plain(text):
    """A command's text without what quoting it adds, a listing's word for a line break (\\012) with it."""
    return re.sub(r"\\01[12]|[\\'\"\s]+", "", text or "")


def _runs_text(shell, command, is_part=False):
    """Whether a shell of the engine's runs this command and no other (`is_part`: one that begins so), told by the text it was given (2.1.358): what readies
    the shell, `eval` and the command quoted, and where the shell stands then written to a file."""
    _, found, rest = shell.partition(" && eval ")
    text = rest.rpartition(" && pwd -P >| ")[0]
    if is_part:
        return bool(found and _plain(command)) and _plain(text).startswith(_plain(command))
    return bool(found and _plain(command)) and _plain(command) in (_plain(text), _plain(text.removesuffix(" < /dev/null")))


def _ran(shell):
    """What a shell of the engine's was given to run, as it was written, for a command no row tells of; of any other the end of its line."""
    _, found, rest = shell.partition(" && eval ")
    text = rest.rpartition(" && pwd -P >| ")[0].removesuffix(" < /dev/null").replace("\\012", "\n")
    with contextlib.suppress(ValueError):
        words = shlex.split(text)
        if found and len(words) == 1:
            return words[0]
    return shell[-300:]


def _ended_unread(transcript, task, own):
    """The engine's queued word that a task ended (main's transcript has it) where no row of its loop's transcript, `own`,
    brought it to the loop; "" for none."""
    said, needle = "", b"<task-id>%s</task-id>" % task.encode()
    for path in dict.fromkeys((transcript, own)):
        mm = A._open_map(path)
        if mm is None:
            continue
        with contextlib.closing(mm):
            for span in A._lines_holding(mm, needle):
                row = S._record(mm[span[0]:span[1]]) or {}
                if path == own and row.get("type") in ("user", "attachment") and _is_end(json.dumps(row), task):
                    return ""
                queued = jobs.queued_notice(row)
                said = queued if queued and _is_end(queued, task) else said
    return said


def _is_end(text, task):
    """Whether a notice in the text says that the task ended, and not only what a monitor saw."""
    return any("<task-id>%s</task-id>" % task in n and "<status>" in n for n in re.findall(r"<task-notification>.*?</task-notification>", text, re.S))


# ------------------------------------------------------------------ the stop


def _note_path(op):
    return os.path.join(S.root(), "moves", op, "rest", "stop.json")


def _caught(op, known, answered):
    """What reached the engine during the hold: what the last answer, at `answered`, named, and what the module kept on disk
    since. Older words on disk that it did not name were given before."""
    kept = _read(os.path.join(os.path.dirname(_note_path(op)), "caught.json"))
    return known + [c for c in kept if isinstance(c, dict) and c not in known and (c.get("at") or 0) >= answered] if isinstance(kept, list) else known


def _note(session, op):
    note = _read(_note_path(op))
    if note is None:
        return {}
    if note.get("session") != session:
        raise Refused("move %s is another session's" % op)
    return note


def _keep(op, note):
    os.makedirs(os.path.dirname(_note_path(op)), mode=0o700, exist_ok=True)
    S.write_json(_note_path(op), note, durable=True)


def _until(is_so, seconds, step=0.05):
    end = time.monotonic() + seconds
    while not is_so():
        if time.monotonic() > end:
            return False
        time.sleep(step)
    return True


def _name(command):
    return " ".join(command.split())[:200]


def _moved_since(rest, seen):
    """The first loop of which something was written after the answer it was sealed on, "" for none: the row the answer names for it
    must be the last that says anything, or one that was there when the session was last looked at before (`seen`), since not every
    row is one the module names. Asked once the process is frozen. Then the answer is true of what lies on disk, and of a loop on
    its way to its next request too: nothing of it is put right afterwards."""
    for x in rest["loops"]:
        last, before = next(_talk(x["transcript"], SAID_ROWS), None) if x["transcript"] else None, seen.get(x["id"])
        if last is None and (before or x["named"]):
            return x["id"]   # it cannot be read
        if last is not None and last not in (x["named"], before) and not _named(x["transcript"], x["named"], last):
            return x["id"]
    return ""


def _named(path, uuid, last):
    """Whether the row the module names stands after the last that says anything: it may be one of the engine's additions."""
    mm = A._open_map(path) if uuid else None
    if mm is None:
        return False
    with contextlib.closing(mm):
        for row, _ in A._rows_back(mm):
            if row["uuid"] in (uuid, last):
                return row["uuid"] == uuid
    return False


def stop(session, op):
    """The session's process ended at rest, nothing cut: {stopped, commands (still running here), ended, left, rest}.

    Asks the bridge once more itself, sealing the hold; `rest` is that answer (state()'s), the word on every loop, which
    the move goes on with. It is kept in `moves/<op>/rest/stop.json` before the first signal: a caller that dies meanwhile calls
    this again, or thaw(), which reads it; nothing need be journaled but that the stop was begun. Refused, and
    the session thawed, where a loop wrote meanwhile, the seal ran out before the freeze (hold it again) or the
    supervisor was surely not told to stop the job. The answer is true of the session as it was ended, or the stop is refused: no
    part of it is put right from what was written since."""
    note = _note(session, op)
    if note.get("done"):
        return note["done"]
    if not note:
        got = who(session)
        if got is None:
            raise Refused("the session's process is gone, and this move did not stop it")
        # Who is stopped is settled before the session is asked: the pid might be another's by the time it has answered.
        (rec, engine), asked = got, time.time()
        short, _, _ = _job(session, rec)
        if not short:
            raise Refused("the session is open in a terminal: send it to the background first")
        seen = _SEEN.get(session) or _shown_rows(state(session, op))
        rest = state(session, op, seal_s=SEAL_S)
        if not rest["at_rest"]:
            raise Refused("the session is not at rest: %s" % ", ".join("%s (%s)" % (w["id"], w["state"]) for w in rest["waits_for"]))
        for x in rest["loops"]:
            x["disk_row"] = _last(x["transcript"]) if x["transcript"] else None
        if (who(session) or (None, None))[1] != engine:
            raise Refused("the session's process changed while it was asked")
        table, start = _tree(engine)
        tree = [{"pid": p, "parent": table[p][0], "start": s, "command": _name(table[p][1])} for p, s in start.items()]
        note = {"session": session, "engine": engine, "short": short, "config": S.session_config_dir(session),
                "record": os.path.join(S.session_config_dir(session), "sessions", "%d.json" % rec["pid"]), "tree": tree,
                "rest": rest, "seen": seen, "at": asked, "until": asked + (rest["sealed_until"] - rest["now"]) / 1000}
        _keep(op, note)
    engine = note["engine"]
    if P.send(engine, signal.SIGSTOP):
        is_frozen = False
        with contextlib.suppress(P.Unknown):
            is_frozen = _until(lambda: P.state(engine) in ("T", ""), 5)
        if not is_frozen:
            if not note.get("telling"):
                _thaw(op, note)
            raise Refused("the session's process could not be frozen")
        if not note.get("told"):
            if not note.get("telling"):   # frozen, its record stays as it is: that it reads and names the session holds for every order from here on
                try:
                    is_its = has(session, engine)
                except P.Unknown:
                    is_its = False
                if not is_its:
                    _thaw(op, note)
                    raise Refused("the session's process could not be seen to have the session still")
            if not note.get("telling") and time.time() > note["until"]:
                _thaw(op, note)
                raise Refused("the session was not stopped while its hold was sealed")
            wrote = "" if note.get("telling") else _moved_since(note["rest"], note.get("seen") or {})
            if wrote:
                _thaw(op, note)
                raise Refused("loop %s wrote after it was at rest" % wrote)
            # Told, the engine has its order to shut down and may not run again: from here on the stop is finished.
            isnew, told = not note.get("telling"), None
            note["telling"] = True
            _keep(op, note)
            for n in range(TOLD_TRIES):
                told = tell_to_stop(session, engine, note["short"])
                if told is not None:
                    isnew = isnew and n == 0
                    break
            if told is False and isnew:   # no earlier word of this move's may have reached it
                _thaw(op, note)
                raise Refused("the engine's supervisor could not be told to stop the job")
            note["told"] = bool(told)
            _keep(op, note)
        P.send(engine, signal.SIGKILL)
        if not _until(lambda: not P.runs(engine), 10):
            raise Refused("the session's process did not end")
        if not note["told"]:   # whatever it did with what it was told, there is nothing left of the process to run on
            note["told"] = bool(tell_to_stop(session, engine, note["short"]))
    note["rest"]["caught"] = _caught(op, note["rest"]["caught"], note["rest"]["now"] or 0)
    # While the supervisor still counts the process, starting the session starts a copy of it under another id.
    _until(lambda: not is_listed(session, note["short"]), 10, 0.1)
    after = _after(note)
    note["rest"]["unknown"] = [p for p in note["rest"].get("unknown") or [] if _there(p) is not False]
    done = {"stopped": True, **after, "rest": note["rest"]}
    _keep(op, {**note, "done": done})
    return done


def is_listed(session, short):
    """Whether the engine's supervisor has the session's process among those it runs."""
    try:
        return short in (S.json_at(os.path.join(S.session_config_dir(session), "daemon", "roster.json")).get("workers") or {})
    except FileNotFoundError:
        return False
    except (OSError, ValueError, AttributeError):
        return True


def has(session, p):
    """Whether `p` surely runs and is the session's: the engine's record of that pid names the session, now. The process alone does not say it,
    as another conversation may be opened in the same one."""
    got = who(session)
    return got is not None and got[1]["pid"] == p["pid"] and P.runs(p)


def tell_to_stop(session, p, short):
    """The supervisor told to end the job of `p`, the session's process: every order of a move's that goes by the session's id. It falls on
    whoever has the job, so it is given while `p` surely `has` the session; or where `p` is gone and it is established that nobody has it: that
    is for a job which this move started or whose process it has just ended, and which the supervisor may be about to start again. Whether it was told, by the command's own answer: the job's state says nothing of it, an idle
    session's being `done` while its process runs on. False where it surely was not told, None where that cannot be known:
    the order may be waiting for the process then, which is not to run again."""
    if not has(session, p) and (P.runs(p) or who(session) is not None):
        return False
    try:
        r = subprocess.run(["claude", "stop", short], capture_output=True, text=True, errors="replace", timeout=STOP_S,
                           env={**os.environ, "CLAUDE_CONFIG_DIR": S.session_config_dir(session)})
    except OSError:
        return False
    except subprocess.SubprocessError:
        return None
    return True if r.returncode == 0 else False if NOT_KNOWN in r.stdout + r.stderr else None


def _thaw(op, note):
    """The session's process let run again, or seen to be no more; the note goes only then, being what says that it may stand
    frozen."""
    engine = note["engine"]

    def is_settled():
        P.send(engine, signal.SIGCONT)
        return P.state(engine) != "T"
    try:
        if not _until(is_settled, 5, 0.1):
            raise Refused("it does not run on")
    except Refused as e:
        raise Refused("the session's process may stand frozen: %s" % e)
    with contextlib.suppress(OSError):
        os.unlink(_note_path(op))


def thaw(session, op):
    """After a mover that died in stop(): {process: "running"} where the session goes on here (thawed, still held until its
    seal ends or release()), {process: "gone"} where the supervisor had been told, or was being told, and the stop is finished now.
    Refused where neither could be seen to: call it again."""
    note = _note(session, op)
    if note.get("done"):
        return {"process": "gone"}
    if not note:
        got = who(session)
        if got and P.state(got[1]) == "T":
            raise Refused("the session's process stands frozen")
        return {"process": "running" if got else "gone"}
    if note.get("telling"):
        stop(session, op)
        return {"process": "gone"}
    _thaw(op, note)
    return {"process": "running" if P.runs(note["engine"]) else "gone"}


def _after(note):
    """What the engine's own shutdown would have done of what is needed: its helpers ended with all beneath them, its record of
    the process removed. Everything else stays: the background commands, and what nothing tells."""
    known = {(h["pid"], h["start"]) for h in note["rest"].get("helpers") or []}
    end = {p["pid"] for p in note["tree"] if (p["pid"], p["start"]) in known}
    grown = True
    while grown:   # what a helper started, in whatever order the table listed it
        more = {p["pid"] for p in note["tree"] if p["parent"] in end} - end
        end, grown = end | more, bool(more)
    helpers = [p for p in note["tree"] if p["pid"] in end]
    _until(lambda: all(_there(p) is False for p in helpers), HELPERS_S, 0.25)
    late = [p for p in helpers if _there(p) is not False]
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for p in late:
            with contextlib.suppress(P.Unknown):
                P.send(p, sig, 0.5)
        if _until(lambda: all(_there(p) is False for p in late), 3, 0.1):
            break
    left = [p for p in late if _there(p) is not False]
    with contextlib.suppress(OSError, ValueError):   # the process's record and what is named after it (its inbox's key)
        if S.json_at(note["record"]).get("sessionId") == note["session"]:
            for path in glob.glob(glob.escape(note["record"][:-len("json")]) + "*"):
                os.unlink(path)
    show = lambda ps: [{k: p[k] for k in ("pid", "command")} for p in ps]  # noqa: E731
    return {"commands": [c for c in note["rest"].get("commands") or [] if _there(c) is not False], "ended": show([p for p in late if p not in left]),
            "left": show(left + [p for p in note["rest"].get("unknown") or [] if _there(p) is not False])}
