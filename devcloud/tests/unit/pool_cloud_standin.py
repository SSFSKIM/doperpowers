"""A cloud's API on localhost for the pool's provider tests: the base of the two stand-ins, and the ways an answer goes missing."""

import http.server
import json
import re
import tempfile
import threading
import time
import unittest
import urllib.parse

import _path  # noqa: F401


class Trouble:
    """What befalls the next `times` requests that match: `before` the cloud has read them, or `after` it has done them."""

    def __init__(self, method, path, how, times=1, **more):
        self.method, self.path, self.how, self.times, self.more = method, path, how, times, more


class Cloud(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.requests, self.troubles, self.lock = [], [], threading.RLock()

    def trouble(self, *args, **kwargs):
        self.troubles.append(Trouble(*args, **kwargs))

    def asked(self, method, path):
        return [r for r in self.requests if r[0] == method and re.search(path, r[1])]

    def answer(self, method, path, query, body, headers):
        raise NotImplementedError       # (status, object or bytes)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *args):
        pass

    def handle_any(self):
        cloud = self.server
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path, _, query = self.path.partition("?")
        query = dict(urllib.parse.parse_qsl(query))
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            body = dict(urllib.parse.parse_qsl(raw.decode()))
        with cloud.lock:
            cloud.requests.append((self.command, path, query, body))
            t = next((t for t in cloud.troubles if t.times and t.method == self.command and re.search(t.path, path)), None)
            if t:
                t.times -= 1
        if t and t.how == "drop-before":
            return self.connection.close()
        if t and t.how == "answer":
            return self.say(t.more["status"], t.more["body"])
        if t and t.how == "slow":
            time.sleep(t.more["seconds"])
        with cloud.lock:
            status, answer = cloud.answer(self.command, path, query, body, self.headers)
        if t and t.how == "drop-after":
            return self.connection.close()
        if t and t.how == "cut":
            data = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data[:len(data) // 2])
            return self.connection.close()
        self.say(status, answer)

    def say(self, status, answer):
        data = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        self.send_response(status)
        if status == 302:
            self.send_header("Location", self.server.url + "/elsewhere")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_DELETE = handle_any


class CloudCase(unittest.TestCase):
    """`self.cloud` serves, and `self.state` is the coordinator's directory."""

    Standin = Cloud

    def setUp(self):
        self.cloud = self.Standin()
        # The accept loop's default poll makes every shutdown take half a second.
        thread = threading.Thread(target=self.cloud.serve_forever, kwargs=dict(poll_interval=0.01), daemon=True)
        thread.start()
        self.addCleanup(self.cloud.server_close)
        self.addCleanup(self.cloud.shutdown)
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = directory.name

    def refuses(self, kind, act, *args, **kwargs):
        from pool.coord.cloud import No
        with self.assertRaises(No) as caught:
            act(*args, **kwargs)
        self.assertEqual(caught.exception.kind, kind, caught.exception)
        return str(caught.exception)

    def unclear(self, act, *args, **kwargs):
        from pool.coord.cloud import NotKnown
        with self.assertRaises(NotKnown) as caught:
            act(*args, **kwargs)
        return str(caught.exception)


LOST = ("drop-before", "drop-after", "cut")
NO_ANSWER = [(503, dict(error=dict(code="unavailable", message="try later"))), (500, b"<html>"), (502, b""), (302, b""),
             (429, dict(error=dict(code="rate_limit_exceeded", message="slowly"))), (200, b"<html>welcome</html>"), (200, b"[]")]
