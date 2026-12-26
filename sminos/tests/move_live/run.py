"""One run whole: a subject brought to its state, written to, something done to it, then judged (README.md).

    run.py <scenario> --on <a|b> --do <none|restart|move> [--to b] [--writers] [--scale S] [--limit SECONDS]
           [--after SECONDS] [--fault cut-ssh|cut-log|disk|kill-mover:<state>] [--model M] [--keep]

`restart` stops the session's process and starts it again on the same machine, as the engine does it: what a judge says
of that is what a move must not leave behind. `move` is `sminos move <session> --to <machine>`; everything it printed and
its journals from both ends go to live/out/<run>/. Exit 0 when every judge is content."""
import argparse
import os
import sys
import time

import common as C
import judge
import rig
import subject
import writers


def finished(d):
    """Every loop said it was done, or nothing has moved for a while."""
    ms = C.machines()

    def ask():
        for k in ("a", "b"):
            x = ms[k].local("look", d["session"])
            if not x["loops"]:
                continue
            acts = x["acts"]
            for h in ("a", "b"):
                if h != k:
                    for who, st in ms[h].local("look", d["session"])["acts"].items():
                        for step, runs in st.items():
                            acts.setdefault(who, {}).setdefault(step, []).extend(runs)
            left = [w for w, n in d["acts"].items()
                    if sum(1 for r in acts.get(w, {}).values() if any(y["ended"] for y in r)) < n]
            still = max([e for e in (x["loops"][a]["to"] for a in x["loops"]) if e], default=None)
            quiet = time.time() - judge.epoch(still) if still else 0
            if not left and quiet > 12 and x["status"] != "busy":
                return "done"
            if quiet > 90 and x["status"] != "busy":
                return "stopped short of: %s" % ", ".join(left)
        return None
    return ask


def move(d, to, limit, fault, say):
    ms = C.machines()
    src, dst = ms[d["on"]], ms[to]
    at = time.time()
    if fault == "cut-log":
        rig.cut("log", [], True)
    if fault == "disk":
        dst.local("disk-fill", 40)
    env = {}
    if (fault or "").startswith("kill-mover:"):
        env["SMINOS_MOVE_FAULT"] = fault.split(":", 1)[1] + ":kill"
    argv = ["/usr/bin/env"] + ["%s=%s" % kv for kv in env.items()] if env else []
    code, out = src.run(argv + ["sminos", "move", d["session"], "--to", dst.name, "--wait", "--json"] +
                        (["--limit", "%ds" % limit] if limit else []), timeout=1800)
    if fault == "cut-log":
        time.sleep(30)
        rig.cut("log", [], False)
    if fault == "cut-ssh":
        rig.cut("ssh", [], False)
    if fault == "disk":
        dst.local("disk-free")
    say("move: exit %d after %.0f s: %s" % (code, time.time() - at, out.strip()[-600:]))
    where = os.path.join(C.LIVE, "out", d["run"] + "-move")
    for m in (src, dst):
        ops = m.sh("cd %s && ls -d s/moves/*.json s/moves/*/worker.log 2>/dev/null; true" % m.root).split()
        m.fetch([os.path.join(m.root, o) for o in ops], os.path.join(where, m.name))
    C.write(os.path.join(where, "said.json"), {"code": code, "out": out, "at": at, "until": time.time()})
    return at, code


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("scenario")
    p.add_argument("--on", default="a")
    p.add_argument("--to")
    p.add_argument("--do", default="none", choices=("none", "restart", "move"))
    p.add_argument("--writers", action="store_true")
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--after", type=float, default=15, help="seconds between the wanted state and what is done")
    p.add_argument("--fault")
    p.add_argument("--model", default="haiku")
    p.add_argument("--cut", default="")
    p.add_argument("--wait", type=float, default=900)
    p.add_argument("--keep", action="store_true", help="leave the session running")
    a = p.parse_args()
    say = lambda s: print(time.strftime("%H:%M:%S"), s, flush=True)  # noqa: E731
    ms = C.machines()
    d = subject.start(a.scenario, a.on, a.scale, a.model, say=say)
    at = None
    try:
        if a.writers:
            leaf = [n for n in d["acts"] if n in d["agents"]][:2]
            writers.start(d["run"], ["a", "b"], ["main"] + leaf, True, 6)
        time.sleep(a.after)
        if a.do == "restart":
            at = time.time()
            say("stop: %s" % subject.stop(d))
            say("resume: %s" % subject.resume(d))
        elif a.do == "move":
            to = a.to or ("b" if a.on == "a" else "a")
            at, code = move(d, to, a.limit, a.fault, say)
        say("then: %s" % (C.until(finished(d), a.wait, 5) or "still at work after %d s" % a.wait))
    finally:
        if a.writers:
            writers.stop(d["run"])
            time.sleep(20)     # the last ones on their way
    d.update(at=at)
    subject.save(d)
    out = judge.judge(d, at, cut=[c for c in a.cut.split(",") if c])
    judge.show(d, out)
    C.write(os.path.join(C.LIVE, "out", d["run"] + ".json"), out)
    if not a.keep:
        for k in ("a", "b"):
            if ms[k].local("look", d["session"])["pid"]:
                say("ended on %s: %s" % (ms[k].name, subject.stop(d, k)))
    sys.exit(0 if all(r["ok"] for r in out.values()) else 1)


if __name__ == "__main__":
    main()
