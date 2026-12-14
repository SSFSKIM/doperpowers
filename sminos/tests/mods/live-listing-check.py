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
- the session-start guide teaches the four tools first where the mod runs;
- without the mod (the plugin's copy with no hooks module: with
  CLAUDE_CODE_ENABLE_FUNCTION_HOOKS unset the engine loaded the module all
  the same, measured on 2.1.346), ListAgents is there, ListSessions is not,
  and the guide teaches the CLI as before.

It spends model calls (haiku, short prompts), so no suite runs it: run it by
hand with the model gateway's keys in the environment. Isolation is
live-agent-tools-check.py's (a temporary HOME and SMINOS_HOME, a copy of the
worktree's plugin, a tmux server of its own; the peer a `sleep` with an inbox
served by inbox_standin.py, a member of the throwaway project only).

    sminos/tests/mods/live-listing-check.py [--keep]
"""

import glob
import importlib.util
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
import uuid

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

        # -- A10: the guide this session read at its start taught the tools first
        guide = [json.dumps(r) for r in self.rows() if "Your agent tools reach them" in json.dumps(r)]
        self.check("the session-start guide teaches the agent tools where the mod runs",
                   bool(guide) and "ListSessions" in guide[0] and "For the rest, run sminos in Bash" in guide[0]
                   and "run sminos in Bash:" not in guide[0], (guide[0][:300] if guide else "no guide row"))

        # -- no mod (with CLAUDE_CODE_ENABLE_FUNCTION_HOOKS unset the engine loaded the module all the same, measured on
        # 2.1.346, so the plugin's copy without its module stands for a session the mod does not run in)
        bare = os.path.join(self.root, "plugin-nomod")
        shutil.copytree(self.plugin, bare)
        hooks = os.path.join(bare, "hooks", "hooks.json")
        with open(hooks) as f:
            spec = json.load(f)
        spec.pop("modules", None)
        with open(hooks, "w") as f:
            json.dump(spec, f)
        sid = str(uuid.uuid4())
        r = self.claude(["-p", "--model", "haiku", "--plugin-dir", bare, "--permission-mode", "default",
                         "--session-id", sid, "--output-format", "json",
                         'Call ToolSearch with query "select:ListAgents,ListSessions" and reply with the exact names '
                         "of the tools it returned, comma separated, nothing else."], member=True, timeout=240)
        answer = ""
        try:
            answer = json.loads(r.stdout).get("result", "")
        except ValueError:
            pass
        self.check("without the mod, ListAgents is there and ListSessions is not",
                   "ListAgents" in answer and "ListSessions" not in answer, repr(answer or r.stderr[-300:]))
        body = ""
        for path in glob.glob(os.path.join(self.cfg, "projects", "*", sid + ".jsonl")):
            with open(path) as f:
                body += f.read()
        self.check("without the mod, the guide teaches the CLI as before",
                   "run sminos in Bash:" in body and "Your agent tools reach them" not in body,
                   "guide rows: %d" % body.count("sminos: you are"))

    def setup(self):
        super().setup()
        # Enrolled, by a stand-in identity naming this machine (no endpoint is reached: no daemon runs in the check's
        # home), so the session-start guide speaks.
        daemon = os.path.join(self.smh, "daemon")
        os.makedirs(daemon, exist_ok=True)
        with open(os.path.join(daemon, "identity.json"), "w") as f:
            json.dump({"org": "live-check-org", "hub": "http://127.0.0.1:9", "name": socket.gethostname().split(".")[0],
                       "former": {}, "ref": "ref-live", "enrolled": "2026-12-13T00:00:00.000Z",
                       "cutover": "2026-12-13T00:00:01.000Z", "build": "live"}, f)

    def claude(self, args, member=False, timeout=120):
        """A headless run under the check's isolation; `member`: marked as its host's (SMNS_MEMBER, this process,
        its parent once the shells exec away), so sminos takes it for a member and guides it."""
        extra = "export SMNS_MEMBER=%d; " % os.getpid() if member else ""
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
