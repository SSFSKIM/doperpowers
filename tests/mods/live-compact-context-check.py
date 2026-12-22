#!/usr/bin/env python3
"""Live check of the compact mod's context line (a row it appends for the model) in a real session.

What only a running engine shows, pinned so a release that breaks it fails
loudly, in a terminal session with the plugin:
- the line rides the main conversation's next request without starting a
  turn: inside a turn of several tool calls, a line enters between them
  (mid-turn), and the turn's end is followed by no turn of the plugin's;
- a line due when a turn ends rides the next turn the person starts, and
  none lands after a compaction from before it;
- what the person's terminal draws for the line;
- the model's tool list carries compact behind ToolSearch, and the plugin's
  MCP server instructions carry the guidance (the transcript keeps the
  engine's text, so the model quotes them).

It spends model calls (haiku, short prompts, one compaction), so no suite
runs it: run it by hand with the model gateway's keys in the environment.
Isolation is sminos/tests/mods/live-bridge-check.py's (whose class it extends): a temporary
HOME whose .claude is the session's config dir, a temporary SMINOS_HOME, a
copy of the worktree's plugin, a tmux server of its own, the gateway keys in
a 0600 env file removed at the end. The gate is set to a floor of zero and a
step of zero through DOPERPOWERS_COMPACT_CONTEXT_FLOOR and _STEP, so a
session this small sees a line at every growth.

    tests/mods/live-compact-context-check.py [--keep]
"""

import glob
import importlib.util
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DOPERPOWERS_PARTS = (".claude-plugin", "hooks", "skills", "agents", "output-styles")
_spec = importlib.util.spec_from_file_location("live_bridge_check", os.path.join(REPO, "sminos", "tests", "mods",
                                                                                 "live-bridge-check.py"))
LB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LB)
wait_for = LB.wait_for

COMPACT = "mcp__doperpowers__compact"


def text_of(row):
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def tool_uses(row):
    content = (row.get("message") or {}).get("content")
    if row.get("type") != "assistant" or not isinstance(content, list):
        return []
    return [b.get("name") for b in content if isinstance(b, dict) and b.get("type") == "tool_use"]


LINE = re.compile(r"\(context: \d+k(/\d+k)?\)")


def is_line(row):
    """A context line as the transcript keeps it: a plugin note beside tool results, or a prompt's context.

    Read off the row's whole record, whatever shape the engine stores it in,
    but not the rows that quote the guidance's example (the server
    instructions, the prompt snapshot, a tool record) or the summary.
    """
    kind = (row.get("attachment") or {}).get("type")
    return row.get("type") in ("user", "attachment") and not row.get("isCompactSummary") \
        and kind not in ("mcp_instructions_delta", "prompt_snapshot", "deferred_tools_record") \
        and bool(LINE.search(json.dumps(row)))


def is_tool_result(row):
    content = (row.get("message") or {}).get("content")
    return row.get("type") == "user" and isinstance(content, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in content)


def input_total(row):
    """What a response was answered over: its input tokens, cached and not."""
    u = (row.get("message") or {}).get("usage") or {}
    return sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))


def answers(rows):
    """The indexes of the assistant rows that carry text."""
    return [i for i, r in enumerate(rows) if r.get("type") == "assistant" and text_of(r).strip()]


def is_compaction(row):
    return (row.get("type") == "system" and row.get("subtype") == "compact_boundary") or bool(row.get("isCompactSummary"))


class Context(LB.Live):
    def setup(self):
        super().setup()
        self.doperpowers = os.path.join(self.root, "doperpowers")
        LB.stage(REPO, self.doperpowers, DOPERPOWERS_PARTS)
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": [COMPACT, "Bash(echo:*)"]}}, f)
        with open(self.envfile, "a") as f:
            f.write("export DOPERPOWERS_COMPACT_CONTEXT_FLOOR=0\nexport DOPERPOWERS_COMPACT_CONTEXT_STEP=0\n")

    def plugin_dirs(self):
        return [self.plugin, self.doperpowers]

    def rows(self):
        out = []
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", self.session + ".jsonl")):
            with open(path) as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    def main_turn_ends(self, since):
        return self.seen(lambda e: e.get("type") == "turn" and e.get("phase") == "complete" and e.get("agentId") is None, since)

    def quiet(self, since, ends, seconds=10):
        """Waits `seconds` and answers whether the main turns ended since `since` are still `ends`."""
        time.sleep(seconds)
        return len(self.main_turn_ends(since)) == ends

    def run(self):
        self.setup()
        self.start_session()
        sock_dir = os.path.join(self.smh, "bridge")
        found = wait_for("the bridge's socket", 90, lambda: [n for n in os.listdir(sock_dir)
                                                             if n.endswith(".sock") and not n.startswith(".")]
                         if os.path.isdir(sock_dir) else None)
        self.session = found[0][:-5]
        wait_for("the endpoint to answer", 20, self.status)
        threading.Thread(target=self.subscribe_forever, daemon=True).start()
        wait_for("the subscription", 10, lambda: self.subscriptions > 0)

        # A first turn: the guidance quoted; its end leaves a line due, and no
        # turn of the plugin's follows.
        t1 = time.time()
        self.prompt('Quote, verbatim, the first line under the "## doperpowers" heading of your MCP server '
                    "instructions, and nothing else.")
        wait_for("the turn's end", 120, lambda: len(self.main_turn_ends(t1)) >= 1)
        quiet = self.quiet(t1, 1)
        rows = self.rows()
        self.check("a turn's end starts no turn of the plugin's", quiet,
                   "main turn ends %d" % len(self.main_turn_ends(t1)))
        tools = set()
        for r in rows:
            tools.update(tool_uses(r))
        deferred = [n for r in rows if (r.get("attachment") or {}).get("type") == "deferred_tools_delta"
                    for n in r["attachment"].get("addedNames") or []]
        self.check("compact waits behind ToolSearch", COMPACT in deferred, "deferred: %s" % sorted(deferred))
        quoted = [text_of(rows[i]) for i in answers(rows)]
        self.check("the server instructions the model reads open the plugin's block with the guidance",
                   any("mcp__doperpowers__compact compacts your own context" in t for t in quoted),
                   "the model quoted %r" % [t[:120] for t in quoted])

        # A turn of three tool calls one after another: a line rides each
        # request after the first, beside the results, inside the one turn.
        before = len(self.rows())
        t2 = time.time()
        self.prompt("Run these three Bash commands one at a time, each in its own turn of tool use, waiting for each "
                    "result before the next: echo one; echo two; echo three. Then reply with the single word done.")
        wait_for("the turn's end", 180, lambda: len(self.main_turn_ends(t2)) >= 1)
        quiet = self.quiet(t2, 1)
        rows = self.rows()[before:]
        prompt_at = [i for i, r in enumerate(rows) if r.get("type") == "user" and "echo one" in text_of(r)]
        lines = [i for i, r in enumerate(rows) if is_line(r)]
        results = [i for i, r in enumerate(rows) if is_tool_result(r)]
        last_answer = answers(rows)[-1:] or [len(rows)]
        mid = [i for i in lines if results and results[0] <= i < last_answer[0]]
        self.check("the turn's own first request carries the line left due by the turn before",
                   prompt_at and any(prompt_at[0] < i < (results[0] if results else len(rows)) for i in lines),
                   "prompt at %s, lines at %s, results at %s" % (prompt_at, lines, results))
        self.check("lines enter mid-turn, beside the tool results, and the turn runs on as one",
                   len(results) >= 3 and len(mid) >= 2 and quiet,
                   "lines at %s, results at %s, answers %s, main turn ends %d" % (
                       lines, results, answers(rows), len(self.main_turn_ends(t2))))
        self.check("a line reads as the figure against the harness threshold",
                   lines and all(re.search(r"\(context: \d+k/\d+k\)", json.dumps(rows[i])) for i in lines),
                   "%r" % [LINE.search(json.dumps(rows[i])).group(0) for i in lines[:2]])
        pane = self.pane()
        self.drawn = [l.rstrip() for l in pane.splitlines() if "context:" in l]
        print("  the terminal draws for the lines: %r" % self.drawn[:4], flush=True)

        # A compaction: the resume prompt's turn carries no line from before it.
        t3 = time.time()
        self.prompt("This is a test of the compact tool. Call mcp__doperpowers__compact now, with resume set to "
                    "exactly: Say done.")
        wait_for("the turn's end, the compaction, and the resume prompt's turn", 240,
                 lambda: len(self.main_turn_ends(t3)) >= 2)

        def resumes(rows):
            boundary = [i for i, r in enumerate(rows) if is_compaction(r)]
            return [i for i, r in enumerate(rows) if boundary and i > boundary[-1] and r.get("type") == "user"
                    and not r.get("isCompactSummary") and "Say done." in text_of(r)]

        def resumed_and_answered():
            rows = self.rows()
            resumed = resumes(rows)
            return rows if resumed and any(i > resumed[0] for i in answers(rows)) else None
        rows = wait_for("the resume prompt and its answer in the transcript", 30, resumed_and_answered)
        compactions = [i for i, r in enumerate(rows) if is_compaction(r)]
        resumed = resumes(rows)
        answered = [i for i in answers(rows) if i > resumed[0]]
        stale = [i for i, r in enumerate(rows) if is_line(r) and compactions[-1] < i < answered[0]]
        self.check("the compaction runs and its resume prompt is answered with no line from before it",
                   compactions and resumed and answered and not stale,
                   "compaction rows at %s, resume at %s, answered at %s, lines between %s" % (
                       compactions, resumed, answered[:1], [text_of(rows[i])[:60] for i in stale]))


def main():
    live = Context("--keep" in sys.argv[1:])
    print("live compact-context check (%s):" % live.root, flush=True)
    try:
        live.run()
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        live.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
        print("  pane at the failure:\n" + "\n".join("    " + l for l in live.pane().rstrip().splitlines()[-25:]))
    finally:
        live.cleanup()
    failed = [r for r in live.results if not r[1]]
    print("%s: %d of %d checks passed" % ("FAILED" if failed else "passed", len(live.results) - len(failed),
                                         len(live.results)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
