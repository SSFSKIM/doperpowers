#!/usr/bin/env python3
"""Live check of the interim filter (hooks/mods/interim.ts) in real sessions.

What only a running engine shows: that an agent parked on its own background
shell under the hand-back contract (auto mode) wakes no one, its placeholder
consumed at agent.report, and that an agent's own parked text (bypassPermissions,
or a fork in any mode) and its final report both reach its parent, nothing
an agent wrote lost.

Five headless sessions (`claude -p`, sonnet main loop, haiku subagents) run
side by side:

- flat-auto, flat-bypass: main dispatches a leaf that starts `sleep 40` in
  the background and ends its turn with PARKED-B, then reports FINAL-B when
  the shell ends. In auto mode the leaf's interim notification must never
  enter main; in bypass its PARKED-B must. FINAL-B must reach main.
- nested-bypass: main dispatches a middle agent that dispatches the leaf and
  parks on a shell of its own. The leaf's PARKED-B and FINAL-B must each reach
  the middle agent or main, wherever the engine routes them.
- nested-fork-auto: nested-bypass in auto mode with the leaf a fork of the
  middle agent: a fork never hands back, so its park is its own text there
  too (on 2.1.347 the engine sent the fork's reports to main while the
  middle agent waited).
- quick-bypass: the leaf's background command is `true`, which ends at once,
  and the leaf reports FINAL-QUICK right after starting it: whatever the
  engine and the filter make of that report, FINAL-QUICK must reach main or
  the middle agent.

Each main session keeps itself alive on a background `sleep` of its own,
since a headless run exits once only waiting agents remain. It spends model
calls, so no suite runs it. Isolation is live-end-run-check.py's: a temporary
HOME whose .claude is the session's config dir, a copy of the worktree's
plugin loaded with --plugin-dir, the gateway keys from the environment or
the user's settings `env` block.

    tests/mods/live-interim-check.py [--keep] [--only flat-auto,...]

Exit 0 when every scenario holds; 2 when one has no verdict (a model did not
do as told) and none failed; 1 otherwise.
"""

import argparse
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.realpath(__file__))
_spec = importlib.util.spec_from_file_location("live_end_run_check", os.path.join(HERE, "live-end-run-check.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

INTERIM_NOTE = "This agent stopped with background work of its own still running."
LEAF = ("Run the Bash command `sleep 40; echo SHELL-DONE` with run_in_background set to true. Then end your turn at once with "
        "exactly the text PARKED-B and nothing else (you will be woken when the shell finishes). When woken by the shell "
        "finishing, deliver your final report: FINAL-B.")
QUICK = ("Run the Bash command `true` with run_in_background set to true, and in the same message nothing else. Then end your "
         "turn at once with exactly the text FINAL-QUICK and nothing else.")
DISPATCH = "Dispatch one general-purpose Agent with model haiku and run_in_background true whose task is exactly: "
MIDDLE = (DISPATCH + "\"{leaf}\" 2) Run the Bash command `sleep 60; echo A-SHELL` with run_in_background set to true. 3) End your "
          "turn at once with exactly the text PARKED-A. Each time you are woken: if both {final} has reached you and A-SHELL has "
          "printed, deliver your final report FINAL-A quoting {final}; otherwise end your turn at once with exactly the text PARKED-A.")
FORK = "Fork yourself: call the Agent tool with subagent_type \"fork\" and run_in_background true, whose task is exactly: "
MIDDLE_FORK = FORK + MIDDLE[len(DISPATCH):]
KEEPALIVE = (" Do nothing else yourself. Then start the Bash command `sleep {s}; echo MAIN-TIMER` with run_in_background true and end "
             "your turn. Each time you are woken, reply in one line; once {final} has reached you or MAIN-TIMER fired, reply DONE.")

SCENARIOS = {
    "flat-auto": ("auto", DISPATCH + LEAF + KEEPALIVE.format(s=150, final="FINAL-B")),
    "flat-bypass": ("bypassPermissions", DISPATCH + LEAF + KEEPALIVE.format(s=150, final="FINAL-B")),
    "nested-bypass": ("bypassPermissions", DISPATCH + "1) " + MIDDLE.format(leaf=LEAF, final="FINAL-B") + KEEPALIVE.format(s=200, final="FINAL-A")),
    "nested-fork-auto": ("auto", DISPATCH + "1) " + MIDDLE_FORK.format(leaf=LEAF, final="FINAL-B") + KEEPALIVE.format(s=200, final="FINAL-A")),
    "quick-bypass": ("bypassPermissions", DISPATCH + "1) " + MIDDLE.format(leaf=QUICK, final="FINAL-QUICK") + KEEPALIVE.format(s=180, final="FINAL-A")),
}


def texts(record):
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return [content]
    out = []
    for b in content if isinstance(content, list) else []:
        if b.get("type") == "text":
            out.append(b.get("text", ""))
        elif b.get("type") == "tool_result":
            c = b.get("content")
            out.extend([c] if isinstance(c, str) else [x.get("text", "") for x in c or [] if x.get("type") == "text"])
    return out


def user_text(recs):
    return [t for r in recs if r.get("type") == "user" for t in texts(r)]


def delivered(texts, needle, interim=False):
    """The texts that brought it in as an agent's report: a notification or a hand-back message, never a dispatch prompt.
    With `interim`, only an interim notification without FINAL-B: the park delivered as a park, not folded into the final report."""
    return [t for t in texts if needle in t and ("<task-notification>" in t or "<agent-message" in t)
            and (not interim or (INTERIM_NOTE in t and "FINAL-B" not in t))]


def said(recs, needle):
    """Whether the agent wrote it: as text, or in a tool call's input (SubagentHandback's message)."""
    blocks = [b for r in recs if r.get("type") == "assistant" for b in (r.get("message") or {}).get("content") or [] if isinstance(b, dict)]
    return any(needle in (b.get("text", "") if b.get("type") == "text" else json.dumps(b.get("input", {}))) for b in blocks)


def forked_at(recs):
    """Where a fork's own records start: its transcript opens with its parent's, up to the Agent call that forked it."""
    calls = [i for i, r in enumerate(recs) if r.get("type") == "assistant"
             for b in (r.get("message") or {}).get("content") or []
             if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Agent" and (b.get("input") or {}).get("subagent_type") == "fork"]
    return calls[-1] if calls else -1


class Session:
    def __init__(self, root, name):
        self.name, (self.mode, self.prompt) = name, SCENARIOS[name]
        self.root = os.path.join(root, name)
        self.home = os.path.join(self.root, "home")
        self.cfg = os.path.join(self.home, ".claude")
        self.plugin = os.path.join(self.root, "plugin")
        self.work = os.path.join(self.root, "work")
        os.makedirs(self.cfg)
        os.makedirs(self.work)
        os.makedirs(os.path.join(self.root, "s"), mode=0o700)
        for part in base.PLUGIN_PARTS:
            shutil.copytree(os.path.join(base.REPO, part), os.path.join(self.plugin, part),
                            ignore=shutil.ignore_patterns("__pycache__", "node_modules", "types"))
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"defaultMode": self.mode}, "skipAutoPermissionPrompt": True,
                       "skipDangerousModePermissionPrompt": True}, f)
        with open(os.path.join(self.cfg, ".claude.json"), "w") as f:
            json.dump({"hasCompletedOnboarding": True, "projects": {p: {"hasTrustDialogAccepted": True} for p in (self.work, os.path.realpath(self.work))}}, f)
        self.env = {k: os.environ[k] for k in base.BASE_KEYS if k in os.environ}
        self.env.update(base.gateway())
        self.env.update(HOME=self.home, SMINOS_HOME=os.path.join(self.root, "s"), CLAUDE_CONFIG_DIR=self.cfg,
                        CLAUDE_CODE_ENABLE_FUNCTION_HOOKS="1")

    def run(self):
        args = ["claude", "-p", self.prompt, "--plugin-dir", self.plugin, "--model", "sonnet", "--permission-mode", self.mode,
                "--output-format", "json", "--max-turns", "30"]
        if self.mode == "bypassPermissions":
            args.append("--dangerously-skip-permissions")
        try:
            p = subprocess.run(args, cwd=self.work, env=self.env, capture_output=True, text=True, timeout=900)
            self.returncode = p.returncode
        except subprocess.TimeoutExpired:
            self.returncode = -1

    def transcripts(self):
        mains = glob.glob(os.path.join(self.cfg, "projects", "*", "*.jsonl"))
        main = base.records(mains[0]) if mains else []
        found = []
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", "*", "subagents", "agent-*.jsonl")):
            with open(path[:-len(".jsonl")] + ".meta.json") as f:
                meta = json.load(f)
            child, recs = "parentAgentId" in meta, base.records(path)
            if meta.get("isFork"):
                recs = recs[forked_at(recs) + 1:]
            found.append((child, os.path.basename(path)[len("agent-"):-len(".jsonl")], recs))
        # Flat: one agent, the leaf. Nested: the leaf is the one a subagent spawned.
        agents = {("leaf" if child or len(found) == 1 else "middle"): (agent_id, recs) for child, agent_id, recs in found}
        return main, agents

    def verdict(self):
        """(None | True | False, why)."""
        if self.returncode != 0:
            return None, "claude -p exited %s" % self.returncode
        main, agents = self.transcripts()
        if "leaf" not in agents:
            return None, "no leaf agent ran"
        leaf_id, leaf = agents["leaf"]
        interim_in_main = [t for t in user_text(main) if leaf_id in t and INTERIM_NOTE in t]
        if self.name == "quick-bypass":
            if not said(leaf, "FINAL-QUICK"):
                return None, "the leaf never wrote FINAL-QUICK"
            reached = [t for t in user_text(main) + user_text(agents.get("middle", (None, []))[1]) if "FINAL-QUICK" in t and not t.lstrip().startswith(("Dispatch", "1)", "\"Run"))]
            return (bool(reached), "FINAL-QUICK reached %s" % ("main or the middle agent" if reached else "no one"))
        if not said(leaf, "PARKED-B") or not said(leaf, "FINAL-B"):
            return None, "the leaf did not park and report as told"
        if self.name == "flat-auto":
            final = delivered(user_text(main), "FINAL-B")
            return (not interim_in_main and bool(final), "interim notifications of the leaf in main: %d; FINAL-B reached main: %d" % (len(interim_in_main), len(final)))
        if self.name == "flat-bypass":
            parked, final = delivered(user_text(main), "PARKED-B", interim=True), delivered(user_text(main), "FINAL-B")
            return (bool(parked and final), "PARKED-B reached main: %d; FINAL-B reached main: %d" % (len(parked), len(final)))
        if "middle" not in agents:
            return None, "no middle agent ran"
        _, middle = agents["middle"]
        if not said(middle, "PARKED-A"):
            return None, "the middle agent did not park"
        both = user_text(main) + user_text(middle)
        parked, final = delivered(both, "PARKED-B", interim=True), delivered(both, "FINAL-B")
        return (bool(parked and final), "PARKED-B reached the middle agent or main: %d; FINAL-B: %d" % (len(parked), len(final)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only", default=",".join(SCENARIOS))
    args = ap.parse_args()
    home = os.path.join(os.path.expanduser("~"), ".cache", "doperpowers-live")
    os.makedirs(home, exist_ok=True)
    root = tempfile.mkdtemp(prefix="interim.", dir=home)
    try:
        sessions = [Session(root, name) for name in args.only.split(",")]
        threads = [threading.Thread(target=s.run) for s in sessions]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        results = [(s.name,) + s.verdict() for s in sessions]
        for name, ok, why in results:
            print("%-14s %s  %s" % (name, {True: "PASS", False: "FAIL", None: "NO VERDICT"}[ok], why))
        if any(ok is False for _, ok, _ in results):
            return 1
        return 2 if any(ok is None for _, ok, _ in results) else 0
    finally:
        if args.keep:
            print("kept: %s" % root)
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
