"""Named outputs: kept apart from the workspace under the attempt that made them, read by whoever has a ticket, and
fetched from another worker."""

import contextlib
import http.client
import http.server
import os
import pathlib
import shutil
import socket
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.parse

from .. import wire
from . import procs
from .workspace import Refused, Stopped, below, open_up, run

PORTS = range(8791, 8800)     # what the tailnet lets workers reach of each other
CHUNK = 1 << 20
SCRATCH = ".scratch-"          # directories of this name beside a checkout, or in an attempt's directory, are for the taking


def inside(root, path):
    """`path` below `root` with the links on its way followed. Refused where one leads out of `root`: what is there is
    somebody else's, and would be replaced."""
    top = pathlib.Path(os.path.realpath(root))
    parent = pathlib.Path(os.path.realpath(top / os.path.dirname(path)))
    if not parent.is_relative_to(top):
        raise Refused(f"{os.path.dirname(path)} leads out of its directory, to {parent}", job_fault=True)
    return parent / os.path.basename(path)


@contextlib.contextmanager
def scratch(root):
    """A new directory beside `root`, so on its file system and among nobody's files."""
    at = pathlib.Path(tempfile.mkdtemp(prefix=SCRATCH, dir=root.parent))
    try:
        yield at
    finally:
        delete(at)


def clear_scratch(at):
    """What runners that were killed left in `at`."""
    for old in at.glob(SCRATCH + "*"):
        delete(old)


def copy(source, root, path, stopped, durably=False):
    """`path` below `root` becomes a copy of `source`, sharing its blocks where the file system can, never its files."""
    to = inside(root, path)
    with scratch(root) as aside:
        new = aside / "new"
        if procs.LINUX:
            run(["cp", "-aH", "--reflink=auto", str(source), str(new)], stopped)
        else:
            try:
                run(["cp", "-cRpH", str(source), str(new)], stopped)
            except subprocess.CalledProcessError:
                delete(new)
                run(["cp", "-RpH", str(source), str(new)], stopped)
        if durably:
            sync_tree(new)
        put(new, to, aside / "old")
        if durably:
            for place in [to] * to.is_dir() + [p for p in to.parents if p.is_relative_to(os.path.realpath(root.parent))]:
                wire.sync_dir(place)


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


def put(new, to, old):
    """`new` takes the place of whatever is at `to`, which goes to `old`."""
    to.parent.mkdir(parents=True, exist_ok=True)
    if new.is_dir() or to.is_dir() and not to.is_symlink():
        with contextlib.suppress(FileNotFoundError):
            move(to, old)
    move(new, to)


def move(at, to):
    """A rename. A directory that goes elsewhere has to be writable on the way."""
    mode = os.lstat(at).st_mode
    fixed = stat.S_ISDIR(mode) and not mode & 0o200
    if fixed:
        os.chmod(at, mode | 0o200)
    os.replace(at, to)
    if fixed:
        os.chmod(to, stat.S_IMODE(mode))


def delete(path):
    """Removes a file or a tree, read-only directories in it included. What stays all the same is not worth an error."""
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        try:
            shutil.rmtree(path)
        except OSError:
            open_up(path)
            shutil.rmtree(path, ignore_errors=True)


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
            about = os.fstat(f.fileno())
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Mode", f"{about.st_mode & 0o777:o}")
            if zipped:
                import gzip
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                sink = Chunked(self.wfile)
                with gzip.GzipFile(fileobj=sink, mode="wb", compresslevel=1) as out:
                    shutil.copyfileobj(f, out, CHUNK)
                sink.close()
            else:
                self.send_header("Content-Length", str(about.st_size))
                self.end_headers()
                shutil.copyfileobj(f, self.wfile, CHUNK)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, attempts, key):
        self.attempts, self.key, self.host = attempts, key, address[0]
        super().__init__(address, Handler)
        self.url = f"http://{self.host}:{self.server_address[1]}"

    def handle_error(self, request, client_address):
        pass         # a reader that went away


def where(config):
    """The address to serve on: the config's, or this machine's on the way to the coordinator as the network is now. None:
    there is no way yet."""
    host = str(config.get("serve") or "").partition(":")[0]
    if host:
        return host
    to = urllib.parse.urlsplit(config["coordinator"])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((to.hostname, to.port or 80))      # sends nothing: only asks which way it would go
            return s.getsockname()[0]
    except OSError:
        return None


def serve(host, config, attempts):
    """A Server that serves on `host`, or None when it cannot listen there."""
    chosen = str(config.get("serve") or "").partition(":")[2]
    for port in ([int(chosen)] if chosen else [*PORTS, 0]):
        try:
            server = Server((host, port), attempts, wire.digest(config["token"]))
        except OSError:
            continue
        threading.Thread(target=server.serve_forever, name="serve", daemon=True).start()
        return server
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


def fetch(url, ticket, root, path, stopped):
    """`path` below `root` becomes the output another worker keeps. Raises OSError or HTTPException when it cannot be
    reached, Refused when it is there no longer."""
    parts, to = urllib.parse.urlsplit(url), inside(root, path)
    with scratch(root) as aside, contextlib.closing(http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)) as connection:
        new = aside / "new"
        connection.request("GET", parts.path, headers={"X-Ticket": ticket})
        answer = connection.getresponse()
        if answer.status != 200:
            answer.read()
            raise Refused(f"its worker answered {answer.status}", job_fault=answer.status in (404, 410))
        body = Reading(answer, stopped)
        if answer.headers.get("Content-Type") == "application/x-tar":
            try:
                with tarfile.open(fileobj=body, mode="r|", bufsize=CHUNK) as tar:
                    tar.extractall(new, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
            except tarfile.TarError as error:
                raise OSError(f"the archive was cut short: {error}") from None
            while body.read(CHUNK):      # to the last chunk, which says that it was whole
                pass
        else:
            with open(new, "wb") as f:
                shutil.copyfileobj(body, f, CHUNK)
                if f.tell() != int(answer.headers.get("Content-Length", f.tell())):
                    raise OSError("the answer was cut short")
                os.fchmod(f.fileno(), int(answer.headers.get("X-Mode", "644"), 8))
        put(new, to, aside / "old")
