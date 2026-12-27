"""Named outputs: kept apart from the workspace under the attempt that made them, read by whoever has a ticket, and
fetched from another worker."""

import contextlib
import http.client
import http.server
import io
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
from . import procs, record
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

def held(attempts, attempt, path):
    """Where the output `path` of an attempt is kept, or None."""
    root = (attempts / attempt / "out").resolve()
    at = (root / (below(path) or "?")).resolve()
    if below(attempt) != attempt or "/" in attempt or not at.is_relative_to(root) or at == root or not at.exists():
        return None
    return at


def extent(at):
    """[entries, bytes] of an output: noted when it is kept, and told with it, so that whoever comes to have less knows it."""
    if not at.is_dir():
        return [1, at.stat().st_size]
    count = size = 0
    for place, dirs, names in os.walk(at):
        for name in dirs + names:
            about = os.lstat(os.path.join(place, name))
            if stat.S_ISREG(about.st_mode):
                size += about.st_size
            elif not stat.S_ISDIR(about.st_mode) and not stat.S_ISLNK(about.st_mode):
                continue            # a socket, which an archive hasn't
            count += 1
    return [count, size]


def bytes_in(at):
    return sum(os.lstat(os.path.join(place, name)).st_size for place, _, names in os.walk(at) for name in names)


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
        at = held(self.server.attempts, attempt, inside)
        if not at:
            return self.refuse(404, "gone", "this output is not held here")
        self.extent = ((record.read(self.server.attempts / attempt / "kept.json") or {}).get("extents") or {}).get(below(inside))
        self.send(at)

    def send(self, at):
        """Compressed where the other side can take it: half the bytes, each of which costs up to $0.12/GB between clouds."""
        zipped = "zstd" in self.headers.get("Accept-Encoding", "") and shutil.which("zstd")
        self.send_response(200)
        if self.extent:
            self.send_header("X-Extent", "{} {}".format(*self.extent))
        if zipped:
            self.send_header("Content-Encoding", "zstd")
        if at.is_dir():
            self.send_header("Content-Type", "application/x-tar")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            with self.sink(zipped) as sink, tarfile.open(fileobj=sink, mode="w|", bufsize=CHUNK) as tar:
                tar.add(at, arcname=".")
            return
        with open(at, "rb") as f:
            about = os.fstat(f.fileno())
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Mode", f"{about.st_mode & 0o777:o}")
            if zipped:
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                with self.sink(zipped) as sink:
                    shutil.copyfileobj(f, sink, CHUNK)
            else:
                self.send_header("Content-Length", str(about.st_size))
                self.end_headers()
                shutil.copyfileobj(f, self.wfile, CHUNK)

    @contextlib.contextmanager
    def sink(self, zipped):
        """What is written to it goes out as chunks. The last one, which says that all has come, is sent only if nothing failed."""
        chunks = Chunked(self.wfile)
        if zipped:
            with through(["nice", "zstd", "-q", "-3", "-T4", "-c"], chunks.write) as sink:
                yield sink
        else:
            yield chunks
        chunks.close()


@contextlib.contextmanager
def through(argv, write):
    """A file to write to, whose content goes through a command and then to `write`."""
    failed = []
    with subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        def carry():
            try:
                while piece := p.stdout.read1(CHUNK):
                    write(piece)
            except Exception as error:
                failed.append(error)
                p.kill()        # or it would wait for a reader, and whoever writes for it
        carrier = threading.Thread(target=carry, daemon=True)
        carrier.start()
        try:
            yield p.stdin
            p.stdin.close()
            carrier.join()
        except BaseException:
            p.kill()
            carrier.join()
            if failed:
                raise failed[0] from None
            raise
    if failed:
        raise failed[0]
    if p.returncode:
        raise OSError(f"{argv[0]} ended with {p.returncode}")


@contextlib.contextmanager
def unzipped(body):
    """What `body` is when unpacked. An error in reading it is raised as such, not as the damage it did."""
    failed = []
    with subprocess.Popen(["zstd", "-dqc"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as p:
        def carry():
            try:
                shutil.copyfileobj(body, p.stdin, CHUNK)
            except Exception as error:
                failed.append(error)
            finally:
                with contextlib.suppress(OSError):
                    p.stdin.close()
        carrier = threading.Thread(target=carry, daemon=True)
        carrier.start()
        try:
            yield p.stdout
            while p.stdout.read(CHUNK):
                pass
            carrier.join()
        except BaseException:
            p.kill()
            if failed:
                raise failed[0] from None
            raise
    if failed:
        raise failed[0]
    if p.returncode:
        raise OSError("what came could not be unpacked")


class Unread(Exception):
    """An output could not be read, or not as it was when its length was told."""


def packed(at):
    """An output in the form `Handler.send` gives it, for a request that has to say its length before: (whether as a tar, its
    mode, the length, its pieces). Nothing is read before the pieces are, and not more than a piece is held."""
    mode = f"{at.stat().st_mode & 0o777:o}"
    if at.is_dir():
        held = sum(len(head) + -(-size // tarfile.BLOCKSIZE) * tarfile.BLOCKSIZE for head, _, size in members(at))
        length = -(-(held + 2 * tarfile.BLOCKSIZE) // tarfile.RECORDSIZE) * tarfile.RECORDSIZE
        return True, mode, length, exactly(length, gathered(tar_pieces(at, held, length)))
    length = at.stat().st_size
    return False, mode, length, exactly(length, file_pieces(at, length))


def members(at):
    """(header, file or None, size) of what `TarFile.add(at, ".")` would write."""
    tar = tarfile.open(fileobj=io.BytesIO(), mode="w")

    def walk(path, name):
        about = tar.gettarinfo(path, name)
        if about:
            yield about.tobuf(tar.format, tar.encoding, tar.errors), path if about.isreg() else None, about.size
            if about.isdir():
                for entry in sorted(os.listdir(path)):
                    yield from walk(os.path.join(path, entry), os.path.join(name, entry))
    yield from walk(str(at), ".")


def tar_pieces(at, held, length):
    done = 0
    for head, path, size in members(at):
        yield head
        if path:
            yield from file_pieces(path, size)
            yield bytes(-size % tarfile.BLOCKSIZE)
        done += len(head) + size + -size % tarfile.BLOCKSIZE
    if done != held:
        raise OSError("not all of it is there any more")
    yield bytes(length - held)


def file_pieces(path, size):
    with open(path, "rb") as f:
        while size and (data := f.read(min(size, CHUNK))):
            size -= len(data)
            yield data
    if size:
        raise OSError(f"{path} is shorter than it was")


def gathered(pieces):
    """The same bytes, small pieces put together."""
    held = bytearray()
    for piece in pieces:
        held += piece
        if len(held) >= CHUNK:
            yield bytes(held)
            held.clear()
    yield bytes(held)


def exactly(length, pieces):
    done = 0
    try:
        for piece in pieces:
            done += len(piece)
            if done > length:
                break
            if piece:
                yield piece
    except OSError as error:
        raise Unread(str(error)) from None
    if done != length:
        raise Unread("it changed while it was sent")


def quoted(path):
    """An output's path in a request, whatever bytes its name has."""
    return urllib.parse.quote(path, errors="surrogateescape")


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
        self.answer, self.stopped, self.got = answer, stopped, 0

    def read(self, size=-1):
        if self.stopped.is_set():
            raise Stopped()
        piece = self.answer.read(size)
        self.got += len(piece)
        return piece


def fetch(url, ticket, root, path, stopped):
    """`path` below `root` becomes the output another worker keeps. Returns how many bytes came. Raises OSError or HTTPException
    when it cannot be reached, Refused when it is there no longer."""
    parts, to = urllib.parse.urlsplit(url), inside(root, path)
    with scratch(root) as aside, contextlib.closing(http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)) as connection:
        new = aside / "new"
        connection.request("GET", parts.path, headers={"X-Ticket": ticket, **({"Accept-Encoding": "zstd"} if shutil.which("zstd") else {})})
        answer = connection.getresponse()
        if answer.status != 200:
            answer.read()
            raise Refused(f"its worker answered {answer.status}", job_fault=answer.status in (404, 410))
        raw = Reading(answer, stopped)
        with unzipped(raw) if answer.headers.get("Content-Encoding") == "zstd" else contextlib.nullcontext(raw) as body:
            if answer.headers.get("Content-Type") == "application/x-tar":
                try:
                    with tarfile.open(fileobj=body, mode="r|", bufsize=CHUNK) as tar:
                        tar.extractall(new, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
                        came = tar.getmembers()
                except tarfile.TarError as error:
                    raise OSError(f"the archive was cut short: {error}") from None
                while body.read(CHUNK):      # to the last chunk, which says that it was whole
                    pass
                for one in came:            # `extractall` makes anew a directory that somebody took away from under it, and says nothing
                    if (there := os.lstat(new / one.name)) and one.isreg() and there.st_size != one.size:
                        raise OSError(f"{one.name} has {there.st_size} of its {one.size} bytes")
            else:
                with open(new, "wb") as f:
                    shutil.copyfileobj(body, f, CHUNK)
                    os.fchmod(f.fileno(), int(answer.headers.get("X-Mode", "644"), 8))
        if answer.length:       # what Content-Length named and did not come: `read` says nothing of it, and a tar may seem whole
            raise http.client.IncompleteRead(b"", answer.length)
        said = answer.headers.get("X-Extent")
        if said and said.split() != [str(n) for n in extent(new)]:
            raise OSError("only a part of it came: {} entries, {} bytes instead of {}".format(*extent(new), said))
        put(new, to, aside / "old")
        return raw.got
