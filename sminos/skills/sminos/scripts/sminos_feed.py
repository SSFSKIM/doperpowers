"""sminos_feed — the projection's baseline and deltas, `daemon run` → the
uplink (E4 and E8 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md,
its M4).

The uplink no longer reconciles and no longer polls: what it publishes of
this machine's sessions (presence, member frames, the machine's presence)
it reads from the projection `daemon run` keeps, and the file-backed work
it owes (uploads, host messages, outcomes) it is told to look at when a
fact names it. This module is both ends of that, and the projection's side
for an uplink with no provider.

**What flows** (one ordered history, every message but `synced` numbered
by one counter, `gen`):

- `live {sid, rec}`: the engine record of a session whose process runs
  (the session layer's `live()`, E2), `rec` null once it does not;
- `rows {project, rows}`: one project's local members as the uplink
  publishes them, `{members: {sid: row}, here: {sid: cwd}, left: {sid:
  when}, at}` (sminos_plane.Plane.refresh's maps), or null for none —
  always the whole project, so a later one subsumes an earlier one;
  `members` are the member layer's rows (sminos_members.Members.view:
  view_parts' rule, never a reconciliation), local ones only, without
  their ages or record (wire_row);
- `touch {cls, path, project, kind}`: a fact the uplink's file-backed work
  reads (TOUCHED), a hint only: the uplink reads the file itself (N1, N2);
- `synced {id}`: the answer to a consumer's `sync {id, project}`, after the
  rows that project's files give now, read by stat key (Logs.sync): fresh
  against every write completed before the ask (E5's causality rule: an
  upload whose session the rows do not hold yet waits for it, and "not
  yet seen" is never "absent").

**The contract** (E8, binding). A subscriber's first message is
`baseline {v, epoch, gen, live, rows}`, the producer's whole emitted state
cut under its lock at `gen`, so the deltas after it continue at gen + 1:
one gap-free history. A consumer that sees another epoch or a gap
(`gen` not the next) takes a new baseline. A subscriber whose queue
passes QUEUE_MAX is dropped, its connection closed: it takes a new
baseline instead of an unbounded backlog. A baseline is answered only once
the producer is `ready` (its first flush after the projection's start), so
no consumer ever reads the empty rows of a projection still reading the
files as "no members here".

**Ends.** `Producer` keeps the emitted state and computes rows on its
owner thread (the one that owns sminos's caches: `daemon run`'s loop, or
the uplink's main thread for a projection of its own); `live` and `touch`
are emitted from the waiter thread as their facts come. `Server`, in
`daemon run`, serves `daemon/feed.sock` (owner-only; a peer of another
uid is refused where the platform says who it is). `Feed` is the
consumer's state, in the uplink, fed either by a `Client` of that socket
(mode `provider`) or by `Local`, a read-only projection of the uplink's own
with the same code (mode `standalone`: no provider answered; it never
reconciles either). The uplink chooses once, at its start (connect):
a provider that answers is used; none, standalone.
"""

import collections
import ctypes
import ctypes.util
import json
import os
import socket
import struct
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402

PROTOCOL = 1
SOCK_NAME = "feed.sock"
QUEUE_MAX = 20000         # messages a subscriber may hold unsent (or a consumer untaken) before it rebaselines
LINE_MAX = 64 << 20       # bytes of one line a reader takes (a baseline of a big machine is one line)
READY_WAIT = 120.0        # s a consumer waits for its provider's baseline before it runs standalone
REDIAL = (0.05, 2.0)      # a lost provider is dialled again from this, doubling to that
LOST_AFTER = 15.0         # s a lost provider may stay away before the uplink ends (its supervisor restarts it)
# The fact classes the uplink's work reads (sminos_projection's classes): a hint each.
TOUCHED = ("log", "host", "outcomes", "project", "session-record", "thread", "seat", "words", "bridge-sock",
           "bridge-kept", "policy", "org", "config-dir", "nudge", "delivered")
AGES = ("state_age", "active_age", "charge_age", "summary_age")
TUPLES = ("former", "owners", "thread_sessions", "channels")


def registered_strictly(pid):
    """(the project registered as `pid`, or None where none is; whether its
    registration was read): a sync answers only once it was, so a
    registration that could not be read is never told as no project."""
    if not isinstance(pid, str):
        return None, True
    try:
        return sminos.known_project_strictly(pid), True
    except sminos.PositionsUnread:
        return None, False


def sock_path(home=None):
    return os.path.join(home or sminos.root(), "daemon", SOCK_NAME)


def log(line):
    sminos.daemon_log("feed: " + line)


# ------------------------------------------------------------ rows on the wire


def _plain(v):
    if isinstance(v, tuple):
        return [_plain(x) for x in v]
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    return v


def wire_row(m):
    """A member row (sminos.Member) as the feed carries it: every field but
    the ages, which move with the clock and no publish reads, and the
    record, which the uplink reads afresh at each publish (fresh_frame)."""
    d = m._asdict()
    for k in AGES + ("record",):
        d.pop(k, None)
    return _plain(d)


def member_of(d):
    """wire_row's row back as a sminos.Member, its ages and record None."""
    fields = sminos.Member._fields
    kw = {k: d.get(k) for k in fields if k in d}
    for k in TUPLES:
        if k in kw and isinstance(kw[k], list):
            kw[k] = tuple(kw[k])
    if isinstance(kw.get("former_aliases"), list):
        kw["former_aliases"] = tuple(tuple(x) if isinstance(x, list) else x for x in kw["former_aliases"])
    for k in AGES + ("record",):
        kw[k] = None
    for k in ("session", "short", "alias", "name_source", "machine", "state", "charge", "charge_source", "status",
              "by", "worktree", "seat"):
        kw.setdefault(k, None if k == "seat" else "")
    kw.setdefault("local", False)
    return sminos.Member(**kw)


def here_of(info):
    """{session: cwd} of the sessions of a project's rows (`info`) that joined
    it from this machine (sminos_plane.Plane.refresh's `here`)."""
    out = {}
    for sid, r in info.items():
        j = (r or {}).get("joined") or {}
        machine = str(j.get("machine") or "")
        if j and (not machine or sminos.is_self(machine, sid)):
            out[sid] = str(j.get("cwd") or "")
    return out


# ------------------------------------------------------------ the producer


class Producer:
    """The emitted state and its subscribers (the module docstring).
    `mark`/`mark_pid`/`mark_session` and `flush` are the owner thread's;
    `on_presence` and `on_fact` any thread's (the waiter's); `subscribe`
    any thread's."""

    def __init__(self, sessions, logs, members, home=None, project_of=None):
        self.sessions = sessions
        self.logs = logs
        self.members = members
        self.home = os.path.abspath(home or sminos.root())
        self.projects_root = os.path.join(self.home, "projects")
        self.project_of = project_of or sminos.known_project   # pid → its Project, or None
        self.lock = threading.Lock()
        self.epoch = uuid.uuid4().hex
        self.gen = 0
        self.live = {}            # session → its record, as emitted
        self.rows = {}            # project id → its rows object, as emitted (none for a project with none)
        self.subs = []
        self.marked = set()       # project ids whose rows are computed again at the next flush (owner thread)
        self.all = True           # the next flush computes every project's (the start, a pass)
        self.ready = threading.Event()
        self.failed = set()       # project ids whose rows the last flush could not compute
        self.stats = {"emitted": 0, "rows": 0, "computed": 0, "dropped": 0, "baselines": 0, "ms": 0.0}
        self.lost_until = 0.0     # the test hook's window (lose)

    # ------------------------------------------------ any thread

    def _emit(self, msg):
        with self.lock:
            self._emit_locked(msg)

    def _emit_locked(self, msg):
        """One numbered message to every subscriber, under the lock that also
        holds the state it moved: a baseline is cut either before both or
        after both, never between (E8)."""
        self.gen += 1
        msg["gen"] = self.gen
        self.stats["emitted"] += 1
        if self.lost_until and time.monotonic() < self.lost_until:
            return   # the test hook's lost messages (lose)
        for sub in list(self.subs):
            if not sub.put(msg):
                self.subs.remove(sub)
                self.stats["dropped"] += 1

    def on_presence(self, sid):
        """The session layer's listener: the session's live record, emitted
        when it moved from what was emitted. The read, the comparison, the
        state and its message are one critical section: a start's seed (the
        owner thread's) and the waiter's exit of the same session, in either
        order, leave the later reading emitted, never a dead process as
        running."""
        with self.lock:
            rec = self.sessions.live_of({sid}).get(sid)
            if self.live.get(sid) == rec:
                return
            if rec is None:
                self.live.pop(sid, None)
            else:
                self.live[sid] = rec
            self._emit_locked({"t": "live", "sid": sid, "rec": rec})

    def on_fact(self, fact):
        """The projection's tap: a fact the uplink's work reads, as a touch."""
        if fact.cls not in TOUCHED:
            return
        rel = os.path.relpath(fact.path, self.home)
        if rel.startswith(".."):
            return
        parts = rel.split(os.sep)
        project = parts[1] if len(parts) >= 3 and parts[0] == "projects" else None
        self._emit({"t": "touch", "cls": fact.cls, "kind": fact.kind, "path": "/".join(parts), "project": project})

    def lose(self, seconds):
        """The test hook (`daemon run` with SMINOS_WAITER_INJECT=1, inject
        `feed-gap`): a generation skipped and every message emitted for
        `seconds` lost on the way, so a subscriber meets a gap at the next
        one and takes a new baseline (E8's case, on demand)."""
        with self.lock:
            self.gen += 1
            self.lost_until = time.monotonic() + max(0.0, float(seconds or 0))

    def on_delivered(self, project):
        """The projection's delivery tap: a recipient's delivery record in the
        project moved (a head advanced, or an attempt was counted), as a
        touch: the uplink's words pass of it asks what is owed next."""
        self._emit({"t": "touch", "cls": "delivered", "kind": "poke", "path": "projects/%s/delivered" % project,
                    "project": project})

    def on_nudge(self, project):
        """The projection's nudge tap: a nudge poke (sminos.nudge_daemon),
        as a touch naming its project, or none."""
        self._emit({"t": "touch", "cls": "nudge", "kind": "poke", "path": "daemon/nudge", "project": project})

    def subscribe(self, sub):
        """`sub` (put(msg) → False to be dropped) registered, its first
        message the baseline cut now. Call once `ready`."""
        with self.lock:
            msg = {"t": "baseline", "v": PROTOCOL, "epoch": self.epoch, "gen": self.gen,
                   "live": dict(self.live), "rows": {pid: r for pid, r in self.rows.items()}}
            self.stats["baselines"] += 1
            if sub.put(msg):
                self.subs.append(sub)

    def unsubscribe(self, sub):
        with self.lock:
            if sub in self.subs:
                self.subs.remove(sub)

    # ------------------------------------------------ the owner thread

    def mark(self, home):
        """A project home whose log moved (Logs.subscribe_log)."""
        self.marked.add(os.path.basename(os.path.abspath(home)))

    def mark_pid(self, pid):
        if pid:
            self.marked.add(pid)

    def mark_session(self, sid):
        """A session whose evidence moved: every project whose rows hold it,
        or whose log holds its rows."""
        with self.lock:
            held = [pid for pid, r in self.rows.items() if sid in r["here"]]
        self.marked.update(held)
        for home in self.logs.homes_of(sid):
            self.marked.add(os.path.basename(home))

    def mark_all(self):
        self.all = True

    def mark_emitted(self):
        """Every project with rows emitted (a pass: whatever moved unannounced)."""
        with self.lock:
            self.marked.update(self.rows)

    def flush(self, drain=False):
        """The marked projects' rows computed, and each that moved emitted;
        the first flush makes the producer ready. `drain`: the member layer
        drained first (an owner with no loop that drains)."""
        began = time.monotonic()
        if drain:
            self.logs.drain()
        if self.all:
            self.all = False
            marked = {os.path.basename(h) for h in self.logs.projects} | set(self.rows) | self.marked
        else:
            marked = self.marked
        self.marked = set()
        self.failed = set()
        for pid in sorted(marked):
            try:
                self._project(pid)
            except Exception as e:  # noqa: BLE001 — one project's failure is not the feed's; the next pass computes it
                log("the rows of %s could not be computed: %r" % (pid, e))
                self.marked.add(pid)
                self.failed.add(pid)   # a sync of it is not answered by this flush (Loop.feed_flush, Local.step)
        self.stats["ms"] += (time.monotonic() - began) * 1000
        if not self.ready.is_set():
            self.ready.set()

    def _project(self, pid):
        at = time.time()   # before the read: whoever leaves after it is newer than this (Plane.read_at)
        new = None
        if not sminos.is_channel_id(pid):
            home = os.path.join(self.projects_root, pid)
            info = self.logs.info(home)
            here = here_of(info) if info else {}
            if here:
                project = self.project_of(pid)
                if project is not None:
                    self.stats["computed"] += 1
                    view = self.members.view(project, drain=False)
                    members = {}
                    for m in view.members:
                        if m.local and m.session:
                            if not m.title:
                                m = m._replace(title=sminos.published_title(view.info.get(m.session)))
                            members[m.session] = wire_row(m)
                    left = {sid: sminos._ts_epoch((view.info[sid].get("latest") or {}).get("ts"))
                            for sid in here if sid not in members and sid in view.info}
                    new = {"members": members, "here": here, "left": left}
        with self.lock:
            old = self.rows.get(pid)
        if (old is None and new is None) or (old is not None and new is not None
                                             and {k: v for k, v in old.items() if k != "at"} == new):
            return
        if new is not None:
            new["at"] = at
        with self.lock:
            if new is None:
                self.rows.pop(pid, None)
            else:
                self.rows[pid] = new
            self.stats["rows"] += 1
            self._emit_locked({"t": "rows", "project": pid, "rows": new})

    def synced(self, sub, ident):
        """The answer to a sync, after the rows it made: to `sub` alone, in
        order behind them."""
        with self.lock:
            if sub in self.subs and not sub.put({"t": "synced", "id": ident}):
                self.subs.remove(sub)


class Subscriber:
    """A queue a producer puts into (any thread) and a reader takes from;
    past QUEUE_MAX it is dropped (put → False) and `dropped` set."""

    def __init__(self, wake=lambda: None, limit=QUEUE_MAX):
        self.q = collections.deque()
        self.cv = threading.Condition()
        self.wake = wake
        self.limit = limit
        self.dropped = False
        self.closed = False

    def put(self, msg):
        with self.cv:
            if self.closed or self.dropped:
                return False
            if len(self.q) >= self.limit:
                self.dropped = True
                self.q.clear()
                self.cv.notify_all()
                self.wake()
                return False
            self.q.append(msg)
            self.cv.notify_all()
        self.wake()
        return True

    def take(self):
        with self.cv:
            out = list(self.q)
            self.q.clear()
            return out

    def wait(self, timeout=None):
        with self.cv:
            if not self.q and not self.dropped and not self.closed:
                self.cv.wait(timeout)
            return list(self.q), self.dropped or self.closed

    def wait_take(self, timeout=None):
        """wait, and what it returns taken from the queue in the same critical
        section: a put after it stays for the next call."""
        with self.cv:
            if not self.q and not self.dropped and not self.closed:
                self.cv.wait(timeout)
            out = list(self.q)
            self.q.clear()
            return out, self.dropped or self.closed

    def close(self):
        with self.cv:
            self.closed = True
            self.cv.notify_all()


# ------------------------------------------------------------ the server, in `daemon run`


def peer_uid(conn):
    """The uid of the process at the other end of a Unix stream socket, or
    None where the platform does not say (Linux: SO_PEERCRED; macOS and the
    BSDs: getpeereid)."""
    try:
        if hasattr(socket, "SO_PEERCRED"):
            data = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            return struct.unpack("3i", data)[1]
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        uid, gid = ctypes.c_uint32(), ctypes.c_uint32()
        if libc.getpeereid(conn.fileno(), ctypes.byref(uid), ctypes.byref(gid)) == 0:
            return uid.value
    except (OSError, AttributeError, struct.error):
        pass
    return None


class Server:
    """`daemon/feed.sock`, made by `daemon run` before its uplink starts
    (bind), served once a producer is attached (attach) and ready, refused
    when none will be (refuse: the loop fell back to the tick). One thread
    accepts; each subscriber has one thread that reads its asks and one that
    writes its queue. `on_sync(sub, id, project)` is called on the reading
    thread for each `sync` (the loop takes it on its own thread)."""

    def __init__(self, home=None):
        self.path = sock_path(home)
        self.sock = None
        self.producer = None
        self.on_sync = None
        self.refused = None
        self.attached = threading.Event()
        self.closing = False
        self.conns = set()
        self.lock = threading.Lock()

    def bind(self):
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)   # owner-only from its creation: it streams records, folders and rows
        try:
            s.bind(self.path)
        except OSError:
            s.close()
            raise
        finally:
            os.umask(old)
        os.chmod(self.path, 0o600)
        s.listen(16)
        self.sock = s
        threading.Thread(target=self._accept, name="feed-accept", daemon=True).start()
        return self

    def attach(self, producer, on_sync):
        self.producer, self.on_sync = producer, on_sync
        self.attached.set()

    def refuse(self, why):
        self.refused = why
        self.attached.set()

    def close(self):
        self.closing = True
        self.attached.set()
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass
        try:
            os.unlink(self.path)
        except OSError:
            pass
        with self.lock:
            conns = list(self.conns)
        for c in conns:
            try:
                c.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _accept(self):
        while not self.closing:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                if self.closing:
                    return
                time.sleep(0.05)
                continue
            threading.Thread(target=self._serve, args=(conn,), name="feed-serve", daemon=True).start()

    @staticmethod
    def _send(conn, msg):
        conn.sendall((json.dumps(msg, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8"))

    def _serve(self, conn):
        with self.lock:
            self.conns.add(conn)
        sub = None
        try:
            uid = peer_uid(conn)
            if uid is not None and uid != os.getuid():
                self._send(conn, {"t": "refused", "why": "not this machine's user"})
                return
            f = conn.makefile("rb")
            line = f.readline(LINE_MAX)
            try:
                hello = json.loads(line)
            except ValueError:
                return
            if not isinstance(hello, dict) or hello.get("t") != "hello" or hello.get("v") != PROTOCOL:
                self._send(conn, {"t": "refused", "why": "protocol %d only" % PROTOCOL, "v": PROTOCOL})
                return
            self.attached.wait()
            if self.closing:
                return
            if self.refused is not None or self.producer is None:
                self._send(conn, {"t": "refused", "why": self.refused or "no projection"})
                return
            while not self.producer.ready.wait(1.0):
                if self.closing:
                    return
            sub = Subscriber()
            self.producer.subscribe(sub)
            threading.Thread(target=self._write, args=(conn, sub), name="feed-write", daemon=True).start()
            while True:
                line = f.readline(LINE_MAX)
                if not line:
                    return
                try:
                    ask = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ask, dict) and ask.get("t") == "sync" and self.on_sync is not None:
                    self.on_sync(sub, ask.get("id"), ask.get("project"))
        except OSError:
            pass
        finally:
            if sub is not None:
                self.producer.unsubscribe(sub)
                sub.close()
            with self.lock:
                self.conns.discard(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _write(self, conn, sub):
        try:
            while True:
                msgs, ended = sub.wait_take()
                if ended:
                    return
                if msgs:
                    data = b"".join((json.dumps(m, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
                                    for m in msgs)
                    conn.sendall(data)
        except OSError:
            pass
        finally:
            try:
                conn.shutdown(socket.SHUT_RDWR)   # a dropped subscriber's connection ends: its consumer rebaselines
            except OSError:
                pass


# ------------------------------------------------------------ the consumer, in the uplink


class Feed:
    """What the uplink holds of the projection, on its main thread: `live`
    ({session: record}), `rows` ({project id: rows object}), the epoch and
    generation it is at. `take()` applies what came since and says what it
    changed (Change). Filled by a Client (provider) or a Local (standalone)
    through its Subscriber `inbox`; `wake` asks the uplink's main thread to
    look."""

    def __init__(self, wake=lambda: None):
        self.wake = wake
        self.inbox = Subscriber(wake=lambda: self.wake())
        self.mode = None
        self.epoch = None
        self.gen = None
        self.live = {}
        self.rows = {}
        self.source = None       # the Client or the Local
        self.stats = {"baselines": 0, "gaps": 0, "epochs": 0, "deltas": 0, "touches": 0, "syncs": 0, "dropped": 0}
        self.syncs = 0
        self.homes = {}          # session → the projects whose rows hold it (session_projects)
        self.written = {}        # session → the projects a touch named a writer file of its own in, kept

    def _index(self, pid, old, new):
        """`homes` moved from a project's rows `old` to `new`."""
        for sid in _row_sessions(old) - _row_sessions(new):
            held = self.homes.get(sid)
            if held is not None:
                held.discard(pid)
                if not held:
                    del self.homes[sid]
        for sid in _row_sessions(new):
            self.homes.setdefault(sid, set()).add(pid)

    def _wrote(self, msg):
        sid = _own_touch(msg)
        if sid:
            self.written.setdefault(sid, set()).add(msg["project"])

    def session_projects(self, sid):
        """The ids of the projects whose logs may hold a membership event of
        the session's own (sminos.SESSION_HOMES's answer in the uplink, as
        the member layer's own_homes is daemon run's): those whose rows, as
        the feed gave them, hold it (`here`: it joined there from this
        machine; a member; a departure), every project a touch named a
        writer file of its own in since this feed began, and the same of
        what has come and is not taken yet; None before a baseline (every
        project is read). The rows are daemon run's member layer's, so a
        membership the layer has folded is here; a write it has not been
        told of yet is the window, as own_homes's, and a project that
        layer could not read gives no rows (an unstrict scan skips what it
        cannot read)."""
        if self.gen is None:
            return None
        out = set(self.homes.get(sid, ())) | self.written.get(sid, set())
        with self.inbox.cv:
            pending = list(self.inbox.q)
        for msg in pending:
            t = msg.get("t")
            if t == "rows" and sid in _row_sessions(msg.get("rows")):
                out.add(msg.get("project"))
            elif t == "touch" and _own_touch(msg) == sid:
                out.add(msg.get("project"))
            elif t == "baseline":
                for pid, rows in (msg.get("rows") or {}).items():
                    if sid in _row_sessions(rows):
                        out.add(pid)
        return {pid for pid in out if isinstance(pid, str)}

    def take(self):
        """What came since the last take, applied: a Change."""
        ch = Change()
        msgs = self.inbox.take()
        if self.inbox.dropped:
            # Past QUEUE_MAX untaken: what was queued is gone; a new baseline.
            self.stats["dropped"] += 1
            self.inbox = Subscriber(wake=lambda: self.wake())
            self.source.rebase(self.inbox, "the uplink fell behind its feed")
            return ch
        for msg in msgs:
            t = msg.get("t")
            if t == "baseline":
                self.stats["baselines"] += 1
                if self.epoch is not None and msg.get("epoch") != self.epoch:
                    self.stats["epochs"] += 1
                self.epoch, self.gen = msg.get("epoch"), msg.get("gen")
                self.live = dict(msg.get("live") or {})
                self.rows = dict(msg.get("rows") or {})
                self.homes = {}
                for pid, rows in self.rows.items():
                    self._index(pid, None, rows)
                ch.rebased = True
                continue
            if t == "synced":
                ch.synced.add(msg.get("id"))
                continue
            if t == "refused":
                ch.refused = msg.get("why") or "refused"
                continue
            if self.gen is None:
                continue   # before a baseline: its rows hold it
            if msg.get("gen") != self.gen + 1:
                self.stats["gaps"] += 1
                why = "a gap in the feed (%s after %s)" % (msg.get("gen"), self.gen)
                self.gen = None
                self.source.rebase(self.inbox, why)
                return ch
            self.gen = msg["gen"]
            self.stats["deltas"] += 1
            if t == "live":
                sid, rec = msg.get("sid"), msg.get("rec")
                if rec is None:
                    self.live.pop(sid, None)
                else:
                    self.live[sid] = rec
                ch.live.add(sid)
            elif t == "rows":
                pid, rows = msg.get("project"), msg.get("rows")
                self._index(pid, self.rows.get(pid), rows)
                if rows is None:
                    self.rows.pop(pid, None)
                else:
                    self.rows[pid] = rows
                ch.rows.add(pid)
            elif t == "touch":
                self.stats["touches"] += 1
                self._wrote(msg)
                ch.touches.append(msg)
        return ch

    def sync(self, project):
        """Ask for the project's rows as its files give them now: an id,
        answered by a `synced` of it in a later take (a standalone feed
        answers before it returns: its next take holds both)."""
        self.syncs += 1
        self.stats["syncs"] += 1
        self.source.sync(self.syncs, project)
        return self.syncs

    def close(self):
        if self.source is not None:
            self.source.close()


def _own_touch(msg):
    """The session a `touch` of a project's log names a writer file of its
    own of (`projects/<id>/log/<host>.<session>….jsonl`), or None."""
    path, pid = msg.get("path"), msg.get("project")
    if msg.get("cls") != "log" or not isinstance(path, str) or not isinstance(pid, str):
        return None
    parts = path.split("/")
    if len(parts) != 4 or parts[0] != "projects" or parts[1] != pid or parts[2] != "log":
        return None
    return sminos.sibling_module("sminos_members").file_session(parts[3])


def _row_sessions(rows):
    """The sessions a project's rows object names: its members, `here` and
    `left` (here holds them all as the producer writes it; each read)."""
    if not isinstance(rows, dict):
        return set()
    out = set()
    for k in ("members", "here", "left"):
        if isinstance(rows.get(k), dict):
            out.update(s for s in rows[k] if isinstance(s, str))
    return out


class Change:
    """What one take changed: `rebased` (a new baseline: every row and
    record may have moved), the sessions whose `live` moved, the projects
    whose `rows` did, the touches, the syncs answered, and `refused` when
    the provider refused."""

    def __init__(self):
        self.rebased = False
        self.live = set()
        self.rows = set()
        self.touches = []
        self.synced = set()
        self.refused = None

    def __bool__(self):
        return bool(self.rebased or self.live or self.rows or self.touches or self.synced or self.refused)


class Client:
    """The provider's socket, read on a thread of its own into the feed's
    inbox. A connection that ends, or a rebase asked for, is dialled again
    (REDIAL); `lost_since` says since when no connection has held."""

    def __init__(self, feed, path):
        self.feed, self.path = feed, path
        self.sock = None
        self.lock = threading.Lock()
        self.closing = False
        self.lost_since = None
        self.why = ""
        self.connects = 0
        self.thread = None

    def dial(self):
        """One connection, its hello said: the socket, or None (no provider)."""
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(self.path)
            s.sendall((json.dumps({"t": "hello", "v": PROTOCOL}) + "\n").encode())
        except OSError:
            s.close()
            return None
        return s

    def start(self, sock):
        self.sock = sock
        self.connects += 1
        self.thread = threading.Thread(target=self._run, name="feed-client", daemon=True)
        self.thread.start()

    def _read(self, sock, inbox):
        f = sock.makefile("rb")
        while True:
            line = f.readline(LINE_MAX)
            if not line:
                return "the provider closed the feed"
            try:
                msg = json.loads(line)
            except ValueError:
                return "a line that is no JSON"
            if not inbox.put(msg):
                return "rebased"

    def _run(self):
        sock, gap = self.sock, REDIAL[0]
        while not self.closing:
            inbox = self.feed.inbox
            why = "closed"
            if sock is not None:
                self.lost_since = None
                try:
                    why = self._read(sock, inbox)
                except OSError as e:
                    why = str(e)
                finally:
                    try:
                        sock.close()
                    except OSError:
                        pass
                sock = None
                if self.closing:
                    return
                self.why = why
                if self.lost_since is None:
                    self.lost_since = time.monotonic()
                self.feed.wake()
            time.sleep(gap)
            sock = self.dial()
            with self.lock:
                self.sock = sock
            if sock is None:
                gap = min(gap * 2, REDIAL[1])
            else:
                gap = REDIAL[0]
                self.connects += 1

    def rebase(self, inbox, why):
        """A new baseline: the connection closed, the reader dials again into
        `inbox` (the feed's, now)."""
        log("taking a new baseline: %s" % why)
        with self.lock:
            sock = self.sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def sync(self, ident, project):
        with self.lock:
            sock = self.sock
        if sock is None:
            return   # asked again by its waiter at its pace; the next baseline holds the rows as they are
        try:
            sock.sendall((json.dumps({"t": "sync", "id": ident, "project": project}) + "\n").encode())
        except OSError:
            pass

    def lost_for(self):
        return 0.0 if self.lost_since is None else time.monotonic() - self.lost_since

    def close(self):
        self.closing = True
        with self.lock:
            sock = self.sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Local:
    """A read-only projection of the uplink's own (standalone): the waiter
    thread (sminos_projection.Projection, its poke listener named `uplink`),
    the member layer, and a Producer whose owner thread is the uplink's main
    thread (`step`, called whenever the feed wakes it). No loop runs and
    nothing reconciles: the rows are the files' as they are."""

    def __init__(self, feed, home=None):
        import sminos_members as members_mod
        import sminos_projection as projection_mod
        self.feed = feed
        self.home = os.path.abspath(home or sminos.root())
        self.p = projection_mod.Projection(self.home, log=sminos.daemon_log, listener="uplink", status=False)
        self.members = members_mod.Members(self.p.logs)
        self.producer = Producer(None, self.p.logs, self.members, home=self.home)
        self.due = threading.Event()
        self.sub = None
        self.pending = []   # (sync id, project id, whether its read was whole) to answer after the next flush
        self.pending_sessions = set()   # sessions whose evidence moved (the waiter's; taken at the next step)
        self.everything = False         # a seat, thread, record or registration moved: every emitted project again
        self.lock = threading.Lock()

    def start(self, wait=READY_WAIT):
        self.p.start()
        if not self.p.ready.wait(wait) or self.p.failed:
            raise OSError("the uplink's own projection did not start: %s" % (self.p.failed or "not ready"))
        self.producer.sessions = self.p.sessions
        self.p.taps.append(self.producer.on_fact)
        self.p.taps.append(self._fact)
        self.p.nudge_taps.append(self.producer.on_nudge)
        self.p.delivered_taps.append(self.producer.on_delivered)
        self.p.sessions.subscribe(self._presence)
        self.p.logs.subscribe_log(self.producer.mark)
        self.p.owner = lambda item: self._due()
        for sid in self.p.sessions.live():
            self.producer.on_presence(sid)
        self.step()
        self.sub = self.feed.inbox
        self.producer.subscribe(self.sub)

    def _due(self):
        self.due.set()
        self.feed.wake()

    def _presence(self, sid):
        self.producer.on_presence(sid)
        with self.lock:
            self.pending_sessions.add(sid)
        self._due()

    def _fact(self, fact):
        if fact.cls in ("seat", "thread", "session-record", "config-dir", "project"):
            with self.lock:
                self.everything = True
        self._due()

    def step(self):
        """The owner thread's turn: what the waiter noted folded, the rows of
        what moved computed and emitted, the syncs asked answered."""
        if not self.due.is_set() and not self.pending and not self.producer.all:
            return
        self.due.clear()
        sminos.forget_caches()
        with self.lock:
            sids, self.pending_sessions = self.pending_sessions, set()
            everything, self.everything = self.everything, False
        for sid in sids:
            self.producer.mark_session(sid)
        if everything:
            self.producer.mark_emitted()
        self.producer.flush(drain=True)
        pending, self.pending = self.pending, []
        for ident, pid, whole in pending:
            if whole and pid not in self.producer.failed:
                self.producer.synced(self.sub, ident)
            # else unanswered: the consumer asks again after SYNC_WAIT, and waits meanwhile (E5: unread is no absence)

    def drain(self):
        """What the waiter noted folded now (a reader of the index between
        steps), the rows it moved emitted; on the owner thread."""
        self.p.logs.drain()
        if self.producer.marked:
            self.producer.flush()

    def sync(self, ident, project):
        p, whole = registered_strictly(project)
        if p is not None:
            whole = self.p.logs.sync(p) and whole
            self.producer.mark_pid(p.id)
        self.pending.append((ident, p.id if p is not None else None, whole))
        self.step()

    def backstop(self):
        """The uplink's backstop pass: every project's rows computed again."""
        self.producer.mark_all()
        self.step()

    def rebase(self, inbox, why):
        log("taking a new baseline of the uplink's own projection: %s" % why)
        self.producer.unsubscribe(self.sub)
        self.sub = inbox
        self.producer.subscribe(inbox)

    def lost_for(self):
        return 0.0

    def close(self):
        self.p.stop()


def connect(feed, home=None, wait=READY_WAIT, ended=lambda: False):
    """The uplink's feed, chosen once at its start: `daemon run`'s
    (provider) when its socket answers with a baseline within `wait`; else
    a projection of the uplink's own (standalone). The feed's mode says
    which; it holds its first baseline when this returns."""
    path = sock_path(home)
    client = Client(feed, path)
    sock = client.dial() if os.path.exists(path) else None
    if sock is not None:
        feed.source = client
        client.start(sock)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline and not ended():
            ch = feed.take()
            if ch.refused:
                log("the provider refused the uplink (%s): it runs on a projection of its own" % ch.refused)
                break
            if feed.gen is not None:
                feed.mode = "provider"
                return feed
            if client.lost_for() > LOST_AFTER:
                break
            time.sleep(0.02)
        else:
            if not ended():
                log("no baseline from the provider in %.0f s: the uplink runs on a projection of its own" % wait)
        client.close()
        feed.inbox = Subscriber(wake=lambda: feed.wake())
        feed.gen = feed.epoch = None
    local = Local(feed, home)
    feed.source = local
    local.start()
    feed.take()
    feed.mode = "standalone"
    return feed
