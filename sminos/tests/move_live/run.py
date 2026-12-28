"""One run whole: a subject brought to its state, written to, something done to it, then judged (README.md).

    run.py <scenario> --on <a|b> --do <none|restart|move> [--to b[,a…]] [--between S] [--writers] [--write-for 60] [--scale S] [--limit SECONDS]
           [--after SECONDS] [--fault cut-log|cut-ssh:<state>[:<S>]|disk:<state>[:<S>]|kill-engine|kill-commands|fault:<point>:<kill|raise|pause=S>]
           [--expect done|undone] [--model M] [--spawned] [--keep]

`restart` stops the session's process and starts it again on the same machine, as the engine does it: what a judge says
of that is what a move must not leave behind. `move` is `sminos move <session> --to <machine>`; everything it printed and
its journals from both ends go to live/out/<run>/. Exit 0 when every judge is content."""
import argparse
import json
import os
import shlex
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
        still = max([x["to"] for x in loops.values() if x["to"]], default=None)
        if not left and not open_ and (home["status"] != "busy" and still and time.time() - judge.epoch(still) > 15
                                       or d.get("writers")):
            return "done"    # main may say its last words before the reports it asked for have come
        if still and time.time() - judge.epoch(still) > 100 and home["status"] != "busy":
            return "at rest with %s not finished" % ", ".join(sorted(set(left + open_)))
        return None
    return ask


def settled(d):
    """Nothing was written in any of its conversations for a while: what was sent last has been read. sminos lets a burst of
    messages in by 25 a minute, so with writers a minute says nothing yet."""
    ms = C.machines()

    def ask():
        seen = [x for x in (ms[k].local("look", d["session"]) for k in ("a", "b")) if x["loops"]]
        last = max((y["to"] for x in seen for y in x["loops"].values() if y["to"]), default=None)
        return last and time.time() - judge.epoch(last) > (75 if d.get("writers") else 25)
    return ask


class Fault:
    """What is broken during one move (README.md, A7), and the evidence that it was: `with Fault(...) as f` around the move,
    `f.said` afterwards. Everything is whole again when it is left, however the move went.

    `cut-log`: the project log, all along. `cut-ssh:<state>[:<seconds>]`, `disk:<state>[:<seconds>]`: once the move's journal
    says that state, for so long. `kill-engine`: the session's process at the new machine, while its loops are brought back to
    work; `kill-engine:reported`: right after. `kill-commands`: what still runs of the session's when its process at the old
    machine ends. `fault:<point>:<kill|raise|pause=S>`: at that point of the mover's, once, at the side
    its name says; the worker that meets it is started by that machine's daemon."""

    def __init__(self, sid, src, dst, what, say):
        self.sid, self.src, self.dst, self.say = sid, src, dst, say
        self.what, _, rest = (what or "").partition(":")
        self.rest, self.said, self.over = rest, {"asked": what} if what else None, threading.Event()
        self.thread = None

    def __enter__(self):
        self.at = time.time()
        if self.what == "cut-log":
            rig.cut("log", [], True)
            self.said["on"] = time.time()
        elif self.what in ("cut-ssh", "disk"):
            self.thread = threading.Thread(target=self._breaks, daemon=True)
            self.thread.start()
        elif self.what in ("kill-engine", "kill-commands"):
            self.thread = threading.Thread(target=self._kills, daemon=True)
            self.thread.start()
        elif self.what == "fault":
            self.side = self.src if self.rest.startswith("a.") else self.dst
            self.side.local("fault", self.rest)
        elif self.what:
            raise ValueError("no such fault: %s" % self.what)
        return self

    def __exit__(self, *_):
        self.over.set()
        if self.what == "cut-log":
            self.said["off"] = time.time()
            time.sleep(30)       # what the machines do on their own word, before they hear the others again
            rig.cut("log", [], False)
        if self.what == "kill-engine":      # a move that never got there leaves nothing to wait for
            self.dst.sh("sleep 2; touch %s" % shlex.quote(os.path.join(self.dst.root, "run", "over-" + self.sid)))
        if self.thread:
            self.thread.join()
        if self.what == "fault":
            self.said["fired"] = self.side.local("fault")["fired"]
        if self.said:
            self.say("the fault: %s" % json.dumps(self.said))

    def _kills(self):
        try:
            got = self.dst.local("kill-reviving", self.sid, self.rest, timeout=1560) if self.what == "kill-engine" else \
                self.src.local("kill-commands", self.sid, timeout=460)
            self.said.update(got, fired=bool(got["killed"]), on=got.get("at"))
            self.say("killed: %s" % json.dumps(got))
        except Exception as e:  # noqa: BLE001 — the judge reads it
            self.said["error"] = "%s: %s" % (type(e).__name__, str(e)[-300:])

    def _state(self):
        out = self.src.sh("for f in %s/s/moves/*.json; do tr -d '\\n' < $f; echo; done 2>/dev/null; true" % shlex.quote(self.src.root))
        rows = [json.loads(x) for x in out.splitlines() if x.startswith("{")]
        return any(r.get("session") == self.sid and r.get("side") == "source" and r["at"].get("checking", 0) >= self.at - 10
                   and self.rest.split(":")[0] in r["at"] for r in rows)

    def _breaks(self):
        secs = float((self.rest.split(":") + ["60"])[1])
        try:
            while not self._state():
                if self.over.wait(0.2):
                    self.said["error"] = "the move ended and never said it was %s" % self.rest.split(":")[0]
                    return
            try:
                if self.what == "disk":
                    self.said["free_mb"] = self.dst.local("disk-fill", 20)["free_mb"]
                else:
                    rig.cut("ssh", [], True)
                self.said["on"] = time.time()
                self.say("%s, at %s" % (self.what, self.rest))
                time.sleep(secs)
            finally:
                if self.what == "disk":
                    self.dst.local("disk-free")
                else:
                    rig.cut("ssh", [], False)
                self.said["off"] = time.time()
        except Exception as e:  # noqa: BLE001 — the judge reads it
            self.said["error"] = "%s: %s" % (type(e).__name__, str(e)[-300:])


def move(d, to, limit, fault, say, expect="done"):
    """The session moved from where it lives (d["home"]) to `to`: (when it was asked for, the verb's exit). What was
    asked, what should come of it and what did is kept in d["legs"], for the judge."""
    ms = C.machines()
    frm = d.get("home") or d["on"]
    src, dst = ms[frm], ms[to]
    if d.get("look"):   # a person looks first, and then moves
        began = time.time()
        code, out = src.run(["sminos", "move", d["session"], "--to", dst.name, "--check", "--json"], timeout=900)
        say("looked at first: exit %d after %.0f s" % (code, time.time() - began))
    leg = {"from": frm, "to": to, "expect": expect, "at": time.time()}
    d.setdefault("legs", []).append(leg)
    subject.save(d)
    fault = Fault(d["session"], src, dst, fault, say)
    with fault:
        code, out = src.run(["sminos", "move", d["session"], "--to", dst.name, "--wait", "--json"] +
                            (["--limit", "%ds" % limit] if limit else []) +
                            (["--with", d["with"]] if d.get("with") and not d.get("moves") else []), timeout=7200)
        leg["until"] = time.time()
    said = next((json.loads(ln) for ln in reversed(out.splitlines()) if ln.startswith("{")), {})
    leg.update(code=code, op=said.get("op"), fault=fault.said)
    if (said.get("at") or {}).get("checking"):
        say("its journal was written %.0f s after it was asked for" % (said["at"]["checking"] - leg["at"]))
    leg["load"] = {m.name: m.sh("cat /proc/loadavg 2>/dev/null || /usr/sbin/sysctl -n vm.loadavg").strip("{} \n") for m in (src, dst)}
    say("the load, 1, 5 and 15 minutes: %s" % json.dumps(leg["load"]))
    say("move: exit %d after %.0f s: %s" % (code, leg["until"] - leg["at"], out.strip()[-600:]))
    where = os.path.join(C.LIVE, "out", d["run"] + "-move" + (str(len(d["legs"])) if len(d["legs"]) > 1 else ""))
    if code == 0:
        d.update(moves=d.get("moves", 0) + 1, home=to)
    subject.save(d)
    for m in (src, dst):
        ops = m.sh("cd %s && ls -d s/moves/*.json s/moves/*/worker.log 2>/dev/null; true" % shlex.quote(m.root)).splitlines()
        m.fetch([os.path.join(m.root, o) for o in ops], os.path.join(where, m.name))
    C.write(os.path.join(where, "said.json"), {"code": code, "out": out, "at": leg["at"], "until": leg["until"]})
    return leg["at"], code


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("scenario")
    p.add_argument("--on", default="a")
    p.add_argument("--to", help="where to; `b,a` moves it on again")
    p.add_argument("--between", type=float, default=20, help="seconds between one move and the next")
    p.add_argument("--do", default="none", choices=("none", "restart", "move"))
    p.add_argument("--clone", choices=("newer", "older"), help="the other machine's clone of the repository, against this one's")
    p.add_argument("--mode", action="store_true", help="the person changes the permission mode at its screen before the first move")
    p.add_argument("--clean", action="store_true", help="after the last move, what the first one kept is cleaned away, as after a week")
    p.add_argument("--spawned", action="store_true", help="opened by another session's SpawnThread, not by the person")
    p.add_argument("--writers", action="store_true")
    p.add_argument("--every", type=float, default=10)
    p.add_argument("--answer", default="after", choices=("during", "after"), help="an `asks` subject: when the person does")
    p.add_argument("--write-for", type=float, default=60, help="seconds they go on writing afterwards; less than the "
                                                               "agents' scripts last, since an agent written to after "
                                                               "its end runs and reports again")
    p.add_argument("--scale", type=float, default=1.0)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--after", type=float, default=15, help="seconds between the wanted state and what is done")
    p.add_argument("--fault", help="broken during the first move")
    p.add_argument("--expect", default="done", choices=("done", "undone"), help="what should come of the first move")
    p.add_argument("--model", default="haiku")
    p.add_argument("--look", action="store_true", help="`sminos move --check` first")
    p.add_argument("--cut", default="")
    p.add_argument("--wait", type=float, default=900)
    p.add_argument("--keep", action="store_true", help="leave the session running")
    a = p.parse_args()
    say = lambda s: print(time.strftime("%H:%M:%S"), s, flush=True)  # noqa: E731
    ms = C.machines()
    there = "b" if a.on == "a" else "a"
    if a.clone:
        say("one commit more: %s" % ms[there if a.clone == "newer" else a.on].local("trees", "advance"))
    try:
        whole(a, ms, say)
    finally:
        if a.clone:
            say("and there too: %s" % ms[a.on if a.clone == "newer" else there].local("trees", "advance"))


def whole(a, ms, say):
    rig.relay_start()       # its tunnel ends where the other machine does not answer for a while
    d = subject.start(a.scenario, a.on, a.scale, a.model, say=say, spawned=a.spawned)
    d["look"] = a.look
    subject.save(d)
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
            asked = (a.to or ("b" if a.on == "a" else "a")).split(",")
            d.update(asked=asked, clone=a.clone)
            if a.mode:
                d["mode"] = {"before": ms[a.on].local("options", d["session"]), "pressed": ms[a.on].local("shift-tab", d["session"])}
                say("the permission mode: %s" % json.dumps(d["mode"]))
            for i, to in enumerate(asked):
                if i:
                    time.sleep(a.between)
                began, code = move(d, to, a.limit, None if i else a.fault, say, "done" if i else a.expect)
                at = at or began
                if code != 0 and len(asked) > i + 1:
                    break       # the judge misses the rest
            if a.mode:
                d["mode"]["after"] = ms[d.get("home") or a.on].local("options", d["session"])
            if a.clean:
                leg = d["legs"][0]
                m = ms[leg["from"]]
                m.local("age-move", leg["op"], 8)
                code, out = m.run(["sminos", "moves", "clean", leg["op"]])
                d["clean"] = {"op": leg["op"], "code": code, "said": out.strip()}
                say("clean: %s" % json.dumps(d["clean"]))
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
        C.until(settled(d), 420, 5)     # the last messages on their way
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
