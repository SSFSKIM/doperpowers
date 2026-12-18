#!/usr/bin/env python3
"""Live check of the interim filter (hooks/mods/interim.ts) in real sessions.

What only a running engine shows: that an agent parked on its own background
shell under the hand-back contract (auto mode) wakes no one, its placeholder
consumed at agent.report; that an agent's own parked text (bypassPermissions,
or a fork in any mode) and its final report both reach its parent, nothing an
agent wrote lost; and that the main session rests through a parked text while
another agent runs, then reads it.

Twelve sessions (sonnet main loop, haiku subagents but the sonnet S of the
sub- scenarios) run side by side, headless (`claude -p`) but five, which run
interactive, each in a tmux server of its own:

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
- rest-bypass: main dispatches A, which parks with PARKED-A, and B, which
  runs 75 s. Main's model must not answer A's park (it rests), and FINAL-A
  and FINAL-B must reach main.
- never-bypass: A's park is its report (REPORT-A, a keepalive `sleep 400`
  behind it) and A never reports again; B runs 60 s. Main rests through the
  park and must read the number A's report names (GOT-<it>) at B's report,
  B's report being what woke it, with no row but the park having brought
  that number in (A's output read back would).
- nudge-reload-bypass: the same with B running 300 s and a one-minute
  nudge, run as an interactive session (in tmux); at 40 s the plugin's
  module file changes and the engine hot-reloads it. The nudge must come on
  the park's own deadline, and main must read A's number after it and
  before B's report.

- sub-rest-auto, sub-never-auto, sub-monitor-auto, sub-stopped-auto, each
  interactive in tmux (only there does the engine route a parked subagent's
  children to it): main dispatches S, which parks on work of its own and forks
  C, whose park names a number only C knows. Parked on a shell, S rests
  through C's park and must read the number when C's final wakes it
  (sub-rest), or at the nudge's message when C never reports again
  (sub-never); with only a Monitor, S's model must read it at the park
  (sub-monitor); stopped by main after resting, S's park must be read by main
  in its place (sub-stopped). No row but the park (or main's read of it) may
  bring the number in.

The resting scenarios set `DOPERPOWERS_INTERIM_TEST` (hooks/mods/interim.ts),
which lets a headless run rest and sets the nudge's wait.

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
import re
import os
import shutil
import subprocess
import sys
import tempfile
import shlex
import threading
import time
from datetime import datetime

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

LEAF_A = ("Run the Bash command `sleep {s}; echo A-SHELL` with run_in_background set to true. Then end your turn at once with "
          "exactly the text {park} and nothing else (you will be woken when the shell finishes). When woken by the shell "
          "finishing, deliver your final report: FINAL-A.")
LEAF_B = ("Run the Bash command `python3 -c 'import time; time.sleep({s})'` in the foreground (not in the background; it takes {s} "
          "seconds), then deliver your final report: FINAL-B.")
TWO = ("Dispatch two general-purpose Agents with model haiku and run_in_background true, in one message: the first's task is "
       "exactly \"{a}\", the second's exactly \"{b}\".")
GOT = (" Do nothing else yourself. Then start the Bash command `sleep {s}; echo MAIN-TIMER` with run_in_background true and end "
       "your turn. Each time you are woken, reply in one line; if the text REPORT-A appears anywhere in your conversation, begin "
       "that reply with GOT- and the number it names. Once FINAL-B has reached you or MAIN-TIMER fired, reply DONE.")
REPORT = "REPORT-A: the answer is"
# A's report names a number only A knows, so main can have it from A's parked text alone.
LEAF_REPORT = ("Run the Bash command `python3 -c 'import random; print(random.randint(100000, 999999))'` and keep the number it "
               "prints. Then run the Bash command `sleep {s}; echo A-SHELL` with run_in_background set to true. Then end your turn at "
               "once with exactly the text REPORT-A: the answer is N, where N is that number, and nothing else (you will be woken "
               "when the shell finishes). When woken by the shell finishing, deliver your final report: FINAL-A.")

# The subagent rest (#887): S, a background subagent of main, parks on work of its own and forks C, whose park names a number
# only C knows. Only an interactive session routes C's reports to S; S says GOT-<the number> once it has read C's park.
REPORT_C = "REPORT-C: the answer is"
LEAF_C = ("Run the Bash command `python3 -c 'import random; print(random.randint(100000, 999999))'` and keep the number it prints. "
          "Then run the Bash command `sleep {s}; echo C-SHELL` with run_in_background set to true. Then end your turn at once with "
          "exactly the text REPORT-C: the answer is N, where N is that number, and nothing else (you will be woken when the shell "
          "finishes). When woken by the shell finishing, deliver your final report: exactly the text FINAL-C, never the number "
          "again, since whoever reads it must have the number from your first text alone.")
S_WORK = {
    "shell": "Run the Bash command `python3 -c 'import time; time.sleep({s})'; echo S-SHELL` with run_in_background set to true.",
    "monitor": "Call the Monitor tool with description S-watch, timeout_ms 600000 and command `sleep {s}; echo S-SHELL`.",
}
SUB = ("You are agent S in a test. Do these steps in order, one tool call per step: 1) {work} 2) Fork yourself: call the Agent "
       "tool with subagent_type fork and run_in_background true whose task is the text between <c> and </c>: <c>{leaf}</c> 3) End "
       "your turn at once with exactly the text S-PARKED. Each time you are woken after that, reply with one line and end your "
       "turn, calling no tool and messaging no one: if the text REPORT-C appears anywhere in your conversation, begin that line "
       "with GOT- and the number it names; otherwise write S-WAITING. Once S-SHELL has printed, end instead with your final "
       "report: S-DONE.")
SUB_MAIN = ("Dispatch one general-purpose Agent, with model sonnet and run_in_background true, whose task is the text between <task> "
            "and </task>: <task>{task}</task> Do nothing else yourself, and message no agent. Then start the Bash command `sleep {s}; "
            "echo MAIN-TIMER` with run_in_background true and end your turn. Each time you are woken, reply in one line and end your "
            "turn; once S-DONE has reached you or MAIN-TIMER fired, reply DONE.")
SUB_STOP = ("Dispatch one general-purpose Agent, with model sonnet and run_in_background true, whose task is the text between <task> "
            "and </task>: <task>{task}</task> Do nothing else yourself, and message no agent. Then start the Bash command `sleep {stop}; "
            "echo STOP-TIMER` with run_in_background true and end your turn. When STOP-TIMER fires, stop the agent you dispatched "
            "with TaskStop, and nothing else. Each time you are woken, reply in one line and end your turn; if the text REPORT-C "
            "appears anywhere in your conversation, begin that line with GOT- and the number it names.")

SCENARIOS = {
    # Main rests through A's park while B runs (the live check's knob lets a headless run rest), and reads it at the next wake.
    "rest-bypass": ("bypassPermissions", TWO.format(a=LEAF_A.format(s=30, park="PARKED-A"), b=LEAF_B.format(s=75)) + KEEPALIVE.format(s=200, final="both FINAL-A and FINAL-B")),
    # A's park is its report and A never reports again: main reads it at B's report.
    "never-bypass": ("bypassPermissions", TWO.format(a=LEAF_REPORT.format(s=400), b=LEAF_B.format(s=60)) + GOT.format(s=150)),
    # The same, B running for minutes: the nudge wakes main after the knob's minute, across a hot reload of the plugin.
    "nudge-reload-bypass": ("bypassPermissions", TWO.format(a=LEAF_REPORT.format(s=400), b=LEAF_B.format(s=300)) + GOT.format(s=330)),
    "flat-auto": ("auto", DISPATCH + LEAF + KEEPALIVE.format(s=150, final="FINAL-B")),
    "flat-bypass": ("bypassPermissions", DISPATCH + LEAF + KEEPALIVE.format(s=150, final="FINAL-B")),
    "nested-bypass": ("bypassPermissions", DISPATCH + "1) " + MIDDLE.format(leaf=LEAF, final="FINAL-B") + KEEPALIVE.format(s=200, final="FINAL-A")),
    "nested-fork-auto": ("auto", DISPATCH + "1) " + MIDDLE_FORK.format(leaf=LEAF, final="FINAL-B") + KEEPALIVE.format(s=200, final="FINAL-A")),
    "quick-bypass": ("bypassPermissions", DISPATCH + "1) " + MIDDLE.format(leaf=QUICK, final="FINAL-QUICK") + KEEPALIVE.format(s=180, final="FINAL-A")),
    # S rests through C's park on its shell, and reads C's number when C's final wakes it.
    "sub-rest-auto": ("auto", SUB_MAIN.format(task=SUB.format(work=S_WORK["shell"].format(s=240), leaf=LEAF_C.format(s=50)), s=330)),
    # C never reports again: the nudge's message wakes S, which reads the number before its shell ends.
    "sub-never-auto": ("auto", SUB_MAIN.format(task=SUB.format(work=S_WORK["shell"].format(s=300), leaf=LEAF_C.format(s=500)), s=330)),
    # S's only work is a Monitor: no rest, S's model reads C's park when it comes.
    "sub-monitor-auto": ("auto", SUB_MAIN.format(task=SUB.format(work=S_WORK["monitor"].format(s=240), leaf=LEAF_C.format(s=50)), s=330)),
    # S rests, then main stops it: main reads C's park in S's place.
    "sub-stopped-auto": ("auto", SUB_STOP.format(task=SUB.format(work=S_WORK["shell"].format(s=300), leaf=LEAF_C.format(s=500)), stop=100)),
}


# The knob (hooks/mods/interim.ts) for the scenarios that rest: milliseconds before a nudge.
KNOB = {"rest-bypass": 600_000, "never-bypass": 600_000, "nudge-reload-bypass": 60_000,
        "sub-rest-auto": 600_000, "sub-never-auto": 60_000, "sub-monitor-auto": 600_000, "sub-stopped-auto": 600_000}
# Scenarios run as an interactive session, and how many seconds before it is ended. Only an interactive session routes a
# parked subagent's children to it.
INTERACTIVE = {"nudge-reload-bypass": 370, "sub-rest-auto": 300, "sub-never-auto": 260, "sub-monitor-auto": 200, "sub-stopped-auto": 230}
# Seconds after the start at which the plugin's interim module file changes: in an interactive session the engine's
# --plugin-dir watch reloads the module (a headless run's does not, nor does it take /reload-plugins).
RELOAD_AT = {"nudge-reload-bypass": 40}
NUDGE_LEAD = "Reports of agents parked on their own background work have waited unread above"
MAIN_READS_LEAD = "Parked reports that a subagent never read"


def rows_of(recs):
    """Main's user and assistant rows in order, as (type, text)."""
    return [(r["type"], "\n".join(texts(r))) for r in recs if r.get("type") in ("user", "assistant")]


def rested(rows, needle):
    """Whether the interim notification carrying `needle` was answered by no model call: no assistant row with text
    follows it before the next notification or nudge. Returns (index of that row, verdict), index -1 when absent."""
    at = next((i for i, (kind, text) in enumerate(rows) if kind == "user" and INTERIM_NOTE in text and needle in text), -1)
    if at < 0:
        return at, False
    for kind, text in rows[at + 1:]:
        if kind == "assistant" and text.strip():
            return at, False
        if kind == "user" and ("<task-notification>" in text or NUDGE_LEAD in text):
            return at, True
    return at, True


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
        if name in KNOB:
            self.env["DOPERPOWERS_INTERIM_TEST"] = str(KNOB[name])

    def run(self):
        common = ["--plugin-dir", self.plugin, "--model", "sonnet", "--permission-mode", self.mode,
                  "--debug-file", os.path.join(self.root, "debug.log"),
                  *(["--dangerously-skip-permissions"] if self.mode == "bypassPermissions" else [])]
        if self.name in RELOAD_AT:
            threading.Timer(RELOAD_AT[self.name], self.touch).start()
        if self.name in INTERACTIVE:
            return self.run_interactive(common)
        args = ["claude", "-p", self.prompt, *common, "--output-format", "json", "--max-turns", "30"]
        try:
            p = subprocess.run(args, cwd=self.work, env=self.env, capture_output=True, text=True, timeout=900)
            self.returncode = p.returncode
        except subprocess.TimeoutExpired:
            self.returncode = -1

    def run_interactive(self, common):
        """The session in a terminal of its own (a tmux server on a socket in its folder), its prompt given at launch, ended
        once its scenario has had its time: only there does a module file's change reload it."""
        socket, session = os.path.join(self.root, "tmux.sock"), self.name
        env = " ".join("%s=%s" % (k, shlex.quote(v)) for k, v in self.env.items())
        command = "cd %s && exec env -i %s claude %s %s" % (shlex.quote(self.work), env, " ".join(shlex.quote(a) for a in common), shlex.quote(self.prompt))
        subprocess.run(["tmux", "-S", socket, "new-session", "-d", "-s", session, "-x", "200", "-y", "50", command], check=True)
        time.sleep(INTERACTIVE[self.name])
        subprocess.run(["tmux", "-S", socket, "kill-server"], check=False, capture_output=True)
        self.returncode = 0

    def touch(self):
        """A hot reload of the plugin's interim module: its file changes under --plugin-dir."""
        with open(os.path.join(self.plugin, "hooks", "mods", "interim.ts"), "a") as f:
            f.write("\n// touched by the live check\n")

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
        if self.name.startswith("sub-"):
            return sub_verdict_of(self.name, main, agents)
        if self.name in KNOB:
            ok, why = rest_verdict_of(self.name, main)
            if self.name in RELOAD_AT and ok:
                with open(os.path.join(self.root, "debug.log"), errors="replace") as f:
                    reloads = sum(1 for line in f if "hooks module doperpowers@inline reloaded" in line)
                if reloads < 1:
                    return None, why + "; but no reload of the module happened"
                stamps = [(r.get("timestamp", ""), "\n".join(texts(r))) for r in main if r.get("type") == "user"]
                park = next(t for t, text in stamps if INTERIM_NOTE in text and REPORT in text)
                nudge = next(t for t, text in stamps if NUDGE_LEAD in text)
                waited = (datetime.fromisoformat(nudge.replace("Z", "+00:00")) - datetime.fromisoformat(park.replace("Z", "+00:00"))).total_seconds()
                ok = waited < KNOB[self.name] / 1000 + 30
                why += "; module reloaded %d times; the nudge came %.0f s after the park" % (reloads, waited)
            return ok, why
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


def rest_verdict_of(name, main):
    rows = rows_of(main)
    needle = "PARKED-A" if name == "rest-bypass" else REPORT
    at, was_rested = rested(rows, needle)
    if at < 0:
        return None, "A's park never reached main as an interim notification"
    if not was_rested:
        return False, "main's model answered A's park: no rest"
    final_b = next((i for i, (kind, text) in enumerate(rows) if kind == "user" and "<task-notification>" in text and "FINAL-B" in text), -1)
    if name == "rest-bypass":
        final_a = [i for i, (kind, text) in enumerate(rows) if kind == "user" and "<task-notification>" in text and "FINAL-A" in text]
        return (final_b > at and bool(final_a), "A's park rested; FINAL-A reached main: %d; FINAL-B: %s" % (len(final_a), final_b > at))
    number = re.search(r"REPORT-A: the answer is (\d{6})", rows[at][1])
    if number is None:
        return None, "A's park named no number"
    got_text = "GOT-" + number.group(1)
    got = next((i for i, (kind, text) in enumerate(rows) if kind == "assistant" and got_text in text), -1)
    if got < 0:
        return False, "A's park rested; main never read it (%s)" % got_text
    # The wake that led to the read: the last notification or nudge before it.
    woke = max((i for i, (kind, text) in enumerate(rows[:got]) if kind == "user" and ("<task-notification>" in text or NUDGE_LEAD in text)), default=-1)
    # Main had the number from the rested park alone: no tool result (A's output read back) or other row brought it in.
    elsewhere = [i for i, (kind, text) in enumerate(rows[:got]) if kind == "user" and number.group(1) in text and i != at]
    if elsewhere:
        return False, "main had A's number from rows %s besides its park" % elsewhere
    if name == "never-bypass":
        return (got > at and woke == final_b, "A's park rested; main read it (%s) at row %d, woken by row %d, B's report at row %d" % (got_text, got, woke, final_b))
    nudge = next((i for i, (kind, text) in enumerate(rows) if kind == "user" and NUDGE_LEAD in text), -1)
    early = got > nudge > at and woke == nudge and (final_b < 0 or got < final_b)
    return (early, "A's park rested; nudge at row %d, %s at row %d, B's report at row %d" % (nudge, got_text, got, final_b))


def number_reads(rows, park_at, number, got):
    """The rows before main's or S's GOT reply at `got`, other than the park at `park_at`, that carry the number."""
    return [i for i, (kind, text) in enumerate(rows[:got]) if kind == "user" and number in text and i != park_at]


def sub_verdict_of(name, main, agents):
    """S (the agent main dispatched, "middle") and C (its fork, "leaf"): where C's park went, and who read it from where."""
    if "middle" not in agents or "leaf" not in agents:
        return None, "S or its fork C did not run (agents: %s)" % sorted(agents)
    _, s_recs = agents["middle"]
    rows = rows_of(s_recs)
    at, was_rested = rested(rows, REPORT_C)
    if at < 0:
        return None, "C's park never reached S as an interim notification"
    number = re.search(r"REPORT-C: the answer is (\d{6})", rows[at][1])
    if number is None:
        return None, "C's park named no number"
    got_text = "GOT-" + number.group(1)
    if name == "sub-stopped-auto":
        mrows = rows_of(main)
        fallback = next((i for i, (kind, text) in enumerate(mrows) if kind == "user" and MAIN_READS_LEAD in text), -1)
        got = next((i for i, (kind, text) in enumerate(mrows) if kind == "assistant" and got_text in text), -1)
        if not was_rested or fallback < 0 or got < 0:
            return False, "rested in S: %s; main's read in S's place at row %d; main's %s at row %d" % (was_rested, fallback, got_text, got)
        elsewhere = number_reads(mrows, fallback, number.group(1), got)
        return (got > fallback and not elsewhere, "rested in S; main read it in S's place (row %d) and replied %s at row %d; other rows with the number: %s" % (fallback, got_text, got, elsewhere))
    got = next((i for i, (kind, text) in enumerate(rows) if kind == "assistant" and got_text in text), -1)
    if got < 0:
        return False, "S never read C's park (%s); rested: %s" % (got_text, was_rested)
    elsewhere = number_reads(rows, at, number.group(1), got)
    if elsewhere:
        return False, "S had C's number from rows %s besides the park" % elsewhere
    woke = max((i for i, (kind, text) in enumerate(rows[:got]) if kind == "user" and ("<task-notification>" in text or NUDGE_LEAD in text)), default=-1)
    if name == "sub-monitor-auto":
        return (not was_rested and woke == at, "S's model ran at C's park: %s; %s at row %d, woken by row %d, the park at row %d" % (not was_rested, got_text, got, woke, at))
    if not was_rested:
        return False, "S's model answered C's park: no rest"
    if name == "sub-rest-auto":
        final_c = next((i for i, (kind, text) in enumerate(rows) if i > at and kind == "user" and "FINAL-C" in text), -1)
        return (woke == final_c, "C's park rested in S; S read it (%s) at row %d, woken by row %d, C's final at row %d" % (got_text, got, woke, final_c))
    nudge = next((i for i, (kind, text) in enumerate(rows) if kind == "user" and NUDGE_LEAD in text), -1)
    return (woke == nudge > at, "C's park rested in S; the nudge at row %d; S read it (%s) at row %d, woken by row %d" % (nudge, got_text, got, woke))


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
