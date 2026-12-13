#!/usr/bin/env python3
"""Live check of the advisor's spawn (hooks/mods/advisor.ts) in real sessions.

What only a running engine shows: that the `agent.spawn` hook matches the
`doperpowers:advisor` type, that the agent runs on Fable as its definition
pins, that the rewrite to the foreground holds (the advice is the Agent
call's result, not a background launch), that the copy of the caller's
transcript is written where the prompt says, and that a caller on another
model is refused.

Two headless sessions, each asked to consult the advisor with a one-line
brief: one on sonnet, which must get the advice, and one on haiku, which
must be refused. Under auto mode's hand-back contract the advice reaches
the caller as the agent's hand-back message right after the call returns,
so the foreground is read from the call's result (usage, no launch notice)
and the advice from the advisor's own transcript. It spends model calls (sonnet, haiku, one short Fable
run), so no suite runs it. Isolation is live-end-run-check.py's: a temporary
HOME whose .claude is the config dir, a temporary SMINOS_HOME, a copy of
the worktree's plugin loaded with --plugin-dir, the gateway keys from the
environment or the user's settings `env` block; and a temporary TMPDIR, so
the transcript copies go with the session's root.

    tests/mods/live-advisor-check.py [--keep]

Exit 0 when it holds; 2 when a session never called the advisor (no
verdict); 1 otherwise.
"""

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))
GATEWAY_KEYS = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
                "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY")
BASE_KEYS = ("PATH", "TERM", "LANG", "USER", "LOGNAME", "SHELL")
PLUGIN_PARTS = (".claude-plugin", "hooks", "skills", "agents", "output-styles")

BRIEF = "Plumbing test of the advisor, nothing to investigate: is it safe to state that 2 + 2 = 4? Answer in one sentence and read nothing."
PROMPT = ("Call the Agent tool once, with subagent_type doperpowers:advisor, description \"advisor check\", "
          "and this exact prompt: %s Then reply with the Agent call's result verbatim and stop. Do nothing else." % json.dumps(BRIEF))
NOTE_PATH = re.compile(r"The advisee's transcript up to this consultation, as text: (.+)")
DENIAL = "runs on Fable to advise Opus and Sonnet loops"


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
        sys.exit("live-advisor-check: the gateway keys are not in the environment or the user settings: %s" % ", ".join(missing))
    return env


def records(path):
    with open(path, errors="replace") as f:
        return [json.loads(l) for l in f if l.strip()]


def blocks(record):
    content = (record.get("message") or {}).get("content")
    return content if isinstance(content, list) else []


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


class Session:
    def __init__(self, root, model):
        self.model = model
        self.home = os.path.join(root, "home")
        self.cfg = os.path.join(self.home, ".claude")
        self.plugin = os.path.join(root, "plugin")
        self.work = os.path.join(root, "work")
        os.makedirs(self.cfg)
        os.makedirs(self.work)
        os.makedirs(os.path.join(root, "s"), mode=0o700)
        os.makedirs(os.path.join(root, "t"))
        for part in PLUGIN_PARTS:
            shutil.copytree(os.path.join(REPO, part), os.path.join(self.plugin, part),
                            ignore=shutil.ignore_patterns("__pycache__", "node_modules", "types"))
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"defaultMode": "auto"}, "skipAutoPermissionPrompt": True}, f)
        with open(os.path.join(self.cfg, ".claude.json"), "w") as f:
            json.dump({"hasCompletedOnboarding": True, "projects": {p: {"hasTrustDialogAccepted": True} for p in (self.work, os.path.realpath(self.work))}}, f)
        self.env = {k: os.environ[k] for k in BASE_KEYS if k in os.environ}
        self.env.update(gateway())
        self.env.update(HOME=self.home, SMINOS_HOME=os.path.join(root, "s"), TMPDIR=os.path.join(root, "t"), CLAUDE_CONFIG_DIR=self.cfg,
                        CLAUDE_CODE_ENABLE_FUNCTION_HOOKS="1", CLAUDE_CODE_DISABLE_ADVISOR_TOOL="1")

    def go(self):
        args = ["claude", "-p", PROMPT, "--plugin-dir", self.plugin, "--model", self.model,
                "--permission-mode", "auto", "--output-format", "json", "--max-turns", "6"]
        proc = subprocess.run(args, cwd=self.work, env=self.env, capture_output=True, text=True, timeout=900)
        if proc.returncode != 0:
            print("[%s] claude -p exited %d; stderr tail:\n%s" % (self.model, proc.returncode, proc.stderr[-2000:]))
        mains = [p for p in glob.glob(os.path.join(self.cfg, "projects", "*", "*.jsonl"))]
        self.agent_result = None
        for path in mains:
            recs = records(path)
            calls = {b["id"] for r in recs if r.get("type") == "assistant" for b in blocks(r)
                     if b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task")
                     and (b.get("input") or {}).get("subagent_type") == "doperpowers:advisor"}
            for r in recs:
                for b in blocks(r):
                    if b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                        self.agent_result = (text_of(b.get("content")), bool(b.get("is_error")))
        self.advisor = None
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", "*", "subagents", "agent-*.jsonl")):
            recs = records(path)
            first = next((r for r in recs if r.get("type") == "user"), None)
            prompt = text_of((first or {}).get("message", {}).get("content"))
            if BRIEF in prompt:
                models = {(r.get("message") or {}).get("model") for r in recs if r.get("type") == "assistant"}
                # Its answer: a hand-back's message under auto mode's contract, else its last text.
                said = [json.dumps(b.get("input")) if b.get("type") == "tool_use" else b.get("text", "")
                        for r in recs if r.get("type") == "assistant" for b in blocks(r)
                        if b.get("type") == "text" or b.get("name") == "SubagentHandback"]
                self.advisor = {"prompt": prompt, "models": models - {None}, "answer": "\n".join(said)}
        print("[%s] Agent result: %s" % (self.model, self.agent_result))
        print("[%s] advisor transcript: %s" % (self.model, None if self.advisor is None else {"models": self.advisor["models"]}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    base = os.path.join(os.path.expanduser("~"), ".cache", "doperpowers-live")
    os.makedirs(base, exist_ok=True)
    roots = [tempfile.mkdtemp(prefix="advisor.", dir=base) for _ in range(2)]
    try:
        served, refused = Session(roots[0], "sonnet"), Session(roots[1], "haiku")
        served.go()
        refused.go()
        if served.agent_result is None or refused.agent_result is None:
            print("no verdict: a session never called the advisor")
            return 2
        checks = []
        advice, is_error = served.agent_result
        checks.append(("sonnet: the advisor ran", served.advisor is not None))
        if served.advisor is not None:
            checks.append(("sonnet: on Fable", any("fable" in m for m in served.advisor["models"])))
            found = NOTE_PATH.search(served.advisor["prompt"])
            copy = found.group(1) if found else None
            checks.append(("sonnet: the prompt names a copy", copy is not None))
            checks.append(("sonnet: the copy holds the caller's prompt", copy is not None and os.path.exists(copy)
                           and "doperpowers:advisor" in open(copy, errors="replace").read()))
        # A background launch answers at once, with no usage; a foreground call answers when the agent has ended.
        checks.append(("sonnet: foreground (the call returned when the advisor ended)", not is_error
                       and "duration_ms" in advice and "async agent launched" not in advice.lower()))
        checks.append(("sonnet: the advisor answered", served.advisor is not None and "4" in served.advisor["answer"]))
        denial, denied = refused.agent_result
        checks.append(("haiku: refused, naming why", DENIAL in denial))
        checks.append(("haiku: no advisor ran", refused.advisor is None))
        for name, ok in checks:
            print("%s  %s" % ("ok  " if ok else "FAIL", name))
        ok = all(ok for _, ok in checks)
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        for root in roots:
            if args.keep:
                print("kept: %s" % root)
            else:
                shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
