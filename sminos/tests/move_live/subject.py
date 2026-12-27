"""Disposable sessions for the rig (README.md):

    subject.py start <scenario> --on <a|b> [--scale S] [--model M] [--wait SECONDS]
    subject.py look <run>        the session as the files show it now
    subject.py stop <run>        its process ended
    subject.py resume <run>      started again, on the machine it is on
    subject.py respond <run>     the person answers an `asks` subject's question and does its task

A run is live/runs/<run>.json on the controlling machine: the session, its scenario, codewords and agents' ids."""
import argparse
import json
import os
import re
import secrets
import sys
import time

import common as C
import scenarios

RUNS = os.path.join(C.LIVE, "runs")


def load(run):
    d = C.read(os.path.join(RUNS, run + ".json"))
    if d is None:
        sys.exit("no run %s" % run)
    return d


def save(d):
    C.write(os.path.join(RUNS, d["run"] + ".json"), d)


def launch(m, args, cwd):
    code, out = m.run(["claude", *args], cwd=cwd, timeout=300)
    got = re.search(r"backgrounded · ([0-9a-f]{8})", re.sub(r"\x1b\[[0-9;]*m", "", out))
    if code or not got:
        raise RuntimeError("claude did not start (%s): %s" % (code, out[-800:]))
    return got.group(1)


def spawn(m, args, prompt, cwd):
    """A thread as another session's SpawnThread opens one: the rig's writer there is its spawner."""
    who = m.local("writer", "sender", "-")["sender"]
    code, out = m.run(["sminos", "spawn", "--thread", "--within", "100", "--cwd", cwd, *args, "--", "-"], session=who, stdin=prompt)
    got = re.search(r'"session": ?"([0-9a-f]{8})', out)
    if code or not got:
        raise RuntimeError("no thread was spawned (%s): %s" % (code, out[-800:]))
    return got.group(1)


def session_of(m, short):
    def ask():
        for s in m.local("status")["sessions"]:
            if (s["sessionId"] or "").startswith(short):
                return s["sessionId"]
    sid = C.until(ask, 120, 1)
    if not sid:
        raise RuntimeError("job %s has no session" % short)
    return sid


def start(kind, on, scale=1.0, model="haiku", wait=300, say=print, spawned=False):
    m = C.machines()[on]
    sc = scenarios.make(kind.replace("-", "_"), scale)
    run = "%s-%s" % (kind.replace("-", ""), secrets.token_hex(3))
    cwd, beside = os.path.join(m.root, "w", "app"), None
    if sc.get("trees"):
        got = m.local("trees", "make", run)
        cwd, beside = got["one"], got["two"]     # it writes to that one once, by a relative path: named with the first move
    at = time.time()
    short = spawn(m, ["--alias", "rig-" + run, "--model", model, "--effort", "low"], sc["prompt"], cwd) if spawned else \
        launch(m, ["--bg", "--name", "rig-" + run, "--model", model, "--effort", "low",
                       *(["--settings", os.path.join(m.root, sc["settings"])] if sc.get("settings") else []), sc["prompt"]],
                   cwd)
    sid = session_of(m, short)
    d = {"run": run, "scenario": kind, "scale": scale, "on": on, "session": sid, "words": sc["words"], "model": model,
         "loops": sc["loops"], "acts": sc["acts"], "cwd": cwd, "started": at, "steps": [], "with": beside}
    save(d)
    say("%s: session %s on %s" % (run, sid[:8], m.name))
    try:
        got = bring(d, m, sc, on, model, wait, say)
    except Exception:
        stop(d)
        raise
    d.update(agents={x["name"]: a for a, x in got["loops"].items() if x["name"] in sc["loops"]}, ready=time.time(), launched=short,
             flags=(got["job"] or {}).get("respawnFlags"))
    save(d)
    say("%s: ready after %.0f s: %s" % (run, d["ready"] - at, ", ".join(sorted(d["agents"])) or "main alone"))
    return d


def bring(d, m, sc, on, model, wait, say):
    """The subject taken through its scenario's steps, to the state it is wanted in."""
    sid = d["session"]
    for what, arg in sc.get("then", []):
        if what == "until":
            reach(m, sid, arg, wait)
        elif what == "compact":
            code, out = m.run(["sminos", "compact", sid], timeout=240)
            if code:
                raise RuntimeError("compact: %s" % out[-400:])
        elif what == "inflate":
            older = start("plain-agent", on, 0.3, model, wait, say)
            C.until(lambda: named_done(m, older), 120, 2)
            say("%s" % stop(older))
            say("%s" % stop(d))
            say("%s" % m.local("big", sid, older["session"], *arg[0], timeout=1800))
            say("%s" % resume(d, prompt=arg[1]))
            C.until(lambda: m.local("look", sid, timeout=300)["pid"], 120, 2)
        elif what == "say":
            tell(m, sid, arg)
    return reach(m, sid, sc["ready"], wait)


def respond(d, say=print):
    """What the person does about an `asks` subject: the question answered and the nested agent's task marked done, each
    on the machine where it can be seen now, or on the one where it was asked."""
    ms, out = C.machines(), {}
    for k in ("b", "a") if d["on"] == "a" else ("a", "b"):
        if "question" not in out:
            code, text = ms[k].run(["sminos", "sheet", "answer", "--session", d["session"], "q1", "--pick", "1"])
            if code == 0:
                out["question"] = ms[k].name
            else:
                say("question on %s: %s" % (ms[k].name, text.strip()[-200:]))
        code, text = ms[k].run(["sminos", "task", "list"])
        for ln in text.splitlines():
            got = re.search(r"^(t\d+)\b.*Rig task (\w+)", ln)
            if got and got.group(2) == d["words"].get("B"):
                code, text = ms[k].run(["sminos", "task", "done", got.group(1), "--note", "Seen by the person."])
                out["task"] = "%s on %s%s" % (got.group(1), ms[k].name, "" if code == 0 else ": " + text[-200:])
    return out


def named_done(m, d):
    return m.local("look", d["session"])["loops"].get("main", {}).get("done")


def tell(m, sid, text):
    """Words of the person's at that machine, as sminos delivers them: read in a running turn, or a turn of their own."""
    code, out = m.run(["sminos", "say", "--to", "@rig-app/" + sid[:8], "--", text], timeout=60)
    if code:
        raise RuntimeError("say: %s" % out[-400:])


def reach(m, sid, pred, wait):
    last = {}

    def ask():
        last.update(m.local("look", sid, timeout=120))
        return last if last["loops"] and pred(last) else None
    got = C.until(ask, wait, 1 if not m.host else 2)
    if not got:
        raise RuntimeError("not in the wanted state after %d s: %s" % (wait, json.dumps(brief(last))))
    return got


def brief(d):
    return {"pid": d.get("pid"), "status": d.get("status"),
            "loops": {x["name"]: "%s %s, %d steps%s" % (x["last"], x["end"], x["steps"], ", open: " + ", ".join(
                c["tool"] + " " + c["input"][:60] for c in x["open"].values()) if x["open"] else "")
                for x in d.get("loops", {}).values()},
            "acts": {k: "%d/%d" % (sum(1 for s in v.values() if any(r["ended"] for r in s)), len(v))
                     for k, v in d.get("acts", {}).items()}}


def stop(d, on=None):
    m = C.machines()[on or d["on"]]
    code, out = m.run(["claude", "stop", d["session"][:8]], timeout=60)
    gone = C.until(lambda: m.local("look", d["session"])["pid"] is None, 30, 0.5)
    return {"code": code, "said": out.strip()[-200:], "gone": bool(gone)}


def resume(d, on=None, prompt=None):
    """Started again under its own id, with the person's next prompt when one is given. Asked a moment after a stop, the engine starts a copy under a new id instead (its
    supervisor still held the job, measured on 2.1.358): the copy is removed and it is asked again."""
    m = C.machines()[on or d["on"]]
    copies = []
    for _ in range(5):
        code, out = m.run(["claude", "--bg", "--resume", d["session"], *(["--", prompt] if prompt else [])],
                          cwd=d["cwd"], timeout=300)
        got = re.search(r"backgrounded · ([0-9a-f]{8})", re.sub(r"\x1b\[[0-9;]*m", "", out))
        if code or not got or got.group(1) == d["session"][:8]:
            break
        copies.append(got.group(1))
        m.run(["claude", "rm", got.group(1)], timeout=60)
        time.sleep(2)
    return {"code": code, "short": got.group(1) if got else out.strip()[-300:], "copies removed": copies}


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("verb", choices=("start", "look", "stop", "resume", "respond"))
    p.add_argument("what")
    p.add_argument("--on", default="a")
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--model", default="haiku")
    p.add_argument("--wait", type=float, default=300)
    a = p.parse_args()
    if a.verb == "start":
        start(a.what, a.on, a.scale, a.model, a.wait)
        return
    d = load(a.what)
    if a.verb == "look":
        print(json.dumps(brief(C.machines()[d["on"]].local("look", d["session"])), indent=1, ensure_ascii=False))
    else:
        print(json.dumps({"stop": stop, "resume": resume, "respond": respond}[a.verb](d)))


if __name__ == "__main__":
    main()
