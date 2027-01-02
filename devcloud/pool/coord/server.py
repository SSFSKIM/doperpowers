"""The HTTP edge. A held request sleeps on the store's condition, never in a transaction."""

import contextlib
import functools
import http.server
import io
import hashlib
import json
import os
import pathlib
import re
import secrets
import select
import shutil
import socket
import subprocess
import tarfile
import tempfile
import threading
import time
import traceback
import urllib.parse
import zlib

from .. import wire
from . import hosts
from .login import Logins
from .report import report
from .fleet import ZIPPED
from .source import no_room
from .store import encode, fail

ROOM_GB = 5     # stays free on the coordinator's disk, whatever outputs it is given
SOURCE_ROOM_GB = 2      # and whatever source, but for the small ones


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128

    def __init__(self, address, store, clouds=None):
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)
        self.store, self.clouds, self.logins = store, clouds, Logins(store)
        self.next_tick = time.monotonic() + wire.REPORT_S
        self.room, self.promised, self.coming = threading.Lock(), 0, 0        # for outputs and sources on their way here

    def service_actions(self):
        if time.monotonic() >= self.next_tick:
            self.next_tick = time.monotonic() + wire.REPORT_S
            try:
                self.store.tick()
            except Exception:
                traceback.print_exc()


@contextlib.contextmanager
def zstd(level, out, really=True):
    """A file to write to, whose content comes to `out` compressed."""
    if not really:
        yield out
        return
    with subprocess.Popen(["zstd", "-q", level, "-T1", "-c"], stdin=subprocess.PIPE, stdout=out) as p:
        try:
            yield p.stdin
        except BaseException:
            p.kill()
            raise
    if p.returncode:
        raise OSError(f"zstd ended with {p.returncode}")


@functools.cache
def runner_app():
    """The runner's package, as a new machine fetches it."""
    out, home = io.BytesIO(), pathlib.Path(__file__).resolve().parents[1]
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for path in [home / "__init__.py", home / "wire.py", *sorted((home / "runner").rglob("*.py"))]:
            tar.add(path, f"pool/{path.relative_to(home)}")
    return out.getvalue()


def seconds(value):
    return min(wire.WAIT_S, max(0, float(value)))


def number(value):
    n = int(value)
    if not 0 <= n < 2 ** 63:
        raise ValueError("not a nonnegative integer")
    return n


def _changes(path, had):
    """(a file with the blocks of `path` that `had`, the digests of an older copy, lacks; what puts the copy together from them)."""
    out, press, whole = path.with_name("changes"), zlib.compressobj(3), hashlib.blake2b()
    with path.open("rb") as source, out.open("wb") as f:
        for i, block in enumerate(iter(lambda: source.read(wire.BLOCK), b"")):
            whole.update(block)
            if hashlib.blake2b(block, digest_size=16).digest() != had[16 * i:16 * i + 16]:
                f.write(press.compress(i.to_bytes(4, "big") + len(block).to_bytes(4, "big") + block))
        f.write(press.flush())
    return out, {"X-Size": path.stat().st_size, "X-Whole": whole.hexdigest()}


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
        except ConnectionError:         # whoever asked is gone
            self.close_connection = True
            return
        except (TypeError, KeyError, ValueError, OverflowError, AttributeError) as e:
            status, payload, headers = 400, dict(error=f"Invalid request: {e}.", code="invalid"), {}
        except Exception:
            traceback.print_exc()
            self.close_connection = True
            status, payload, headers = 500, dict(error="Coordinator error.", code="error"), {}
        kind = "application/octet-stream"
        if isinstance(payload, bytes):
            payload = io.BytesIO(payload)
        elif not hasattr(payload, "read"):
            kind = "application/json"
            payload = io.BytesIO(encode(payload).encode())
        try:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(payload.seek(0, 2)))
            payload.seek(0)
            for key, value in headers.items():
                self.send_header(key, str(value))
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            shutil.copyfileobj(payload, self.wfile)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        finally:
            payload.close()

    do_POST = do_GET

    def dispatch(self):
        store = self.server.store
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) > 1:
            self.close_connection = True
            fail(400, "length", "Use one Content-Length.")
        target = urllib.parse.urlsplit(self.path)
        path = target.path
        get = self.command == "GET"
        if get and path.startswith("/out/"):
            return self.kept(urllib.parse.unquote(path.removeprefix("/out/")))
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
        query = dict(urllib.parse.parse_qsl(target.query))
        if path == "/v1/runner/output" and not get:
            return self.keep(name, query, size, token)
        if path == "/v1/jobs" and not get:
            return self.submitted(size)
        data = self.rfile.read(size)
        if len(data) != size:
            self.close_connection = True
            fail(400, "length", "Request body incomplete.")
        if path == "/v1/backup/changes" and not get:
            return self.backup(data)
        if get:
            if path == "/v1/top":
                return 200, store.top(), {}
            if path == "/v1/backup":
                return self.backup()
            if path == "/v1/runner/app":
                return 200, runner_app(), {}
            if path == "/v1/report":
                return 200, report(store, float(query["from"]), float(query["to"])), {}
            if path == "/v1/machines":
                return 200, store.machines(), {}
            if path == "/v1/hosts":
                return 200, hosts.listed(store), {}
            if path == "/v1/jobs":
                limit = number(query["limit"]) if "limit" in query else None
                return 200, store.jobs(query.get("state"), query.get("project"), limit), {}
            if match := re.fullmatch(r"/v1/jobs/([0-9]+)(/log)?", path):
                job = number(match[1])
                return self.log(job, query) if match[2] else (200, store.job(job), {})
        elif path == "/v1/runner/log":
            return 200, store.append(name, number(query["job"]), number(query["attempt"]), number(query["at"]), data, token), {}
        else:
            body = json.loads(data or b"{}")
            if path == "/v1/runner/report":
                return 200, store.report(name, body, token), {}
            if path == "/v1/runner/wait":
                return self.wait(name, body, token)
            if path == "/v1/runner/source":
                return 200, store.source(name, body["project"], body["commit"], body["have"], token, self.gone), {}
            if path == "/v1/runner/trouble":
                return 200, store.trouble(name, body["text"], token) or {}, {}
            if path == "/v1/profile":
                return 200, self.server.clouds.set(body), {}
            if match := re.fullmatch(r"/v1/kinds/([^/]+)/up", path):
                return 200, store.by_hand("kind", match[1], body), {}
            if match := re.fullmatch(r"/v1/machines/([^/]+)/(up|down)", path):
                return 200, store.by_hand(match[2], match[1], body), {}
            if match := re.fullmatch(r"/v1/machines/([^/]+)/login", path):
                return 200, self.server.logins.sign(match[1], name, body["key"]), {}
            if match := re.fullmatch(r"/v1/jobs/([0-9]+)/(cancel|ticket)", path):
                job = number(match[1])
                if match[2] == "cancel":
                    return 200, store.cancel(job), {}
                ticket = store.ticket(job, body["path"])
                if isinstance(ticket, dict):
                    return 200, ticket, {}
                return 202, {"code": "keeping" if not ticket else "starting", "why": ticket}, {}
            if match := re.fullmatch(r"/v1/machines(?:/([^/]+))?", path):
                return 200, store.machine(body, match[1]), {}
            if path == "/v1/backup":
                return 200, store.copy_is_safe(body["copy"]) or {}, {}
            if path == "/v1/projects":
                return 200, store.project(body), {}
            if path == "/v1/first":
                return 200, store.first(body), {}
        fail(404, "not-known", "No such request.")

    def gone(self):
        """Whether whoever asked has closed the connection."""
        try:
            now = select.poll()         # select() knows no descriptor above 1023
            now.register(self.connection, select.POLLIN)
            return bool(now.poll(0)) and not self.connection.recv(1, socket.MSG_PEEK)
        except OSError:
            return True

    def submitted(self, size):
        """A line about the job, and its source, which goes by way of the disk: it can be larger than this machine's memory."""
        server, store = self.server, self.server.store
        with server.room:
            free = shutil.disk_usage(store.sources.root).free - server.coming - 2 * size        # here, and in the pack it becomes
            room = size < 10e6 or free > SOURCE_ROOM_GB * 1e9
            taken = 2 * size * room
            server.coming += taken          # counted twice while its bytes arrive, which errs on the safe side
        try:
            line = self.rfile.readline(size)
            with tempfile.TemporaryFile(dir=store.sources.root) as pack:
                left = there = size - len(line)
                while left and (piece := self.rfile.read(min(left, 1 << 20))):
                    left -= len(piece)
                    if room:        # read either way: who is still sending would not see the answer
                        pack.write(piece)
                if left:
                    self.close_connection = True
                    fail(400, "length", "Request body incomplete.")
                pack.seek(0)
                try:
                    return 200, store.submit(json.loads(line), pack if there and room else b""), {}
                except wire.WireError as e:
                    if room or e.body.get("code") != "need-source":     # the job may be here already, or its source
                        raise
                    raise no_room(413) from None
        finally:
            with server.room:
                server.coming -= taken

    def keep(self, machine, query, size, token):
        """An output of a machine that is about to go, onto this disk."""
        store = self.server.store
        zipped = bool(shutil.which("zstd"))
        target = store.kept_path(number(query["job"]), number(query["attempt"]), query["path"], zipped)
        aside = target.with_name(f"{target.name}.{secrets.token_hex(4)}.part")      # another request may bring the same
        until, tar, mode = float(query["until"]), int(query["tar"]), int(query["mode"], 8)
        server = self.server
        with server.room:
            if shutil.disk_usage(store.kept).free - server.promised - size < ROOM_GB * 1e9:
                self.close_connection = True
                fail(507, "no-room", "The coordinator has no room for it.")
            server.promised += size         # counted twice while its bytes arrive, which errs on the safe side
        try:
            target.parent.mkdir(exist_ok=True)
            with aside.open("wb") as f, zstd("-1", f, zipped) as sink:       # builds take half the room so
                left = size
                while left and (piece := self.rfile.read(min(left, 1 << 20))):
                    sink.write(piece)
                    left -= len(piece)
                if left:
                    self.close_connection = True
                    fail(400, "length", "Request body incomplete.")
            with aside.open("rb") as f:
                os.fsync(f.fileno())
            wire.sync_dir(target.parent)
            store.keep(machine, number(query["job"]), number(query["attempt"]), query["path"], until, size, f"{mode:o}", tar | ZIPPED * zipped, token,
                       lambda: (os.replace(aside, target), wire.sync_dir(target.parent)))
        except OSError:
            self.close_connection = True
            raise
        finally:
            aside.unlink(missing_ok=True)
            with server.room:
                server.promised -= size
        return 200, {}, {}

    def kept(self, output):
        row, path = self.server.store.kept_output(output, self.headers.get("X-Ticket", ""))
        tar, zipped = row["tar"] & 1, row["tar"] & ZIPPED
        as_it_is = not zipped or "zstd" in self.headers.get("Accept-Encoding", "")
        try:
            with open(path, "rb") as source, contextlib.nullcontext(source) if as_it_is else subprocess.Popen(
                    ["zstd", "-dqc"], stdin=source, stdout=subprocess.PIPE) as p:
                self.send_response(200)
                self.send_header("Content-Type", "application/x-tar" if tar else "application/octet-stream")
                self.send_header("Content-Length", str(os.fstat(source.fileno()).st_size if as_it_is else row["bytes"]))
                if zipped and as_it_is:
                    self.send_header("Content-Encoding", "zstd")
                if not tar:
                    self.send_header("X-Mode", row["mode"])
                self.end_headers()
                shutil.copyfileobj(source if as_it_is else p.stdout, self.wfile)
                if not as_it_is and p.wait():
                    self.close_connection = True        # fewer bytes came than were promised
        except FileNotFoundError:
            fail(410, "gone", "It is not kept any more.")
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def backup(self, had=None):
        """The record; or, to one who tells the digests of the copy it has, the blocks that are others now: (number, bytes) each, compressed."""
        try:
            with self.server.store.backup_file() as (path, copy):
                extra = {}
                if had is not None:
                    path, extra = _changes(path, had)
                self._send_copy(path, copy, extra)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def _send_copy(self, path, copy, extra):
        with path.open("rb") as source:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("X-Copy", copy)
            for name, value in extra.items():
                self.send_header(name, str(value))
            self.end_headers()
            shutil.copyfileobj(source, self.wfile)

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
                view, data, after, total = store.log(job, start)
                state = view["state"]
                news = state, view["reason"], view["machine"], view["doing"]
                left = deadline - time.monotonic()
                if (left <= 0 or data or state in wire.FINAL or state != query.get("state")
                        or previous and previous != news):
                    break
                previous = news
                store.logged.wait(left)
        headers = {"X-Next": after, "X-State": state}
        if view["reason"]:
            headers["X-Reason"] = encode(view["reason"])
        if view["machine"]:
            headers["X-Machine"] = view["machine"]
        if view["doing"]:
            headers["X-Doing"] = encode(view["doing"])
        if state in wire.FINAL:
            headers["X-End"] = encode(view["end"] and dict(view["end"], log_bytes=total))
        return 200, data, headers
