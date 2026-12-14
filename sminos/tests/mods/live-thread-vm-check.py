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

import datetime
import glob
import json
import os
import re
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
CALL_BOUND = 15   # seconds the Agent call answers within: the 5 s wait, the CLI and the mod (B5: at once)
SMINOS_HOME = os.environ.get("SMINOS_HOME") or os.path.expanduser("~/.claude/sminos")
STARTED_RE = re.compile(r"Started thread (\S+): a persistent Claude session \(sminos, session ([0-9a-f]{8}) on ([^)\s]+)\)")
TOLD_RE = re.compile(r"the thread you started with the Agent tool runs: (\S+) \(session ([0-9a-f]{8}) on ([^)\s]+)\)")
ACCEPTED_RE = re.compile(r"Accepted thread request ([0-9a-f]{16}) for \\?\"(\S+?)\\?\"")
results = []


def seconds_between(a, b):
    def t(x):
        return datetime.datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
    try:
        return t(b) - t(a)
    except ValueError:
        return float("inf")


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

    def frames(self, word, since):
        """Rows of the main loop after row `since` that are a sminos frame carrying `word` (a prompt is none)."""
        return [r for r in self.rows()[since:] if not r.get("isSidechain") and r.get("type") == "user"
                and word in self.text(r) and "[sminos" in self.text(r) and "Call the Agent tool" not in self.text(r)]

    def agent_call(self, since):
        """The first Agent call of the main loop after row `since`, and its result: (seconds between them, the
        result's text), or None before the result."""
        rows = self.rows()[since:]
        use = next(((r, c) for r in rows if r.get("type") == "assistant" and not r.get("isSidechain")
                    for c in (r.get("message") or {}).get("content") or []
                    if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Agent"), None)
        if use is None:
            return None
        for r in rows:
            for c in (r.get("message") or {}).get("content") or [] if r.get("type") == "user" else []:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") == use[1]["id"]:
                    text = c["content"] if isinstance(c["content"], str) else json.dumps(c["content"])
                    return seconds_between(use[0].get("timestamp"), r.get("timestamp")), text
        return None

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


def request_log(rid):
    try:
        with open(os.path.join(SMINOS_HOME, "spawns", "%s.log" % rid)) as f:
            return f.read()
    except OSError:
        return ""


def made_by(rid):
    """The VMs the request's `vm up` named in its log (its `created` and `ready` lines)."""
    log = request_log(rid) if rid else ""
    return set(re.findall(r"^created   (\S+) ", log, re.M)) | set(re.findall(r"^(\S+)  ready in ", log, re.M))


def on_vm(vm, alias, short):
    """The VM's own row of the thread this request started (alias and session both), or None."""
    r = sh("devcloud", "vm", "ssh", vm, "--", "sminos", "list", "--json", timeout=180)
    try:
        rows = json.loads(r.stdout)
    except ValueError:
        return None
    return next((x for x in rows if isinstance(x, dict) and x.get("alias") == alias
                 and str(x.get("session") or "").startswith(short)), None)


def thread_case(s, alias, run, host="", isolation="", outcome_wait=300):
    """One Agent call and what follows it, every reading scoped to rows after the call's prompt and to its
    request. `run` collects what this request made (`threads`: (vm, session) once identified; `requests`)."""
    word = "%sREADY%d" % (alias.upper(), os.getpid())
    since = len(s.rows())
    typ = "sminos:thread@%s" % host if host else "sminos:thread"
    extra = ', isolation "%s"' % isolation if isolation else ""
    s.prompt('Call the Agent tool exactly once: subagent_type "%s", name "%s", model "haiku"%s, description "vm check '
             '%s", prompt "%s". Then reply with the exact text of the tool\'s result.'
             % (typ, alias, extra, alias, TASK % word))
    took, result = wait_for("the Agent call's result", 300, lambda: s.agent_call(since))
    check("%s: the call answers within %d s (%.1f s)" % (alias, CALL_BOUND, took), took <= CALL_BOUND, result[-300:])
    started, accepted = STARTED_RE.search(result), ACCEPTED_RE.search(result)
    check("%s: it answers the thread's address or an accepted request, for this alias" % alias,
          bool(started and started.group(1) == alias or accepted and accepted.group(2) == alias), result[-400:])
    if accepted:
        rid = accepted.group(1)
        run["requests"].append(rid)
        mark = "[sminos: thread request %s]" % rid
        told = wait_for("%s's outcome by message" % alias, outcome_wait, lambda: s.frames(mark, since), every=10)
        hit = TOLD_RE.search(s.text(told[-1]))
        check("%s: the outcome of request %s follows by message: its address" % (alias, rid), bool(hit),
              s.text(told[-1])[-400:])
        if not hit:
            return ""
        address, short, machine = hit.groups()
    elif started:
        _, short, machine = started.groups()
    else:
        return ""
    if host:
        check("%s: on the VM asked for" % alias, machine == host, "on %r, asked %r" % (machine, host))
    row = wait_for("%s on %s" % (alias, machine), 120, lambda: on_vm(machine, alias, short), every=10)
    run["threads"].append((machine, row["session"]))   # identified: this request's, by alias and session
    listed = wait_for("%s in sminos list --org" % alias, 300,
                      lambda: next((x for x in (json.loads(sh(SMINOS, "list", "--org", "--json").stdout or "[]"))
                                    if isinstance(x, dict) and x.get("session") == row["session"]), None), every=10)
    check("%s: sminos list --org shows it on %s, started by this session" % (alias, machine),
          listed.get("machine") == machine and listed.get("by") == NAME,
          "machine %r, by %r" % (listed.get("machine"), listed.get("by")))
    wait_for("%s's first message" % alias, 600, lambda: s.frames(word, since), every=10)
    check("%s: its first message reaches the session" % alias, bool(s.frames(word, since)))
    return machine


def vms():
    """devcloud vm ls's rows ({name, creator, ...}); raises where it gives none, never an empty list for a
    failure."""
    r = sh("devcloud", "vm", "ls", "--json", timeout=300)
    rows = json.loads(r.stdout).get("vms")
    if not isinstance(rows, list):
        raise RuntimeError("devcloud vm ls --json gave no list (exit %d): %s" % (r.returncode, r.stderr[-300:]))
    return rows


def step(what, fn):
    """A cleanup step whose failure, a timeout included, is a failed check and never skips the next."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        check(what, False, "%s: %s" % (type(e).__name__, e))


def retire(vm, session):
    """The thread this request started, retired by its whole session id (which binds that one seat only)."""
    r = sh("devcloud", "vm", "ssh", vm, "--", "sminos", "retire", session, timeout=180)
    check("%s retired on %s" % (session[:8], vm), r.returncode == 0, (r.stdout + r.stderr)[-300:])


def main():
    args = sys.argv[1:]
    remote = "--remote" in args
    vm = args[args.index("--vm") + 1] if "--vm" in args else ""
    if remote == bool(vm):
        sys.exit("usage: live-thread-vm-check.py --vm <name> | --remote")
    before = set()
    if remote:
        try:
            before = {v.get("name") for v in vms()}
        except Exception as e:  # noqa: BLE001 — no VM is made while what exists cannot be read
            sys.exit("live-thread-vm-check: devcloud's VMs cannot be listed, so no VM is made: %s" % e)
    s, run = Session(), {"threads": [], "requests": []}
    print("live thread vm check (%s, session %s):" % ("remote" if remote else vm, NAME), flush=True)
    try:
        s.start()
        if remote:
            vm = thread_case(s, "t7", run, isolation="remote", outcome_wait=1800)
        if vm:
            thread_case(s, "t3", run, host=vm)
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
    finally:
        for where, session in run["threads"]:
            step("retire %s on %s" % (session[:8], where), lambda: retire(where, session))
        step("end the session", s.end)
        if remote:
            # Every VM this run made, whatever the cases got to: the ones its requests' logs name, and the ones
            # devcloud lists as made since the start by this session. A listing that fails is said, never read as
            # none, and the logs' VMs are deleted all the same.
            made = set().union(*(made_by(r) for r in run["requests"])) if run["requests"] else set()
            sid = getattr(s, "sid", "")
            try:
                made |= {v["name"] for v in vms() if v.get("name") not in before and sid and v.get("creator") == sid[:8]}
            except Exception as e:  # noqa: BLE001
                check("devcloud's VMs listed for the cleanup", False, "%s: %s (deleting the ones the logs name: %s)"
                      % (type(e).__name__, e, sorted(made)))
            for name in sorted(made):
                def down(name=name):
                    r = sh("devcloud", "vm", "down", name, timeout=900)
                    check("the new VM %s deleted" % name, r.returncode == 0, (r.stdout + r.stderr)[-400:])
                step("delete %s" % name, down)
            step("devcloud vm ls", lambda: print(sh("devcloud", "vm", "ls", timeout=300).stdout, flush=True))
        elif not run["threads"] and run["requests"]:
            print("  note: a thread of request %s may have started on %s without being identified here: devcloud vm "
                  "ssh %s -- sminos list shows it" % (", ".join(run["requests"]), vm, vm), flush=True)
    failed = [r for r in results if not r[1]]
    print("%s: %d of %d checks passed" % ("FAILED" if failed else "passed", len(results) - len(failed), len(results)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
