"""One run whole: a subject brought to its state, written to, something done to it, then judged (README.md).

    run.py <scenario> --on <a|b> --do <none|restart|move> [--to b[,a…]] [--between S] [--writers] [--write-for 60] [--scale S] [--limit SECONDS]
           [--after SECONDS] [--fault cut-log|cut-ssh:<state>[:<S>]|disk:<state>[:<S>]|fault:<point>:<kill|raise|pause=S>] [--model M] [--keep]

`restart` stops the session's process and starts it again on the same machine, as the engine does it: what a judge says
of that is what a move must not leave behind. `move` is `sminos move <session> --to <machine>`; everything it printed and
its journals from both ends go to live/out/<run>/. Exit 0 when every judge is content."""
import argparse
import json
import os
import sys
import threading
import time

import common as C
import judge
import rig
import subject
import writers


def finished(d):
    """Every loop said it is done (with writers at it, the session is never quiet), or it does nothing any more."""
    ms = C.machines()

    def ask():
        seen = [ms[k].local("look", d["session"]) for k in ("a", "b")]
        ended = {(w, i) for x in seen for w, st in x["acts"].items() for i, rs in st.items() if any(r["ended"] for r in rs)}
        left = [w for w, n in d["acts"].items() if any((w, str(i)) not in ended for i in range(1, n + 1))]
        home = max(seen, key=lambda x: sum(y["rows"] for y in x["loops"].values()))
        loops = {x["name"]: x for x in home["loops"].values()}
        open_ = [n for n in ["main", *d["loops"]] if n not in loops or not loops[n]["done"]]
        if d["scenario"] in ("asks", "dialog") and open_ == ["main"]:
            open_ = []       # it has no end of its own: its question is answered or not
        if not left and not open_:
            return "done"
        still = max([x["to"] for x in loops.values() if x["to"]], default=None)
        if still and time.time() - judge.epoch(still) > 100 and home["status"] != "busy":
            return "at rest with %s not finished" % ", ".join(sorted(set(left + open_)))
        return None
    return ask


def settled(d):
    """Nothing was written in any of its conversations for a while: what was sent last has been read."""
    ms = C.machines()

    def ask():
        seen = [x for x in (ms[k].local("look", d["session"]) for k in ("a", "b")) if x["loops"]]
        last = max((y["to"] for x in seen for y in x["loops"].values() if y["to"]), default=None)
        return last and time.time() - judge.epoch(last) > 25
    return ask


def breaks(sid, src, dst, fault, say):
    """`cut-ssh:<state>[:<seconds>]`, `disk:<state>[:<seconds>]`: once the move's journal says that state, for so long."""
    what, state, secs = (fault.split(":") + ["60"])[:3]

    def there():
        out = src.sh("cat %s/s/moves/*.json 2>/dev/null; true" % src.root)
        return any(r.get("session") == sid and r.get("side") == "source" and state in r["at"] and "done" not in r["at"]
                   for r in map(json.loads, out.splitlines()))
    if not C.until(there, 600, 0.2):
        return say("the state %s never came" % state)
    say("%s, at %s" % (what, state))
    if what == "disk":
        dst.local("disk-fill", 20)
        time.sleep(float(secs))
        dst.local("disk-free")
    else:
        rig.cut("ssh", [], True)
        time.sleep(float(secs))
        rig.cut("ssh", [], False)
    say("%s over" % what)


def move(d, to, limit, fault, say):
    """The session moved from where it lives (d["home"]) to `to`: (when it was asked for, the verb's exit)."""
    ms = C.machines()
    src, dst = ms[d.get("home") or d["on"]], ms[to]
    at = time.time()
    if fault == "cut-log":
        rig.cut("log", [], True)
    broken = threading.Thread(target=breaks, args=(d["session"], src, dst, fault, say), daemon=True) \
        if (fault or "").startswith(("cut-ssh:", "disk:")) else None
    if broken:
        broken.start()
    point = fault.split(":", 1)[1] if (fault or "").startswith("fault:") else ""
    if point:       # at the side its name says; the worker that meets it is started by that machine's daemon
        (src if point.startswith("a.") else dst).local("fault", point)
    code, out = src.run(["sminos", "move", d["session"], "--to", dst.name, "--wait", "--json"] +
                        (["--limit", "%ds" % limit] if limit else []) +
                        (["--with", d["with"]] if d.get("with") and not d.get("moves") else []), timeout=1800)
    if fault == "cut-log":
        time.sleep(30)
        rig.cut("log", [], False)
    if broken:
        broken.join()
    if point:
        say("the fault at %s: %s" % (point, (src if point.startswith("a.") else dst).local("fault")))
    say("move: exit %d after %.0f s: %s" % (code, time.time() - at, out.strip()[-600:]))
    where = os.path.join(C.LIVE, "out", d["run"] + "-move" + (str(d["moves"] + 1) if d.get("moves") else ""))
    if code == 0:
        d.update(moves=d.get("moves", 0) + 1, home=to)
        subject.save(d)
    for m in (src, dst):
        ops = m.sh("cd %s && ls -d s/moves/*.json s/moves/*/worker.log 2>/dev/null; true" % m.root).split()
        m.fetch([os.path.join(m.root, o) for o in ops], os.path.join(where, m.name))
    C.write(os.path.join(where, "said.json"), {"code": code, "out": out, "at": at, "until": time.time()})
    return at, code


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("scenario")
    p.add_argument("--on", default="a")
    p.add_argument("--to", help="where to; `b,a` moves it on again")
    p.add_argument("--between", type=float, default=20, help="seconds between one move and the next")
    p.add_argument("--do", default="none", choices=("none", "restart", "move"))
    p.add_argument("--writers", action="store_true")
    p.add_argument("--every", type=float, default=10)
    p.add_argument("--answer", default="after", choices=("during", "after"), help="an `asks` subject: when the person does")
    p.add_argument("--write-for", type=float, default=60, help="seconds they go on writing afterwards; less than the "
                                                               "agents' scripts last, since an agent written to after "
                                                               "its end runs and reports again")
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
            leaf = [n for n in d["acts"] if n in d["agents"]][:1]
            writers.start(d["run"], ["a", "b"], ["main"] + leaf, True, a.every)
        time.sleep(a.after)
        early = None
        if a.scenario == "asks" and a.answer == "during":
            early = threading.Timer(4, lambda: say("the person, meanwhile: %s" % subject.respond(d, say)))
            early.start()
        if a.do == "restart":
            at = time.time()
            say("stop: %s" % subject.stop(d))
            say("resume: %s" % subject.resume(d))
        elif a.do == "move":
            d = subject.load(d["run"])
            for i, to in enumerate((a.to or ("b" if a.on == "a" else "a")).split(",")):
                if i:
                    time.sleep(a.between)
                began, _ = move(d, to, a.limit, a.fault, say)
                at = at or began
            d["moved_at"] = at
            subject.save(d)
        if early:
            early.join()
        elif a.scenario == "asks":
            say("the person: %s" % subject.respond(d, say))
        if a.writers:
            time.sleep(a.write_for)
    finally:
        if a.writers:
            writers.stop(d["run"])
            d = subject.load(d["run"])
    say("then: %s" % (C.until(finished(d), a.wait, 5) or "still at work after %d s" % a.wait))
    if a.writers:
        C.until(settled(d), 240, 5)     # the last messages on their way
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
