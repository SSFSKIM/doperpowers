#!/usr/bin/env python3
"""live-sheet-runner.sh, the live sheet check's runner for a line booked on the second Mac, run where no engine or
model is. Its environment is stubbed: a repository of its own whose origin holds the runner, the module it reads the
check's names from (live-bridge-check.py) and a stand-in for live-sheet-check.py; a stand-in `claude` where the
engine's installer puts it, and a stand-in `tmux`; a HOME whose settings file holds the gateway variables. It asserts:

- with every check passing before start-by, the runner fetches the sha, starts the check from a worktree at it with
  the arguments given and the gateway variables taken from the settings file, and ends with the outcome and the log;
- a missing `claude`, a missing gateway variable, a sha the repository does not have (a wrong head) and a start-by
  already past each refuse to start, naming the check that failed, and the check is never started; so do a sha whose
  check predates the runner (it could not be stopped at stop-at) and a run that names no case;
- no variable's value is printed, whatever the outcome, nor left in the log, though the check printed one (a model's
  with its suffix dropped too); a variable exported empty is taken from the settings file;
- a failed check's evidence directory is printed; a check still running at stop-at is stopped, and its evidence
  printed;
- each run removes its worktree, and the check's tmux socket by the path its server's name resolves to, and no other
  server's socket; a check that ended without its own cleanup has its scratch root removed, and under --keep its env
  file alone.

Run by tests/mods/run.sh (the sminos-mods gate).
"""
import datetime
import json
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.realpath(__file__))
runpy.run_path(os.path.join(HERE, "..", "git_isolation.py"))
FAILED = []
GATEWAY = {k: "lsr-value-%d" % i for i, k in enumerate((
    "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL", "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY"))}
GATEWAY["ANTHROPIC_DEFAULT_HAIKU_MODEL"] += "[1m]"   # a model the check prints without its suffix
CHECKS = ("claude", "path", "gateway", "head")

# The check, stood in for: it records what it was started with, leaves its tmux server's socket as a killed server
# does, and passes, fails having saved its evidence, runs until it is stopped and then saves it, or crashes, leaving its
# scratch root and the env file in it.
STAND_IN = r'''
import importlib.util, json, os, re, signal, socket, sys, tempfile, time
here = os.path.dirname(os.path.realpath(__file__))
spec = importlib.util.spec_from_file_location("lb", os.path.join(here, "live-bridge-check.py"))
lb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lb)
left = socket.socket(socket.AF_UNIX)
left.bind(lb.tmux_socket(["tmux", "-L", "shl-%d" % os.getpid()]))
mode = os.environ["STUB_MODE"]
root = tempfile.mkdtemp(prefix="brl.", dir="/tmp") if mode == "crash" else "/tmp/brl.standin"
if mode == "crash":
    with open(os.path.join(root, "env"), "w") as f:
        f.write("export ANTHROPIC_AUTH_TOKEN=x\n")
with open(os.environ["STUB_RECORD"], "w") as f:
    json.dump({"argv": sys.argv[1:], "cwd": os.getcwd(), "pid": os.getpid(), "root": root,
               "gateway": {k: os.environ.get(k) for k in lb.GATEWAY_KEYS}}, f)
print("live sheet check (%s):" % root, flush=True)
if mode == "pass":
    print("live-sheet-check: 3 passed")
    sys.exit(0)
if mode == "hang":
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        time.sleep(300)
    except KeyboardInterrupt:
        pass
print("  saved for the failure: " + os.environ["STUB_SAVED"])
model = os.environ["ANTHROPIC_DEFAULT_HAIKU_MODEL"]
print("FAIL the check ran to its end: stand-in, with %s, printed as %s" % (model, re.sub(r"\[[^\]]*\]$", "", model)))
if mode == "crash":
    os.kill(os.getpid(), signal.SIGKILL)
print("live-sheet-check: 0 passed, 1 failed")
sys.exit(1)
'''


def check(ok, what):
    print("%s %s" % ("ok  " if ok else "FAIL", what))
    if not ok:
        FAILED.append(what)


def git(*args, cwd=None):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                           "-c", "commit.gpgsign=false", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def commit(src, message):
    git("commit", "-q", "--allow-empty", "-m", message, cwd=src)
    return git("rev-parse", "HEAD", cwd=src)


def at(seconds):
    """HH:MM:SS, UTC, `seconds` from now."""
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)).strftime("%H:%M:%S")


class Rig:
    def __init__(self):
        self.base = tempfile.mkdtemp(prefix="lsr-test.", dir="/tmp")
        src, origin, self.local = (os.path.join(self.base, n) for n in ("src", "origin.git", "local"))
        mods = os.path.join(src, "sminos", "tests", "mods")
        os.makedirs(mods)
        shutil.copy(os.path.join(HERE, "..", "git_isolation.py"), os.path.join(src, "sminos", "tests"))
        for name in ("live-sheet-runner.sh", "live-bridge-check.py"):
            shutil.copy(os.path.join(HERE, name), mods)
        with open(os.path.join(mods, "live-sheet-check.py"), "w") as f:
            f.write(STAND_IN)
        git("init", "-q", src)
        git("add", "-A", cwd=src)
        commit(src, "the runner")
        git("init", "-q", "--bare", origin)
        git("push", "-q", origin, "main", cwd=src)
        git("clone", "-q", origin, self.local)
        self.runner = os.path.join(self.local, "sminos", "tests", "mods", "live-sheet-runner.sh")
        # A sha whose check predates the runner: its module has no tmux_socket.
        git("checkout", "-q", "-b", "earlier", cwd=src)
        bridge = os.path.join(mods, "live-bridge-check.py")
        with open(bridge) as f:
            text = f.read()
        with open(bridge, "w") as f:
            f.write(re.sub(r"\ndef tmux_socket\(.*?(?=\n\n\n)", "", text, flags=re.S))
        git("commit", "-q", "-am", "an earlier check", cwd=src)
        self.earlier = git("rev-parse", "HEAD", cwd=src)
        git("push", "-q", origin, "earlier", cwd=src)
        git("checkout", "-q", "main", cwd=src)
        # The sha a line runs is pushed after the runner's checkout was made: the runner fetches it.
        self.sha = commit(src, "the sha a line runs")
        git("push", "-q", origin, "main", cwd=src)
        # A sha never pushed: the worktree's head cannot be it.
        self.unpushed = commit(src, "never pushed")
        self.bin = os.path.join(self.base, "bin")
        os.makedirs(self.bin)
        self.tmux_log = os.path.join(self.base, "tmux.log")
        with open(os.path.join(self.bin, "tmux"), "w") as f:
            f.write('#!/bin/sh\necho "$*" >> "$STUB_TMUX_LOG"\nexit 1\n')
        os.chmod(os.path.join(self.bin, "tmux"), 0o755)
        self.path = self.bin + ":/usr/bin:/bin"
        # tmux's socket folder, holding two other servers' sockets beside the ones the stand-ins leave.
        self.tmux_dir = os.path.join(self.base, "t")
        self.sockets = os.path.join(os.path.realpath(self.tmux_dir), "tmux-%d" % os.getuid())
        os.makedirs(self.sockets, 0o700)
        self.held = []
        for name in ("default", "shl-1"):
            self.held.append(socket.socket(socket.AF_UNIX))
            self.held[-1].bind(os.path.join(self.sockets, name))
        self.runs = 0

    def run(self, sha=None, start=3600, stop=7200, mode="pass", claude=True, unset=(), args=("--case", "html-preview"),
            exported=None):
        self.runs += 1
        run = os.path.join(self.base, "run-%d" % self.runs)
        home = os.path.join(run, "home")
        os.makedirs(os.path.join(home, ".claude"))
        with open(os.path.join(home, ".claude", "settings.json"), "w") as f:
            json.dump({"env": {k: v for k, v in GATEWAY.items() if k not in unset}}, f)
        if claude:
            os.makedirs(os.path.join(home, ".local", "bin"))
            with open(os.path.join(home, ".local", "bin", "claude"), "w") as f:
                f.write('#!/bin/sh\n[ "$1" = --version ] && echo "2.1.337 (Claude Code)"\n')
            os.chmod(os.path.join(home, ".local", "bin", "claude"), 0o755)
        record = os.path.join(run, "record.json")
        env = {"PATH": self.path, "HOME": home, "USER": "me", "LOGNAME": "me", "LANG": "C", "TMUX_TMPDIR": self.tmux_dir,
               "STUB_MODE": mode, "STUB_RECORD": record, "STUB_SAVED": os.path.join(run, "evidence"),
               "STUB_TMUX_LOG": self.tmux_log, **(exported or {})}
        open(self.tmux_log, "w").close()
        r = subprocess.run(["bash", self.runner, sha or self.sha, at(start), at(stop), *args], env=env,
                           capture_output=True, text=True, timeout=240)
        out = r.stdout + r.stderr
        rec = None
        if os.path.exists(record):
            with open(record) as f:
                rec = json.load(f)
        with open(self.tmux_log) as f:
            tmux = f.read().splitlines()
        wt = next((l.split(": ", 1)[1] for l in out.splitlines() if l.startswith("worktree: ")), None)
        log = next((l.split(": ", 1)[1] for l in out.splitlines() if l.startswith("log: ")), None)
        logged = ""
        if log and os.path.exists(log):
            with open(log) as f:
                logged = f.read()
        return types.SimpleNamespace(code=r.returncode, out=out, rec=rec, tmux=tmux, wt=wt, run=run, home=home,
                                     logged=logged)

    def checks(self, out):
        """Each check's line, by name: "ok", or "FAIL, <why>"."""
        return {l.split(":")[0][len("CHECK "):]: l.split(": ", 1)[1] for l in out.splitlines() if l.startswith("CHECK ")}

    def common(self, what, r):
        """What every run holds: no value printed, the worktree removed, and the sockets as they should be."""
        shown = [k for k, v in GATEWAY.items() if v in r.out + r.logged or v.replace("[1m]", "") in r.out + r.logged]
        check(not shown, "%s: no gateway variable's value is printed or logged (%r)" % (what, shown))
        logs = os.path.join(r.home, ".local", "share", "sminos-live-sheet")
        kept = os.listdir(logs) if os.path.isdir(logs) else []
        check(len(kept) == (1 if r.rec is not None else 0), "%s: a log is kept only for a check started (%r)" % (
            what, kept))
        trees = git("worktree", "list", "--porcelain", cwd=self.local).count("worktree ")
        check(r.wt is not None and not os.path.exists(r.wt) and trees == 1,
              "%s: the run's worktree is removed (%r, %d left)" % (what, r.wt, trees))
        left = sorted(os.listdir(self.sockets))
        check(left == ["default", "shl-1"], "%s: no stand-in's socket is left, and the other servers' are (%r)" % (
            what, left))

    def close(self):
        for s in self.held:
            s.close()
        shutil.rmtree(self.base, ignore_errors=True)


def refused(rig, what, r, failing):
    got = rig.checks(r.out)
    check(r.code == 2 and "NOT STARTED" in r.out and r.rec is None and "STARTED " not in r.out,
          "%s: the runner refuses to start, and the check is never started (exit %r)" % (what, r.code))
    check(set(got) == set(CHECKS) and all(got[c].startswith("FAIL") == (c in failing) for c in CHECKS),
          "%s: the check that refuses is named, %s (%r)" % (what, ", ".join(failing) or "none", got))


def main():
    rig = Rig()
    try:
        check(shutil.which("claude", path=rig.path) is None, "no claude on the stubbed PATH but the stand-in's")

        # The token exported empty, as a shell profile can leave it: the settings file's is taken.
        r = rig.run(exported={"ANTHROPIC_AUTH_TOKEN": ""})
        got = rig.checks(r.out)
        check(r.code == 0 and "OUTCOME passed" in r.out and list(got) == list(CHECKS)
              and all(v == "ok" for v in got.values()) and "STARTED " in r.out,
              "every check passes before start-by: the check starts and passes (exit %r; %r)" % (r.code, got))
        rec = r.rec or {}
        check(rec.get("argv") == ["--case", "html-preview"] and r.wt
              and os.path.realpath(rec.get("cwd", "")) == os.path.realpath(r.wt),
              "the check runs from the sha's worktree with the arguments given (%r)" % rec)
        check(rec.get("gateway") == GATEWAY,
              "the check has the gateway variables from the settings file, the one exported empty among them")
        logs = os.path.join(r.home, ".local", "share", "sminos-live-sheet")
        check(any(l.startswith("log: " + logs) for l in r.out.splitlines()) and "evidence: " not in r.out,
              "a passed run names its log, and no evidence")
        check(r.tmux == ["-L shl-%d kill-server" % rec.get("pid", -1)],
              "the tmux server killed is the check's own, named for its process (%r)" % r.tmux)
        rig.common("passed", r)

        r = rig.run(mode="fail")
        check(r.code == 1 and "OUTCOME failed" in r.out and "evidence: " + os.path.join(r.run, "evidence") in r.out
              and "FAIL the check ran to its end: stand-in, with <ANTHROPIC_DEFAULT_HAIKU_MODEL>, printed as "
                  "<ANTHROPIC_DEFAULT_HAIKU_MODEL>" in r.out
              and "with <ANTHROPIC_DEFAULT_HAIKU_MODEL>" in r.logged,
              "a failed check: the outcome, its FAIL lines and the evidence directory it saved, a value it printed "
              "replaced by its name (exit %r)" % r.code)
        rig.common("failed", r)

        r = rig.run(mode="crash")
        root = (r.rec or {}).get("root", "")
        check(r.code == 1 and root.startswith("/tmp/brl.") and not os.path.exists(root),
              "a check that ended without its own cleanup has its scratch root removed (exit %r, %r)" % (r.code, root))
        rig.common("crashed", r)

        r = rig.run(mode="crash", args=("--case", "html-preview", "--keep"))
        root = (r.rec or {}).get("root", "")
        check(r.code == 1 and os.path.isdir(root) and not os.path.exists(os.path.join(root, "env")),
              "under --keep it keeps that root, and removes the env file in it (exit %r, %r)" % (r.code, root))
        shutil.rmtree(root, ignore_errors=True)
        rig.common("crashed, kept", r)

        r = rig.run(claude=False)
        refused(rig, "a missing claude", r, ("claude",))
        rig.common("a missing claude", r)

        r = rig.run(unset=("ANTHROPIC_AUTH_TOKEN",))
        refused(rig, "a missing variable", r, ("gateway",))
        check("not set: ANTHROPIC_AUTH_TOKEN" in r.out, "the variable missing is named")
        rig.common("a missing variable", r)

        r = rig.run(sha=rig.unpushed)
        refused(rig, "a wrong head", r, ("claude", "path", "gateway", "head"))
        rig.common("a wrong head", r)

        r = rig.run(sha=rig.earlier)
        refused(rig, "a sha whose check predates the runner", r, ("head",))
        check("predates this runner" in r.out, "the earlier check's refusal says why")
        rig.common("an earlier check", r)

        r = rig.run(start=-120)
        refused(rig, "a start-by already past", r, ())
        check("start-by has passed" in r.out, "the start-by's refusal says so")
        rig.common("a start-by already past", r)

        for args in (("--guard-plugin", "x"), ("--keep", "--case"), ("--case", "--keep")):
            r = rig.run(args=args)
            check(r.code == 2 and "usage:" in r.out and r.rec is None and r.wt is None,
                  "a run that names no case is refused before anything is made (%r: exit %r)" % (args, r.code))

        r = rig.run(start=10, stop=11, mode="hang")
        check(r.code == 124 and "STOPPING at stop-at" in r.out and "OUTCOME stopped at stop-at" in r.out
              and r.rec is not None and "evidence: " + os.path.join(r.run, "evidence") in r.out,
              "a check running at stop-at is stopped, and the evidence it saved is printed (exit %r)" % r.code)
        rig.common("stopped", r)
    finally:
        rig.close()


if __name__ == "__main__":
    main()
    print("test_live_sheet_runner: %s" % ("%d failed" % len(FAILED) if FAILED else "all passed"))
    sys.exit(1 if FAILED else 0)
