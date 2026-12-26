"""Named outputs: kept apart from the workspace under the attempt that made them, read by whoever has a ticket, and
fetched from another worker."""

import http.client
import http.server
import os
import shutil
import socket
import subprocess
import tarfile
import threading
import time
import urllib.parse

from .. import wire
from . import procs
from .workspace import Refused, Stopped, below, run

PORT = 8791
CHUNK = 1 << 20


def copy(source, to, stopped, durably=False):
    """`to` becomes a copy of `source`, sharing its blocks where the file system can, never its files."""
    to.parent.mkdir(parents=True, exist_ok=True)
    aside = to.parent / f".new-{to.name}"
    delete(aside)
    try:
        if procs.LINUX:
            run(["cp", "-aH", "--reflink=auto", str(source), str(aside)], stopped)
        else:
            try:
                run(["cp", "-cRpH", str(source), str(aside)], stopped)
            except subprocess.CalledProcessError:
                delete(aside)
                run(["cp", "-RpH", str(source), str(aside)], stopped)
        if durably:
            sync_tree(aside)
        put(aside, to)
        if durably:
            wire.sync_dir(to.parent)
    finally:
        delete(aside)


def sync_tree(at):
    for place, _, names in os.walk(at) if at.is_dir() and not at.is_symlink() else [(at.parent, [], [at.name])]:
        for name in names:
            path = os.path.join(place, name)
            if os.path.isfile(path) and not os.path.islink(path):
                try:
                    with open(path, "rb") as f:
                        os.fsync(f.fileno())
                except PermissionError:
                    pass
        wire.sync_dir(place)


def put(aside, to):
    """`aside` takes the place of whatever is at `to`."""
    if to.is_dir() and not to.is_symlink():
        old = to.parent / f".old-{to.name}"
        delete(old)
        os.rename(to, old)
        os.rename(aside, to)
        delete(old)
    else:
        if aside.is_dir() and (to.exists() or to.is_symlink()):
            to.unlink()
        os.replace(aside, to)


def delete(path):
    """Removes a file or a tree, read-only directories in it included."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        def again(function, name, _):
            try:
                os.chmod(os.path.dirname(name), 0o700)
                os.chmod(name, 0o700)
                function(name)
            except OSError:
                pass
        shutil.rmtree(path, onerror=again)


def why_failed(error):
    if isinstance(error, subprocess.CalledProcessError):
        return ((error.stderr or "").strip().splitlines() or [f"cp ended with {error.returncode}"])[-1]
    return str(error)


# --- serving -------------------------------------------------------------------

class Chunked:
    """A file to write to that sends HTTP chunks."""

    def __init__(self, sink):
        self.sink = sink

    def write(self, data):
        if data:
            self.sink.write(b"%x\r\n" % len(data) + data + b"\r\n")
        return len(data)

    def close(self):
        self.sink.write(b"0\r\n\r\n")


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *_):
        pass

    def refuse(self, status, code, why):
        body = b'{"error": "%s", "code": "%s"}' % (why.encode(), code.encode())
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        attempt, _, inside = path.removeprefix("/out/").partition("/")
        given = self.headers.get("X-Ticket", "")
        if not path.startswith("/out/") or not wire.ticket_holds(self.server.key, f"{attempt}/{inside}", given, time.time()):
            return self.refuse(403, "ticket", "no valid ticket for this output")
        root = (self.server.attempts / attempt / "out").resolve()
        at = (root / (below(inside) or "?")).resolve()
        if below(attempt) != attempt or "/" in attempt or not at.is_relative_to(root) or at == root or not at.exists():
            return self.refuse(404, "gone", "this output is not held here")
        self.send(at)

    def send(self, at):
        zipped = "gzip" in self.headers.get("Accept-Encoding", "")
        self.send_response(200)
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        if at.is_dir():
            self.send_header("Content-Type", "application/x-tar")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            sink = Chunked(self.wfile)
            with tarfile.open(fileobj=sink, mode="w|gz" if zipped else "w|", bufsize=CHUNK, **({"compresslevel": 1} if zipped else {})) as tar:
                tar.add(at, arcname=".")
            sink.close()
            return
        with open(at, "rb") as f:
            stat = os.fstat(f.fileno())
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Mode", f"{stat.st_mode & 0o777:o}")
            if zipped:
                import gzip
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                sink = Chunked(self.wfile)
                with gzip.GzipFile(fileobj=sink, mode="wb", compresslevel=1) as out:
                    shutil.copyfileobj(f, out, CHUNK)
                sink.close()
            else:
                self.send_header("Content-Length", str(stat.st_size))
                self.end_headers()
                shutil.copyfileobj(f, self.wfile, CHUNK)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, attempts, key):
        self.attempts, self.key = attempts, key
        super().__init__(address, Handler)

    def handle_error(self, request, client_address):
        pass         # a reader that went away


def serve(config, attempts):
    """Starts serving; the address to tell the coordinator, or None when there is none to listen on."""
    host, _, chosen = str(config.get("serve") or "").partition(":")
    if not host:
        to = urllib.parse.urlsplit(config["coordinator"])
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((to.hostname, to.port or 80))      # sends nothing: only asks which way it would go
                host = s.getsockname()[0]
        except OSError:
            return None
    for port in ([int(chosen)] if chosen else [PORT, 0]):
        try:
            server = Server((host, port), attempts, wire.digest(config["token"]))
        except OSError:
            continue
        threading.Thread(target=server.serve_forever, name="serve", daemon=True).start()
        return f"http://{host}:{server.server_address[1]}"
    return None


# --- fetching ------------------------------------------------------------------

class Reading:
    """An answer's body, given up when the attempt is refused meanwhile."""

    def __init__(self, answer, stopped):
        self.answer, self.stopped = answer, stopped

    def read(self, size=-1):
        if self.stopped.is_set():
            raise Stopped()
        return self.answer.read(size)


def fetch(url, ticket, to, stopped):
    """`to` becomes the output another worker keeps. Raises OSError or HTTPException when it cannot be reached, Refused
    when it is there no longer."""
    parts = urllib.parse.urlsplit(url)
    to.parent.mkdir(parents=True, exist_ok=True)
    aside = to.parent / f".new-{to.name}"
    delete(aside)
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)
    try:
        connection.request("GET", parts.path, headers={"X-Ticket": ticket})
        answer = connection.getresponse()
        if answer.status != 200:
            answer.read()
            raise Refused(f"its worker answered {answer.status}", job_fault=answer.status in (404, 410))
        body = Reading(answer, stopped)
        if answer.headers.get("Content-Type") == "application/x-tar":
            with tarfile.open(fileobj=body, mode="r|", bufsize=CHUNK) as tar:
                tar.extractall(aside, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
            while body.read(CHUNK):      # to the last chunk, which says that it was whole
                pass
        else:
            with open(aside, "wb") as f:
                shutil.copyfileobj(body, f, CHUNK)
                if f.tell() != int(answer.headers.get("Content-Length", f.tell())):
                    raise OSError("the answer was cut short")
                os.fchmod(f.fileno(), int(answer.headers.get("X-Mode", "644"), 8))
        put(aside, to)
    except tarfile.TarError as error:
        raise OSError(f"the archive was cut short: {error}") from None
    finally:
        connection.close()
        delete(aside)
