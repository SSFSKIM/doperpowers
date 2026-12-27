"""Numbered messages to a subject from several machines, so that each can be counted at its reader (README.md):

    writers.py start <run> [--from a,b] [--to main,D] [--channel] [--every 6]
    writers.py stop <run>

A writer is a session of its machine in the subject's project (an inbox stand-in under an engine record: nobody's
model reads what it is sent), and says each message with `sminos say`, as any session does. With --channel it says each
of them into a channel both are in as well. What it said, and how sminos answered, is under run/writers/ there."""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid

import common as C


def sender_id(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "session-move-rig:writer:" + name))


# ------------------------------------------------------------ on the writer's machine


def here(root, args):
    verb, run = args[0], args[1]
    if verb == "stop":
        return {"writer": C.stop(root, "writer-" + run)}
    if verb == "sender":
        return sender(root)
    spec = json.loads(args[2])
    sender(root)
    C.spawn(root, "writer-" + run, [os.path.join(root, "bin", "python3"), "-B", os.path.realpath(__file__), "write",
                                    json.dumps({**spec, "run": run})],
            C.environment(root, CLAUDE_CODE_SESSION_ID=sender_id(C.me(root)["name"])))
    return {"writer": C.running(root, "writer-" + run)}


def sender(root):
    """The writer's own session on this machine: a process with an inbox, and the engine's record of it."""
    me = C.me(root)["name"]
    sid, cwd = sender_id(me), os.path.join(root, "w", "app")
    pid = C.running(root, "sender")
    if pid is None:
        box = os.path.join(root, "run", "sender.sock")
        pid = C.spawn(root, "sender", [os.path.join(root, "bin", "python3"), "-B",
                                       os.path.join(root, "tree", "sminos", "tests", "inbox_standin.py"), box,
                                       os.path.join(root, "run", "sender.received")],
                      C.environment(root, INBOX_STANDIN_MAX_LIFE="86400"))
        C.until(lambda: os.path.exists(box), 20, 0.1)
        C.write(os.path.join(C.config(root), "sessions", "%d.json" % pid),
                {"pid": pid, "sessionId": sid, "name": "writer-" + me, "nameSource": "user", "kind": "interactive",
                 "status": "idle", "cwd": cwd, "messagingSocketPath": box, "entrypoint": "cli",
                 "procStart": time.strftime("%a %b %d %H:%M:%S %Y", time.gmtime(time.mktime(time.strptime(C.started(pid), "%a %b %d %H:%M:%S %Y"))))})
        t = os.path.join(C.config(root), "projects", "rig-writer", sid + ".jsonl")
        if not os.path.exists(t):
            C.append(t, {"type": "user", "uuid": sid[:8] + "-u1", "isSidechain": False, "sessionId": sid, "cwd": cwd,
                         "origin": {"kind": "human"}, "message": {"role": "user", "content": "go"}})
    return {"sender": sid, "pid": pid}


def write(spec):
    root, me = os.environ["RIG_ROOT"], os.environ["DAEMON_HOST"]
    log = os.path.join(root, "run", "writers", spec["run"] + ".jsonl")
    n = 0
    while True:
        n += 1
        for t in spec["targets"]:
            at = time.time()
            mid = "%s:%s:%s:%d" % (spec["run"], me, t["name"], n)
            text = "[note %s] number %d from %s; nothing to answer or do." % (mid, n, me)
            p = subprocess.run(["sminos", "say", "--json", "--to", t["to"], "--", text], cwd=os.path.join(root, "w", "app"),
                               capture_output=True, text=True)
            try:
                got = json.loads(p.stdout)
                said = [r.get("status") for r in got.get("recipients", [])]
                refs = [r.get("ref") for r in got.get("recorded", [])]
            except ValueError:
                said, refs = [(p.stdout + p.stderr)[-300:]], []
            C.append(log, {"id": mid, "n": n, "writer": me, "target": t["name"], "loop": t["loop"], "at": at,
                           "took": time.time() - at, "code": p.returncode, "said": said, "refs": refs})
        time.sleep(max(0.2, spec["every"]))


# ------------------------------------------------------------ from the controlling machine


def start(run, froms, loops, channel, every):
    import subject
    ms, d = C.machines(), subject.load(run)
    home, sid = ms[d["on"]], d["session"]
    targets = []
    for name in loops:
        aid = None if name == "main" else d["agents"][name]
        targets.append({"name": name, "loop": aid or "main",
                        "to": "@rig-app/%s" % (sid + ("." + aid if aid else ""))})
    for k in froms:
        ms[k].local("writer", "sender", run)
        wait_for(ms[k], sid)
    if channel:
        ch = "ch-" + run.split("-")[-1]
        for args in [["create", ch, sid[:8]]] + [["add", ch, "rig-app/writer-" + ms[k].name] for k in froms]:
            code, out = home.run(["sminos", "channel", *args], timeout=120)
            if code:
                raise RuntimeError("channel %s: %s" % (" ".join(args), out[-500:]))
        targets.append({"name": "main-by-channel", "loop": "main", "to": "@%s/%s" % (ch, sid[:8])})
        d["channel"] = ch
        for k in froms:     # the subject a member of it, as that machine's copy has it
            C.until(lambda k=k: sid in ms[k].run(["sminos", "list", "--channel", ch, "--json"],
                                                 cwd=os.path.join(ms[k].root, "w", "app"))[1], 90, 2)
    for k in froms:
        print(ms[k].name, ms[k].local("writer", "start", run, json.dumps({"targets": targets, "every": every})))
    d["writers"] = {"from": froms, "targets": targets, "every": every, "at": time.time()}
    subject.save(d)


def wait_for(m, sid):
    """The subject is a member as that machine's copy of the log has it."""
    if not C.until(lambda: sid in m.run(["sminos", "list", "--json"])[1], 120, 2):
        raise RuntimeError("%s does not list %s" % (m.name, sid[:8]))


def stop(run):
    import subject
    ms, d = C.machines(), subject.load(run)
    for k in d.get("writers", {}).get("from", []):
        print(ms[k].name, ms[k].local("writer", "stop", run))
    d["writers"]["until"] = time.time()
    subject.save(d)


def main():
    if sys.argv[1:2] == ["write"]:
        write(json.loads(sys.argv[2]))
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("verb", choices=("start", "stop"))
    p.add_argument("run")
    p.add_argument("--from", dest="froms", default="a,b")
    p.add_argument("--to", default="main")
    p.add_argument("--channel", action="store_true")
    p.add_argument("--every", type=float, default=6)
    a = p.parse_args()
    if a.verb == "stop":
        stop(a.run)
    else:
        start(a.run, a.froms.split(","), a.to.split(","), a.channel, a.every)


if __name__ == "__main__":
    main()
