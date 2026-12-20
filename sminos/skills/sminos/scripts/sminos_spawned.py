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
rule under no_reconcile, the same state word AgentRegistry shows; a retired
thread from the view's ended rows), cut to what the mod draws, its `target`
the session in full (`@<uuid>`: what the pane's actions name, which no alias
taken since can shadow),
and `exchange`: the latest `say` between the caller and the thread, either
way, from the tails of the two writers' files (their audience streams in a
hub project too) in the projects the thread and the caller are in (EXCHANGE_BUDGET bytes of each at most: an exchange older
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


def _writer_files(project, writer, names):
    """A writer's files in a project's log: its plain stream and, in a hub project, each audience stream
    (`<machine>.<session>~<digest>.jsonl`, sminos_audience), from the log directory's listing `names`."""
    stem = writer.replace("/", ".")
    d = os.path.dirname(sminos.writer_path(project, writer))
    return [os.path.join(d, n) for n in names if n == stem + ".jsonl" or (n.startswith(stem + "~") and n.endswith(".jsonl"))]


def exchange(caller, caller_host, thread_session, thread_host, projects):
    """The latest say between the caller and the thread in `projects`: {dir: out|in, ts, text}, or None."""
    best = None
    for p in projects:
        try:
            names = os.listdir(os.path.dirname(sminos.writer_path(p, "x/x")))
        except OSError:
            continue
        for direction, writer, to in (("out", "%s/%s" % (caller_host, caller), thread_session),
                                      ("in", "%s/%s" % (thread_host, thread_session), caller)):
            for path in _writer_files(p, writer, names):
                e = _says_to(path, writer.split("/", 1)[1], to)
                if e is not None and (best is None or str(e.get("ts") or "") > best["ts"]):
                    best = {"dir": direction, "ts": str(e.get("ts") or ""), "text": str(e.get("text") or "")[:TEXT_MAX]}
    return best


def rows(caller, cwd=None):
    """The caller's thread rows. Its own project is the one its session speaks in (caller_project's rule for a
    session, from the caller's id, never this process's environment: `daemon run` computes them for every spawner,
    sminos_threads_status); `cwd` is the directory that stands for its launch directory before its transcript names
    one, the process's own by default (the CLI runs in the session's)."""
    host = sminos.host_name()
    requests = spawn_requests(caller)
    mine = sminos.session_project(caller, sminos.launch_cwd(caller, fallback=os.getcwd() if cwd is None else cwd))
    pids = [o.get("project") for _, o in requests if isinstance(o.get("project"), str) and o.get("project")]
    projects = []
    for p in ([mine] if mine is not None else []) + [sminos.known_project(pid) for pid in pids]:
        if p is not None and p.id not in {q.id for q in projects}:
            projects.append(p)
    members = []   # (project, Member): the view's rows and its ended threads, which a retired one is among
    for p in projects:
        for m in sminos.project_rows(p) + list(sminos.view_of(p).ended):
            if m.session or m.thread:
                members.append((p, m))
    out, taken = [], set()

    def row_of(p, m, created, spawned):
        d = sminos.member_json(m, p)
        transcript = sminos.transcript_path(d["session"]) if d.get("local") and d.get("session") else ""
        thread_host = d.get("machine") or host
        ex = exchange(caller, host, d["session"], thread_host, projects) if d.get("session") else None
        # `target` is what an action names: the session in full, which no alias taken since can shadow.
        return {"alias": d["alias"], "address": spawned.get("address") or ("@%s" % d["short"] if d.get("short") else ""),
                "target": "@%s" % d["session"] if d.get("session") else "",
                "session": d["session"], "short": d.get("short"), "thread": d.get("thread"),
                "project": d.get("project"), "machine": d.get("machine"), "local": bool(d.get("local")),
                "state": d.get("state"), "charge": d.get("charge") or "",
                "spawned": created, "exchange": ex, "transcript": transcript or None}

    for created, o in requests:
        sid = o["session"]
        hit = next(((p, m) for p, m in members if (m.session, m.thread) not in taken
                    and (m.session == sid or sid in sminos.former_ids(m))), None)
        if hit is not None:
            taken.add((hit[1].session, hit[1].thread))
            out.append(row_of(hit[0], hit[1], created, o))
            continue
        machine = o.get("machine") or (host if not o.get("host") else o.get("host"))
        # No view holds it yet: reached by its session only where its spawn gave an address (an outcome that said
        # nothing reaches it gives none).
        out.append({"alias": o.get("alias") or o["session"][:8], "address": o.get("address") or "",
                    "target": "@%s" % o["session"] if o.get("address") else "",
                    "session": o["session"], "short": o["session"][:8], "thread": None, "project": None,
                    "machine": machine, "local": machine == host, "state": None, "charge": "",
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
    # A read for a display, never a reconciliation: no join, retirement or hand-off written on its behalf.
    with sminos.no_reconcile():
        threads = rows(caller)
    body = {"v": PROTOCOL, "session": caller, "threads": threads, "took": round(time.time() - began, 3)}
    if getattr(a, "json", False):
        print(json.dumps(body, separators=(",", ":")))
        return
    for t in body["threads"]:
        print("%-24s %-10s %-8s %s" % (t["alias"], t["machine"] or "", t["state"] or "unknown", t["charge"]))
