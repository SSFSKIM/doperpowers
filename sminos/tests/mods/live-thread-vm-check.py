#!/usr/bin/env python3
"""Live check of a thread on a devcloud VM through the Agent tool (the sminos
agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md,
B10; acceptance A12 and A6's `isolation: "remote"`), in the real
environment: this machine's enrollment, the org, devcloud and a project the
enrollment carries (this checkout's), since the VM driver refuses anything
less.

    --vm <name>   `sminos:thread@<name>` on a live VM: the call answers at once,
                  the outcome follows by message where it came after the call,
                  `sminos list --org` shows t3 on that machine with this session
                  as `by`, and its first message reaches the session.
    --remote      `isolation: "remote"`: a new VM (it costs money; run it only
                  with the owner's yes), the outcome by message, the thread's
                  first message; then the --vm case on that VM; then the VM is
                  deleted (`devcloud vm down`) and `devcloud vm ls` printed.

The requester is a throwaway interactive session of its own (haiku) in this
checkout, with this branch's sminos plugin in place of the installed one and
function hooks on; it messages no other session. Its branch must be pushed at
HEAD (the new VM checks it out). Each thread it starts is retired on its VM
(`devcloud vm ssh <vm> -- sminos retire <alias>`) before the check exits, and
the session is ended.

    sminos/tests/mods/live-thread-vm-check.py --vm <name> | --remote
"""

import glob
import json
import os
import shlex
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.realpath(os.path.join(HERE, "..", ".."))
CHECKOUT = os.path.realpath(os.path.join(PLUGIN, ".."))
SMINOS = os.path.join(PLUGIN, "skills", "sminos", "scripts", "sminos")
NAME = "vmcheck%d" % os.getpid()
TMUX = ["tmux", "-L", "vmc-%d" % os.getpid(), "-f", "/dev/null"]
TASK = ('Your only task: call the SendMessage tool once, to the address the paragraph above tells you to report to, '
        'with the message "%s" (else run sminos say with it in Bash). Then stop.')
results = []


def check(what, ok, detail=""):
    results.append((what, ok))
    print("  %s %s%s" % ("ok  " if ok else "FAIL", what, (" — " + detail) if detail and not ok else ""), flush=True)


def wait_for(what, seconds, fn, every=2.0):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(every)
    raise TimeoutError("timed out after %ss waiting for %s" % (seconds, what))


def sh(*argv, timeout=120):
    return subprocess.run(list(argv), capture_output=True, text=True, timeout=timeout)


class Session:
    def start(self):
        settings = json.dumps({"enabledPlugins": {"sminos@doperpowers": False},
                               "permissions": {"allow": ["Agent", "SendMessage"]}})
        inner = ("cd %s && CLAUDE_CODE_ENABLE_FUNCTION_HOOKS=1 exec claude --model haiku --plugin-dir %s --settings %s "
                 "--permission-mode default -n %s") % (shlex.quote(CHECKOUT), shlex.quote(PLUGIN), shlex.quote(settings),
                                                       NAME)
        subprocess.run(TMUX + ["new-session", "-d", "-s", "vmc", "-x", "200", "-y", "50", inner], check=True)
        rec = wait_for("the session's record", 90, self.record)
        self.sid = rec["sessionId"]
        wait_for("the session in its project", 120, lambda: self.row(NAME))

    def record(self):
        for p in glob.glob(os.path.expanduser("~/.claude/sessions/*.json")):
            try:
                with open(p) as f:
                    d = json.load(f)
            except (OSError, ValueError):
                continue
            if d.get("name") == NAME:
                return d
        return None

    def rows(self):
        out = []
        for p in glob.glob(os.path.expanduser("~/.claude/projects/*/%s.jsonl" % self.sid)):
            with open(p) as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    def text(self, row):
        return json.dumps(row.get("message"))

    def tool_results(self, word):
        return [self.text(r) for r in self.rows() if r.get("type") == "user" and "tool_result" in self.text(r)
                and word in self.text(r)]

    def frames(self, word):
        """Rows of the main loop that are a sminos frame carrying `word` (a prompt naming it is none)."""
        return [r for r in self.rows() if not r.get("isSidechain") and word in self.text(r)
                and "[sminos" in self.text(r) and "Call the Agent tool" not in self.text(r)]

    def row(self, alias, org=False):
        r = sh(SMINOS, "list", *(["--org"] if org else []), "--json")
        try:
            rows = json.loads(r.stdout)
        except ValueError:
            return None
        return next((x for x in rows if isinstance(x, dict) and x.get("alias") == alias), None)

    def prompt(self, text):
        subprocess.run(TMUX + ["send-keys", "-t", "vmc", "-l", text], check=True)
        time.sleep(0.3)
        subprocess.run(TMUX + ["send-keys", "-t", "vmc", "Enter"], check=True)

    def end(self):
        subprocess.run(TMUX + ["kill-server"], capture_output=True)


def agent_call(s, alias, word, host="", isolation=""):
    typ = "sminos:thread@%s" % host if host else "sminos:thread"
    extra = ', isolation "%s"' % isolation if isolation else ""
    s.prompt('Call the Agent tool exactly once: subagent_type "%s", name "%s", model "haiku"%s, description "vm check '
             '%s", prompt "%s". Then reply with the exact text of the tool\'s result.'
             % (typ, alias, extra, alias, TASK % word))
    got = wait_for("the Agent call's result", 300, lambda: s.tool_results("Started thread %s" % alias)
                   or s.tool_results("Accepted thread request") or s.tool_results("not started")
                   or s.tool_results("Not known whether thread"))
    return got[-1]


def thread_case(s, alias, host="", isolation="", outcome_wait=300):
    word = "%sREADY%d" % (alias.upper(), os.getpid())
    t0 = time.time()
    result = agent_call(s, alias, word, host, isolation)
    check("%s: the call answers with what is known (%.0f s)" % (alias, time.time() - t0),
          "Started thread %s" % alias in result or "Accepted thread request" in result, result[-400:])
    if "Accepted thread request" in result:
        told = wait_for("%s's outcome by message" % alias, outcome_wait,
                        lambda: s.frames("the thread you started with the Agent tool runs")
                        or s.frames("you asked for with the Agent tool was not started")
                        or s.frames("you asked for with the Agent tool started is not known"), every=10)
        check("%s: the outcome follows by message, the thread's address" % alias,
              "the thread you started with the Agent tool runs" in s.text(told[-1]), s.text(told[-1])[-400:])
    row = wait_for("%s in sminos list --org" % alias, 300, lambda: s.row(alias, org=True), every=10)
    check("%s: sminos list --org shows it on its VM, started by this session" % alias,
          row.get("machine") not in ("", None, os.uname().nodename) and row.get("by") == NAME,
          "machine %r, by %r" % (row.get("machine"), row.get("by")))
    wait_for("%s's first message" % alias, 600, lambda: s.frames(word), every=10)
    check("%s: its first message reaches the session" % alias, bool(s.frames(word)))
    return row.get("machine") or ""


def vms():
    """devcloud vm ls's rows ({name, creator, ...}), [] where it gives none."""
    try:
        return json.loads(sh("devcloud", "vm", "ls", "--json", timeout=300).stdout).get("vms") or []
    except (ValueError, AttributeError, subprocess.TimeoutExpired):
        return []


def retire(vm, alias):
    r = sh("devcloud", "vm", "ssh", vm, "--", "sminos", "retire", alias, timeout=180)
    check("%s retired on %s" % (alias, vm), r.returncode == 0, (r.stdout + r.stderr)[-300:])


def main():
    args = sys.argv[1:]
    remote = "--remote" in args
    vm = args[args.index("--vm") + 1] if "--vm" in args else ""
    if remote == bool(vm):
        sys.exit("usage: live-thread-vm-check.py --vm <name> | --remote")
    s, started = Session(), []
    before = {v.get("name") for v in vms()} if remote else set()
    print("live thread vm check (%s, session %s):" % ("remote" if remote else vm, NAME), flush=True)
    try:
        s.start()
        if remote:
            vm = thread_case(s, "t7", isolation="remote", outcome_wait=1800)
            started.append((vm, "t7"))
        started.append((vm, "t3"))
        thread_case(s, "t3", host=vm)
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
    finally:
        for where, alias in started:
            if where:
                retire(where, alias)
        s.end()
        # Every VM made by this session (created after the check began, its creator this session's short id),
        # whatever the case got to: a VM is never left behind.
        for v in [v for v in vms() if remote and v.get("name") not in before
                  and v.get("creator") == getattr(s, "sid", "")[:8] and getattr(s, "sid", "")]:
            r = sh("devcloud", "vm", "down", v["name"], timeout=900)
            check("the new VM %s deleted" % v["name"], r.returncode == 0, (r.stdout + r.stderr)[-400:])
        if remote:
            print(sh("devcloud", "vm", "ls", timeout=300).stdout, flush=True)
    failed = [r for r in results if not r[1]]
    print("%s: %d of %d checks passed" % ("FAILED" if failed else "passed", len(results) - len(failed), len(results)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
