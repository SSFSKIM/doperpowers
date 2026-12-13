#!/usr/bin/env python3
"""Live check of threads through the Agent tool and TaskStop on one (the
sminos agent tools spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-
design.md, B5 and B6; acceptance A6 to A8), in a real session with the sminos
mod.

What only a running engine shows:
- U3: an Agent call of `sminos:thread` answered by the mod in the Agent tool's
  `completed` shape reaches the model as the mod's text, and no notification
  about it follows;
- A6: from the main loop the call returns the thread's address (or an
  accepted request whose address follows); `sminos list` shows it with this
  session as its spawner; its first message (SendMessage to the address its
  preamble names) arrives in the main loop; `isolation: "worktree"` gives a
  thread `.claude/worktrees/<alias>`;
- the host carrier: t1 is asked as `sminos:thread@<this machine>`, and `name`
  is passed with agent teams off (the engine carries it unlisted; a model may
  still leave it out, so t2's description is its alias too);
- A8: TaskStop on `@<alias>` stops its process, its seat kept, and the next
  SendMessage to it wakes it; a thread in a worktree (t2) wakes in it, its
  worktree and branch intact;
- A7: from a subagent, the thread reports to the subagent's agent address: its
  message lands in that subagent's transcript, not the main loop's.

It spends model calls (haiku, short prompts, in the session and in each
thread), so no suite runs it: run it by hand with the model gateway's keys in
the environment. Isolation is live-control-check.py's, whose class it extends
(a temporary HOME whose .claude is the config dir, so the `--bg` supervisor the
threads start is that config's; a temporary SMINOS_HOME; a copy of the
worktree's plugin, which the threads load through the config's settings; a
tmux server of its own). Every thread is retired and every job and the
temporary supervisor stopped before it exits.

    sminos/tests/mods/live-thread-check.py [--keep]
"""

import glob
import importlib.util
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


LC = _load("live_control_check", os.path.join(HERE, "live-control-check.py"))
LP = _load("live_peer_check", os.path.join(HERE, "live-peer-check.py"))
LB = LC.LB
wait_for = LB.wait_for

THREAD_TASK = ('Your only task: call the SendMessage tool once, to the address the paragraph above tells you to report '
               'to, with the message "%s". Then stop. If a message reaches you later, do what it says.')


class Threads(LC.Control, LP.Peer):
    def setup(self):
        super().setup()
        # The threads are sessions of this config: they load the plugin copy, with function hooks, from its settings.
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": ["Bash", "SendMessage", "Agent", "TaskStop"]},
                       "env": {"CLAUDE_CODE_PLUGIN_DIRS": self.plugin, "CLAUDE_CODE_ENABLE_FUNCTION_HOOKS": "1"}}, f)
        # A worktree needs a commit to branch from.
        subprocess.run(["git", "-C", self.work, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "start"], check=True)

    def threads_json(self):
        r = self.cli("list", "--json")
        try:
            rows = json.loads(r.stdout)
        except ValueError:
            return []
        return [x for x in rows if isinstance(x, dict)]

    def row(self, alias):
        return next((x for x in self.threads_json() if x.get("alias") == alias), None)

    def tool_results(self, word):
        return [json.dumps(r.get("message")) for r in self.rows() if r.get("type") == "user"
                and "tool_result" in json.dumps(r.get("message")) and word in json.dumps(r.get("message"))]

    def subagent_files(self):
        return glob.glob(os.path.join(self.cfg, "projects", "*", self.session, "subagents", "agent-*.jsonl"))

    def in_main(self, word, sender):
        """The main loop's rows that are a sminos frame from `sender` carrying `word` (a prompt that names the
        word is no frame)."""
        return [r for r in self.carrying(word) if not r.get("isSidechain")
                and "[sminos chat" in json.dumps(r.get("message")) and "from %s " % sender in json.dumps(r.get("message"))]

    def keep_job(self, alias):
        row = self.row(alias)
        seat = (row or {}).get("seat") or {}
        if seat.get("short"):
            self.jobs.append(seat["short"])

    def turn(self, text, seconds=240):
        t = time.time()
        self.prompt(text)
        self.wait_turn_end(t, seconds)
        LP.Peer.idle(self)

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
        LP.Peer.idle(self)
        try:
            self.main_loop()
            self.taskstop()
            self.from_subagent()
        finally:
            for alias in ("t1", "t2"):
                self.keep_job(alias)
                self.cli("retire", alias)

    # -- A6, U3: from the main loop

    def main_loop(self):
        machine = (self.row(LB.NAME) or {}).get("machine") or ""
        self.check("the session's own row names its machine", bool(machine), repr(self.row(LB.NAME))[:200])
        self.turn('Call the Agent tool exactly once: subagent_type "sminos:thread@%s", name "t1", model "haiku", '
                  'description "live thread one", prompt "%s". Then reply with the exact text of the tool\'s result.'
                  % (machine, THREAD_TASK % "T1READY"))
        results = self.tool_results("Started thread t1") or self.tool_results("Accepted thread request")
        self.check("U3/A6: the call answers at once, in the mod's words, with the thread's address",
                   any('SendMessage to \\"@t1\\"' in x and "no completion notice" in x for x in results)
                   or any("Accepted thread request" in x for x in results), repr([x[-300:] for x in results]))
        row = wait_for("t1 in sminos list", 90, lambda: self.row("t1"))
        self.check("A6: sminos list shows t1 with this session as its spawner",
                   row.get("by") == LB.NAME and (row.get("origin") or {}).get("spawnerSession") == self.session,
                   "by %r, origin %r" % (row.get("by"), row.get("origin")))
        wait_for("t1's first message in the main loop", 300, lambda: self.in_main("T1READY", "t1"))
        self.check("A6: the thread's first message arrives in the main loop", bool(self.in_main("T1READY", "t1")), "")
        LP.Peer.idle(self)
        time.sleep(10)
        notes = [r for r in self.rows() if "task-notification" in json.dumps(r.get("message"))
                 and ("sminos-thread" in json.dumps(r.get("message")) or "t1" in json.dumps(r.get("message")))]
        self.check("U3: no notification follows the thread's result", not notes, repr(notes[:1])[:300])

    # -- A8: TaskStop

    def taskstop(self):
        self.turn('Call the TaskStop tool exactly once with task_id "@t1". Then reply with the exact text of its '
                  "result.")
        results = self.tool_results("stopped t1")
        self.check("A8: TaskStop on @t1 stops its process and says so", bool(results), repr(self.tool_results("t1")[-2:])[-400:])
        row = wait_for("t1 stopped in sminos list", 60, lambda: (lambda r: r if r and r.get("state") == "stopped"
                                                                 else None)(self.row("t1")))
        self.check("A8: sminos list shows t1 stopped, its seat kept", row is not None and bool(row.get("seat")),
                   repr(row and (row.get("state"), bool(row.get("seat")))))
        self.turn('Call the SendMessage tool exactly once: to "@t1", message "T1WAKE: send the message T1AWAKE to the '
                  'address you report to, then stop." Then reply DONE.')
        wait_for("t1's answer after its wake", 300, lambda: self.in_main("T1AWAKE", "t1"))
        self.check("A8: the next SendMessage to @t1 wakes it", bool(self.in_main("T1AWAKE", "t1")), "")
        LP.Peer.idle(self)

    # -- A7: from a subagent

    def from_subagent(self):
        before = set(self.subagent_files())
        self.turn('Call the Agent tool exactly once, in the foreground: subagent_type "general-purpose", model '
                  '"haiku", description "starter", prompt "Call the Agent tool exactly once with subagent_type '
                  '\\"sminos:thread\\", name \\"t2\\", model \\"haiku\\", isolation \\"worktree\\", description \\"t2\\", prompt '
                  '\\"%s\\". Then reply DONE and stop. If a message reaches you later, reply with the single word GOT '
                  'and stop." When it returns, reply OK.' % (THREAD_TASK % "T2READY"), seconds=300)
        files = sorted(set(self.subagent_files()) - before)
        self.check("A7: the subagent ran", len(files) == 1, "%s" % files)
        if not files:
            return
        agent = os.path.basename(files[0])[len("agent-"):-len(".jsonl")]
        row = wait_for("t2 in sminos list", 90, lambda: self.row("t2"))
        pid = (row or {}).get("project_id") or ""
        address = "@%s/%s.%s" % (pid, self.session, agent)
        self.check("A7: the thread's spawner is the subagent's address", row.get("by_agent") == address,
                   "by_agent %r, want %r" % (row.get("by_agent"), address))
        self.check("A6: isolation worktree gives it .claude/worktrees/t2",
                   os.path.isdir(os.path.join(self.work, ".claude", "worktrees", "t2")), row.get("cwd"))

        def holds(word):
            """A row of the subagent's that is a sminos frame from t2 carrying `word`."""
            with open(files[0]) as f:
                return any(word in line and "[sminos chat" in line and "from t2 " in line for line in f)
        wait_for("t2's message in the subagent", 300, lambda: holds("T2READY"))
        self.check("A7: its message lands in the subagent, not the main loop",
                   holds("T2READY") and not self.in_main("T2READY", "t2"), "in main: %d" % len(self.in_main("T2READY", "t2")))
        # A8 for a thread in a worktree (#89): stopped, then woken by a message, in its worktree, which stays.
        tree = os.path.join(self.work, ".claude", "worktrees", "t2")
        self.turn('Call the TaskStop tool exactly once with task_id "@t2". Then reply with the exact text of its '
                  "result.")
        self.check("A8: TaskStop on @t2 (a worktree thread) stops it", bool(self.tool_results("stopped t2")),
                   repr(self.tool_results("t2")[-2:])[-400:])
        wait_for("t2 stopped in sminos list", 60, lambda: (lambda r: r if r and r.get("state") == "stopped"
                                                           else None)(self.row("t2")))
        self.turn('Call the SendMessage tool exactly once: to "@t2", message "T2WAKE: send the message T2AWAKE to the '
                  'address you report to, then stop." Then reply DONE.')
        woke = wait_for("t2's answer after its wake", 300, lambda: holds("T2AWAKE") or None)
        row = self.row("t2") or {}
        self.check("A8: the next SendMessage to @t2 wakes it, in its worktree",
                   bool(woke) and os.path.realpath(row.get("cwd") or "") == os.path.realpath(tree),
                   "cwd %r" % row.get("cwd"))
        branch = subprocess.run(["git", "-C", self.work, "branch", "--list", "worktree-t2"], capture_output=True,
                                text=True).stdout.strip()
        self.check("A8: its worktree and branch are intact", os.path.isdir(tree) and bool(branch), branch)


def main():
    live = Threads("--keep" in sys.argv[1:])
    print("live thread check (%s):" % live.root, flush=True)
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
