"""A session as large as the real ones (A6), made from a small real one: `local.py big <session> <older session>
<transcript MB> <agents> <tmp MB>`, on its machine, while it is stopped.

What is added is what real ones carry: rows that main's compactions left behind (whole call-and-result pairs, whose
bytes come before the conversation the engine loads), thousands of finished subagents with their sidecars, one link in
`subagents/` to an older session's agent, and files in the job's `tmp/`. The conversation itself is untouched, so the
engine resumes it."""
import json
import os
import sys
import uuid

import common as C


def filler(sid, cwd, megabytes):
    """Rows of a long working day, linked to each other and older than the conversation."""
    prev, done, n = None, 0, 0
    while done < megabytes << 20:
        n += 1
        call = "toolu_rig%020d" % n
        at = "2026-12-20T%02d:%02d:%02d.000Z" % (n // 3600 % 24, n // 60 % 60, n % 60)
        base = {"isSidechain": False, "timestamp": at, "sessionId": sid, "cwd": cwd, "version": "2.1.358",
                "userType": "external", "gitBranch": "main"}
        text = "%s\n" % " ".join("line %d of what command %d printed" % (i, n) for i in range(200 + n % 400))
        rows = [{"parentUuid": prev, **base, "type": "assistant", "uuid": str(uuid.uuid4()), "requestId": "req_rig%d" % n,
                 "message": {"id": "msg_rig%d" % n, "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
                             "stop_reason": "tool_use", "content": [{"type": "tool_use", "id": call, "name": "Bash",
                                                                     "input": {"command": "cat part%d" % n}}],
                             "usage": {"input_tokens": 4, "output_tokens": 40, "cache_read_input_tokens": 9000,
                                       "cache_creation_input_tokens": 300}}}]
        rows.append({"parentUuid": rows[0]["uuid"], **base, "type": "user", "uuid": str(uuid.uuid4()),
                     "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call,
                                                              "content": text, "is_error": False}]},
                     "toolUseResult": {"stdout": text, "stderr": "", "interrupted": False}})
        prev = rows[1]["uuid"]
        for r in rows:
            ln = json.dumps(r, ensure_ascii=False) + "\n"
            done += len(ln)
            yield ln


def inflate(root, sid, older, megabytes, agents, tmp_mb):
    if any(alive and r.get("sessionId") == sid for r, alive in C.sessions(root)):
        raise RuntimeError("stop it first")
    t = C.transcript(root, sid)
    st = os.stat(t)
    with open(t, encoding="utf-8") as f:
        real = f.read()
    cwd = os.path.join(root, "w", "app")
    with open(t + ".new", "w", encoding="utf-8") as f:
        f.writelines(filler(sid, cwd, megabytes))
        f.write(real)
    os.chmod(t + ".new", st.st_mode & 0o777)
    os.replace(t + ".new", t)
    side = os.path.join(t[:-len(".jsonl")], "subagents")
    os.makedirs(side, exist_ok=True)
    old = os.path.join(C.transcript(root, older)[:-len(".jsonl")], "subagents")
    model = next(os.path.join(old, n) for n in sorted(os.listdir(old)) if n.endswith(".jsonl"))
    with open(model, encoding="utf-8") as f:
        body = f.read()
    meta, was = C.read(model[:-6] + ".meta.json"), os.path.basename(model)[6:-6]
    for i in range(agents):
        aid = "a%016x" % (0x1000000 + i)
        p = os.path.join(side, "agent-%s.jsonl" % aid)
        with open(p, "w", encoding="utf-8") as f:
            f.write(body.replace(was, aid).replace(older, sid) * (1 if i % 50 else 20))
        C.write(p[:-6] + ".meta.json", {**{k: v for k, v in meta.items() if k != "parentAgentId"}, "finished": True,
                                       "spawnDepth": 1, "description": "old agent %d" % i})
        for q in (p, p[:-6] + ".meta.json"):
            os.utime(q, (1797700000 + i, 1797700000 + i))
    for end in (".jsonl", ".meta.json"):
        link = os.path.join(side, "agent-" + was + end)
        if not os.path.lexists(link):
            os.symlink(os.path.join(old, "agent-" + was + end), link)
    tmp = os.path.join(C.config(root), "jobs", sid[:8], "tmp", "rig")
    os.makedirs(tmp, exist_ok=True)
    each = 64
    for i in range(max(1, tmp_mb // each)):
        with open(os.path.join(tmp, "data-%03d.bin" % i), "wb") as f:
            for _ in range(each):
                f.write(os.urandom(1 << 20))
    for i in range(500):
        with open(os.path.join(tmp, "note-%03d.txt" % i), "w", encoding="utf-8") as f:
            f.write("note %d\n" % i * 50)
    return {"transcript_mb": os.path.getsize(t) >> 20, "agents": len(os.listdir(side)) // 2, "link": was,
            "tmp_mb": sum(os.path.getsize(os.path.join(tmp, n)) for n in os.listdir(tmp)) >> 20}


def main(root, args):
    return inflate(root, args[0], args[1], int(args[2]), int(args[3]), int(args[4]))


if __name__ == "__main__":
    print(json.dumps(main(os.environ["RIG_ROOT"], sys.argv[1:])))
