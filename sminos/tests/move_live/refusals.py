"""What a move must not write over (README.md, A4 and A8): `refusals.py [--on a] [--to b]`.

A `trees` subject; at the other end first a branch of its name at another commit, then a folder in a worktree's place:
the check refuses each, by name, and nothing there changes. Both taken away, the session moves. Then a file of the
worktree it left is changed at the first machine, and the way back is refused and the file stands."""
import argparse
import json
import os
import shlex
import sys
import time

import common as C
import run as R
import subject


def check(ms, src, dst, sid):
    code, out = ms[src].run(["sminos", "move", sid, "--to", ms[dst].name, "--check", "--json"], timeout=400)
    got = json.loads(next(ln for ln in out.splitlines() if ln.startswith("{")))
    return code, [r["text"] for r in got.get("refusals") or [{"text": got.get("refused")}]]


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("--on", default="a")
    p.add_argument("--to", default="b")
    a = p.parse_args()
    ms, bad = C.machines(), []
    say = lambda s: print(time.strftime("%H:%M:%S"), s, flush=True)  # noqa: E731

    def must(ok, what):
        say(("ok   " if ok else "BAD  ") + what)
        if not ok:
            bad.append(what)
    d = subject.start("trees", a.on, 4, say=say)
    d["home"] = a.on
    app, one = os.path.join(ms[a.on].root, "w", "app"), d["cwd"]
    branch = "rig/%s-one" % d["run"]
    q_app, q_one = shlex.quote(app), shlex.quote(one)
    try:
        there = lambda: ms[a.to].sh("cd %s && git for-each-ref; git worktree list; git status --porcelain; "  # noqa: E731
                                    "ls -laR .claude/worktrees/%s 2>/dev/null; true" % (q_app, d["run"]))
        for name, make, unmake in (
                (branch, "cd %s && git branch %s $(git commit-tree origin/main^{tree} -p origin/main -m other)" % (q_app, branch),
                 "git -C %s branch -D %s" % (q_app, branch)),
                (one, "mkdir -p %s && echo mine > %s/mine.txt" % (q_one, q_one), "rm -rf %s" % shlex.quote(os.path.dirname(one)))):
            ms[a.to].sh(make)
            before = there()
            code, why = check(ms, a.on, a.to, d["session"])
            must(code == 1 and any(name in w for w in why), "refused for %s: %s" % (name, why))
            must(there() == before, "nothing at %s changed" % ms[a.to].name)
            ms[a.to].sh(unmake)
        _, code = R.move(d, a.to, 0, None, say)
        must(code == 0, "with both gone it moves")
        if code == 0:
            ms[a.on].sh("echo 'somebody worked here' >> %s/src/part09.txt" % q_one)
            code, why = check(ms, a.to, a.on, d["session"])
            must(code == 1 and any("part09.txt" in w for w in why), "the way back is refused: %s" % why)
            must("somebody worked here" in ms[a.on].sh("tail -1 %s/src/part09.txt" % q_one), "and the file stands")
    finally:
        for k in ("a", "b"):
            if ms[k].local("look", d["session"])["pid"]:
                say("ended on %s: %s" % (ms[k].name, subject.stop(d, k)))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
