#!/usr/bin/env python3
"""Live check of the listing tool, ListSessions, in place of ListAgents (the
sminos agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-
tools-design.md, B7; acceptance A9), in a real session with the sminos mod.

What only a running engine shows:
- the tool a `tool.list` hook adds is in the pool, deferred: ToolSearch finds
  it for "list agents" and for "sessions", and finds no ListAgents, in the
  main loop and in a subagent's;
- a call with no input runs (no permission prompt for a read-only tool) and
  lists the project's sessions and the session's own subagents in one call;
- an address a row gives works as SendMessage's `to`: the message lands in
  the peer's inbox;
- with function hooks off, ListAgents is there and ListSessions is not.

It spends model calls (haiku, short prompts), so no suite runs it: run it by
hand with the model gateway's keys in the environment. Isolation is
live-agent-tools-check.py's (a temporary HOME and SMINOS_HOME, a copy of the
worktree's plugin, a tmux server of its own; the peer a `sleep` with an inbox
served by inbox_standin.py, a member of the throwaway project only).

    sminos/tests/mods/live-listing-check.py [--keep]
"""

import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LA = _load("live_agent_tools_check", os.path.join(HERE, "live-agent-tools-check.py"))
LB = LA.LB
wait_for = LB.wait_for
PEER = LA.PEER


class Listing(LA.AgentTools):
    def results_of(self, tool, rows=None):
        """[(input, result text)] of each call of `tool` in `rows` (the main loop's by default)."""
        rows = self.rows() if rows is None else rows
        calls = {}
        for r in rows:
            for c in (r.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == tool:
                    calls[c["id"]] = c.get("input")
        out = []
        for r in rows:
            for c in (r.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("tool_use_id") in calls:
                    out.append((calls[c["tool_use_id"]], json.dumps(c.get("content"))))
        return out

    def turn(self, text, seconds=180):
        t = time.time()
        self.prompt(text)
        self.wait_turn_end(t, seconds)
        self.idle()

    def run(self):
        self.setup()
        self.start_session()
        sock_dir = os.path.join(self.smh, "bridge")
        found = wait_for("the bridge's socket", 90, lambda: [n for n in os.listdir(sock_dir)
                                                             if n.endswith(".sock") and not n.startswith(".")]
                         if os.path.isdir(sock_dir) else None)
        self.session = found[0][:-5]
        wait_for("the endpoint to answer", 20, self.status)
        import threading
        threading.Thread(target=self.subscribe_forever, daemon=True).start()
        wait_for("the subscription", 10, lambda: self.subscriptions > 0)
        self.idle()

        # -- the pool: found deferred for both words, ListAgents gone
        self.turn('Call ToolSearch three times, one after another: query "list agents", then query "sessions", then '
                  'query "select:ListAgents". Then reply with the word DONE.')
        searched = self.results_of("ToolSearch")
        by = {str((i or {}).get("query")): text for i, text in searched}
        self.check('ToolSearch finds ListSessions for "list agents"', "ListSessions" in by.get("list agents", ""),
                   repr(by.get("list agents", ""))[:300])
        self.check('ToolSearch finds ListSessions for "sessions"', "ListSessions" in by.get("sessions", ""),
                   repr(by.get("sessions", ""))[:300])
        self.check("ListAgents is not in the main loop's pool",
                   "select:ListAgents" in by and '"name": "ListAgents"' not in by["select:ListAgents"]
                   and "<function>" not in by["select:ListAgents"], repr(by.get("select:ListAgents", ""))[:300])

        # -- one call: the project's sessions and the session's subagents, addresses that SendMessage takes
        self.turn('Load ListSessions with ToolSearch ("select:ListSessions"), call it once with no input, then call '
                  'SendMessage exactly once, to the address its result gives for the session named %s (copy it '
                  'exactly), with the message "LIVELIST hello". Then reply with the word DONE.' % PEER, 240)
        listed = self.results_of("ListSessions")
        text = listed[0][1] if listed else ""
        self.check("ListSessions runs with no input and answers", len(listed) == 1 and "you: " in text,
                   repr(text)[:400])
        self.check("its rows open with addresses, the peer's among them, and its subagents follow",
                   re.search(r"\\n  @%s \[" % re.escape(PEER), text) is not None and "your subagents" in text,
                   repr(text)[:600])
        self.check("no permission prompt held the call", "Do you want" not in self.pane(), self.pane()[-300:])
        self.check("the row's address works as SendMessage's to: the peer got the message",
                   len(self.frames("LIVELIST")) == 1, "%d frames" % len(self.frames("LIVELIST")))

        # -- a subagent's pool
        before = set(self.subagent_files())
        self.turn('Call the Agent tool once, in the foreground: subagent_type "general-purpose", model "haiku", '
                  'description "pool probe", prompt "Call ToolSearch with query \\"select:ListAgents,ListSessions\\" '
                  'and reply with the exact names of the tools it returned, nothing else." When it returns, reply '
                  'with the word OK.', 240)
        new = sorted(set(self.subagent_files()) - before)
        sub_rows = []
        for path in new:
            with open(path) as f:
                sub_rows += [json.loads(line) for line in f if line.strip()]
        got = " ".join(text for _, text in self.results_of("ToolSearch", sub_rows))
        self.check("in a subagent's pool too: ListSessions, and no ListAgents",
                   "ListSessions" in got and '"name": "ListAgents"' not in got and "ListAgents</name>" not in got,
                   repr(got)[:400])

        # -- function hooks off: the native tool, and no listing tool
        r = self.claude(["-p", "--model", "haiku", "--plugin-dir", self.plugin, "--permission-mode", "default",
                         "--output-format", "json", 'Call ToolSearch with query "select:ListAgents,ListSessions" and '
                         "reply with the exact names of the tools it returned, comma separated, nothing else."],
                        unset=("CLAUDE_CODE_ENABLE_FUNCTION_HOOKS",), timeout=240)
        answer = ""
        try:
            answer = json.loads(r.stdout).get("result", "")
        except ValueError:
            pass
        self.check("with function hooks off, ListAgents is there and ListSessions is not",
                   "ListAgents" in answer and "ListSessions" not in answer, repr(answer or r.stderr[-300:]))

    def claude(self, args, unset=(), timeout=120):
        import shlex
        import subprocess
        extra = "".join("unset %s; " % k for k in unset)
        inner = "set -e; . %s; %scd %s; exec claude %s" % (shlex.quote(self.envfile), extra, shlex.quote(self.work),
                                                           " ".join(shlex.quote(a) for a in args))
        return subprocess.run(["env", "-i", "/bin/bash", "--noprofile", "--norc", "-c", inner],
                              capture_output=True, text=True, timeout=timeout)


def main():
    live = Listing("--keep" in sys.argv[1:])
    print("live listing check (%s):" % live.root, flush=True)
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
