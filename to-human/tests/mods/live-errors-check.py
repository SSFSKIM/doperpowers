#!/usr/bin/env python3
"""Live check of two rows the report draws for itself: a failed subagent's,
and sminos' MessageAgent row.

Two isolated interactive sessions (haiku), on live-message-check.py's
isolated session (a temporary HOME whose .claude is the config dir,
SMINOS_HOME and a project of their own, copies of the worktree's to-human and
sminos plugins, a tmux server of its own, the gateway keys in a 0600 env file
removed at the end):
- under the `doperpowers:to-human` output style, with every subagent's model
  one that does not exist (`CLAUDE_CODE_SUBAGENT_MODEL`), the model sends a
  message and starts a background subagent, which fails on its first
  request;
- without the style, the model calls MessageAgent twice: a note in the
  project's own log (`@log`, this check's isolated project), and a thread no
  project has (`@nobody-zzz`).

It prints PASS or FAIL for each item:
1. a subagent's failure draws as the report's own row (`✗ Agent "…"
   failed`, the reason beneath), outside every fold, both where the running
   turn absorbs its notice (a foreground `sleep` while it fails: 1a, the run
   around it still folding: 1b) and where it arrives between turns (1c);
2. MessageAgent's note draws `Message → the project log (note, wakes no
   one)` and `noted`, not the engine's `MessageAgent(...)` line;
3. MessageAgent's refused call draws `Message → nobody-zzz` and `not sent:`.
Where the engine's run did not do what the item judges (the subagent did not
fail, haiku skipped a call), the item says "not exercised" and fails.

It spends model calls (about 6 to 10, haiku), so no suite runs it: run it by
hand with the model gateway's keys in the environment. With --keep each
session's directory stays (minus the env file), holding its frame and debug
log.

    to-human/tests/mods/live-errors-check.py [--keep]
"""

import argparse
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
_spec = importlib.util.spec_from_file_location("live_message_check", os.path.join(HERE, "live-message-check.py"))
base = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(base)

MESSAGE_TOOL = base.MESSAGE_TOOL
TASK = "Doomed probe"
NO_MODEL = "claude-nonexistent-0"
FOLD = re.compile(r"^\s*› \S", re.M)

SECOND = "Doomed second"
# Turn A waits in the foreground while the subagent fails, so the turn absorbs its notice (a queued command's
# attachment); turn B ends at once, so the notice arrives between turns, as a prompt of its own.
PROMPT_ABSORBED = (
    "This is a test of your tools; do exactly these steps. Step 1: call the tool %s with the text "
    "`Dispatching the probe.` Step 2: use the Agent tool once, subagent_type general-purpose, description '%s', "
    "run_in_background true, with the prompt 'Reply with the single word ok.' Step 3: run the Bash command `sleep 8` "
    "in the foreground with the description `Wait for the probe`. Step 4: call the tool %s with the text "
    "`dispatched` and final set to true." % (MESSAGE_TOOL, TASK, MESSAGE_TOOL))
PROMPT_BETWEEN = (
    "Do exactly these steps. Step 1: use the Agent tool once, subagent_type general-purpose, description '%s', "
    "run_in_background true, with the prompt 'Reply with the single word ok.' Step 2: call the tool %s with the text "
    "`second dispatched` and final set to true. When a notification about that agent arrives, call the tool %s with "
    "the text `noted the agent` and final set to true." % (SECOND, MESSAGE_TOOL, MESSAGE_TOOL))
PROMPT_ROWS = (
    "This is a test of your tools; do exactly these steps. Step 1: call the MessageAgent tool with to `@log` and "
    "message `live row probe`. Step 2: call the MessageAgent tool with to `@nobody-zzz` and message `x`. Step 3: "
    "reply with the plain text `rows done` and nothing else.")


class Session(base.Live):
    def __init__(self, keep, styled):
        super().__init__(keep, "haiku", "")
        self.styled = styled

    def setup(self):
        super().setup()
        settings = os.path.join(self.cfg, "settings.json")
        with open(settings) as f:
            data = json.load(f)
        if not self.styled:
            data.pop("outputStyle", None)
        with open(settings, "w") as f:
            json.dump(data, f)
        if self.styled:
            with open(self.envfile, "a") as f:
                f.write("export CLAUDE_CODE_SUBAGENT_MODEL=%s\n" % NO_MODEL)

    def said(self, marker):
        """Whether an assistant row of the session wrote the marker, as text."""
        return any(r.get("type") == "assistant" and any(marker in b.get("text", "") for _, b in self.blocks([r], "text"))
                   for r in self.rows())

    def frame(self, name):
        frame = self.pane()
        with open(os.path.join(self.root, name), "w") as f:
            f.write(frame)
        return frame


def notices(rows):
    """The task notifications the main conversation took: prompt rows, and the queued commands a turn absorbed."""
    out = []
    for r in rows:
        if r.get("type") == "attachment" and (r.get("attachment") or {}).get("type") == "queued_command":
            out.append(str(r["attachment"].get("prompt", "")))
        elif r.get("type") == "user" and r.get("message", {}).get("role") == "user":
            content = r["message"].get("content")
            text = content if isinstance(content, str) else "".join(c.get("text", "") for c in content or [] if isinstance(c, dict))
            if text.lstrip().startswith("<task-notification>"):
                out.append(text)
    return [n for n in out if "<task-notification>" in n]


def failure_drawn(s, frame, task, item, how):
    failed = [n for n in notices(s.rows()) if '"%s" failed' % task in n and "<status>failed</status>" in n]
    if not failed:
        s.check(item, False, "not exercised: no failed notice for %r (%d notice(s))" % (task, len(notices(s.rows()))))
        return
    head = re.search(r'^\s*✗ Agent "%s" failed\s*$' % re.escape(task), frame, re.M)
    reason = head is not None and "terminated early" in frame[head.end():head.end() + 400]
    s.check(item, head is not None and reason, "%s: row %r, its reason beneath %s" % (how, head and head.group(0).strip(), reason))


def failed_subagent(keep):
    s = Session(keep, styled=True)
    try:
        s.setup()
        s.start()
        base.wait_for("the prompt", 60, lambda: "❯" in s.pane())
        s.refuse_locked_copies()
        s.send(PROMPT_ABSORBED)
        base.wait_for("turn A's end", 240, lambda: s.turn_done("dispatched"), during=s.watch_prompts)
        time.sleep(3)
        frame = s.frame("frame-absorbed.txt")
        failure_drawn(s, frame, TASK, "1a a subagent's failure the turn absorbed draws in the report", "absorbed")
        folds = len(FOLD.findall(frame))
        s.check("1b the record around it still folds", folds >= 1, "%d fold(s)" % folds)
        s.send(PROMPT_BETWEEN)
        base.wait_for("turn B's end", 240, lambda: s.turn_done("second dispatched"), during=s.watch_prompts)
        try:
            base.wait_for("the reply to the notice", 120, lambda: s.turn_done("noted the agent"))
        except TimeoutError:
            pass
        time.sleep(3)
        frame = s.frame("frame-between.txt")
        failure_drawn(s, frame, SECOND, "1c a subagent's failure between turns draws in the report", "between turns")
        return s.results
    finally:
        s.cleanup()


def message_rows(keep):
    s = Session(keep, styled=False)
    try:
        s.setup()
        s.start()
        base.wait_for("the prompt", 60, lambda: "❯" in s.pane())
        s.refuse_locked_copies()
        s.send(PROMPT_ROWS)
        base.wait_for("the turn's end", 240, lambda: s.said("rows done"), during=s.watch_prompts)
        time.sleep(3)
        frame = s.frame("frame.txt")
        below = frame[frame.find("nothing else."):]
        calls = [b for _, b in s.blocks(s.rows(), "tool_use") if b.get("name") == "MessageAgent"]
        if len(calls) < 2:
            s.check("2 a note draws as MessageAgent's row", False, "not exercised: %d MessageAgent call(s)" % len(calls))
            s.check("3 a refused call draws why", False, "not exercised")
            return s.results
        raw = "MessageAgent(" in below
        note = re.search(r"Message → the project log \(note, wakes no one\)", below)
        noted = note is not None and "noted" in below[note.end():note.end() + 200]
        s.check("2 a note draws as MessageAgent's row", note is not None and noted and not raw,
                "row %s, noted %s, the engine's line %s" % (bool(note), noted, raw))
        refused = re.search(r"Message → nobody-zzz", below)
        why = refused is not None and "not sent:" in below[refused.end():refused.end() + 300]
        s.check("3 a refused call draws why", refused is not None and why, "row %s, not sent %s" % (bool(refused), why))
        return s.results
    finally:
        s.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--keep", action="store_true", help="keep each session's directory")
    args = parser.parse_args()
    results = failed_subagent(args.keep) + message_rows(args.keep)
    sys.exit(0 if results and all(ok for _, ok in results) else 1)


if __name__ == "__main__":
    main()
