"""The HTTP edge. A held request sleeps on the store's condition, never in a transaction."""

import http.server
import json
import re
import shutil
import socket
import time
import traceback
import urllib.parse

from .. import wire
from .store import encode, fail


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128

    def __init__(self, address, store):
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)
        self.store = store
        self.next_tick = time.monotonic() + wire.REPORT_S

    def service_actions(self):
        if time.monotonic() >= self.next_tick:
            self.next_tick = time.monotonic() + wire.REPORT_S
            try:
                self.store.tick()
            except Exception:
                traceback.print_exc()


def seconds(value):
    return min(wire.WAIT_S, max(0, float(value)))


def number(value):
    n = int(value)
    if not 0 <= n < 2 ** 63:
        raise ValueError("not a nonnegative integer")
    return n


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 120

    def log_request(self, *args):
        pass  # a runner's regular report and wait are not events

    def do_GET(self):
        try:
            response = self.dispatch()
            if response is None:  # backup streamed directly
                return
            status, payload, headers = response
        except wire.WireError as e:
            status, payload, headers = e.status, e.body, {}
        except (TypeError, KeyError, ValueError, OverflowError, AttributeError) as e:
            status, payload, headers = 400, dict(error=f"Invalid request: {e}.", code="invalid"), {}
        except Exception:
            traceback.print_exc()
            self.close_connection = True
            status, payload, headers = 500, dict(error="Coordinator error.", code="error"), {}
        if isinstance(payload, bytes):
            kind = "application/octet-stream"
        else:
            kind = "application/json"
            payload = encode(payload).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(payload)))
            for key, value in headers.items():
                self.send_header(key, str(value))
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(payload)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    do_POST = do_GET

    def dispatch(self):
        store = self.server.store
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
            self.close_connection = True
            fail(400, "length", "Use one Content-Length.")
        target = urllib.parse.urlsplit(self.path)
        path = target.path
        get = self.command == "GET"
        role = "runner" if path.startswith("/v1/runner/") else "client"
        try:
            size = number(self.headers.get("Content-Length", 0))
        except ValueError:
            self.close_connection = True
            raise
        try:
            if self.headers.get("X-Devcloud-Wire") != str(wire.WIRE):
                fail(400, "version", f"Use wire version {wire.WIRE}.", wire=wire.WIRE)
            auth = self.headers.get("Authorization", "")
            token = auth.removeprefix("Bearer ") if auth.startswith("Bearer ") else ""
            name = store.authenticate(token, role)
        except wire.WireError:
            if size <= 65536:
                self.rfile.read(size)
            else:
                self.close_connection = True
            raise
        data = self.rfile.read(size)
        if len(data) != size:
            self.close_connection = True
            fail(400, "length", "Request body incomplete.")
        query = dict(urllib.parse.parse_qsl(target.query))
        if get:
            if path == "/v1/top":
                return 200, store.top(), {}
            if path == "/v1/backup":
                return self.backup()
            if path == "/v1/machines":
                return 200, store.machines(), {}
            if path == "/v1/jobs":
                limit = number(query["limit"]) if "limit" in query else None
                return 200, store.jobs(query.get("state"), query.get("project"), limit), {}
            if match := re.fullmatch(r"/v1/jobs/([0-9]+)(/log)?", path):
                job = number(match[1])
                return self.log(job, query) if match[2] else (200, store.job(job), {})
        elif path == "/v1/jobs":
            line, _, pack = data.partition(b"\n")
            return 200, store.submit(json.loads(line), pack), {}
        elif path == "/v1/runner/log":
            return 200, store.append(name, number(query["job"]), number(query["attempt"]), number(query["at"]), data, token), {}
        else:
            body = json.loads(data or b"{}")
            if path == "/v1/runner/report":
                return 200, store.report(name, body, token), {}
            if path == "/v1/runner/wait":
                return self.wait(name, body, token)
            if path == "/v1/runner/source":
                return 200, store.source(name, body["project"], body["commit"], body["have"], token), {}
            if match := re.fullmatch(r"/v1/jobs/([0-9]+)/(cancel|ticket)", path):
                job = number(match[1])
                if match[2] == "cancel":
                    return 200, store.cancel(job), {}
                ticket = store.ticket(job, body["path"])
                return (200, ticket, {}) if ticket else (202, {"code": "keeping"}, {})
            if match := re.fullmatch(r"/v1/machines(?:/([^/]+))?", path):
                return 200, store.machine(body, match[1]), {}
            if path == "/v1/backup":
                return 200, store.copy_is_safe(body["copy"]) or {}, {}
            if path == "/v1/projects":
                return 200, store.project(body), {}
            if path == "/v1/first":
                return 200, store.first(body), {}
        fail(404, "not-known", "No such request.")

    def backup(self):
        try:
            with self.server.store.backup_file() as (path, copy), path.open("rb") as source:
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(path.stat().st_size))
                self.send_header("X-Copy", copy)
                self.end_headers()
                shutil.copyfileobj(source, self.wfile)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def wait(self, name, body, token):
        store = self.server.store
        deadline = time.monotonic() + seconds(body.get("wait", wire.WAIT_S))
        with store.changed:
            while True:
                answer = store.wait(name, body["incarnation"], token)
                left = deadline - time.monotonic()
                if answer["n"] != body["seen"] or left <= 0:
                    return 200, answer, {}
                store.changed.wait(left)

    def log(self, job, query):
        store = self.server.store
        start = number(query.get("from", 0))
        deadline = time.monotonic() + seconds(query.get("wait", 0))
        previous = None
        with store.changed:
            while True:
                view, data = store.log(job, start)
                state = view["state"]
                news = state, view["reason"], view["machine"]
                left = deadline - time.monotonic()
                if (left <= 0 or data or state in wire.FINAL or state != query.get("state")
                        or previous and previous != news):
                    break
                previous = news
                store.changed.wait(left)
        headers = {"X-Next": start + len(data), "X-State": state}
        if view["reason"]:
            headers["X-Reason"] = encode(view["reason"])
        if view["machine"]:
            headers["X-Machine"] = view["machine"]
        if state in wire.FINAL:
            headers["X-End"] = encode(view["end"])
        return 200, data, headers
