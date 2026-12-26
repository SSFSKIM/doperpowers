"""A session as the files of one machine show it: its loops, what each is doing, and what its agents logged. Nothing
here asks the session anything. `look(root, sid)` on a machine; `loops_of(transcript)` on a copy of its files too."""
import glob
import json
import os
import re

import common as C

TEXT = re.compile(r"\s+")


def content(row):
    c = (row.get("message") or {}).get("content")
    return [{"type": "text", "text": c}] if isinstance(c, str) else [b for b in c or [] if isinstance(b, dict)]


def text_of(block):
    if isinstance(block, str):
        return block
    if block.get("type") == "text":
        return block.get("text") or ""
    c = block.get("content")
    return c if isinstance(c, str) else "\n".join(text_of(b) for b in c or [] if isinstance(b, (dict, str)))


def loop(path, name="main"):
    """One loop's state from its transcript: rows, model steps, calls with no result, how its last step ended, and
    whether it said its script is done."""
    s = {"path": path, "rows": 0, "steps": 0, "open": {}, "last": None, "last_uuid": None, "end": None, "from": None,
         "to": None, "compactions": 0, "done": False}
    seen = set()
    for row in C.lines(path):
        s["rows"] += 1
        kind, at = row.get("type"), row.get("timestamp")
        if at and row.get("uuid"):
            s["from"] = s["from"] or at
            s["to"] = at
        if row.get("uuid"):
            s["last_uuid"] = row["uuid"]
        if row.get("isCompactSummary") or row.get("subtype") == "compact_boundary":
            s["compactions"] += row.get("subtype") == "compact_boundary"
        if kind == "assistant":
            m = row.get("message") or {}
            if m.get("id") not in seen and row.get("requestId"):
                seen.add(m.get("id"))
                s["steps"] += 1
            s["end"] = m.get("stop_reason") or s["end"]
            for b in content(row):
                words = b.get("text") if b.get("type") == "text" else json.dumps(b.get("input")) \
                    if b.get("name") == "SubagentHandback" else ""
                s["done"] = s["done"] or name + "-finished" in (words or "")
                if b.get("type") == "tool_use":
                    s["open"][b["id"]] = {"tool": b.get("name"), "input": json.dumps(b.get("input"))[:300], "at": at}
        if kind == "user":
            for b in content(row):
                if b.get("type") == "tool_result":
                    s["open"].pop(b.get("tool_use_id"), None)
        if kind in ("assistant", "user"):
            s["last"] = kind
    return s


def loops_of(transcript):
    """{"main": state, <agent id>: state with its sidecar's description, parent, depth, type}"""
    out = {"main": {**loop(transcript), "name": "main"}}
    for side in glob.glob(os.path.join(glob.escape(transcript[:-len(".jsonl")]), "subagents", "**", "agent-*.jsonl"),
                          recursive=True):
        aid = os.path.basename(side)[len("agent-"):-len(".jsonl")]
        meta = C.read(side[:-len(".jsonl")] + ".meta.json", {})
        out[aid] = {**loop(side, meta.get("description") or aid), "name": meta.get("description") or aid, "parent": meta.get("parentAgentId") or "main",
                    "depth": meta.get("spawnDepth"), "type": meta.get("agentType"), "finished": meta.get("finished"),
                    "tool_use": meta.get("toolUseId"), "cwd": meta.get("worktreePath")}
    return out


def acts_of(path):
    """{agent: {step: [each run {"id", "host", "begun", "ended"}]}} from an agents' log."""
    runs = {}
    for r in C.lines(path):
        x = runs.setdefault(r["id"], {"id": r["id"], "agent": r["agent"], "step": r["step"], "host": r["host"],
                                      "begun": None, "ended": None})
        x[r["what"]] = r["at"]
    out = {}
    for x in runs.values():
        out.setdefault(x["agent"], {}).setdefault(x["step"], []).append(x)
    return out


def look(root, sid):
    t = C.transcript(root, sid)
    procs = [r for r, alive in C.sessions(root) if alive and r.get("sessionId") == sid]
    job = C.read(os.path.join(C.config(root), "jobs", sid[:8], "state.json"), {})
    return {"session": sid, "machine": C.me(root).get("name"), "transcript": t,
            "pid": procs[0]["pid"] if procs else None, "status": procs[0].get("status") if procs else None,
            "job": {k: job.get(k) for k in ("state", "status", "respawnFlags", "cwd", "worktreePath")} if job else None,
            "loops": loops_of(t) if t else {}, "acts": acts_of(os.path.join(root, "acts", sid + ".jsonl"))}
