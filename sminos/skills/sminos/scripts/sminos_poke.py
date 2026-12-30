"""sminos_poke — a writer's hint about its own write (the poke datagram of
E8, docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md).

A sminos writer of this version, after a write, sends one datagram to every
process listening under `$SMINOS_HOME/daemon/poke/`: one Unix datagram
socket a listener, `<name>.sock` (`daemon run` is `run`). Pokes are an
accelerator: a listener re-reads what a poke names and never trusts it
alone (N2), and finds by its OS watches and its coverage pass whatever no
poke announced, so a poke that is lost costs latency, never correctness.

The datagram (protocol 1) is one compact JSON object, UTF-8, at most
MAX_BYTES:

    {"v": 1, "kind": <kind>, "path": <path under $SMINOS_HOME>,
     "project": <id>, "store": "log"|"host", "writer": <writer>,
     "entity": <seat, session, thread or reply key>, "pid": <sender>}

`v` and `kind` are always there; the others only where the kind has them.
Kinds: `log` (an append to a project's store: project, store, writer,
path), `seat`, `session-record`, `thread`, `words` (entity, path),
`outcomes` (a project's outcomes owed to the hub: project, path; M4),
`delivered` (a recipient's delivery record in a project or channel moved:
project, path; M4), and
`nudge` (today's generic touch of daemon/nudge, which is still made beside
it, N5). `path` is relative to `$SMINOS_HOME`, with `/` separators.

Rules a reader keeps: a datagram that is not a JSON object, or whose `v` is
not an int, is dropped; a `v` above the reader's is dropped (a newer writer
may mean something else by the same fields); an unknown kind or field is
ignored; a `path` is taken only when it stays inside `$SMINOS_HOME`. A
datagram over MAX_BYTES is sent as its kind alone.

Sending never blocks the writer and never raises: no directory, no
listener, a listener gone (its socket file left behind), a full buffer,
any error at all: the poke is dropped.
"""

import json
import os
import socket

PROTOCOL = 1
# A datagram past this is cut to {v, kind}: macOS's default largest local
# datagram is 2048 bytes (net.local.dgram.maxdgram).
MAX_BYTES = 1024
# A listener's receive buffer: a burst of writes (one poke each) is held
# rather than dropped. macOS's default is a few kilobytes.
RCVBUF = 1 << 20
KINDS = ("log", "seat", "session-record", "thread", "words", "nudge", "outcomes", "delivered", "tasks")
SUFFIX = ".sock"

_SOCK = [None]       # this process's sending socket, made at the first poke
_LISTENING = {}      # poke dir → ((st_ino, st_mtime_ns), [socket paths])


def home():
    return os.environ.get("SMINOS_HOME") or os.environ.get("DAEMON_HOME") \
        or os.path.join(os.path.expanduser("~"), ".claude", "sminos")


def poke_dir(root=None):
    return os.path.join(root or home(), "daemon", "poke")


def datagram(kind, **names):
    """The bytes of one poke: `names` with a value of None left out."""
    body = {"v": PROTOCOL, "kind": kind}
    body.update((k, v) for k, v in names.items() if v is not None)
    data = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8", "surrogateescape")
    if len(data) > MAX_BYTES:
        data = json.dumps({"v": PROTOCOL, "kind": kind}, separators=(",", ":")).encode()
    return data


def _listeners(d):
    try:
        st = os.stat(d)
    except OSError:
        return []
    key = (st.st_ino, st.st_mtime_ns)
    held = _LISTENING.get(d)
    if held is None or held[0] != key:
        try:
            names = os.listdir(d)
        except OSError:
            return []
        held = _LISTENING[d] = (key, [os.path.join(d, n) for n in sorted(names) if n.endswith(SUFFIX)])
    return held[1]


def send(kind, root=None, **names):
    """One poke to every listener. Never blocks, never raises."""
    try:
        targets = _listeners(poke_dir(root))
        if not targets:
            return
        data = datagram(kind, pid=os.getpid(), **names)
        s = _SOCK[0]
        if s is None:
            # Published only once it cannot block: another thread's first poke may use it at once.
            fresh = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            try:
                fresh.setblocking(False)
            except OSError:
                fresh.close()
                return
            s = _SOCK[0] = fresh
        for t in targets:
            try:
                s.sendto(data, t)
            except OSError:
                pass   # nobody there, or a full buffer: a lost poke (N2)
    except Exception:  # noqa: BLE001 — a hint must never fail its write
        pass


def classify(rel):
    """(kind, names) for a file at `rel` (relative to $SMINOS_HOME, `/`
    separators), or None for a file no poke names."""
    parts = rel.split("/")
    name = parts[-1]
    if len(parts) == 1 and name.endswith(".json") and not name.endswith(".reply.json"):
        return "seat", {"entity": name[:-5]}
    if parts[0] == "session-records" and len(parts) == 2 and name.endswith(".json"):
        return "session-record", {"entity": name[:-5]}
    if parts[0] == "threads" and (len(parts) == 2 or (len(parts) == 3 and parts[1] == "ended")) \
            and name.endswith(".json"):
        return "thread", {"entity": name[:-5]}
    if parts[:3] == ["doors", "words", "replies"] and len(parts) == 4:
        return "words", {"entity": name.rsplit(".", 1)[0]}
    if parts[0] == "projects" and len(parts) == 4 and parts[2] in ("log", "host") and name.endswith(".jsonl"):
        return "log", {"project": parts[1], "store": parts[2], "writer": name[:-6]}
    if parts[0] == "projects" and len(parts) == 3 and name == "outcomes.jsonl":
        return "outcomes", {"project": parts[1]}
    if parts[0] == "projects" and len(parts) == 4 and parts[2] == "fates" and name.endswith(".json"):
        return "outcomes", {"project": parts[1]}   # what became of messages here (sminos_fate), the uplink's to tell
    if parts[0] == "projects" and len(parts) == 4 and parts[2] == "delivered" and name.endswith(".json") \
            and not name.endswith(".notices.json"):
        return "delivered", {"project": parts[1]}
    if rel == "tasks/state.json":
        return "tasks", {}   # the Task Board's store (M5: daemon run's per-session status follows it)
    return None


def wrote(path, root=None):
    """The poke for a file a sminos writer just wrote, its kind told by
    where it is (classify); nothing for a file no poke names, or outside
    the home. Never raises."""
    try:
        base = os.path.abspath(root or home())
        rel = os.path.relpath(os.path.abspath(path), base)
        if rel.startswith("..") or os.path.isabs(rel):
            return
        rel = rel.replace(os.sep, "/")
        got = classify(rel)
        if got is not None:
            send(got[0], root=root, path=rel, **got[1])
    except Exception:  # noqa: BLE001
        pass


def parse(data, root):
    """A received datagram as a dict, or None when a reader of protocol
    PROTOCOL drops it (the rules above). `path` made absolute under `root`,
    dropped when it would leave it."""
    try:
        body = json.loads(data.decode("utf-8", "surrogateescape"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(body, dict) or type(body.get("v")) is not int or body["v"] > PROTOCOL \
            or not isinstance(body.get("kind"), str):
        return None
    rel = body.pop("path", None)
    if isinstance(rel, str) and rel and not rel.startswith("/") and "\0" not in rel:
        base = os.path.abspath(root)
        full = os.path.normpath(os.path.join(base, *rel.split("/")))
        if full.startswith(base + os.sep):
            body["path"] = full
    return body


class Listener:
    """A bound poke socket, `<poke dir>/<name>.sock`, non-blocking. OSError
    when it cannot be bound (a path past the platform's socket path length
    among others): the listener then has no pokes, only its OS watches."""

    def __init__(self, name, root=None):
        self.root = root or home()
        d = poke_dir(self.root)
        os.makedirs(d, mode=0o700, exist_ok=True)
        self.path = os.path.join(d, name + SUFFIX)
        try:
            os.unlink(self.path)   # one listener of a name: its owner holds the lock that makes it one
        except FileNotFoundError:
            pass
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            self.sock.bind(self.path)
            os.chmod(self.path, 0o600)
            self.sock.setblocking(False)
            try:
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RCVBUF)
            except OSError:
                pass
        except OSError:
            self.sock.close()
            raise

    def fileno(self):
        return self.sock.fileno()

    def receive(self):
        """Every datagram waiting, parsed (parse); those dropped left out."""
        out = []
        while True:
            try:
                data = self.sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                return out
            except OSError:
                return out
            body = parse(data, self.root)
            if body is not None:
                out.append(body)

    def close(self):
        try:
            os.unlink(self.path)
        except OSError:
            pass
        self.sock.close()
