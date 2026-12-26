#!/usr/bin/env python3
"""The subagents a background move leaves behind, live (sminos_left_behind.py, MessageAgent in hooks/mods/tools.tsx).

What only a running engine shows, on a real move, by `/bg` typed and by ←: which subagents at work the engine carries
over, what the moved session is told at its start, and whether a message brings a lost one back with its context.

The session starts two subagents. One waits in a long command. The other starts a child that waits in a long command,
and ends its own turn. Under this isolation the engine (2.1.358) says it will stop them and carries neither; in the
person's own configuration it carried the first and not the child of the finished one. So the check goes by what the
moved session holds: the notice names, once, exactly those at work that it does not, and a message from the moved
session's main agent links and resumes one, which answers with the word only its own transcript holds.

Everything runs on this worktree's plugin loaded with --plugin-dir under live-bridge-check.py's isolation, whose class
it extends; the background host is the run's own, stopped at the end. It spends model calls (haiku), so no suite runs
it: run it by hand with the model gateway's keys in the environment.

    sminos/tests/mods/live-left-behind-check.py [bg] [left] [--keep]     # no case named: both
"""
import glob
import hashlib
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
_spec = importlib.util.spec_from_file_location("live_bridge_check", os.path.join(HERE, "live-bridge-check.py"))
LB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LB)
wait_for = LB.wait_for
WAIT = "python3 -c 'import time; time.sleep(280)'"


class LeftBehind(LB.Live):
    typed = None

    def setup(self):
        super().setup()
        LB.stage(LB.PLUGIN_ROOT, self.plugin, ("bin",))
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": ["Bash(python3:*)", "Agent", "MessageAgent"]}}, f)

    def rows(self, path):
        out = []
        for p in glob.glob(path):
            with open(p, errors="replace") as f:
                for line in f:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    out.append(row) if isinstance(row, dict) else None
        return out

    def main_rows(self, sid):
        return self.rows(os.path.join(self.cfg, "projects", "*", sid + ".jsonl"))

    def agents(self, sid):
        """{description: (id, meta)} of the session's subagents, from the folder it has."""
        out = {}
        for p in glob.glob(os.path.join(self.cfg, "projects", "*", sid, "subagents", "agent-*.meta.json")):
            try:
                with open(p) as f:
                    meta = json.load(f)
            except (OSError, ValueError):
                continue
            out[meta.get("description")] = (os.path.basename(p)[len("agent-"):-len(".meta.json")], meta)
        return out

    def agent_rows(self, sid, agent):
        return self.rows(os.path.join(self.cfg, "projects", "*", sid, "subagents", "agent-%s.jsonl" % agent))

    def waits(self, sid, description):
        """The subagent's id once it is in its long command."""
        agent, _ = self.agents(sid).get(description, (None, None))
        return agent if agent and any(WAIT[:12] in json.dumps((r.get("message") or {}).get("content"))
                                      for r in self.agent_rows(sid, agent) if r.get("type") == "assistant") else None

    def bridges(self):
        folder = os.path.join(self.smh, "bridge")
        return [n[:-5] for n in (os.listdir(folder) if os.path.isdir(folder) else ()) if re.fullmatch(r"[0-9a-f-]{36}\.sock", n)]

    def running(self):
        """{session id: pid} of the engine's records whose process runs."""
        out = {}
        for p in glob.glob(os.path.join(self.cfg, "sessions", "*.json")):
            try:
                with open(p) as f:
                    rec = json.load(f)
            except (OSError, ValueError):
                continue
            if rec.get("pid") and LB._alive(rec["pid"]):
                out[rec.get("sessionId")] = rec["pid"]
        return out

    def run(self):
        word = "lantern-" + secrets.token_hex(3)
        long = "Run this Bash command in the foreground with timeout 300000, exactly as written: %s . Then reply with one word: awake." % WAIT
        child = "The word to remember is %s. %s" % (word, long)
        lead = ("Use the Agent tool exactly once (subagent_type general-purpose, description \"nested keeper\", run_in_background "
                "true) with this as its whole prompt: <<%s>> Then end your turn at once with the reply: started. Do not wait for it." % child)
        self.setup()
        self.start_session()
        self.session = x = wait_for("the bridge's socket", 90, self.bridges)[0]
        time.sleep(3)
        self.prompt("Make two Agent tool calls, both with subagent_type general-purpose and run_in_background true. The first: "
                    "description \"lone keeper\", prompt <<%s>> The second: description \"lead\", prompt <<%s>> Then reply "
                    "with one word: started." % (long, lead))
        lone = wait_for("the lone subagent at its command", 180, lambda: self.waits(x, "lone keeper"))
        nested = wait_for("the nested subagent at its command", 180, lambda: self.waits(x, "nested keeper"))
        wait_for("the lead's end", 120, lambda: self.agents(x)["lead"][1].get("finished"))
        time.sleep(3)
        if self.typed:
            self.prompt(self.typed)
        else:
            self.keys("Left")
        time.sleep(3)
        if "Background this session?" in self.pane():
            print("  seen: %s" % " ".join(re.findall(r"\d+ background agents? will be stopped\.", self.pane())), flush=True)
            self.keys("Enter")
        y = wait_for("the continued-in row", 60, lambda: next((r["continuedInSessionId"] for r in self.main_rows(x)
                                                              if r.get("type") == "continued-in"), None))
        wait_for("the moved session's bridge", 60, lambda: y in self.bridges())
        time.sleep(5)
        held = {d: a for d, (a, _) in self.agents(y).items()}
        lost = {lone, nested} - set(held.values())
        print("  seen: %s moved to %s; carried over %s; the old process is %s" % (
            x[:8], y[:8], sorted(held) or "none", "up" if x in self.running() else "gone"), flush=True)
        t = time.time()
        code, _ = LB.request(os.path.join(self.smh, "bridge", y + ".sock"), "POST", "/command?wait=8000", {
            "op": "deliver", "key": {"writer": "hub/live", "seq": int(t * 1000)},
            "text": "Read what sminos told you at this session's start about subagents that were not carried over. Call "
                    "MessageAgent once for each id it lists, with this message: Do not run the command again. Reply with only "
                    "the word you were told to remember. Then reply with one word: sent."}, timeout=15)
        starts = lambda: [(r.get("attachment") or {}).get("content") or "" for r in self.main_rows(y)
                          if (r.get("attachment") or {}).get("hookEvent") == "SessionStart"]
        said = wait_for("the notice in the moved session", 90, lambda: [s for s in starts() if "not carried over" in s])
        print("    " + said[0].replace("\n", "\n    "), flush=True)
        named = re.findall(r"^- (a[0-9a-f]{16}) ", said[0], re.M)
        self.check("the notice is given once, and names those at work that were not carried over, the child among them",
                   len(said) == 1 and nested in named and sorted(named) == sorted(lost), "named %s, lost %s" % (named, sorted(lost)))
        answer = lambda: next((r for r in self.agent_rows(y, nested) if r.get("type") == "assistant" and r.get("sessionId") == y
                               and word in json.dumps(r["message"]["content"])), None)
        try:
            got = wait_for("the lost subagent's answer", 180, answer)
        except TimeoutError:
            got = None
        results = [json.dumps(b.get("content"))[:300] for r in self.main_rows(y) if r.get("type") == "user"
                   and isinstance(r["message"].get("content"), list) for b in r["message"]["content"]
                   if isinstance(b, dict) and b.get("type") == "tool_result"]
        self.check("a message brings it back, and it answers with the word its own context holds", bool(got),
                   "delivered %s; the message's result %s" % (code, results[-1:]))
        path = next(iter(glob.glob(os.path.join(self.cfg, "projects", "*", y, "subagents", "agent-%s.jsonl" % nested))), "")
        self.check("its transcript is a link to the old session's file", os.path.islink(path) and "/%s/" % x in os.path.realpath(path),
                   os.path.realpath(path)[-90:])

    def cleanup(self):
        subprocess.run(["claude", "daemon", "stop", "--any"], cwd=self.work, env=self.local_env(), capture_output=True, timeout=60)
        super().cleanup()
        # The run's own background host, by the folder its configuration directory names (live-sheet-check.py's daemon_of).
        host = "/tmp/cc-daemon-%d/%s" % (os.getuid(), hashlib.sha256(self.cfg.encode()).hexdigest()[:8])
        mine = re.compile(re.escape(host) + r"(?:/|\s|$)")
        for line in subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout.splitlines():
            if mine.search(line):
                try:
                    os.kill(int(line.split()[0]), signal.SIGTERM)
                except (OSError, ValueError):
                    pass
        shutil.rmtree(host, ignore_errors=True)


class Bg(LeftBehind):
    typed = "/bg"


def main():
    cases = {"bg": Bg, "left": LeftBehind}
    named = [a for a in sys.argv[1:] if not a.startswith("--")]
    if set(named) - set(cases):
        sys.exit("live-left-behind-check: no case %s (bg, left)" % ", ".join(sorted(set(named) - set(cases))))
    failed = 0
    for name in named or cases:
        live = cases[name]("--keep" in sys.argv)
        print("live left-behind check, %s (%s):" % (name, live.root), flush=True)
        try:
            live.run()
        except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
            live.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
            print("  pane at the failure:\n" + "\n".join("    " + l for l in live.pane().rstrip().splitlines()[-25:]))
        finally:
            live.cleanup()
        bad = [r for r in live.results if not r[1]]
        failed += len(bad)
        print("%s: %d of %d checks passed" % ("FAILED" if bad else "passed", len(live.results) - len(bad), len(live.results)),
              flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
