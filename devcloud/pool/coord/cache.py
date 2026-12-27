"""What one machine of the pool compiled, for the others: bytes by key, GET, HEAD and PUT at /<owner>/<repository>/<key>.

A program of its own beside the coordinator, since builds ask it hundreds of times a second. An entry is never changed, only
used, and goes when the store is full and others were used since. It isn't synced: whoever reads one after the machine lost
power may find it damaged, and has to know by itself (the entries of compiler caches carry a checksum)."""

import argparse
import contextlib
import http.server
import json
import os
import pathlib
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.parse

from .. import wire

PATH = re.compile(r"/([\w.-]+/[\w.-]+)/([\w][\w./-]{7,299})")
LARGEST = 256 << 20
FREE_GB = 15            # stays free on the disk, for the outputs that are kept there too
USED_S = 3600           # an entry's time of use is written at most this often
SAID_S = 60


def leave(key, project, expires):
    """What a job of the project shows to read and write its entries."""
    return wire.ticket(key, f"cache/{project}", expires)


def room(about):
    """What a file takes of the disk, about."""
    return max(4096, about.st_size)


class Full(Exception):
    """No room for another entry at the moment."""


class Store:
    def __init__(self, at, gb):
        self.at, self.gb = at, gb
        self.lock, self.emptying = threading.Lock(), threading.Lock()
        self.coming = 0         # bytes of entries on their way in
        self.counts = {}        # hour -> what was asked for, was there, came, and the bytes of the last two
        at.mkdir(parents=True, exist_ok=True)
        for left in at.glob("*/*/.new-*"):
            left.unlink(missing_ok=True)
        self.size = sum(room(about) for about, _ in self.entries())

    def entries(self):
        for place, _, names in os.walk(self.at):
            for name in names:
                if not name.startswith(".new-"):
                    with contextlib.suppress(FileNotFoundError):
                        yield os.lstat(at := os.path.join(place, name)), at

    def where(self, project, key):
        name = wire.digest(key)
        return self.at / wire.digest(project)[:32] / name[:2] / name[2:]

    def count(self, **what):
        with self.lock:
            hour = self.counts.setdefault(str(int(time.time() // 3600 * 3600)), dict(asked=0, had=0, came=0, out=0, into=0))
            for name, n in what.items():
                hour[name] += n

    def put(self, project, key, source, length):
        at = self.where(project, key)
        at.parent.mkdir(parents=True, exist_ok=True)
        new = at.parent / f".new-{secrets.token_hex(6)}"
        with self.lock:
            if self.free() - self.coming - length < FREE_GB * 1e9:
                raise Full
            self.coming += length           # counted twice while it arrives, which errs on the safe side
        try:
            with open(new, "wb") as f:
                left = length
                while left and (piece := source.read(min(left, 1 << 20))):
                    f.write(piece)
                    left -= len(piece)
            if left:
                raise ConnectionError("the entry was cut short")
            with self.lock:
                before = room(at.stat()) if at.exists() else 0
                self.size += room(new.stat()) - before
                os.replace(new, at)
        finally:
            new.unlink(missing_ok=True)
            with self.lock:
                self.coming -= length
        self.count(came=1, into=length)

    def free(self):
        return shutil.disk_usage(self.at).free

    def empty(self):
        """When it is full, or the disk nearly, down to nine tenths: the least recently used go first, by the minute, so that
        what this holds in memory doesn't grow with the entries."""
        over = max(self.size - self.gb * 1e9, 1.3 * FREE_GB * 1e9 - self.free())
        if over <= 0 or not self.emptying.acquire(blocking=False):
            return
        try:
            minutes = {}
            for about, _ in self.entries():
                minute = int(about.st_mtime // 60)
                minutes[minute] = minutes.get(minute, 0) + room(about)
            over += .1 * self.gb * 1e9
            last = None
            for last in sorted(minutes):
                over -= minutes[last]
                if over <= 0:
                    break
            for about, at in self.entries():
                if last is not None and about.st_mtime // 60 <= last:
                    with self.lock, contextlib.suppress(FileNotFoundError):
                        if (now := os.lstat(at)).st_mtime // 60 <= last:        # not used since, nor replaced
                            os.unlink(at)
                            self.size -= room(now)
        finally:
            self.emptying.release()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    disable_nagle_algorithm = True

    def log_message(self, *_):
        pass

    def say(self, status, length=0):
        self.send_response(status)
        self.send_header("Content-Length", str(length))
        self.end_headers()

    def refuse(self, status):
        self.close_connection = True        # what it may still send is not read
        self.say(status)

    def asked(self):
        """(project, key), or None after a refusal."""
        found = PATH.fullmatch(urllib.parse.unquote(urllib.parse.urlsplit(self.path).path))
        given = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if not found or ".." in found[0]:
            return self.refuse(404)
        if not wire.ticket_holds(self.server.key(), f"cache/{found[1]}", given, time.time()):
            return self.refuse(403)
        return found[1], found[2]

    def do_GET(self):
        if not (asked := self.asked()):
            return
        store, at = self.server.store, self.server.store.where(*asked)
        try:
            f = open(at, "rb")
        except FileNotFoundError:
            store.count(asked=1)
            return self.say(404)
        with f:
            about = os.fstat(f.fileno())
            if time.time() - about.st_mtime > USED_S:
                with contextlib.suppress(FileNotFoundError):
                    os.utime(at)
            self.say(200, about.st_size)
            if self.command == "GET":
                self.wfile.flush()
                self.connection.sendfile(f)
        store.count(asked=1, had=1, out=about.st_size)

    do_HEAD = do_GET

    def do_PUT(self):
        if not (asked := self.asked()):
            return
        length = self.headers.get("Content-Length", "")
        if not length.isdigit() or int(length) > LARGEST:
            return self.refuse(413 if length.isdigit() else 411)
        try:
            self.server.store.put(*asked, self.rfile, int(length))
        except Full:
            return self.refuse(507)
        self.say(201)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 512

    def __init__(self, address, path, gb):
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)
        self.path, self.store, self.known = path, Store(path / "kept/.cache", gb), (None, "")
        self.next = 0.0

    def key(self):
        """The coordinator's for this, which a restored record may change."""
        at = self.path / "cache.key"
        when = at.stat().st_mtime_ns
        if self.known[0] != when:
            self.known = when, at.read_text().strip()
        return self.known[1]

    def handle_error(self, *_):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            traceback.print_exc()

    def service_actions(self):
        if time.monotonic() < self.next:
            return
        self.next = time.monotonic() + SAID_S
        threading.Thread(target=self.store.empty, daemon=True).start()
        self.tell()

    def tell(self):
        """How much is had from it, for the report: by the hour, for a month."""
        at = self.path / "cache-use.json"
        with self.store.lock:
            new, self.store.counts = self.store.counts, {}
        if not new:
            return
        try:
            said = json.loads(at.read_text())
        except (FileNotFoundError, ValueError):
            said = {}
        for hour, counts in new.items():
            old = said.get(hour, {})
            said[hour] = {name: old.get(name, 0) + n for name, n in counts.items()}
        wire.write_durably(at, {hour: said[hour] for hour in sorted(said, key=int)[-31 * 24:]})


def main(argv):
    parser = argparse.ArgumentParser(prog="pool.coord.cache")
    parser.add_argument("--dir", type=pathlib.Path, required=True)
    path = parser.parse_args(argv).dir.resolve()
    config = json.loads((path / "cache.json").read_text())
    host, _, port = config["listen"].rpartition(":")
    with Server((host.strip("[]"), int(port)), path, config["gb"]) as server:
        server.serve_forever()


if __name__ == "__main__":
    os.umask(0o077)
    main(sys.argv[1:])
