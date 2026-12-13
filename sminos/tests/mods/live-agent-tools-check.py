#!/usr/bin/env python3
"""Live check of SendMessage's route into sminos (the sminos agent tools
spec, docs/doperpowers/specs/2026-12-12-sminos-agent-tools-design.md, B1 to
B4; acceptance A1, A4 and A5), in a real session with the sminos mod.

What only a running engine shows:
- U1's answer: an `@` address reaches the mod through the carrier (the
  engine's validation refuses an `@` in `to`, so the tool.call hook carries it
  as `＠` and the tool.run hook claims it): the session's SendMessage to
  `@scout` lands in the peer's inbox as this session's peer message (`say`,
  never `human`), closed by a reply line naming SendMessage first;
- a native `to` still goes to the engine: a name no one has is the engine's own
  refusal;
- A5: two subagents of one session, both running (each in a `sleep`), each
  sent its own code word to its own agent address, each gets exactly its own,
  queued into the running agent;
- U2 and B3: a subagent that finished is revived by a peer's message to its
  agent address (`say --to`, through the session's bridge, `peer-tell`): the
  message reaches the subagent's own transcript, not the main loop, and the
  subagent's answer by SendMessage to the peer's `@` address reaches the peer
  with the subagent's agent address as where to reply (`from_agent`).

It spends model calls (haiku, short prompts), so no suite runs it: run it by
hand with the model gateway's keys in the environment. Isolation is
live-bridge-check.py's (a temporary HOME and SMINOS_HOME, a copy of the
worktree's plugin, a tmux server of its own); the peer is a `sleep` with an
inbox served by inbox_standin.py, a member of the throwaway project only.

    sminos/tests/mods/live-agent-tools-check.py [--keep]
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


LP = _load("live_peer_check", os.path.join(HERE, "live-peer-check.py"))
LB = LP.LB
wait_for = LB.wait_for
PEER, PEER_SID = LP.PEER, LP.PEER_SID
INBOX = os.path.join(HERE, "..", "inbox_standin.py")


class AgentTools(LP.Peer):
    def setup(self):
        super().setup()
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": ["Bash", "SendMessage", "Agent"]}}, f)
        # The peer's inbox, so what the session sends it is read here.
        sock = os.path.join(self.root, "scout.sock")
        self.received = sock + ".received"
        open(self.received, "w").close()
        server = subprocess.Popen([sys.executable, "-B", INBOX, sock, self.received])
        self.procs.append(server)
        wait_for("the peer's inbox", 10, lambda: os.path.exists(sock))
        path = glob.glob(os.path.join(self.cfg, "sessions", "*.json"))[0]
        with open(path) as f:
            rec = json.load(f)
        rec["messagingSocketPath"] = sock
        with open(path, "w") as f:
            json.dump(rec, f)

    def frames(self, word=""):
        with open(self.received) as f:
            out = [json.loads(line)["message"]["content"] for line in f if line.strip()]
        return [x for x in out if word in x]

    def project_id(self):
        r = self.cli("project", "show")
        for line in r.stdout.splitlines():
            if line.split()[:1] == ["id"]:
                return line.split()[1]
        return ""

    def log_events(self):
        out = []
        for p in glob.glob(os.path.join(self.smh, "projects", "*", "log", "*.jsonl")):
            with open(p) as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    def subagent_files(self):
        return glob.glob(os.path.join(self.cfg, "projects", "*", self.session, "subagents", "agent-*.jsonl"))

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
        pid = self.project_id()

        # -- A1 through the carrier: an @ address from the main loop
        t = time.time()
        self.prompt('Call the SendMessage tool exactly once: to "@%s", message "LIVEA1 hello from the main loop". '
                    "Then reply with the word DONE." % PEER)
        self.wait_turn_end(t, 180)
        self.idle()
        frames = self.frames("LIVEA1")
        said = [e for e in self.log_events() if "LIVEA1" in str(e.get("text"))]
        self.check("SendMessage to an @ address reaches the peer as this session's peer message",
                   len(frames) == 1 and len(said) == 1 and said[0].get("kind") == "say"
                   and str(said[0].get("writer", "")).endswith("/" + self.session),
                   "frames %d, events %s" % (len(frames), [(e.get("kind"), e.get("writer")) for e in said]))
        self.check("its reply line names SendMessage first, to this session's @ address",
                   frames and ('[To reply with SendMessage: to "@%s/%s"]' % (pid, self.session[:8])) in frames[0],
                   repr(frames[0][-300:] if frames else None))

        # -- A4: a native name is the engine's own
        t = time.time()
        self.prompt('Call the SendMessage tool exactly once: to "nobody-here", message "x". Then reply with the exact '
                    "text of the tool's result.")
        self.wait_turn_end(t, 180)
        self.idle()
        results = [json.dumps(r.get("message")) for r in self.rows() if r.get("type") == "user"
                   and "tool_result" in json.dumps(r.get("message")) and "nobody-here" in json.dumps(r.get("message"))]
        self.check("a native to is the engine's: a name no one has is its own refusal",
                   any("No agent named 'nobody-here'" in x for x in results), repr([x[-200:] for x in results]))

        # -- A5, U2: a finished subagent revived by a peer's message to its address, and its answer
        t = time.time()
        self.prompt('Call the Agent tool once, in the foreground: subagent_type "general-purpose", model "haiku", '
                    'description "helper", prompt "Reply with the single word READY and stop. If a message from another '
                    "session reaches you later, answer it with the SendMessage tool, to the address its reply line "
                    'names after \\"To reply with SendMessage: to\\", with a message that repeats its code word." '
                    "When it returns, reply with the word OK.")
        self.wait_turn_end(t, 240)
        self.idle()
        files = self.subagent_files()
        self.check("the subagent ran and finished", len(files) == 1, "%s" % files)
        if not files:
            return
        agent = os.path.basename(files[0])[len("agent-"):-len(".jsonl")]
        address = "@%s/%s.%s" % (pid, self.session, agent)
        t = time.time()
        r = subprocess.run([self.sminos(), "say", "--to", address, "-"], input="LIVEA5: the code word is KIWI.",
                           cwd=self.work, env=dict(self.local_env(), CLAUDE_CODE_SESSION_ID=PEER_SID),
                           capture_output=True, text=True, timeout=120)
        self.check("a peer's message to the agent address goes into the subagent through the bridge",
                   r.returncode == 0 and "delivered into subagent %s" % agent in r.stdout, r.stdout + r.stderr)
        wait_for("the subagent's answer", 240, lambda: self.frames("KIWI"))
        with open(files[0]) as f:
            body = f.read()
        self.check("the message is in the subagent's transcript, not the main loop's",
                   "LIVEA5" in body and not [x for x in self.carrying("LIVEA5")
                                             if not x.get("isSidechain")],
                   "in the subagent: %s" % ("LIVEA5" in body))
        answer = self.frames("KIWI")[0]
        said = [e for e in self.log_events() if "KIWI" in str(e.get("text")) and e.get("from_agent")]
        self.check("the subagent's SendMessage answer reaches the peer, its agent address where to reply",
                   ('[To reply with SendMessage: to "%s"]' % address) in answer and said
                   and said[0]["from_agent"] == agent,
                   repr(answer[-300:]))
        self.idle()

        # -- A5: two running subagents of one session, each its own message
        before = set(self.subagent_files())
        t = time.time()
        self.prompt('Call the Agent tool twice in one message, both with run_in_background true, subagent_type '
                    '"general-purpose", model "haiku", descriptions "helper one" and "helper two", each with the prompt '
                    '"First run the Bash command: sleep 60. When it ends, reply with every code word any message from '
                    'another session gave you, or NONE, and stop." Then reply with the word STARTED.')
        running = wait_for("two running subagents", 180,
                           lambda: (lambda new: new if len(new) == 2 else None)(sorted(set(self.subagent_files())
                                                                                        - before)))
        words = {}
        for path, word in zip(running, ("MANGO", "PAPAYA")):
            agent = os.path.basename(path)[len("agent-"):-len(".jsonl")]
            words[path] = word
            r = subprocess.run([self.sminos(), "say", "--to", "@%s/%s.%s" % (pid, self.session, agent), "-"],
                               input="LIVERUN: your code word is %s." % word, cwd=self.work,
                               env=dict(self.local_env(), CLAUDE_CODE_SESSION_ID=PEER_SID), capture_output=True,
                               text=True, timeout=120)
            self.check("a running subagent's address takes its message through the bridge (%s)" % word,
                       r.returncode == 0 and "delivered into subagent %s" % agent in r.stdout, r.stdout + r.stderr)

        def holds(path, word):
            with open(path) as f:
                return word in f.read()
        wait_for("each running subagent to read its message", 240,
                 lambda: all(holds(p, w) for p, w in words.items()))
        (p1, w1), (p2, w2) = words.items()
        self.check("two subagents of one session each get exactly their own message",
                   holds(p1, w1) and holds(p2, w2) and not holds(p1, w2) and not holds(p2, w1)
                   and not [x for x in self.carrying("LIVERUN") if not x.get("isSidechain")],
                   "%s: %s/%s, %s: %s/%s" % (w1, holds(p1, w1), holds(p1, w2), w2, holds(p2, w2), holds(p2, w1)))


def main():
    live = AgentTools("--keep" in sys.argv[1:])
    print("live agent tools check (%s):" % live.root, flush=True)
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
