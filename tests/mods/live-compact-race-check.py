#!/usr/bin/env python3
"""Live check of the compact mod against a prompt that arrives while a compaction is due.

What only a running engine shows, pinned so a release that breaks it fails
loudly, in a terminal session with the plugin, whose Stop hook sleeps
STOP_SECONDS so that the time between a compact call and its turn's end,
otherwise a second or less, is long enough to send something into:
- a compact call alone ends its turn: no model request follows it, the
  turn's last row is the mod's own, and the conversation compacts, then the
  resume prompt the model wrote enters;
- a prompt the person types over that turn waits for the compaction (the mod
  holds it at prompt.submit): the turn's end compacts, then it is answered
  in the first turn after, which brings the resume prompt beside it and is
  answered for both. Run ROUNDS times: let through, it started its turn
  first about half the time;
- a task notification that arrives in that time may start its turn before the
  turn.complete hooks run, so that the compaction finds a turn begun (one run
  in three, 2.1.356). It then waits for that turn's end, with no notice
  queued, which would outrun it in turn, and the resume prompt enters after
  it. Where it waited instead, its turn brings the resume prompt. Either way
  the model asks once, and the check says which came first;
- a message that reaches the session through the bridge (the human's words
  from the desk) in that time is a row the engine holds through the
  compaction and sends, word for word, with the resume prompt;
- a slash command waiting in the queue (a plugin's, as the reload mod's
  /reload-plugins) may outrun the compaction too, and is no turn with an end
  to try again at: the mod's timer compacts once the session is idle. Either
  way it compacts once and the resume prompt enters; the check says which
  came first.

It spends model calls (haiku, short prompts, six compactions), so
no suite runs it: run it by hand with the model gateway's keys in the
environment. Isolation is sminos/tests/mods/live-bridge-check.py's, as in
live-compact-context-check.py, whose transcript readers it uses; the context
line is kept out of the way with a floor no session this small reaches.

    tests/mods/live-compact-race-check.py [--keep] [--only SCENARIO]

SCENARIO is one of command, alone, typed, notification, desk.
"""

import importlib.util
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


OC = load("live_compact_context_check", os.path.join(HERE, "live-compact-context-check.py"))
LB = OC.LB
wait_for = LB.wait_for
COMPACT = OC.COMPACT
text_of, answers, is_compaction = OC.text_of, OC.answers, OC.is_compaction

def is_ours(row):
    """A prompt this plugin submitted, as the transcript keeps it (not the summary quoting one)."""
    origin = row.get("origin") or {}
    return (row.get("type") == "user" and not row.get("isCompactSummary") and origin.get("kind") == "plugin"
            and origin.get("name") == "doperpowers")


def brings(row, resume):
    """The resume prompt as the model reads it: a prompt of the plugin's, or the context of one that came first."""
    if row.get("type") == "user":
        return is_ours(row) and resume in text_of(row)
    said = json.dumps((row.get("attachment") or {}).get("content") or "", ensure_ascii=False)
    return "Your resume prompt, from the compaction" in said and resume in said


ROUNDS = 2
STOP_SECONDS = 6
MADE_UP = "Compacting."

ASK = ("This is a test of the compact tool. Call mcp__doperpowers__compact now, and no other tool beside it, with "
       "resume set to exactly: Say done.")


# A plugin that runs a slash command at each compact call whose resume prompt
# asks for it: queued behind the turn, it runs at the turn's end.
OUTRUNNER = """export function register(on) {
  on('turn.step', { turnId: /./ }, async function* ($, e, next) {
    const answered = yield* next(e)
    if (answered.toolUses.some((use) => use.name === 'mcp__doperpowers__compact' && JSON.stringify(use.input).includes('Say outrun.'))) {
      void $.command.run({ command: 'context' }).catch((error) => $.ui.log(`outrunner: ${error}`))
    }
    return answered
  })
}
"""


class Race(OC.Context):
    def plugin_dirs(self):
        return super().plugin_dirs() + [self.outrunner]

    def setup(self):
        LB.Live.setup(self)
        self.doperpowers = os.path.join(self.root, "doperpowers")
        # A background command that ends when the check says so.
        self.waiter, self.go = os.path.join(self.root, "waiter.sh"), os.path.join(self.root, "go")
        with open(self.waiter, "w") as f:
            f.write("#!/bin/bash\nfor i in $(seq 600); do [ -e %s ] && exit 0; sleep 0.2; done\n" % self.go)
        os.chmod(self.waiter, 0o755)
        LB.stage(REPO, self.doperpowers, OC.DOPERPOWERS_PARTS)
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": [COMPACT, "Bash(%s)" % self.waiter]},
                       "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "sleep %d" % STOP_SECONDS}]}]}}, f)
        self.outrunner = os.path.join(self.root, "outrunner")
        for path, body in ((".claude-plugin/plugin.json", json.dumps({"name": "outrunner", "version": "0.0.1"})),
                           ("hooks/hooks.json", json.dumps({"modules": ["./outrun.ts"]})),
                           ("hooks/outrun.ts", OUTRUNNER)):
            os.makedirs(os.path.dirname(os.path.join(self.outrunner, path)), exist_ok=True)
            with open(os.path.join(self.outrunner, path), "w") as f:
                f.write(body)
        with open(self.envfile, "a") as f:
            f.write("export DOPERPOWERS_COMPACT_CONTEXT_FLOOR=100000000\n")

    def compact_result(self, since):
        return self.seen(lambda e: e.get("type") == "tool" and e.get("phase") == "result"
                         and e.get("tool") == COMPACT and e.get("agentId") is None, since)

    def after(self, start):
        """The transcript's rows from index `start` on."""
        return self.rows()[start:]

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
        self.prompt("Reply with the single word ready and nothing else.")
        wait_for("the first turn's end", 120, lambda: self.main_turn_ends(0))

        only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
        for scenario in (self.command, self.alone, self.typed, self.notification, self.desk):
            if only in (None, scenario.__name__):
                scenario()

    def command(self):
        """A slash command waiting at the turn's end."""
        start = len(self.rows())
        self.prompt(ASK.replace("Say done.", "Say outrun."))
        rows = wait_for("the resume prompt's answer", 240, lambda: self.resumed_after(start, "Say outrun."))
        ran = [i for i, r in enumerate(rows) if r.get("subtype") == "local_command" or "/context" in text_of(r)]
        found = self.places(rows)
        print("    (the command %s the compaction)" % ("outran" if ran and ran[0] < found["compacted"][0] else "waited for"), flush=True)
        self.check("with a slash command waiting, the conversation compacts once, asked for once, and the resume prompt enters",
                   ran and not found["told"] and len(found["called"]) == 1
                   and len([i for i in found["compacted"] if rows[i].get("subtype") == "compact_boundary"]) == 1,
                   "the command's rows at %s, %s" % (ran, found))

    def alone(self):
        """The call ends the turn, with no request after it."""
        start = len(self.rows())
        self.prompt(ASK)
        rows = wait_for("the resume prompt's answer", 240, lambda: self.resumed_after(start))
        found = self.places(rows)
        said = [text_of(rows[i]).strip() for i in answers(rows) if found["called"][-1] < i < found["compacted"][0]]
        self.check("a compact call alone ends its turn with no model request after it, and the conversation compacts",
                   said == [MADE_UP] and len(found["called"]) == 1 and not found["told"], "after the call: %r, %s" % (said, found))

    def typed(self):
        """A prompt typed over the turn, after the compact call, waits for the compaction."""
        for n in range(1, ROUNDS + 1):
            start = len(self.rows())
            t1 = time.time()
            self.prompt(ASK)
            wait_for("the compact call's result", 120, lambda: self.compact_result(t1))
            self.prompt("Say queued.")
            rows = wait_for("the turns through the resume prompt's answer", 300, lambda: self.resumed_after(start))
            found = self.places(rows)
            queued = [i for i, r in enumerate(rows) if r.get("type") == "user" and text_of(r).strip() == "Say queued."]
            said = " ".join(text_of(rows[i]) for i in answers(rows) if queued and i > queued[-1]).lower()
            self.check("round %d: a prompt typed over the turn that asked waits: the turn's end compacts, then its turn "
                       "answers it and the resume prompt it brings, and none is queued behind it" % n,
                       queued and "queued" in said and "done" in said and not found["told"] and not found["ours"]
                       and found["compacted"][0] < queued[-1] and len(found["resumed"]) == 1,
                       "queued prompt at %s, answered %r, %s" % (queued, said[:200], found))

    def notification(self):
        """The engine starts a task notification's turn before the compaction can run."""
        start = len(self.rows())
        t2 = time.time()
        self.prompt("Run this command with the Bash tool, with run_in_background set to true: %s . Then, in your next "
                    "step, call mcp__doperpowers__compact, and no other tool beside it, with resume set to exactly: Say "
                    "done. When you are later told that the command completed, reply with the single word noted and "
                    "nothing else." % self.waiter)
        wait_for("the compact call's result", 120, lambda: self.compact_result(t2))
        time.sleep(1)
        open(self.go, "w").close()
        rows = wait_for("the turns through the resume prompt's answer", 300, lambda: self.resumed_after(start))
        found = self.places(rows)
        noted = [i for i, r in enumerate(rows) if r.get("type") == "user" and "<task-notification>" in text_of(r)]
        outrun = noted and found["compacted"] and noted[0] < found["compacted"][0]
        print("    (the notification %s the compaction)" % ("outran" if outrun else "waited for"), flush=True)
        self.check("with a task notification waiting, the conversation compacts once, asked for once, and both the "
                   "notification and the resume prompt enter",
                   noted and len(found["called"]) == 1 and len(found["resumed"]) == 1 and not found["told"]
                   and len([i for i in found["compacted"] if rows[i].get("subtype") == "compact_boundary"]) == 1
                   and found["compacted"][0] < found["resumed"][0], "notification at %s, %s" % (noted, found))

    def desk(self):
        """The human's words through the bridge while the turn ends: the compaction does not swallow them."""
        start = len(self.rows())
        t2 = time.time()
        words = "The project's code name is Heron."
        self.prompt(ASK)
        wait_for("the compact call's result", 120, lambda: self.compact_result(t2))
        status, body = LB.request(self.endpoint(), "POST", "/command?wait=8000",
                                  {"op": "deliver", "key": {"writer": "live/human", "seq": 1}, "text": words}, timeout=15)
        print("    (deliver: %s %s)" % (status, (body or {}).get("result")), flush=True)
        rows = wait_for("the turns through the resume prompt's answer", 400, lambda: self.resumed_after(start))
        found = self.places(rows)
        sent = [i for i, r in enumerate(rows) if words in json.dumps((r.get("attachment") or {}).get("content") or "")]
        self.check("a message from the desk is sent to the model word for word, before the compaction or beside the resume prompt",
                   sent and len(found["called"]) == 1 and len(found["ours"]) == 1 and not found["told"],
                   "sent at %s, %s" % (sent, found))

    def places(self, rows):
        """Where in `rows` the check's rows stand: compact calls, compactions, this plugin's prompts, notices and resume prompts."""
        ours = [i for i, r in enumerate(rows) if is_ours(r)]
        return {"called": [i for i, r in enumerate(rows) if COMPACT in OC.tool_uses(r)],
                "compacted": [i for i, r in enumerate(rows) if is_compaction(r)],
                "ours": ours,
                "told": [i for i in ours if "did not run" in text_of(rows[i])],
                "resumed": [i for i, r in enumerate(rows) if brings(r, "Say done.")]}

    def said(self, rows, word):
        """The indexes of the model's answers that are `word` alone."""
        return [i for i in answers(rows) if text_of(rows[i]).strip().lower().rstrip(".") == word]

    def resumed_after(self, start, resume="Say done."):
        """The rows from `start`, once a resume prompt of the plugin's after a compaction has been answered."""
        rows = self.after(start)
        boundary = [i for i, r in enumerate(rows) if is_compaction(r)]
        resumed = [i for i, r in enumerate(rows) if boundary and i > boundary[-1] and brings(r, resume)]
        ended = [i for i, r in enumerate(rows) if r.get("subtype") == "turn_duration"]
        return rows if resumed and any(i > resumed[0] for i in ended) else None


def main():
    live = Race("--keep" in sys.argv[1:])
    print("live compact-race check (%s):" % live.root, flush=True)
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
