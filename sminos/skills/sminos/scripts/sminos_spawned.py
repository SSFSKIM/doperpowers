#!/usr/bin/env python3
"""sminos_spawned — `sminos list --spawned --json`: the threads the calling
session spawned, one row each, for its threads mod (hooks/mods/threads.tsx).
A `list` call, so the thin path serves it (sminos_thin.VERBS) where the
executor runs this code.

Which threads: those whose spawn request names the caller as its spawner —
the `spawns/<rid>.json` records `spawn --thread` writes (SpawnThread's, a
subagent's among them: its `report_to` is the subagent's address in this
session), settled `started` — and, in the projects those threads are in and
the caller's own, a member whose record's `origin.spawnerSession` is the
caller (a `sminos spawn` from its shell, and a thread whose spawn request was
pruned, KEPT after it settled). A peer the session only talked to, a channel
member, is none of them.

Each row is the thread's member row as `list --json` gives it (view_of's
rule, the same state word AgentRegistry shows), cut to what the mod draws,
and `exchange`: the latest `say` between the caller and the thread, either
way, from the tails of the two writers' files in the projects the thread and
the caller are in (EXCHANGE_BUDGET bytes of each at most: an exchange older
than that is not looked for). A thread no view here holds yet (another
machine's whose events have not arrived, a launch not yet joined) is a row
with state null, from its spawn record alone.

The output: `{"v": 1, "session": <caller>, "threads": [row, ...]}`, newest
spawn first. Read-only: it writes no file and creates no directory.
"""

import json
import os
import sys
import time

import sminos

PROTOCOL = 1
STORE = "spawns"
EXCHANGE_BUDGET = 256 << 10   # bytes read back from the end of one writer's file for the latest say
TEXT_MAX = 400


def _read(path):
    try:
        with open(path, "rb") as f:
            v = json.loads(f.read().decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return v if isinstance(v, dict) else None


def spawn_requests(caller, root=None):
    """The caller's settled `started` spawn requests, newest first: (created, outcome) each."""
    d = os.path.join(root or sminos.root(), STORE)
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for name in names:
        if not name.endswith(".json"):
            continue
        rec = _read(os.path.join(d, name))
        if rec is None or rec.get("session") != caller:
            continue
        o = rec.get("outcome")
        if not isinstance(o, dict) or o.get("outcome") != "started" or not isinstance(o.get("session"), str):
            continue
        out.append((float(rec.get("created") or 0), {**o, "host": rec.get("host") or ""}))
    out.sort(key=lambda x: -x[0])
    return out


def _says_to(path, writer_session, to_session, budget=EXCHANGE_BUDGET):
    """The latest `say` in a writer's file addressed to `to_session`, or None."""
    try:
        f = open(path, "rb")
    except OSError:
        return None
    with f:
        end = f.seek(0, os.SEEK_END)
        for _at, line in sminos._lines_backward(f, end, budget):
            if b'"say"' not in line or to_session.encode() not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict) or e.get("kind") != "say":
                continue
            tos = e.get("to") if isinstance(e.get("to"), list) else []
            if any(isinstance(t, dict) and t.get("session") == to_session for t in tos):
                return e
    return None


def exchange(caller, caller_host, thread_session, thread_host, projects):
    """The latest say between the caller and the thread in `projects`: {dir: out|in, ts, text}, or None."""
    best = None
    for p in projects:
        for direction, writer, to in (("out", "%s/%s" % (caller_host, caller), thread_session),
                                      ("in", "%s/%s" % (thread_host, thread_session), caller)):
            e = _says_to(sminos.writer_path(p, writer), writer.split("/", 1)[1], to)
            if e is not None and (best is None or str(e.get("ts") or "") > best["ts"]):
                best = {"dir": direction, "ts": str(e.get("ts") or ""), "text": str(e.get("text") or "")[:TEXT_MAX]}
    return best


def _matches(row, sessions):
    return row.get("session") in sessions or row.get("thread") in sessions or \
        any(s in sessions for s in row.get("former") or ())


def rows(caller):
    host = sminos.host_name()
    requests = spawn_requests(caller)
    mine = sminos.caller_project()
    pids = [o.get("project") for _, o in requests if isinstance(o.get("project"), str) and o.get("project")]
    projects = []
    for p in ([mine] if mine is not None else []) + [sminos.known_project(pid) for pid in pids]:
        if p is not None and p.id not in {q.id for q in projects}:
            projects.append(p)
    members = []   # (project, member_json)
    for p in projects:
        for m in sminos.project_rows(p):
            if m.session or m.thread:
                members.append((p, m))
    out, taken = [], set()

    def row_of(p, m, created, spawned):
        d = sminos.member_json(m, p)
        transcript = sminos.transcript_path(d["session"]) if d.get("local") and d.get("session") else ""
        thread_host = d.get("machine") or host
        ex = exchange(caller, host, d["session"], thread_host, projects) if d.get("session") else None
        return {"alias": d["alias"], "address": spawned.get("address") or ("@%s" % d["short"] if d.get("short") else ""),
                "session": d["session"], "short": d.get("short"), "thread": d.get("thread"),
                "project": d.get("project"), "machine": d.get("machine"), "local": bool(d.get("local")),
                "state": d.get("state"), "state_age": d.get("state_age"), "charge": d.get("charge") or "",
                "spawned": created, "exchange": ex, "transcript": transcript or None}

    for created, o in requests:
        sessions = {o["session"]}
        hit = next(((p, m) for p, m in members if (m.session, m.thread) not in taken
                    and _matches({"session": m.session, "thread": m.thread, "former": m.former}, sessions)), None)
        if hit is not None:
            taken.add((hit[1].session, hit[1].thread))
            out.append(row_of(hit[0], hit[1], created, o))
            continue
        machine = o.get("machine") or (host if not o.get("host") else o.get("host"))
        out.append({"alias": o.get("alias") or o["session"][:8], "address": o.get("address") or "",
                    "session": o["session"], "short": o["session"][:8], "thread": None, "project": None,
                    "machine": machine, "local": machine == host, "state": None, "state_age": None, "charge": "",
                    "spawned": created, "exchange": exchange(caller, host, o["session"], machine, projects),
                    "transcript": None})
    for p, m in members:
        if (m.session, m.thread) in taken:
            continue
        # A session id is unique across machines: a row on another machine naming the caller is the caller's spawn.
        origin = (m.record or {}).get("origin") if isinstance(m.record, dict) else None
        origin = origin or m.origin or {}
        if isinstance(origin, dict) and origin.get("spawnerSession") == caller:
            taken.add((m.session, m.thread))
            out.append(row_of(p, m, 0.0, {}))
    return out


def cmd_spawned(a):
    caller = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sminos.UUID_RE.fullmatch(caller):
        print("sminos list --spawned: run it from inside a session (CLAUDE_CODE_SESSION_ID)", file=sys.stderr)
        sys.exit(sminos.EXIT_USAGE)
    began = time.time()
    body = {"v": PROTOCOL, "session": caller, "threads": rows(caller), "took": round(time.time() - began, 3)}
    if getattr(a, "json", False):
        print(json.dumps(body, separators=(",", ":")))
        return
    for t in body["threads"]:
        print("%-24s %-10s %-8s %s" % (t["alias"], t["machine"] or "", t["state"] or "unknown", t["charge"]))
