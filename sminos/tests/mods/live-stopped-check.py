#!/usr/bin/env python3
"""MessageAgent in a session its person stopped, live (hooks/mods/stopped.tsx).

What only a running engine shows: after an Esc it refuses a plugin's messages inside the session until the person's
input starts a turn, so what they write into a running turn lifts nothing. A session starts two subagents and is
stopped with Esc; one ends (the helper), the other runs on (the speaker). Then, in turn:
- a peer's message starts a turn and the person has written nothing: MessageAgent to the helper, from the main
  conversation and from the speaker, and from the speaker to the main conversation, is refused, saying to wait, and so
  is the main conversation's own SendMessage to the helper;
- the person types while that turn runs: the main conversation is told to use its own SendMessage, finds it through
  ToolSearch, and wakes the helper with it; the speaker's message to the main conversation arrives through the inbox;
  its message to the helper is handed to the main conversation, which wakes the helper with it;
- a second Esc: refused again;
- the person's words sent into a running turn with the send-now key: the engine takes MessageAgent again;
- a third Esc, for the last case;
- the person types at the idle prompt: the engine takes MessageAgent again.

The model is scripted_model.py's, so nothing is spent and no key is needed. Isolation is live-bridge-check.py's, the
peer live-peer-check.py's, whose class this extends.

    sminos/tests/mods/live-stopped-check.py [--keep]
"""
import glob
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import scripted_model as SM  # noqa: E402

_spec = importlib.util.spec_from_file_location("live_peer_check", os.path.join(HERE, "live-peer-check.py"))
PC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PC)
LB = PC.LB
wait_for = LB.wait_for
WAIT = "has not written since"
OWN = "Your own SendMessage is not refused"


class Model(SM.ScriptedModel):
    """A script's "$<description>" is the id of the subagent so described."""
    ids = staticmethod(lambda: {})

    def reply(self, body):
        block, stop = super().reply(body)
        if block["type"] == "tool_use":
            text = json.dumps(block["input"])
            for name, agent in self.ids().items():
                text = text.replace("$" + name, agent)
            block["input"] = json.loads(text)
        return block, stop


class Stopped(PC.Peer):
    def setup(self):
        self.gates = os.path.join(self.root, "gates")
        os.makedirs(self.gates)

        def gate(name):
            return {"name": "Bash", "input": {"command": "while [ ! -e %s/%s ]; do sleep 0.2; done" % (self.gates, name),
                                              "timeout": 300000}}

        def agent(description, script):
            return {"name": "Agent", "input": {"description": description, "subagent_type": "general-purpose",
                                               "run_in_background": True, "prompt": "go\nRUN-" + script}}

        def tell(to, text):
            return {"name": "MessageAgent", "input": {"to": to, "message": text}}

        own = [{"name": "ToolSearch", "input": {"query": "select:SendMessage"}}]
        send = lambda text: {"name": "SendMessage", "input": {"to": "$helper", "summary": "Go on with it", "message": text}}
        self.model = Model({
            "start": [agent("helper", "help"), agent("speaker", "speak"), gate("never")],
            "help": [gate("help")],
            "speak": [gate("s1"), tell("$helper", "word APPLE"), tell("main", "word BERRY"),
                      gate("s2"), tell("main", "word CEDAR"),
                      gate("s3"), tell("$helper", "word DELTA\nRUN-pass"),
                      gate("s4"), tell("main", "word ELDER"),
                      gate("s5"), tell("$helper", "word FENNEL"), tell("main", "word GRAPE")],
            "peer": [gate("m1"), tell("$helper", "word HAZEL")] + own + [send("word JUNIPER"), gate("m2"), tell("$helper", "word IRIS"),
                                                                         send("word IRIS")],
            "pass": own + [send("word DELTA")],
            "again": [gate("never")],
            "now": [gate("n1"), tell("$helper", "word LEMON")],
            "third": [gate("never")]})
        self.model.ids = self.ids
        os.environ.update(self.model.env)
        for k in LB.GATEWAY_KEYS:
            os.environ.setdefault(k, "claude-haiku-4-5" if k.endswith("_MODEL") else "0")
        super().setup()
        with open(self.envfile, "a") as f:
            f.write("export ENABLE_TOOL_SEARCH=true\n")     # off by default behind another base URL
        with open(os.path.join(self.cfg, "settings.json"), "w") as f:
            json.dump({"permissions": {"allow": ["Bash", "Agent", "MessageAgent", "SendMessage"]}}, f)

    def cleanup(self):
        super().cleanup()
        self.model.close()

    def open_gate(self, name):
        open(os.path.join(self.gates, name), "w").close()

    def ids(self):
        out = {}
        for p in glob.glob(os.path.join(self.cfg, "projects", "*", "*", "subagents", "agent-*.meta.json")):
            try:
                with open(p) as f:
                    out[json.load(f).get("description")] = os.path.basename(p)[len("agent-"):-len(".meta.json")]
            except (OSError, ValueError):
                pass
        return out

    def agent_rows(self, name):
        out = []
        for p in glob.glob(os.path.join(self.cfg, "projects", "*", "*", "subagents", "agent-%s.jsonl" % self.ids().get(name))):
            with open(p) as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    def answer(self, rows, tool, word):
        """What the loop read of its call of the tool whose message carries the word, or None."""
        calls = set()
        for r in rows:
            content = (r.get("message") or {}).get("content")
            for b in content if isinstance(content, list) else []:
                if b.get("type") == "tool_use" and b.get("name") == tool and "word " + word in str(b["input"].get("message")):
                    calls.add(b["id"])
                if b.get("type") == "tool_result" and b.get("tool_use_id") in calls:
                    return b["content"] if isinstance(b.get("content"), str) else json.dumps(b.get("content"))
        return None

    def answered(self, name, tool, word):
        rows = self.rows if name == "main" else lambda: self.agent_rows(name)
        try:
            return wait_for("%s's %s of %s" % (name, tool, word), 60, lambda: self.answer(rows(), tool, word))
        except TimeoutError as e:
            return str(e)

    def got(self, name, word):
        """Whether the loop's transcript holds the word as something it was sent."""
        rows = self.rows if name == "main" else lambda: self.agent_rows(name)
        sent = lambda: [r for r in rows() if r.get("type") in ("user", "attachment") and "tool_result" not in json.dumps(r.get("message"))
                        and "word " + word in json.dumps([r.get("message"), r.get("attachment")])]
        try:
            return bool(wait_for(word, 40, sent))
        except TimeoutError:
            return False

    def type(self, text):
        self.keys("-l", text)
        time.sleep(0.4)
        self.keys("Enter")

    def run(self):
        self.setup()
        self.start_session()
        folder = os.path.join(self.smh, "bridge")
        self.session = wait_for("the bridge's socket", 90, lambda: [n for n in os.listdir(folder) if re.fullmatch(
            r"[0-9a-f-]{36}\.sock", n)] if os.path.isdir(folder) else None)[0][:-len(".sock")]
        wait_for("the endpoint to answer", 20, self.status)
        time.sleep(2)

        self.type("RUN-start")
        wait_for("both subagents", 60, lambda: {"helper", "speaker"} <= set(self.ids()))
        wait_for("the main turn's own command", 60, lambda: "gates/never" in json.dumps(self.rows()))
        time.sleep(3)
        self.keys("Escape")
        wait_for("the Esc's marker", 30, lambda: "interrupted by user" in json.dumps(self.rows()))
        self.open_gate("help")
        wait_for("the helper's end", 60, lambda: "done help" in json.dumps(self.agent_rows("helper")))
        self.idle()

        r = self.cli("say", "--to", "@" + LB.NAME, "go on\nRUN-peer", peer=True)
        self.check("a peer's message starts a turn after the Esc", r.returncode == 0, (r.stdout + r.stderr).strip()[-120:])
        self.open_gate("m1")
        said = self.answered("main", "MessageAgent", "HAZEL")
        self.check("not written: the main conversation's message to the ended subagent is refused, saying to wait",
                   WAIT in said, said)
        said = self.answered("main", "SendMessage", "JUNIPER")
        self.check("not written: nor does the main conversation's own SendMessage wake it", WAIT in said, said)
        self.open_gate("s1")
        for word, to in (("APPLE", "the ended subagent"), ("BERRY", "the main conversation")):
            said = self.answered("speaker", "MessageAgent", word)
            self.check("not written: a subagent's message to %s is refused, saying to wait" % to, WAIT in said, said)

        self.type("please go on")
        time.sleep(3)
        self.open_gate("m2")
        said = self.answered("main", "MessageAgent", "IRIS")
        self.check("written into the running turn: the main conversation is told to use its own SendMessage", OWN in said, said)
        said = self.answered("main", "SendMessage", "IRIS")
        self.check("which it finds through ToolSearch, and which wakes the subagent",
                   "Resuming agent" in said and self.got("helper", "IRIS"), said)
        self.open_gate("s2")
        said = self.answered("speaker", "MessageAgent", "CEDAR")
        self.check("a subagent's message to the main conversation arrives through the inbox",
                   "in the main conversation's inbox" in said and self.got("main", "CEDAR"), said)
        self.idle()
        self.open_gate("s3")
        said = self.answered("speaker", "MessageAgent", "DELTA")
        self.check("its message to the ended subagent is handed to the main conversation", "inbox to be sent on" in said, said)
        said = self.answered("main", "SendMessage", "DELTA")
        self.check("which wakes that subagent with it", "Resuming agent" in said and self.got("helper", "DELTA"), said)
        self.idle()

        self.type("RUN-again")
        time.sleep(5)
        self.keys("Escape")
        time.sleep(3)
        self.open_gate("s4")
        said = self.answered("speaker", "MessageAgent", "ELDER")
        self.check("a second Esc: refused again", WAIT in said, said)

        # The first message after an Esc is read beside the cut call's result, where the scripted model finds no script.
        self.cli("say", "--to", "@" + LB.NAME, "a word first", peer=True)
        wait_for("the first message's turn", 40, lambda: "done again" in json.dumps(self.rows()))
        self.idle()
        self.cli("say", "--to", "@" + LB.NAME, "go on\nRUN-now", peer=True)
        wait_for("the peer's turn", 40, lambda: "gates/n1" in json.dumps(self.rows()))
        self.keys("-l", "please go on")
        time.sleep(0.4)
        self.keys("C-x")
        self.keys("C-s")
        time.sleep(3)
        self.open_gate("n1")
        said = self.answered("main", "MessageAgent", "LEMON")
        self.check("sent now into the running turn: the engine takes a message to the ended subagent again",
                   "Resuming agent" in said and self.got("helper", "LEMON"), said)
        self.idle()

        self.type("RUN-third")
        time.sleep(5)
        self.keys("Escape")
        time.sleep(3)
        self.type("hello")
        self.idle()
        self.open_gate("s5")
        for word, name in (("FENNEL", "helper"), ("GRAPE", "main")):
            said = self.answered("speaker", "MessageAgent", word)
            self.check("typed at the idle prompt: the engine takes a message to the %s again" % name,
                       '"success":true' in said and self.got(name, word), said)


def main():
    live = Stopped("--keep" in sys.argv[1:])
    print("live stopped check (%s):" % live.root, flush=True)
    try:
        live.run()
    except Exception as e:  # noqa: BLE001 — a check that cannot go on is a failed check
        live.check("the check ran to its end", False, "%s: %s" % (type(e).__name__, e))
        print("  pane at the failure:\n" + "\n".join("    " + l for l in live.pane().rstrip().splitlines()[-25:]))
    finally:
        live.cleanup()
    failed = [r for r in live.results if not r[1]]
    print("%s: %d of %d checks passed" % ("FAILED" if failed else "passed", len(live.results) - len(failed), len(live.results)))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
