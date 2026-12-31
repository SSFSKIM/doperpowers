"""A scripted model for the live checks: an HTTP server on loopback that answers the engine's /v1/messages with fixed
replies, so a real engine makes and answers tool calls with no model and nothing spent, and keeps each request, which
is what the engine offers the model: its tools, their schemas, the conversation.

A prompt that holds `RUN-<name>`, alone on a line, is answered with `scripts[<name>]`'s calls, one a request, then the text `done <name>`;
any other with `ok`. A call is {"name": <tool>, "input": {...}}.
"""
import http.server
import json
import re
import socketserver
import threading
import time


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text")


def stream(mid, model, block, stop):
    """The reply's one block as the API's server-sent events."""
    usage = {"input_tokens": 1, "output_tokens": 1, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    if block["type"] == "text":
        begin, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": block["text"]}
    else:
        begin = {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}
        delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
    events = [
        {"type": "message_start", "message": {"id": mid, "type": "message", "role": "assistant", "model": model,
                                              "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}},
        {"type": "content_block_start", "index": 0, "content_block": begin},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 1}},
        {"type": "message_stop"}]
    return "".join("event: %s\ndata: %s\n\n" % (e["type"], json.dumps(e)) for e in events).encode()


class ScriptedModel:
    def __init__(self, scripts=None):
        self.scripts = dict(scripts or {})
        self.requests = []          # (time, body) of each request of a main loop (one offered Bash or Read)
        self.lock = threading.Lock()
        model = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def answer(self, status, kind, data):
                self.send_response(status)
                self.send_header("content-type", kind)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    self.close_connection = True

            def do_GET(self):
                self.answer(200, "application/json", b"{}")

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("content-length", "0")))
                path = self.path.split("?")[0]
                if path.endswith("/count_tokens"):
                    return self.answer(200, "application/json", b'{"input_tokens": 1}')
                if not path.endswith("/v1/messages"):
                    return self.answer(404, "application/json", json.dumps(
                        {"type": "error", "error": {"type": "not_found_error", "message": "scripted"}}).encode())
                body = json.loads(raw)
                block, stop = model.reply(body)
                mid = "msg_scripted_%d" % time.time_ns()
                if body.get("stream"):
                    return self.answer(200, "text/event-stream", stream(mid, body.get("model"), block, stop))
                return self.answer(200, "application/json", json.dumps(
                    {"id": mid, "type": "message", "role": "assistant", "model": body.get("model"), "content": [block],
                     "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}).encode())

        class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self.server = Server(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    @property
    def env(self):
        """The environment that points a session at it."""
        return {"ANTHROPIC_BASE_URL": "http://127.0.0.1:%d" % self.server.server_address[1], "ANTHROPIC_AUTH_TOKEN": "scripted"}

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def reply(self, body):
        messages = body.get("messages") or []
        if not {"Bash", "Read"} & {t.get("name") for t in body.get("tools") or []}:
            return {"type": "text", "text": "ok"}, "end_turn"     # a title, a summary: no conversation's request
        with self.lock:
            self.requests.append((time.time(), body))
        # The latest prompt that names a script, unless a prompt without one came after it; its calls made so far are
        # those whose ids carry its place in the conversation.
        for i in range(len(messages) - 1, -1, -1):
            m = messages[i]
            content = m.get("content")
            is_result = isinstance(content, list) and any(b.get("type") == "tool_result" for b in content if isinstance(b, dict))
            if m.get("role") != "user" or is_result:
                continue
            named = re.search(r"^RUN-([a-z0-9-]+)$", text_of(content), re.M)
            if named is None or named.group(1) not in self.scripts:
                break
            steps, prefix = self.scripts[named.group(1)], "toolu_%s_%d_" % (named.group(1).replace("-", "_"), i)
            done = len(set(re.findall(re.escape(prefix) + r"\d+", json.dumps(messages))))
            if done < len(steps):
                return dict(steps[done], type="tool_use", id=prefix + str(done)), "tool_use"
            return {"type": "text", "text": "done " + named.group(1)}, "end_turn"
        return {"type": "text", "text": "ok"}, "end_turn"

    def since(self, t):
        """The conversations' requests since `t`, oldest first."""
        with self.lock:
            return [body for at, body in self.requests if at >= t]


def offered(body, name):
    """A tool as a request offers it to the model, or None."""
    return next((t for t in body.get("tools") or [] if t.get("name") == name), None)
