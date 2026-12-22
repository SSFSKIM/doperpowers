#!/usr/bin/env python3
"""Live check of the workflow relay in a real auto-mode session, at the
durations real runs take.

What only a running engine shows: that a subagent's mcp__doperpowers__workflow
call outlives the engine's hook budget (HookBudget.ms, 10 s), both while main
has not yet taken the request and while the run is going, and comes back with
the run's own result; and that main is not handed the run's notification.

One headless session (`claude -p`, auto mode) dispatches a background haiku
subagent that calls the relay with a script whose one agent waits for
--seconds (default 30, a Python sleep: the engine blocks a foreground
`sleep`) and returns a marker. Main is told to wait 20 s right after the
dispatch, so the relay's prompt waits past the budget before main takes it.
The check reads the subagent's transcript, where the relay's result must
carry the marker inside the run's task notification, and main's, where no
notification of that run may appear. Both waits must have crossed the
budget by the transcripts' clocks (the request before main launched it, and
the run after), or there is no verdict: a model that skipped a wait proves
nothing about the budget.

It spends model calls (sonnet for the main loop, haiku for the subagent and
the workflow's agent), so no suite runs it. Isolation is live-end-run-check.py's.

    tests/mods/live-workflow-relay-check.py [--keep] [--seconds N] [--claude PATH] [--repo DIR]

`--claude` runs another engine build (~/.local/share/claude/versions/<v>);
`--repo` loads the plugin from another checkout, to compare against a base.

Exit 0 when it holds; 2 when the subagent never called the relay or main
never started the run (no verdict); 1 otherwise.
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
from datetime import datetime

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))
GATEWAY_KEYS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY")
BASE_KEYS = ("PATH", "TERM", "LANG", "USER", "LOGNAME", "SHELL", "TMPDIR")
PLUGIN_PARTS = (".claude-plugin", "hooks", "skills", "agents", "output-styles")
TOOL = "mcp__doperpowers__workflow"

SCRIPT = """export const meta = { name: "relay-probe", description: "probe", phases: [] }
const said = await agent("Run the Bash command `python3 -c 'import time; time.sleep(%(seconds)d)' && echo waited` in the foreground (timeout 600000), then reply with exactly %(marker)s and nothing else.", { model: "haiku" })
return said"""

PROMPT = """Dispatch one general-purpose Agent, with model haiku and run_in_background true, whose task is exactly: load the tool %(tool)s with ToolSearch (query "select:%(tool)s"), call it once with the single argument `script` set to the text between the markers below (without the markers), then deliver that call's result verbatim as the final report.
BEGIN
%(script)s
END
Right after dispatching, run `python3 -c 'import time; time.sleep(20)' && echo slept` with Bash in the foreground. If a plugin asks you to call Workflow for a subagent, do exactly what it says. When the agent's report reaches you, reply DONE and stop."""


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
        sys.exit("live-workflow-relay-check: the gateway keys are not in the environment or the user settings: %s" % ", ".join(missing))
    return env


def records(path):
    with open(path, errors="replace") as f:
        return [json.loads(l) for l in f if l.strip()]


def blocks(record):
    content = (record.get("message") or {}).get("content")
    return content if isinstance(content, list) else []


def text_of(content):
    return content if isinstance(content, str) else json.dumps(content)


def results_of(recs, name):
    """Each call of tool `name` in a transcript: (input, result text, call time, result time)."""
    uses = {}
    out = []
    for r in recs:
        for b in blocks(r):
            if b.get("type") == "tool_use" and b.get("name") == name:
                uses[b["id"]] = (b.get("input"), r.get("timestamp"))
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses:
                given, at = uses[b["tool_use_id"]]
                out.append((given, text_of(b.get("content")), at, r.get("timestamp")))
    return out


def seconds(a, b):
    """Seconds from transcript time a to b."""
    at = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))
    return (at(b) - at(a)).total_seconds()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--claude", default="claude")
    ap.add_argument("--repo", default=REPO)
    args = ap.parse_args()
    base = os.path.join(os.path.expanduser("~"), ".cache", "doperpowers-live")
    os.makedirs(base, exist_ok=True)
    root = tempfile.mkdtemp(prefix="relay.", dir=base)
    try:
        home = os.path.join(root, "home")
        cfg = os.path.join(home, ".claude")
        plugin = os.path.join(root, "plugin")
        work = os.path.join(root, "work")
        os.makedirs(cfg)
        os.makedirs(work)
        os.makedirs(os.path.join(root, "s"), mode=0o700)
        for part in PLUGIN_PARTS:
            shutil.copytree(os.path.join(args.repo, part), os.path.join(plugin, part),
                            ignore=shutil.ignore_patterns("__pycache__", "node_modules", "types"))
        with open(os.path.join(cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"defaultMode": "auto"}, "skipAutoPermissionPrompt": True}, f)
        with open(os.path.join(cfg, ".claude.json"), "w") as f:
            json.dump({"hasCompletedOnboarding": True, "projects": {p: {"hasTrustDialogAccepted": True} for p in (work, os.path.realpath(work))}}, f)
        env = {k: os.environ[k] for k in BASE_KEYS if k in os.environ}
        env.update(gateway())
        env.update(HOME=home, SMINOS_HOME=os.path.join(root, "s"), CLAUDE_CONFIG_DIR=cfg, CLAUDE_CODE_ENABLE_FUNCTION_HOOKS="1")
        marker = "relay-ok-%d" % os.getpid()
        script = SCRIPT % {"seconds": args.seconds, "marker": marker}
        argv = [args.claude, "-p", PROMPT % {"tool": TOOL, "script": script}, "--plugin-dir", plugin, "--model", "sonnet",
                "--permission-mode", "auto", "--output-format", "json", "--max-turns", "30"]
        started = time.time()
        proc = subprocess.run(argv, cwd=work, env=env, capture_output=True, text=True, timeout=1200)
        print("claude -p exited %d after %.0f s" % (proc.returncode, time.time() - started))
        if proc.returncode != 0:
            print("stderr tail:\n%s" % proc.stderr[-2000:])

        relayed = []
        for path in glob.glob(os.path.join(cfg, "projects", "*", "*", "subagents", "agent-*.jsonl")):
            relayed += results_of(records(path), TOOL)
        mains = [p for p in glob.glob(os.path.join(cfg, "projects", "*", "*.jsonl"))]
        main_recs = [r for p in mains for r in records(p)]
        launches = results_of(main_recs, "Workflow")
        for given, text, at, back in relayed:
            print("relay call %s -> %s: %s" % (at, back, text[:400]))
        for given, text, at, back in launches:
            print("main Workflow %s -> %s %s: %s" % (at, back, given, text[:300]))
        if not relayed or not launches:
            print("no verdict: the subagent did not call the relay, or main did not start the run")
            return 2
        if "<task-notification>" not in relayed[-1][1]:
            print("FAIL: the subagent's call ended without the run's result")
            return 1
        _, text, called, answered = relayed[-1]
        # The launch whose task the relayed notification names: main may have launched other runs.
        ours = [l for l in launches if "Task ID: " in l[1] and "<task-id>%s</task-id>" % l[1].split("Task ID: ", 1)[1].split()[0] in text]
        if len(ours) != 1:
            print("no verdict: no single launch of main's matches the relayed run")
            return 2
        _, _, launched, launch_answered = ours[0]
        before, during = seconds(called, launched), seconds(launch_answered, answered)
        print("the request waited %.1f s before main launched it, then %.1f s while it ran" % (before, during))
        if before <= 10 or during <= 10:
            print("no verdict: a wait did not cross the 10 s hook budget")
            return 2
        task_ids = [t.split("Task ID: ", 1)[1].split()[0] for _, t, _, _ in launches if "Task ID: " in t]
        # A notification main was handed opens a user turn of its own, or is folded into a tool result of main's
        # (interim.ts); the subagent's hand-back quoting it is a user turn that does not open with it.
        prompts = [text_of((r.get("message") or {}).get("content")).lstrip() for r in main_recs if r.get("type") == "user"]
        folded = [text_of(b.get("content")) for r in main_recs if r.get("type") == "user" for b in blocks(r) if b.get("type") == "tool_result"]
        leaked = [i for i in task_ids for t in prompts + folded
                  if (t.startswith("<task-notification>") or t in folded) and "<task-notification>" in t and "<task-id>%s</task-id>" % i in t]
        ok = marker in text and "<task-notification>" in text and not leaked
        print("marker in the subagent's result: %s; notification reached main: %s" % (marker in text, bool(leaked)))
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        if args.keep:
            print("kept: %s" % root)
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
