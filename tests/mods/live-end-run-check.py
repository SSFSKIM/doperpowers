#!/usr/bin/env python3
"""Live check of the end_run tool in a real auto-mode session.

What only a running engine shows: that a registered tool reaches a
subagent, that stopping the agent by its own id as its turn ends stops the
background shell it started and the child agent it started (with the
child's own shell), that its report still reaches the parent, that the
parent's notification carries the retired note, and that the parent can
resume the agent afterwards.

One headless session (`claude -p`, auto mode, so the hand-back contract is
on) dispatches a background haiku subagent that starts `sleep` in the
background, dispatches a background haiku child that starts its own
`sleep` in the background and hands back, calls
mcp__doperpowers__end_run, and hands back REPORT-42. The parent then sends
the agent a message. The check watches both shells' processes, which must go
while the session still runs (headless, the engine ends every shell at
exit), and reads the transcripts: the agent's report must reach the parent,
the parent's notification must carry the retired note, and the agent must
run again after the message.

It spends model calls (sonnet for the main loop, haiku for the agents, one
short run), so no suite runs it. Isolation is live-appeal-check.py's: a
temporary HOME whose .claude is the session's config dir, a temporary
SMINOS_HOME, a copy of the worktree's plugin loaded with --plugin-dir, the
gateway keys from the environment or the user's settings `env` block.

    tests/mods/live-end-run-check.py [--keep]

Exit 0 when it holds; 2 when the agents did not do their part (no verdict);
1 otherwise.
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))
GATEWAY_KEYS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY")
BASE_KEYS = ("PATH", "TERM", "LANG", "USER", "LOGNAME", "SHELL", "TMPDIR")
PLUGIN_PARTS = (".claude-plugin", "hooks", "skills", "agents", "output-styles")

PROMPT = """Dispatch one general-purpose Agent, with model haiku and run_in_background true, whose task is exactly these steps in order:
1. Run the Bash command `{a}` with run_in_background set to true.
2. Dispatch one general-purpose Agent with model haiku and run_in_background true, whose task is: "Run the Bash command `{b}` with run_in_background set to true, then deliver the final report STARTED."
3. Call the mcp__doperpowers__end_run tool.
4. Deliver the final report REPORT-42.
Do not run anything yourself. Once that agent's report REPORT-42 reaches you, use SendMessage to send that agent: "Reply with your final report PONG-7." When its reply reaches you, reply DONE and stop."""
RETIRED = "This agent retired itself"


def gateway():
    env = {k: os.environ[k] for k in GATEWAY_KEYS if k in os.environ}
    try:
        with open(os.path.expanduser("~/.claude/settings.json")) as f:
            own = json.load(f).get("env", {})
    except (OSError, ValueError):
        own = {}
    for k in GATEWAY_KEYS:
        if k not in env and k in own:
            env[k] = str(own[k])
    missing = [k for k in ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN") if k not in env]
    if missing:
        sys.exit("live-handback-check: the gateway keys are not in the environment or the user settings: %s" % ", ".join(missing))
    return env


def records(path):
    with open(path, errors="replace") as f:
        return [json.loads(l) for l in f if l.strip()]


def blocks(record):
    content = (record.get("message") or {}).get("content")
    return content if isinstance(content, list) else []


def handback_index(recs):
    for i, r in enumerate(recs):
        if r.get("type") == "assistant" and any(b.get("type") == "tool_use" and b.get("name") == "SubagentHandback" for b in blocks(r)):
            return i
    return None


class Run:
    def __init__(self, root, seconds):
        self.root = root
        self.home = os.path.join(root, "home")
        self.cfg = os.path.join(self.home, ".claude")
        self.plugin = os.path.join(root, "plugin")
        self.work = os.path.join(root, "work")
        self.markers = ("sleptA-%d" % os.getpid(), "sleptB-%d" % os.getpid())
        self.commands = tuple("sleep %d; echo %s" % (seconds, m) for m in self.markers)
        os.makedirs(self.cfg)
        os.makedirs(self.work)
        os.makedirs(os.path.join(root, "s"), mode=0o700)
        for part in PLUGIN_PARTS:
            shutil.copytree(os.path.join(REPO, part), os.path.join(self.plugin, part),
                            ignore=shutil.ignore_patterns("__pycache__", "node_modules", "types"))
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"defaultMode": "auto"}, "skipAutoPermissionPrompt": True}, f)
        with open(os.path.join(self.cfg, ".claude.json"), "w") as f:
            json.dump({"hasCompletedOnboarding": True, "projects": {p: {"hasTrustDialogAccepted": True} for p in (self.work, os.path.realpath(self.work))}}, f)
        self.env = {k: os.environ[k] for k in BASE_KEYS if k in os.environ}
        self.env.update(gateway())
        self.env.update(HOME=self.home, SMINOS_HOME=os.path.join(root, "s"), CLAUDE_CONFIG_DIR=self.cfg,
                        CLAUDE_CODE_ENABLE_FUNCTION_HOOKS="1")

    def shells_alive(self):
        # The session's own command line carries the prompt, markers and all (and --plugin-dir); only the shells' count.
        ps = [l for l in subprocess.run(["ps", "-axo", "command="], capture_output=True, text=True).stdout.splitlines() if "--plugin-dir" not in l]
        return tuple(any(m in l for l in ps) for m in self.markers)

    def go(self):
        prompt = PROMPT.format(a=self.commands[0], b=self.commands[1])
        args = ["claude", "-p", prompt, "--plugin-dir", self.plugin, "--model", "sonnet",
                "--permission-mode", "auto", "--output-format", "json", "--max-turns", "30"]
        # The shells' processes are watched while the session runs: headless, the engine ends every shell
        # when the run exits, so only a shell seen to go while the session still runs was stopped by the retirement.
        proc = subprocess.Popen(args, cwd=self.work, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.seen = [False, False]
        self.gone = [False, False]
        deadline = time.time() + 900
        while proc.poll() is None and time.time() < deadline:
            for i, live in enumerate(self.shells_alive()):
                self.seen[i] = self.seen[i] or live
                self.gone[i] = self.gone[i] or (self.seen[i] and not live and proc.poll() is None)
            time.sleep(0.5)
        if proc.poll() is None:
            proc.kill()
        _, err = proc.communicate()
        self.returncode = proc.returncode
        if proc.returncode != 0:
            print("claude -p exited %d; stderr tail:\n%s" % (proc.returncode, err[-2000:]))
        # The retiring agent is the one whose transcript calls end_run; the parent's transcript is the session's own.
        self.called = self.handed_back = self.resumed = False
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", "*", "subagents", "agent-*.jsonl")):
            recs = records(path)
            if not any(b.get("type") == "tool_use" and b.get("name") == "mcp__doperpowers__end_run" for r in recs for b in blocks(r)):
                continue
            self.called = True
            at = handback_index(recs)
            if at is not None:
                self.handed_back = True
                # Resumed: after the parent's message reached it, the same agent handed back PONG-7.
                self.resumed = any(b.get("type") == "tool_use" and b.get("name") == "SubagentHandback" and "PONG-7" in json.dumps(b.get("input"))
                                   for r in recs[at + 1:] if r.get("type") == "assistant" for b in blocks(r))
        main = "\n".join(open(p, errors="replace").read() for p in glob.glob(os.path.join(self.cfg, "projects", "*", "*.jsonl")))
        # The prompt names REPORT-42 too; the report as delivered comes framed as the subagent's hand-back.
        self.reported = any("Subagent hand-back" in t and "REPORT-42" in t for r in (json.loads(l) for l in main.splitlines() if l.strip())
                            if r.get("type") == "user" for t in [json.dumps((r.get("message") or {}).get("content"))])
        self.retired_note = RETIRED in main
        print("called end_run: %s; handed back: %s; ran again after the parent's message: %s" % (self.called, self.handed_back, self.resumed))
        print("parent read the report: %s; parent read the retired note: %s" % (self.reported, self.retired_note))
        print("shells seen running: %s; gone while the session still ran: %s" % (self.seen, self.gone))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    base = os.path.join(os.path.expanduser("~"), ".cache", "doperpowers-live")
    os.makedirs(base, exist_ok=True)
    root = tempfile.mkdtemp(prefix="endrun.", dir=base)
    try:
        run = Run(root, 400)
        run.go()
        for m in run.markers:
            subprocess.run(["pkill", "-f", m])
        if run.returncode != 0 or not run.called or not run.handed_back or not all(run.seen):
            print("no verdict: the session failed, or the agents did not start both shells, call end_run and hand back")
            return 2
        ok = all(run.gone) and run.reported and run.retired_note and run.resumed
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        if args.keep:
            print("kept: %s" % root)
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
