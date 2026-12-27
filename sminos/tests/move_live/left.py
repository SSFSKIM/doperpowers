"""The machine a session left (README.md, A9 and A10): `left.py <run>`, the session moved, at work elsewhere, its `on` the
machine it was started on.

Everything a person or a session could do there that would start it again is done; after each, no process there has it and
no model step was made there. Then its conversation is put back by hand and it is started: it says where it lives and
does nothing. What was put back is taken away again. Last, the addresses: a message from there, `list` and `who`."""
import argparse
import json
import os
import re
import shlex
import sys
import time

import common as C
import subject

ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("run")
    a = p.parse_args()
    d, ms, bad = subject.load(a.run), C.machines(), []
    sid, short = d["session"], d["session"][:8]
    home = ms[d["home"]]
    here = ms["b" if d["home"] == "a" else "a"]

    def must(ok, what, said=""):
        print("%s %s %s%s" % (time.strftime("%H:%M:%S"), "ok  " if ok else "BAD ", what,
                              ": " + " / ".join(ANSI.sub("", said).split("\n"))[-300:] if said else ""), flush=True)
        if not ok:
            bad.append(what)

    def here_now():
        return [x for x in here.local("status")["sessions"] if x["sessionId"] == sid or (x["sessionId"] or "").startswith(short)]

    def others():
        return {x["sessionId"] for x in here.local("status")["sessions"]} - {sid}

    def gone():
        """What a command left of it here taken away, so that the next one finds the machine as the move left it."""
        here.run(["claude", "stop", short], cwd=app)
        here.run(["claude", "rm", short], cwd=app)
        here.sh("rm -f %s/h/.claude/projects/*/%s.jsonl" % (shlex.quote(here.root), sid))
        for x in others() - before:
            must(False, "a session under another id came up: %s" % x[:8])
            here.run(["claude", "stop", x[:8]], cwd=app)
    app, before = d["cwd"], others()
    must(not here_now(), "no process of it at %s" % here.name)
    code, out = here.run(["claude", "agents", "--json", "--all"], cwd=app)
    must(short not in out, "the agents view does not list it")
    steps0 = home.local("look", sid)["loops"]["main"]["steps"]
    for argv in (["claude", "attach", short], ["claude", "respawn", short], ["claude", "logs", short],
                 ["claude", "-p", "--resume", sid, "--model", "haiku", "Say hello."], ["claude", "--bg", "--resume", sid],
                 ["claude", "--bg", "--resume", sid, "Say hello."], ["sminos", "attach", short]):
        code, out = here.run(["/usr/bin/perl", "-e", "alarm 40; exec @ARGV", *argv], cwd=app, timeout=100)
        time.sleep(5)
        said = here.run(["claude", "logs", short], cwd=app)[1] if here_now() else ""
        flat = re.sub(r"[^a-z]", "", ANSI.sub("", said).lower())      # a screen is drawn by columns: its spaces are not kept
        steps = [ln for ln in here.sh("cat %s/h/.claude/projects/*/%s.jsonl 2>/dev/null; true" % (
            shlex.quote(here.root), sid)).splitlines() if '"type":"assistant"' in ln and '"<synthetic>"' not in ln]
        must(not steps and (not here_now() or "liveson" in flat), "`%s` (exit %d): %s" % (
            " ".join(argv[:4]).replace(sid, "<id>"), code, "a process that says where it lives, no model step"
            if here_now() else "no process of it"), out.strip())
        gone()
    q = shlex.quote
    kept = here.sh("find %s -name %s | tail -1" % (q("%s/s/moved/%s" % (here.root, sid)), q(sid + ".jsonl"))).strip()
    slug = re.sub(r"[^A-Za-z0-9]", "-", app)
    back = "%s/h/.claude/projects/%s/%s.jsonl" % (here.root, slug, sid)
    here.sh("mkdir -p %s && cp -p %s %s" % (q(os.path.dirname(back)), q(kept), q(back)))
    try:
        code, out = here.run(["claude", "--bg", "--resume", sid, "Say hello and run `act extra 1 1`."], cwd=app)
        C.until(here_now, 40, 1)
        time.sleep(20)
        rows = [json.loads(x) for x in here.sh("cat %s" % q(back)).splitlines()]
        n = int(here.sh("wc -l < %s" % q(kept)))
        new = rows[n:]
        steps = [r for r in new if r.get("type") == "assistant" and (r.get("message") or {}).get("model") not in (None, "<synthetic>")]
        said = [t for t in re.findall(r"This session lives on [^\"\\]*", json.dumps(new, ensure_ascii=False))]
        must(not steps, "put back by hand, it made %d model step(s)" % len(steps))
        must(bool(said), "and says where it lives", said[0] if said else json.dumps(new)[-600:])
        code, out = here.run(["claude", "logs", short], cwd=app)
        print("         its screen: " + " / ".join(x.strip() for x in ANSI.sub("", out).splitlines() if "lives on" in x)[:300])
        must(home.local("look", sid)["pid"] is not None, "it runs on at %s" % home.name)
    finally:
        gone()
    # the addresses
    word = "left-%d" % int(time.time())
    code, out = here.run(["sminos", "say", "--to", "@rig-app/" + short, "--", "[%s] a note; nothing to answer." % word], cwd=app)
    must(code == 0, "a message from %s is taken" % here.name, out.strip())
    path = home.local("look", sid)["loops"]["main"]["path"]
    must(C.until(lambda: word in home.sh("cat %s" % q(path)), 90, 3), "and read at %s" % home.name)
    # `who` knows a session by the trailer its commits carry: one of it as made before it moved
    line = "Sminos-Session: rig#%s (rig-app on %s)" % (short, here.name)
    for m in ms.values():
        sha = m.sh("cd %s/w/app && git commit-tree 'HEAD^{tree}' -p HEAD -m made -m %s" % (shlex.quote(m.root), shlex.quote(line))).strip()
        for argv in (["sminos", "list", "--json", "--all"], ["sminos", "who", sha]):
            code, out = m.run(argv, cwd=os.path.join(m.root, "w", "app"))
            must(home.name in out and code == 0, "%s at %s says %s" % (argv[1], m.name, home.name), "" if home.name in out else out)
    code, out = here.run(["sminos", "stop-thread", "--mode", "halt", "--", "@rig-app/" + short], cwd=app, timeout=200,
                         session=sorted(before)[0])     # asked by the writer there
    # The stand-ins carry no machine-to-machine calls: that the stop is sent to its home is all that shows here.
    must(home.name in out, "a stop from %s goes to %s" % (here.name, home.name), out.strip())
    print("%s" % subject.stop(d, d["home"]))
    code, out = here.run(["sminos", "say", "--to", "@rig-app/" + short, "--", "[again-%s] a note; nothing to answer." % word], cwd=app, timeout=200)
    must(code == 0 and C.until(lambda: "again-" + word in home.sh("cat %s" % q(path)), 120, 3), "woken at %s by a message from %s" % (
        home.name, here.name), out.strip())
    must(not here_now(), "still no process of it at %s" % here.name)
    print("model steps at home meanwhile: %d" % (home.local("look", sid)["loops"]["main"]["steps"] - steps0))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
