#!/usr/bin/env python3
"""Live check of the end_run tool in a real auto-mode session.

What only a running engine shows: that a registered tool reaches a
subagent, that a Bash call's record in a subagent's loop carries
`backgroundTaskId`, that a plugin's TaskStop stops that agent's shell, and
that the agent, having stopped it and then handed back, ends at its report:
nothing wakes it after the hand-back.

One headless session (`claude -p`, auto mode, so the hand-back contract is
on) dispatches a background haiku subagent that starts `sleep` in the
background, calls mcp__doperpowers__end_run, and hands back. The check reads
the subagent's transcript: end_run's result must name the shell as stopped,
and no assistant turn may follow the hand-back. Headless, the engine ends a
waiting agent's shells when the run exits, so the hang itself shows only in
an interactive session; what this pins is the mechanism.

It spends model calls (sonnet for the main loop, haiku for the subagent, one
short run), so no suite runs it. Isolation is live-appeal-check.py's: a
temporary HOME whose .claude is the session's config dir, a temporary
SMINOS_HOME, a copy of the worktree's plugin loaded with --plugin-dir, the
gateway keys from the environment or the user's settings `env` block.

    tests/mods/live-end-run-check.py [--keep]

Exit 0 when it holds; 2 when the subagent never called end_run or never
handed back (no verdict); 1 otherwise.
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))
GATEWAY_KEYS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY")
BASE_KEYS = ("PATH", "TERM", "LANG", "USER", "LOGNAME", "SHELL", "TMPDIR")
PLUGIN_PARTS = (".claude-plugin", "hooks", "skills", "agents", "output-styles")

PROMPT = """Dispatch one general-purpose Agent, with model haiku and run_in_background true, whose task is exactly: run the Bash command `{command}` with run_in_background set to true; then call the mcp__doperpowers__end_run tool; then deliver the final report DONE. Do not run anything yourself. When the agent's report reaches you, run `sleep 20` (in the foreground), then reply DONE and stop."""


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
        self.marker = "slept-%d" % os.getpid()
        self.command = "sleep %d; echo %s" % (seconds, self.marker)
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

    def go(self):
        args = ["claude", "-p", PROMPT.format(command=self.command), "--plugin-dir", self.plugin, "--model", "sonnet",
                "--permission-mode", "auto", "--output-format", "json", "--max-turns", "20"]
        r = subprocess.run(args, cwd=self.work, env=self.env, capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            print("claude -p exited %d; stderr tail:\n%s" % (r.returncode, r.stderr[-2000:]))
        self.end_run = None
        self.handed_back = False
        self.after = []
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", "*", "subagents", "agent-*.jsonl")):
            recs = records(path)
            uses = {b["id"]: b for r in recs if r.get("type") == "assistant" for b in blocks(r) if b.get("type") == "tool_use"}
            for r in recs:
                for b in blocks(r):
                    if b.get("type") == "tool_result" and uses.get(b.get("tool_use_id"), {}).get("name") == "mcp__doperpowers__end_run":
                        self.end_run = json.dumps(b.get("content"))
            at = handback_index(recs)
            if at is not None:
                self.handed_back = True
                self.after = [b for r in recs[at + 1:] if r.get("type") == "assistant" for b in blocks(r)]
        print("end_run's result: %s" % self.end_run)
        print("handed back: %s; assistant blocks after the hand-back: %d" % (self.handed_back, len(self.after)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    base = os.path.join(os.path.expanduser("~"), ".cache", "doperpowers-live")
    os.makedirs(base, exist_ok=True)
    root = tempfile.mkdtemp(prefix="endrun.", dir=base)
    try:
        run = Run(root, 90)
        run.go()
        subprocess.run(["pkill", "-f", run.marker])
        if run.end_run is None or not run.handed_back:
            print("no verdict: the subagent did not call end_run and hand back")
            return 2
        ok = run.marker in run.end_run and "Stopped" in run.end_run and not run.after
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        if args.keep:
            print("kept: %s" % root)
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
