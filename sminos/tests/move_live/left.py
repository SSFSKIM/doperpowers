"""The machine a session left (README.md, A9 and A10): `left.py <run>`, the session moved, at work elsewhere, its `on` the
machine it was started on.

Everything a person or a session could do there that would start it again is done; after each, no process there has it and
no model step was made there. Then its conversation is put back by hand and it is started: it says where it lives and
does nothing. What was put back is taken away again. Last, the addresses: a message from there, `list` and `who`."""
import argparse
import glob
import json
import os
import re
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
        return [s for s in here.local("status")["sessions"] if s["sessionId"] == sid or (s["sessionId"] or "").startswith(short)]
    app = d["cwd"]
    must(not here_now(), "no process of it at %s" % here.name)
    steps0 = home.local("look", sid)["loops"]["main"]["steps"]
    for argv in (["claude", "--bg", "--resume", sid], ["claude", "-p", "--resume", sid, "--model", "haiku", "Say hello."],
                 ["claude", "attach", short], ["claude", "respawn", short], ["claude", "logs", short],
                 ["sminos", "wake", sid], ["sminos", "idle-restart", sid]):
        code, out = here.run(["/usr/bin/perl", "-e", "alarm 40; exec @ARGV", *argv], cwd=app, timeout=100)
        time.sleep(2)
        got = [s["sessionId"][:8] for s in here.local("status")["sessions"]]
        must(not here_now() and not got, "`%s` (exit %d) started nothing%s" % (" ".join(argv[:4]).replace(sid, "<id>"), code,
                                                                              ", but %s runs" % got if got else ""), out.strip())
    code, out = here.run(["claude", "agents", "--json", "--all"], cwd=app)
    must(short not in out, "the agents view does not list it")
    # put back by hand
    kept = here.sh("ls %s/s/moved/%s/*/%s.jsonl %s/s/moved/%s/*/*/%s.jsonl 2>/dev/null | tail -1; true" % (
        here.root, sid, sid, here.root, sid, sid)).strip()
    if not kept:
        kept = here.sh("find %s/s/moved/%s -name '%s.jsonl' | tail -1" % (here.root, sid, sid)).strip()
    slug = re.sub(r"[^A-Za-z0-9]", "-", app)
    back = "%s/h/.claude/projects/%s/%s.jsonl" % (here.root, slug, sid)
    here.sh("mkdir -p %s && cp -p %s %s" % (os.path.dirname(back), kept, back))
    try:
        code, out = here.run(["claude", "--bg", "--resume", sid, "Say hello and run `act extra 1 1`."], cwd=app)
        C.until(here_now, 40, 1)
        time.sleep(20)
        rows = [json.loads(x) for x in here.sh("cat %s" % back).splitlines()]
        n = int(here.sh("wc -l < %s" % kept))
        new = rows[n:]
        steps = [r for r in new if r.get("type") == "assistant" and (r.get("message") or {}).get("model") not in (None, "<synthetic>")]
        said = [t for t in re.findall(r"This session lives on [^\"\\]*", json.dumps(new, ensure_ascii=False))]
        must(not steps, "put back by hand, it made %d model step(s)" % len(steps))
        must(bool(said), "and says where it lives", said[0] if said else json.dumps(new)[-600:])
        code, out = here.run(["claude", "logs", short], cwd=app)
        print("         its screen: " + " / ".join(x.strip() for x in ANSI.sub("", out).splitlines() if "lives on" in x)[:300])
        must(home.local("look", sid)["pid"] is not None, "it runs on at %s" % home.name)
    finally:
        here.run(["claude", "stop", short], cwd=app)
        here.run(["claude", "rm", short], cwd=app)
        here.sh("rm -f %s; rm -rf %s/h/.claude/jobs/%s/state.json" % (back, here.root, short))
    # the addresses
    word = "left-%d" % int(time.time())
    code, out = here.run(["sminos", "say", "--to", "@rig-app/" + short, "--", "[%s] a note; nothing to answer." % word], cwd=app)
    must(code == 0, "a message from %s is taken" % here.name, out.strip())
    path = home.local("look", sid)["loops"]["main"]["path"]
    must(C.until(lambda: word in home.sh("cat %s" % path), 90, 3), "and read at %s" % home.name)
    for m in ms.values():
        for argv in (["sminos", "list", "--json", "--all"], ["sminos", "who", sid, "--json"]):
            code, out = m.run(argv, cwd=os.path.join(m.root, "w", "app"))
            must(home.name in out and code == 0, "%s at %s says %s" % (argv[1], m.name, home.name), "" if home.name in out else out)
    code, out = here.run(["sminos", "stop-thread", "--mode", "halt", "--", "@rig-app/" + short], cwd=app, timeout=200)
    must(code == 0 and C.until(lambda: home.local("look", sid)["pid"] is None, 60, 2), "halted from %s" % here.name, out.strip())
    code, out = here.run(["sminos", "say", "--to", "@rig-app/" + short, "--", "[again-%s] a note; nothing to answer." % word], cwd=app, timeout=200)
    must(code == 0 and C.until(lambda: "again-" + word in home.sh("cat %s" % path), 120, 3), "woken at %s by a message from %s" % (
        home.name, here.name), out.strip())
    must(not here_now(), "still no process of it at %s" % here.name)
    print("model steps at home meanwhile: %d" % (home.local("look", sid)["loops"]["main"]["steps"] - steps0))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
