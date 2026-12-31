#!/usr/bin/env python3
"""Close an unfolded run while its turn still works, in a real fullscreen session.

The engine's pill (`ctrl+b to run in background`) takes the run's fold button
while its call runs, and goes without a word to the plugin; only a real turn
shows when. Reuses live-reload-check's isolated tmux server and home. A stub
of the model API on this machine scripts the turn, so nothing reaches a model:
one call outlasts the pill's delay, two follow it, and the last reply is held
back, which leaves the turn working. About 20 s.
"""
import argparse
import json
import runpy
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RELOAD = runpy.run_path(str(Path(__file__).with_name("live-reload-check.py")))
REPO = Path(RELOAD["REPO"])
wait_for = RELOAD["wait_for"]


class Script:
    """What the stub answers: `replies` lists of Bash commands, one list a request, then a reply held until `release`."""

    def __init__(self, replies):
        self.replies, self.asked, self.release = replies, 0, threading.Event()
        self.lock = threading.Lock()

    def blocks(self, body):
        if not any(t.get("name") == "Bash" for t in body.get("tools") or []):
            return [dict(type="text", text="ok")]
        with self.lock:
            at, self.asked = self.asked, self.asked + 1
        if at < len(self.replies):
            return [dict(type="tool_use", id=f"toolu_{at}_{i}", name="Bash", input=dict(command=c, description=d))
                    for i, (c, d) in enumerate(self.replies[at])]
        self.release.wait(120)
        return [dict(type="text", text="All done.")]


def serve(script):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            if "count_tokens" in self.path:
                return self.reply("application/json", json.dumps(dict(input_tokens=10)).encode())
            blocks = script.blocks(body)
            stop = "tool_use" if blocks[-1]["type"] == "tool_use" else "end_turn"
            usage = dict(input_tokens=10, output_tokens=5)
            message = dict(id=f"msg_{time.time_ns()}", type="message", role="assistant", model=body.get("model"),
                           content=[], stop_reason=None, stop_sequence=None, usage=usage)
            if not body.get("stream"):
                message.update(content=blocks, stop_reason=stop)
                return self.reply("application/json", json.dumps(message).encode())
            events = [dict(type="message_start", message=message)]
            for i, b in enumerate(blocks):
                if b["type"] == "tool_use":
                    start, delta = dict(b, input={}), dict(type="input_json_delta", partial_json=json.dumps(b["input"]))
                else:
                    start, delta = dict(b, text=""), dict(type="text_delta", text=b["text"])
                events += [dict(type="content_block_start", index=i, content_block=start),
                           dict(type="content_block_delta", index=i, delta=delta), dict(type="content_block_stop", index=i)]
            events += [dict(type="message_delta", delta=dict(stop_reason=stop, stop_sequence=None), usage=usage),
                       dict(type="message_stop")]
            self.reply("text/event-stream", b"".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events))

        def reply(self, kind, data):
            self.send_response(200)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def row(live, label, last=False):
    found = [(y, line) for y, line in enumerate(live.pane().splitlines(), 1) if label in line]
    return found[-1 if last else 0] if found else None


def click(live, label, last=False):
    y, line = row(live, label, last)
    x = line.index(label) + 4
    live.keys("-H", *(f"{b:02x}" for b in f"\033[<0;{x};{y}M\033[<0;{x};{y}m".encode()))


def start(live, script):
    """A new session under the style, its first prompt sent."""
    empty = Path(live.root, "empty.jsonl")
    prompt = dict(parentUuid=None, isSidechain=False, cwd=live.work, sessionId=live.session, userType="external",
                  version="2.1.353", type="user", message=dict(role="user", content="Earlier prompt"),
                  uuid="00000000-0000-4000-8000-000000000001", timestamp="2026-12-20T10:00:00.000Z")
    empty.write_text(json.dumps(prompt) + "\n")
    live.args.transcript = empty
    live.setup()
    style = Path(live.root, "doperpowers")
    (style / ".claude-plugin").mkdir(parents=True)
    (style / ".claude-plugin/plugin.json").write_text(json.dumps(dict(name="doperpowers", version="1.0.0", description="style")))
    shutil.copytree(REPO / "output-styles", style / "output-styles")
    live.dirs.append(str(style))
    server = serve(script)
    Path(live.cfg, "settings.json").write_text(json.dumps(dict(
        outputStyle="doperpowers:to-human", tui="fullscreen", permissions=dict(allow=["Bash"]),
        env=dict(TO_HUMAN_FOLD_SUMMARIES="off", ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_port}"),
        prependPlugins=["to-human", "sminos"])))
    live.start()
    wait_for("the session", 90, lambda: "Earlier prompt" in live.pane())
    time.sleep(3)
    live.keys("-l", "Do the work")
    time.sleep(0.5)
    live.keys("Enter")
    return server


def check(live):
    script = Script([[("echo one", "First step")], [("sleep 6; echo two", "Second step")],
                     [("echo three", "Third step")], [("sleep 1; echo four", "Fourth step")]])
    server = start(live, script)
    try:
        wait_for("the slow call", 30, lambda: row(live, "› Second step"), every=0.1)
        click(live, "Second step")
        wait_for("the pill", 10, lambda: row(live, "to run in background"), every=0.05)
        wait_for("the button under the pill", 5, lambda: row(live, "fold to report"), every=0.05)
        wait_for("the held reply", 30, lambda: script.asked > len(script.replies), every=0.1)
        wait_for("the button after the pill", 5, lambda: row(live, "fold to report"), every=0.1)
        click(live, "fold to report", last=True)
        wait_for("the closed run", 5, lambda: row(live, "› Fourth step") and not row(live, "fold to report"), every=0.1)
    except TimeoutError:
        print(live.pane())
        raise
    finally:
        script.release.set()
        server.shutdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--to-human", default=str(REPO / "to-human"), help="the to-human folder to load")
    parser.add_argument("--keep", action="store_true")
    session = RELOAD["Live"](parser.parse_args())
    try:
        check(session)
        print("PASS")
    finally:
        session.cleanup()
