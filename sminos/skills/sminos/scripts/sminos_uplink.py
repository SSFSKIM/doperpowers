#!/usr/bin/env python3
"""sminos_uplink — the machine's connection to its endpoint (RL10, MAWS's
`mawsd`; DC4 of the desk, the frames O10's Interfaces §D).

`sminos daemon uplink` is its own process, which `daemon run` starts as a
child on a machine cut over to its endpoint (sminos_rl10: daemon/identity.json)
and restarts when it exits; at most one runs per $SMINOS_HOME
(`daemon/uplink.lock`), and it ends when its parent does (the parent names
itself at spawn, so one already gone at startup counts). It dials the
endpoint rl10.json names, says `hello`, keeps the identity the welcome gives
(sminos_rl10.welcomed), and reconnects with backoff while rl10.json names
an endpoint. Before the cutover no uplink runs: the endpoint is only probed
(cmd_probe), and a whole welcome cuts the machine over.

The threads: a reader that only reads the socket (sminos_rl10.Reader, no
sminos call) into a queue, so the socket is drained whatever the rest is
doing; one lane (SocketLane), a thread that writes in order what the main
thread queues on it — the log plane's frames (the connect's bundle,
uploads, outcomes, rejections, the machine's presence, every re-`hello`),
the session plane's, the members', the requests' and the RPC results — so
an endpoint slow to read stops neither the pump nor the reader; and the
process's main thread, which does every sminos call and never waits on
the network. sminos's per-invocation caches are module globals no second
thread may share, and a git phase of `daemon run`, a derivation, or this
process's own delivery never holds the reader up. The main thread takes
whatever is queued as one batch, then runs once (Link.step): a burst from
the endpoint costs one run, not one a frame. The lane's continuations come
back on the same queue and run there, in order: the socket is one ordered
stream with no per-frame answer, so a frame written is a frame taken.

**On the projection** (the events spec's M4, E4 and E8). The uplink
neither polls nor reconciles. It reads this machine's sessions and
members from `daemon run`'s feed (sminos_feed: a baseline, then gap-free
deltas, over daemon/feed.sock), or, with no provider at its start, from a
read-only projection of its own. Each run (Link.react) does only what the
feed's facts, the endpoint's frames and the deadlines due name (Wants):
a log that moved is that project's upload pass, a record that moved its
presence, a registration a scan. Work that could not finish (the lane's
window full, a member not out yet, a failure) stays owed per scope until
a run of it is clean, retried at a paced backoff and when the lane has
room (Link.defer, rerun); a new baseline and the backstop (backstop_every)
are a whole pass over the feed's rows and the files, never view_of. The
deadlines are the asks', the requests' and RPCs' retries, the warmer's
round, each bridge's probe (BRIDGE_RECHECK), the open subscriptions' pump
and the status file (daemon/uplink-status.json: the feed, the upload
window's deferrals, the reconciles counted, which stay 0). A provider lost
past sminos_feed.LOST_AFTER ends the uplink for its supervisor to start
again. With a provider, `daemon run` delivers what the uplink imports (its
append pokes); standalone, the uplink delivers it.

The endpoint sends the org's directory (`org`: every project of the org,
with its kind and whether it is retired, and every enrolled machine); the
uplink keeps it at daemon/org.json and registers every project of it it
does not know (root ""), so the machine follows every project of its org;
the frame's `locations` (this machine's declared folders and their stored
statements) and `complete` are kept in the same write, and each kept
`locations` is acknowledged `locations-kept {gen}` (keep_org, on_org).
A followed project with no folder here that the connection's complete
frames lack for LEAVE_AFTER_S of connected time leaves (Leaving): out of
hub_projects and the CLI's org scope until a frame lists it again.
On every connection, for every hub project of this machine's org known
here (hub_projects), the uplink sends `hello` with its vector — `follow`
when the machine has no checkout of it and no session in it, and again
whenever that changes — and, for a project it holds, its machine's
presence (DX4 `machine`), then uploads its own writers' suffix past the
endpoint's `have`, and from then on what they append; it follows `resend`,
says each `refused` in daemon.log, and imports what the endpoint sends
(sminos_hublog.py: each event checked before it enters the log, a refused
one reported up as `rejected`). Every archive period it says `hello` again
for each project it opened, so the answer — whether this machine writes
the project's git archive (sminos_archive.py) — is never older than a
period, even on a connection that never drops. The session plane
(sminos_plane.py) rides the same connection: each session's presence
after the `hello` and whenever it changes, and the endpoint's
subscriptions served as DX4 messages; a bridge's reader wakes the main
thread, so what it read goes up at once. The plane's transcripts and its
warmer are the process's, kept across connections: the builds the warmer
keeps current for the live members are saved under daemon/plane/ as they
grow and once more at the uplink's stop (STOP_SAVE_SECONDS at most), and
loaded by the next process, which sweeps the ones past their keep as it
starts. The machine's policy (sminos_policy) goes up in `machine` on every
connect and again whenever it changes; the requests the bridges raise and
settle go up as DX4 `raised` and `settled`, and the complete pending set
after every connect (sminos_requests); what delivery made of each event
from outside, as DX4 `delivery` (sminos_outcomes); and the RPCs the
endpoint forwards, checked, executed at most once, and answered as
`rpc-result` until `rpc-ack` (sminos_rpc). A write that fails, or a lane
holding more than SEND_QUEUE_MAX unsent, ends the connection, and the next
one redoes the handshake: what the handshake heals is marked sent when
queued (the vector's reach, a complete pending set, an RPC result), and
what it does not (the presence tombstone, rejections reported, outcomes
dropped, settlements and compaction messages) only once its frame is
written, in flight meanwhile. Frames larger than FRAME_LIMIT travel as
parts, both ways.

Everything a reconnect restates goes again after each welcome, closed by
`restated {}` once the whole of it is queued (Link.restated_due): the
endpoint then withdraws whatever session the restatement left out. The
endpoint's own frames down — its policy, its revocation set, its ask for
the machine's old desk key (`legacy-key?`, answered from hub.json), a
device's `query` and `tombstone` of an operation, and `spent`, a position
it refused for good, recorded as one refused here (HubLog.spend) — are
handled in the Link. Up the socket go `member` frames too (O12 M6,
Link.members): every session of this machine, in every project known here
whether the endpoint relays it or not (the endpoint decides a person's
words from them), the whole set after each welcome, then each one that
changed, and `{session, gone: true}` for one that left. A revocation set
from the endpoint marks every event owed here that a revoked signer signed
(Link.mark_revoked: never delivered, its outcome up). And a person's words
are delivered here alone, on the endpoint's verdict: each react's words pass
(Link.ask_words), behind its upload pass, asks `words?` about the first
owed event of each words-gated writer, naming the project whose log holds
it, and the `words` answer is carried out at once (on_words,
sminos.deliver_verdict). Where the welcome advertised `reach` (P5 O18
D3, D8) every peer push is delivered here alone too, on the endpoint's
answer: the same pass asks `reach?` about the first owed event of each
writer a push would hand over as a peer frame (sminos.reach_due), a
`peer` words verdict asks it again for its event, and a `deliver` is
carried out at once under a permit for that push alone
(sminos.deliver_reach); `refuse` settles `refused-reach` here, and no
answer leaves it owed. An endpoint rebuilding a lost policy cache asks
`snapshots?` of one project at a time, and each ask is answered with one
bounded page of the newest stored `joined` and `state` of each remote
session writer, plain and stream (on_snapshots, snapshot_page; O18 D7).
"""

import collections
import fcntl
import itertools
import json
import os
import queue
import re
import signal
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402
import sminos_archive as archive  # noqa: E402
import sminos_audience as audience  # noqa: E402
import sminos_codes as codes  # noqa: E402
import sminos_daemon as daemon  # noqa: E402
import sminos_feed as feed_mod  # noqa: E402
import sminos_hublog as hublog  # noqa: E402
import sminos_outcomes as outcomes  # noqa: E402
import sminos_plane as plane  # noqa: E402
import sminos_policy as policy  # noqa: E402
import sminos_profile as profile  # noqa: E402
import sminos_requests as requests  # noqa: E402
import sminos_rl10 as rl10  # noqa: E402
import sminos_rpc as rpc  # noqa: E402
import sminos_visibility as setters  # noqa: E402

BACKOFF_MAX = 60
POLL = 0.25               # how often an idle lane's thread looks up for the uplink's end
DRAIN_FRAMES = 1000       # what is queued is handled as one batch, then one react: at most this many items
DRAIN_FOR = 1.0           # or this long of handling, so a burst neither starves the react nor holds delivery
FRAME_LIMIT = 1 << 20     # every frame, either way, at most 1 MiB of UTF-8 a line; a larger one goes as parts
CHECKOUTS_EVERY = 10.0    # a machine presence drawn this long after its checkouts' last read reads them again
SEND_QUEUE_MAX = 16 << 20  # a lane holding more unsent than this: the endpoint is not taking frames, the connection ends
UPLOAD_AHEAD = 4 << 20    # an upload pass queues no more while the lane holds this much unsent
LANE_ENTRY = 256 * 1024    # RL10: the host and words passes queue lane entries of at most this many bytes
WORDS_WAIT = 10.0         # RL10: how long a `words?` waits for its verdict; past it, a failed attempt (O12 M6)
HEAR_AGAIN = 0.5          # s until a move heard while its own step was at work is looked at again
MOVE_ASK = 3.0            # s after a `moved` went up before the hub's `have` is asked for, which says whether it was taken
WORDS_EVERY = 10.0        # RL10: how often the words pass looks for owed words when nothing asked for one
REACH_WAIT = 10.0         # RL10: how long a `reach?` waits for its answer; past it, owed still, no attempt (P5 O18)
PRESS_WAIT = 10.0         # RL10: how long a `press?` waits for its answer; past it, owed still, nothing counted (H6)
SNAPSHOT_PAGE = 200       # RL10: a `snapshots` page carries at most this many events, in at most LANE_ENTRY bytes
SNAPSHOT_KINDS = ("joined", "state")
LOGS_KEEP = 60.0          # a log or host file read whole stays parsed for the passes after it at most about this long
LEAVE_AFTER_S = 86400     # the registry's §E.4: counted seconds before a followed project with no folder here leaves
LEAVE_STEP_MAX = 60.0     # a longer gap between two looks counts this much (Leaving)
LEAVE_SAVE_EVERY = 60.0   # how often a running count is written while it runs
# RL10: a file each words pass appends one line to ({at, wall, cpu, asks}), when set: the measurement
# O14's B2 gates the cutover on (sminos/tests/bench_scale.py run --rl10), and nothing else's
WORDS_TIMES = "SMINOS_WORDS_TIMES"

# On the projection (the events spec's M4: E4, E5, E8). The uplink waits on its feed, its sockets and its deadlines;
# no period above wakes it (WORDS_EVERY paces a channel request's retry and CHECKOUTS_EVERY a presence's reads).
FOLLOWUPS = 3             # reacts a react's own asks run at once, in a row, before they wait RETRY_FIRST
ASK_FIRST, ASK_MOST = 5.0, 40.0   # an ask whose push was held back is made again after the first, doubling up to the last
FAIL_FIRST, FAIL_MOST = 1.0, 10.0   # push failed before hand-over, often while the bridge is still starting
RETRY_FIRST = 0.5         # an owed scope runs again after this, doubling while it stays unclean, up to the backstop
SUBS_EVERY = POLL         # while a desk subscription is open, it is pumped at least this often (its own timers)
SYNC_WAIT = 5.0           # s a fresh read of a project's members (a subscribe, an RPC's check) waits for the feed
STATUS_FILE = "uplink-status.json"   # under daemon/: the uplink's mode, its feed, its window and its reconciliations
NUDGE_QUIET = 0.5         # a nudge naming nothing that no specific fact accounts for within this long, either side,
#                           is a fan-out (an older copy's write the daemon's writer pass finds comes as a fact well in it)
FANOUT_EVERY = 1.0        # the nudges' fan-outs at most this often: a burst of them costs one
STATUS_SLACK = 0.05        # s early a status wake may be and still write (write_status)
STATUS_EVERY = 1.0        # written at most this often, when what it says moved


def backstop_every():
    """The uplink's backstop pass (E5, E6): SMINOS_SWEEP_EVERY as the
    daemon's coverage pass reads it (60 s), never past LEAVE_STEP_MAX, so
    the leaving counts, which a look advances by at most that, lose no
    connected time."""
    try:
        v = float(os.environ.get("SMINOS_SWEEP_EVERY") or 60.0)
    except ValueError:
        v = 60.0
    return min(v if v > 0 else 60.0, LEAVE_STEP_MAX)


def status_path():
    return daemon.daemon_path(STATUS_FILE)


class Wants:
    """What a react runs, as the feed, the frames and the deadlines asked
    for it: `whole` (every pass over everything: a baseline, a welcome, the
    backstop); `scan` (the hub projects looked over: a registration or the
    org's directory moved); `projects` (each one's upload pass: uploads,
    outcomes, notices, host messages); `presence` (each one's sessions'
    presence); `members` (the member frames); `machine` (the machine's
    presence and each project's follow; `checkouts` read again); `words`
    (each project's words and reach asks; `words_all` every project's);
    `warm` (the warmer handed the live members)."""

    def __init__(self):
        self.whole = self.scan = self.members = self.machine = self.checkouts = self.words_all = self.warm = False
        self.projects, self.presence, self.words = set(), set(), set()

    def everything(self):
        self.whole = self.scan = self.members = self.machine = self.checkouts = self.words_all = self.warm = True

    def any(self):
        return bool(self.whole or self.scan or self.members or self.machine or self.checkouts or self.words_all
                    or self.warm or self.projects or self.presence or self.words)


class Watch(threading.Thread):
    """The uplink's own small waiter (sminos_waiter), on a thread of its
    own: its parent's exit (the uplink ends with its `daemon run`, at once
    rather than at a poll) and each open desk subscription's transcript
    (a row appended is pumped at once). `files` is set from the main
    thread (want); hints are told through `tell(kind, path)`."""

    def __init__(self, parent, tell):
        super().__init__(name="uplink-watch", daemon=True)
        import sminos_waiter as waiter_mod
        self.w = waiter_mod.Waiter()
        self.parent = parent
        self.tell = tell
        self.lock = threading.Lock()
        self.wanted = set()
        self.closing = False

    def want(self, paths):
        with self.lock:
            if set(paths) == self.wanted:
                return
            self.wanted = set(paths)
        self.w.wake()

    def run(self):
        held = set()
        # inotify reports a file through its directory's watch (sminos_waiter: watch_file is a no-op there): the
        # wanted files' directories are watched, and only a wanted file's event, or its creation or replacement
        # by name, is told. kqueue watches each file itself.
        by_dir = not self.w.files_need_watch
        try:
            if self.parent and not self.w.watch_pid(self.parent):
                self.tell("parent", None)
            while not self.closing:
                with self.lock:
                    wanted = set(self.wanted)
                targets = {os.path.dirname(p) for p in wanted} if by_dir else wanted
                for path in held - targets:
                    self.w.unwatch(path)
                for path in targets - held:
                    try:
                        (self.w.watch_dir if by_dir else self.w.watch_file)(path)
                    except OSError:
                        pass
                held = {p for p in targets if self.w.watching(p)}
                for kind, a, name in self.w.wait(None):
                    if kind == "pid" and a == self.parent:
                        self.tell("parent", None)
                    elif by_dir:
                        if kind == "gone":
                            held.discard(a)
                        elif kind == "file" and a in wanted:
                            self.tell("file", a)
                        elif kind == "dir" and name and os.path.join(a, name) in wanted:
                            self.tell("file", os.path.join(a, name))
                    elif kind in ("file", "gone"):
                        if kind == "gone":
                            held.discard(a)
                        self.tell("file", a)
        except Exception as e:  # noqa: BLE001 — the uplink goes on without it, its subscriptions at their pace
            log("its watch stopped: %r" % e)
        finally:
            self.w.close()

    def close(self):
        self.closing = True
        self.w.wake()


def legacy_key_path():
    """hub.json, as `legacy-key?` reads it: its `org` and DX1 `key`, nothing
    else (Link.on_legacy_key). No enrollment and no credential."""
    return daemon.daemon_path("hub.json")


def log(line):
    sminos.daemon_log("uplink: " + line)


# ------------------------------------------------------------- frames on the wire


def wire_text(frame):
    """A frame's JSON text, one line. A string UTF-8 cannot carry (a lone
    surrogate a lying hub sent, echoed in a report) is written escaped."""
    text = json.dumps(frame, ensure_ascii=False, separators=(",", ":"))
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        text = json.dumps(frame, separators=(",", ":"))
    return text


def escaped_size(ch):
    """The UTF-8 bytes a character of a frame's text takes once that text is
    a JSON string itself (a part's `data`)."""
    c = ord(ch)
    if ch in ('"', "\\"):
        return 2
    if c < 0x20:
        return 6
    if c < 0x80:
        return 1
    if c < 0x800:
        return 2
    return 4 if c > 0xFFFF else 3


def to_wire(frame, limit=FRAME_LIMIT):
    """The lines a frame travels as: its JSON text when within `limit`
    bytes, else `part` frames, each a slice of that text (parts.ts's toWire;
    a Python str holds whole code points, so no slice splits a pair)."""
    text = wire_text(frame)
    if len(text.encode("utf-8")) <= limit:
        return [text]
    pid = codes.b64url(os.urandom(codes.NONCE_BYTES))
    budget = limit - len(wire_text({"t": "part", "id": pid, "index": 999999999, "count": 999999999, "data": ""}))
    slices, start, used = [], 0, 0
    for i, ch in enumerate(text):
        cost = escaped_size(ch)
        if used + cost > budget:
            slices.append(text[start:i])
            start, used = i, 0
        used += cost
    slices.append(text[start:])
    return [wire_text({"t": "part", "id": pid, "index": i, "count": len(slices), "data": data})
            for i, data in enumerate(slices)]


class Parts:
    """Joins `part` sets (parts.ts's PartAssembler): `add` returns the whole
    frame once its set is complete, in whatever order its parts came, and
    None before; ValueError for a malformed part."""

    def __init__(self):
        self.sets = {}

    def add(self, part):
        pid, index, count, data = part.get("id"), part.get("index"), part.get("count"), part.get("data")
        if not (isinstance(pid, str) and isinstance(data, str) and type(index) is int and type(count) is int
                and 0 <= index < count):
            raise ValueError("a malformed part")
        held = self.sets.setdefault(pid, {"count": count, "slices": {}})
        if held["count"] != count:
            raise ValueError("a part whose count differs within its set")
        held["slices"][index] = data
        if len(held["slices"]) < count:
            return None
        del self.sets[pid]
        return codes.loads("".join(held["slices"][i] for i in range(count)))


class EndStream(Exception):
    """This stream is done with: the next one starts over with `hello`."""


class NotDelivered(EndStream):
    """A frame not written to the endpoint: nothing queued may be taken as landed."""


class FeedLost(EndStream):
    """The projection's feed is gone for good (its provider refused it, or
    stayed away past LOST_AFTER): the uplink ends, and the supervisor's
    restart chooses its feed again."""


class Stopping(EndStream):
    """The uplink is ending (SIGTERM, or its daemon is gone) while it writes."""


# ------------------------------------------------------------- frames by project


def project_of(frame):
    """The project a frame up is of, when it says (a session message's, a
    pending set's, an RPC result's); else None."""
    pid = frame.get("project")
    if not isinstance(pid, str) and isinstance(frame.get("message"), dict):
        pid = frame["message"].get("project")
    return pid if isinstance(pid, str) else None


def by_project(frames):
    """The frames as runs of one project each, in the order each project
    first comes, each run in its own order."""
    runs = {}
    for frame in frames:
        runs.setdefault(project_of(frame), []).append(frame)
    return list(runs.values())


# ------------------------------------------------------------- RL10's lane

BULK_OWNERSHIP = threading.Lock()   # search batches must not queue a short, interactive check behind them
OWNERSHIP = threading.Lock()   # held while one `ownership?` is read (Link.on_ownership)


class SocketLane(threading.Thread):
    """RL10's one lane: a thread that writes, in FIFO order, what the main
    thread queues (`send`) on the endpoint's socket. The socket is one ordered
    stream with no per-frame answer, so a frame written is taken: once an
    entry's lines are written, ("sent", [then, ...]) goes on the transport's
    items for the main loop to run. A write that fails, or more than
    SEND_QUEUE_MAX unsent, ends the lane: ("closed", NotDelivered) is put
    once, and the connection ends."""

    def __init__(self, conn, put, ended):
        super().__init__(name="uplink-rl10-lane", daemon=True)
        self.conn, self.put = conn, put
        self.closing = threading.Event()
        self.ended = lambda: ended() or self.closing.is_set()
        self.cv = threading.Condition()
        self.entries = collections.deque()   # (bytes, then or None), in the order they go
        self.unsent = 0
        self.state = "idle"                  # idle | writing | closed

    def send(self, frames, then=None):
        data = b"".join(line.encode("utf-8") + b"\n" for frame in frames for line in to_wire(frame))
        with self.cv:
            if self.state == "closed":
                return
            self.entries.append((data, then))
            self.unsent += len(data)
            over = self.unsent > SEND_QUEUE_MAX
            self.cv.notify()
        if over:
            self.close()
            raise NotDelivered("the RL10 lane holds more than %d MiB unsent: the endpoint is not taking frames"
                               % (SEND_QUEUE_MAX >> 20))

    def posting(self):
        return self.state == "writing"

    def queued(self):
        return self.unsent

    def close(self):
        self.closing.set()
        with self.cv:
            self.state = "closed"
            self.entries.clear()
            self.unsent = 0
            self.cv.notify()

    def run(self):
        while True:
            with self.cv:
                while not self.entries and self.state != "closed" and not self.ended():
                    self.cv.wait(POLL)
                if self.state == "closed" or self.ended():
                    self.state = "closed"
                    return
                taken = list(self.entries)
                self.entries.clear()
                size = sum(len(data) for data, _ in taken)
                self.state = "writing"
            try:
                self.conn.write(b"".join(data for data, _ in taken))
            except OSError as e:
                with self.cv:
                    closed, self.state = self.state == "closed" or self.ended(), "closed"
                    self.entries.clear()
                    self.unsent = 0
                if not closed:
                    self.put(("closed", NotDelivered("a write to the endpoint failed: %s"
                                                     % (" ".join(str(e).split()) or type(e).__name__))))
                return
            with self.cv:
                self.unsent -= size
                if self.state == "writing":
                    self.state = "idle"
            thens = [then for _, then in taken if then is not None]
            if thens:
                self.put(("sent", thens))


class SocketTransport:
    """RL10's transport for a Link: the endpoint's connection, read by
    sminos_rl10's Reader onto `items` (the welcome already read is put first),
    and written by one SocketLane, made at the welcome. `number` counts the
    process's connections: the Link's generation."""

    numbers = itertools.count(1)

    def __init__(self, conn, welcome, ended):
        self.conn, self.ended = conn, ended
        self.number = next(self.numbers)
        self.reader = rl10.Reader(conn)
        self.items = self.reader.items
        self.items.put(("frame", "welcome", json.dumps(welcome), time.time()))
        self.lane_ = None

    def start(self):
        self.reader.start()

    def lane(self):
        if self.lane_ is not None:
            self.lane_.close()
        self.lane_ = SocketLane(self.conn, self.items.put, self.ended)
        self.lane_.start()
        return self.lane_

    def close(self):
        if self.lane_ is not None:
            self.lane_.close()
        self.conn.close()


# ------------------------------------------------------------- the projects


def hub_projects(cred):
    """{project id: project} of every project known here registered as one of
    this machine's org's (its project.json's hub names the org), rooted or
    not, but those the org's directory marks retired and those that have
    left this machine (sminos.has_left, Leaving). Whether a root's .smns
    still names the project decides only whether this machine holds or
    follows it (Link.holds): the org's directory, not a checkout's file, says
    which projects exist, and a .smns edit on one checkout must not strand the
    retirements it causes. The projects of this machine's declared
    locations are registered first, rooted there (sminos.register_declared),
    so a folder declared a moment ago is held before any session runs in
    it. A channel's log is among them (sminos.known_logs): a channel the
    org's directory lists is opened as every log is, `follow` unless a
    thread of this machine is in it (Link.unfollowed)."""
    sminos.register_declared()
    out = {}
    for p in sminos.known_logs():
        if p.id in out or sminos.not_carried(p, cred["org"]):
            continue
        fresh = sminos.resolve_project(p.root) if p.root and not sminos.read_refused(p.root) \
            and os.path.isdir(p.root) else None
        out[p.id] = fresh if fresh is not None and fresh.id == p.id else p
    return out


def register_own(cred):
    """This machine's own project registered here (project.json), so it is
    hello'ed on every stream whether or not the hub has listed it yet — the
    hello is what registers it at a hub this machine enrolled at before
    machine projects existed."""
    sminos.project_path(sminos.machine_project(cred["org"], cred["machine"]), "log")


def frame_locations(frame):
    """An org frame's `locations` (the registry's §D: {gen, at}) when it
    carries one sminos can keep, else None: a frame without one, or with
    one of another shape, keeps the locations held."""
    locs = frame.get("locations")
    if isinstance(locs, dict) and type(locs.get("gen")) is int and locs["gen"] >= 0 \
            and isinstance(locs.get("at"), list):
        return locs
    return None


def held_locations(path):
    """The `locations` the org file at `path` holds, as kept; None for none
    (no file, one that cannot be read, or one with none)."""
    try:
        d = sminos.json_at(path)
    except (OSError, ValueError):
        return None
    return d.get("locations") if isinstance(d, dict) and isinstance(d.get("locations"), dict) else None


def keep_org(frame, cred):
    """The hub's `org` frame kept at daemon/org.json (its projects and
    machines, and when it came), and every project it names that is not
    retired and not known here registered as a followed one: the five fields
    project_path writes, root "", the hub the enrollment's (a channel's,
    one an older copy registered with no hub too: register_listed_channel).
    The registry's
    `locations` and `complete` (§D, §E.3) are kept in the same atomic write,
    under those keys as the frame carries them: a frame with `locations`
    replaces the held ones whole, one without keeps them, and `complete` is
    the frame's alone (absent where it says none). Whether the frame was one
    to keep."""
    projects, machines = frame.get("projects"), frame.get("machines")
    if not (isinstance(projects, list) and isinstance(machines, list)):
        return False
    projects = [p for p in projects if isinstance(p, dict) and isinstance(p.get("id"), str)
                and sminos.valid_name(p["id"]) and isinstance(p.get("name"), str) and p["name"].strip()
                and "\n" not in p["name"] and p.get("kind") in ("hub", "machine") and isinstance(p.get("retired"), bool)]
    machines = [m for m in machines if isinstance(m, dict) and isinstance(m.get("name"), str) and m["name"]
                and isinstance(m.get("online"), bool) and (m.get("seen") is None or isinstance(m.get("seen"), str))]
    path = sminos.org_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    org = {"projects": projects, "machines": machines, "at": sminos.now(ms=True)}
    if isinstance(frame.get("hub_connected"), bool):
        org["hub_connected"] = frame["hub_connected"]
    if isinstance(frame.get("complete"), bool):
        org["complete"] = frame["complete"]
    if isinstance(frame.get("hub_takes_moved"), bool):
        org["hub_takes_moved"] = frame["hub_takes_moved"]   # the session move's X1: this frame's word alone
    locations = frame_locations(frame)
    if locations is None:
        locations = held_locations(path)
    if locations is not None:
        org["locations"] = locations
    # Durable before on_org acknowledges it: the endpoint releases a person's
    # act on the ack, so a crash must not take back what it was told is kept.
    sminos.write_json(path, org, durable=True)
    hub = {"url": cred["hub"], "org": cred["org"]}
    for p in projects:
        if not p["retired"]:
            register = sminos.register_listed_channel if sminos.is_channel_id(p["id"]) else sminos.register_if_absent
            register(sminos.make_project(p["id"], p["name"], "", "", hub))
    sminos.forget_caches()
    return True


def hub_project(pid, cred):
    """The project a frame names, when this machine knows it and its .smns
    names a hub of this machine's org; else None."""
    if not (isinstance(pid, str) and sminos.valid_name(pid)):
        return None
    return hub_projects(cred).get(pid)


def leave_clock():
    """The clock Leaving counts by (tests replace it): monotonic seconds."""
    return time.monotonic()


class Leaving:
    """Leaving a project (the project registry's §E.4): for each followed
    project with no folder here (Link.may_leave), a count of seconds that
    runs only while this connection's last org frame is complete and lacks
    the project. It stands still while disconnected (no Link, or one before
    its first frame), under a frame that is incomplete or says nothing of
    `complete`, and over any gap between two looks longer than
    LEAVE_STEP_MAX (a machine asleep, a loop stalled: time the uplink did
    not see is not counted). A frame's time is when the reader took it, not
    when it was handled, and a connection's end counts nothing past the
    last look. A frame that lists the project sets it to zero and takes it
    out of the kept set; at LEAVE_AFTER_S it enters the set, which
    hub_projects and sminos.org_scope read (sminos.has_left), and one that
    left and has a folder or a session here again leaves the set. Both live
    in daemon/leaving.json, so they survive a restart: written durably at
    each change to the set or by a frame, and every LEAVE_SAVE_EVERY while a
    count runs; a write lost to a crash loses counted time, never adds
    it."""

    def __init__(self, clock=None):
        self.clock = clock
        kept = sminos.leaving_kept()
        self.counted = kept["counted"]   # project id → seconds counted
        self.left = set(kept["left"])
        self.listed = None        # the ids this connection's last org frame listed; None before one
        self.complete = False     # whether that frame said `complete: true`
        self.eligible = set()     # the projects the last scan found may leave (Link.may_leave)
        self.counting = set()     # those whose count runs now
        self.since = None         # up to when the counts were advanced (the clock's), None while none runs
        self.dirty = False
        self.owed = False         # a write something waits on failed: tried again at every scan until one is kept
        self.unsaid = set()       # departures and returns made since the last kept write, (pid, "gone"|"back")
        self.saved = self.now()

    def now(self):
        return (self.clock or leave_clock)()

    def advance(self, at=None):
        """The time up to `at` (now by default) added to every running
        count. An `at` before the last advance takes back what was added past
        it: a frame taken by the reader at `at` ended the old state there."""
        at = self.now() if at is None else at
        if self.since is not None and self.counting:
            step = min(at - self.since, LEAVE_STEP_MAX)
            if step != 0:
                for pid in self.counting:
                    self.counted[pid] = max(self.counted.get(pid, 0.0) + step, 0.0)
                self.dirty = True
        self.since = at

    def recount(self):
        self.counting = self.eligible - self.listed - self.left if self.complete and self.listed is not None else set()

    def frame(self, listed, complete, ago=0.0):
        """This connection's org frame, taken by the reader `ago` seconds
        before now: the time before it counted under the one before, each
        project it lists at zero and out of the set. Whether what it changed
        is kept (False: owed, written again at each scan until it is)."""
        self.advance(self.now() - max(ago, 0.0))
        for pid in listed:
            if self.counted.pop(pid, None) is not None or pid in self.left:
                self.left.discard(pid)
                self.dirty = True
        self.listed, self.complete = set(listed), complete is True
        self.recount()   # from `at` on, under this frame
        if self.dirty:
            self.owed = not self.save()
        return not self.owed

    def scan(self, eligible, stays, at=None):
        """A scan's look, up to `at` (now by default; the receipt of a frame
        not handled yet, Link.unread): `eligible` the projects that may leave
        now, and `stays(pid)` whether a project that left, or has a count, is
        one the rule no longer reaches (a folder or a session of it here
        now): it comes back, its count dropped. (the ids that left at this
        look, the ids that came back), each only once a write has kept it:
        memory is the truth, and a write that fails (before its rename or
        after it, the directory's sync) is owed and tried again at each look,
        what it carries reported by the first look whose write succeeds.
        Whatever the file held meanwhile, that write makes it memory's."""
        self.advance(at)
        self.eligible = set(eligible)
        back = []
        for pid in sorted((self.left | set(self.counted)) - self.eligible):
            if stays(pid):
                if pid in self.left:
                    back.append(pid)
                self.left.discard(pid)
                self.counted.pop(pid, None)
                self.dirty = True
        self.recount()
        gone = sorted(pid for pid in self.counting if self.counted.get(pid, 0.0) >= LEAVE_AFTER_S)
        for pid in gone:
            self.left.add(pid)
            self.counted.pop(pid, None)
        self.counting -= set(gone)
        self.unsaid |= {(pid, "gone") for pid in gone} | {(pid, "back") for pid in back}
        if self.unsaid or self.owed or (self.dirty and self.now() - self.saved >= LEAVE_SAVE_EVERY):
            self.owed = not self.save()
            if self.owed:
                return [], []
        said, self.unsaid = self.unsaid, set()
        return (sorted(pid for pid, what in said if what == "gone" and pid in self.left),
                sorted(pid for pid, what in said if what == "back" and pid not in self.left))

    def ended(self):
        """The connection's end: the counts still from the last look on."""
        self.listed, self.complete, self.counting, self.since = None, False, set(), None
        if self.dirty:
            self.save()

    def save(self):
        """daemon/leaving.json written durably; whether it was."""
        self.dirty = True
        try:
            sminos.write_json(sminos.leaving_path(), {"counted": dict(sorted(self.counted.items())),
                                                      "left": sorted(self.left)}, durable=True)
        except OSError as e:
            log("the leaving counts could not be kept (%s): tried again at the next scan" % e)
            return False
        self.dirty = False
        self.saved = self.now()
        sminos._LEFT.clear()   # this process's next has_left reads the set as written
        return True


def _snapshot_index(events):
    """{writer: {kind: its newest stored event}} of SNAPSHOT_KINDS, for every
    writer of a session (sminos.writer_session: plain and stream), and each
    `moved` of it under its seq: the moves of a session are a chain, which
    its last link alone does not tell (X1)."""
    out = {}
    for e in events:
        if e["kind"] == "moved" and sminos.writer_session(e["writer"]):
            out.setdefault(e["writer"], {})[e["seq"]] = e
        if e["kind"] in SNAPSHOT_KINDS and sminos.writer_session(e["writer"]):
            held = out.setdefault(e["writer"], {})
            if e["kind"] not in held or e["seq"] > held[e["kind"]]["seq"]:
                held[e["kind"]] = e
    return out


def snapshot_page(hl, after=None, moved=False):
    """(events, next): one `snapshots` page of a project (O18 D7, Interfaces
    §B), the newest stored `joined` and `state` of each remote session
    writer (not this machine's under any of its names, HubLog.is_own), in
    writer order past `after` (the last writer of the page before), each as
    stored less `verified`, as `words?` sends one. A page holds whole
    writers, at most SNAPSHOT_PAGE events in at most LANE_ENTRY bytes (and
    at least one writer); `next` is its last writer while any remain, else
    None. Read from the merged log the readers keep (log_memo), so a
    rebuild's pages scan the log once while no file of it moves. `moved`
    (the welcome listed it): every stored `moved` too, this machine's own
    among them but those the hub withheld, whose session stayed bound."""
    events = sminos._store_whole(hl.project, "log", shared=True)[1]
    index = sminos.log_memo(events, "snapshots", _snapshot_index)
    withheld = hl.withheld() if moved and any(hl.is_own(w) for w in index) else {}

    def of(w):
        """The writer's events a page carries: {kind or seq: event}."""
        return {k: e for k, e in index[w].items() if (moved if type(k) is int else not hl.is_own(w))
                and not (type(k) is int and hl.is_own(w) and k in withheld.get(w, ()))}
    index = {w: these for w in index if not (isinstance(after, str) and w <= after) and (these := of(w))}
    writers = sorted(index)
    page, size = [], 1024   # room for the frame around them: its id, project and cursor
    for i, w in enumerate(writers):
        these = [{k: v for k, v in e.items() if k != "verified"}
                 for e in sorted(index[w].values(), key=lambda e: e["seq"])]
        n = sum(len(json.dumps(e, ensure_ascii=False).encode("utf-8")) + 1 for e in these)
        if page and (len(page) + len(these) > SNAPSHOT_PAGE or size + n > LANE_ENTRY):
            return page, writers[i - 1]
        page += these
        size += n
    return page, None


def writer_files(project, sid):
    """The stat keys of the session's writer files in the project's log (its
    plain writer and its audience streams): a negative answer about its
    membership (members_before's `unlisted`) holds only while these stand,
    so a join written since is looked for again, whatever told of it first."""
    out = []
    try:
        with os.scandir(os.path.join(project.home, "log")) as it:
            for entry in it:
                if sid in entry.name and entry.name.endswith(".jsonl"):
                    try:
                        st = entry.stat()
                        out.append((entry.name, st.st_ino, st.st_size, st.st_mtime_ns))
                    except OSError:
                        out.append((entry.name, None))
    except OSError:
        return None   # unreadable: no answer stands on it (members_before never takes None as standing)
    return tuple(sorted(out))


def joined_dirs(here):
    """The directories a project's sessions joined from here, in order, as
    the plane's read holds them ({session: cwd}, Plane.here): what of that
    read the machine presence's checkouts are drawn from
    (policy.known_checkouts). None for a project not read."""
    return None if here is None else tuple(dict.fromkeys(here.values()))


def drawn_from(pid, here):
    """What a project's checkouts are drawn from beside the plane's read:
    its joined_dirs and the locations of it this machine declared, so a
    declaration made or withdrawn is drawn at the next scan."""
    return joined_dirs(here), tuple(loc.path for loc in sminos.declared_here(pid))


# ------------------------------------------------------------- one stream


def member_frame(pid, m, launch=None, visibility=False, channels=()):
    """RL10's `member` for a local member's row (Plane.member_rows): its record's
    provenance and ownership (sminos.session_record; the defaults, `@machine`
    and a terminal origin, with no principal or inference, while it has
    none; its spawner as published), the lane — B when its controller says so, or when no controller
    is set yet and the engine host launched it (origin `maws`), else A —
    what the row says of it, and `launch`, the launch its bridge names (O12
    M7: what a remote action's context is fenced to), absent with no bridge.
    `visibility` (the endpoint's welcome advertised `access`, P5 O18 D9):
    the record's `access`, `shares` and `policyRev` too, the defaults where
    it says nothing (sminos_audience.policy_of); an older endpoint rejects a
    whole frame on a share grade it does not know, so none is sent to it.
    `principal` and `inference` cross because the endpoint is this machine;
    they never ride a log event. `channels` (CH1, §7): the thread's declared
    set, as the frame's last key, a list, for a lane A member and only when
    it is not empty, so a thread in none is sent today's frame; `project`
    stays the thread's own, never a channel."""
    rec = m.record or {}
    # The endpoint signs this origin into the session's events' attestation, and takes a spawner whose audience it
    # does not know as the whole org's: so the spawner goes as the session's `joined` publishes it, withheld where
    # its audience is not known to hold the session's (sminos.published_spawn). Its machine stays here.
    origin = sminos.published_spawn(m.session, rec)["origin"] if isinstance(rec.get("origin"), dict) \
        else dict(sminos.DEFAULT_ORIGIN)
    frame = {"t": "member", "session": m.session, "alias": m.alias, "project": pid,
             "lane": sminos.records_module().lane_of(m.record), "state": m.state}
    if m.title:
        frame["title"] = m.title
    frame["cwd"] = m.cwd
    if m.worktree:
        frame["worktree"] = m.worktree
    if launch is not None:
        frame["launch"] = launch
    frame["owners"] = list(rec["owners"]) if isinstance(rec.get("owners"), list) else list(sminos.DEFAULT_OWNERS)
    frame["ownersProof"] = list(rec["ownersProof"]) if isinstance(rec.get("ownersProof"), list) else []
    frame["origin"] = origin
    for key in ("principal", "inference", "controller"):
        if rec.get(key) is not None:
            frame[key] = rec[key]
    if visibility:
        frame["access"], frame["shares"], frame["policyRev"] = audience.policy_of(rec)
    if channels and frame["lane"] == "A":
        frame["channels"] = list(channels)
    return frame


class Here:
    """What the uplink knows of this machine, as an RPC's checks ask it
    (sminos_rpc), on the main thread."""

    def __init__(self, link):
        self.link = link

    def project(self, pid):
        """An RPC's project: none for a channel's id (CH1), which MAWS's app
        lists among a machine's projects until it has a channel view."""
        return None if sminos.is_channel_id(pid) else hub_project(pid, self.link.cred)

    def has_session(self, project, sid):
        plane_ = self.link.plane
        if sid not in plane_.here.get(project.id, {}):
            plane_.read_now(project)
        return sid in plane_.here.get(project.id, {})

    def record(self, sid):
        plane_ = self.link.plane
        return plane_.live.get(sid) if plane_.running(sid) else None

    def can_send(self, press, launch):
        """The worker waits only for its own link. A cut leaves no message
        to be picked up on another one. The pump alone reads member rows."""
        link = self.link
        key = os.urandom(16).hex()
        answer = queue.Queue()
        pid, sid = press["project"], press["args"]["session"]

        def current():
            row = link.plane.member_rows.get(pid, {}).get(sid)
            if row is None or sminos.under_move(sid) or policy.read_only():
                return None
            frame = link.fresh_frame(pid, row)
            if not frame or frame.get("lane") != "A":
                return None
            # A new bridge can answer /status before the plane has opened
            # its stream. Its launch is the one the command will fence to.
            return {**frame, "launch": launch}

        def ask():
            member = current()
            if not member:
                answer.put(False)
                return
            def allowed(ok):
                latest = current() if ok else None
                # Alias, state, title and working directory may have
                # changed as it came up; only the authority must match.
                fields = ("lane", "project", "owners", "ownersProof", "shares", "access", "policyRev", "controller")
                answer.put(bool(latest) and all(latest.get(k) == member.get(k) for k in fields))

            link.waking[key] = allowed
            link.send_members([member])
            link.session_lane.send([{"t": "wake?", "id": key, "opId": press["opId"], "nonce": press["nonce"],
                                     "session": sid, "launch": launch}])

        items = link.transport.items
        items.put(("sent", [ask]))
        try:
            return answer.get(timeout=10)
        except queue.Empty:
            items.put(("sent", [lambda: link.waking.pop(key, None)]))
            raise rpc.Refused("unavailable", "the endpoint did not confirm the right to send")

    def checkouts(self, project):
        plane_ = self.link.plane
        # The feed's rows say who joined from here (none: an explicit empty map), read after a sync of the
        # project: known_checkouts never reads a view (E1).
        plane_.read_now(project)
        return policy.known_checkouts(project, plane_.here.get(project.id) or {})


# CH1: (channel id, request id) → (the thread answered, when heard, monotonic): Link.hear_answers, kept across
# connections for the uplink process's life.
ANSWERS_HEARD = {}


class Link:
    """One connection's conversation with the endpoint (RL10). Frames down
    are dispatched by `t`: the log plane's here, the session plane's to
    `self.plane`, the RPCs to `self.rpcs`, and the endpoint's own (its
    policy, revocations, verdicts, asks). Frames up go on the connection's
    one SocketLane (`log_lane` and `session_lane` name it both): the log
    plane's — the connect's bundle, uploads, delivery outcomes, rejections,
    the machine's presence and every re-`hello` — and the session plane's,
    the members', the requests' and the RPC results. A write that fails ends
    the connection: the next one redoes the handshake, which is idempotent,
    rather than assume anything landed. So a mark the handshake heals is
    placed when its frames are queued; one it does not — the presence
    tombstone, rejections reported, outcomes dropped — in the continuation
    that runs once the frame carrying them is written, its producer not
    taking the same again meanwhile (`reporting`, `delivering`); settlements
    and compaction messages, in flight from `sending`, leave their outbox in
    that continuation. A continuation clears its in-flight flags whatever
    its local writes meet; a write that fails is kept and done on a later
    pass (settle_marks), so a disk error never holds the network back.
    `wake` asks the main thread for a react now."""

    hear_again = None   # when (monotonic) hear_moves looks again at one whose own step was at work

    def __init__(self, cred, logs, ended=lambda: False, wake=lambda: None, bridges=None, reqs=None, rpcs=None,
                 warmer=None, *, transport, feed, words_index=None, watch=None):
        self.cred = cred
        self.ended = ended
        self.smns_seen = {}   # project id → ((its registered root, its .smns's stat key), why not carried): withdrawn()
        self.reg_seen = {}    # project id → (its project.json's stat key, the registration): withdrawn()
        self.verdicts = {}    # project id → (project.json, .smns or None, their stat keys, the verdict): withdrawn()
        self.transport = transport   # the endpoint's socket (SocketTransport), whose one lane carries everything
        self.policy_asked = None  # RL10: the policy-set last sent on this connection, until the endpoint's `policy`
        self.revoked_whole = False  # RL10: the next revocation set is the welcome's, kept whole
        self.revoked_due = False  # RL10: a revocation set was kept that the owed events have not been marked by
        self.members_sent = {}    # RL10: session → the `member` frame last sent on this connection
        self.frames = {}          # RL10: session → (what its frame was built from, the frame or None, the record
                                  # when it names a spawner): fresh_frame
        self.visibility = False   # RL10: the endpoint's welcome advertised `access` (P5 O18 D9): member frames carry it
        self.takes_ledger = False    # RL10: the welcome listed `ledger-name`: a name learned late is sent on its own
        self.serves_channels = False  # RL10: the welcome listed `channels` (CH1, §7): a thread's frame carries its set
        self.takes_moved = False  # RL10: it advertised `moved` (the session move's X1): its snapshots carry them
        self.move_asks = {}       # a session that left this machine → [when (monotonic) its project's `have` is asked
        #                           for again, the s until the one after] (confirm_moves)
        self.reach = False        # RL10: it advertised `reach` (P5 O18 D3): every peer push here waits for its answer
        self.press = False        # RL10: its own welcome listed `press` (H6's G5): a reply is asked about here alone
        self.press_said = set()   # H6: what the press pass said once in daemon.log (a reply that waits, and why)
        self.members_unsent = set()   # RL10: the sessions whose frame is due and not yet queued (publish_members)
        self.member_known = {}    # RL10: project id → project, every project known here as last listed (members)
        self.transitions_failing = ""   # complete_transitions' failure as last said
        self.unlisted = {}        # RL10: (project id, session) a writer named and its rows did not → its writer files
                                  # then (writer_files): the answer stands only while they have not moved
        self.asks = {}            # RL10: a `words?` or `reach?` id → what it asked (ask_words), until answered or due
        self.asked = {}           # RL10: (project id, session, writer) → the id of its one ask out, of either kind;
        #                           a channel's request's under its event_key (CH1's M7: ask_requests)
        self.reach_silent = set()  # RL10: the asked keys whose `reach?` went unanswered, said once in daemon.log
        self.requests_failing = {}  # CH1: channel id → the failure of its requests' pass as last said (ask_requests)
        self.request_words = {}     # CH1: a request's event_key → (the endpoint's word, its binding): ask_requests'
        self.ask_retry = {}         # an ask's key → when (monotonic) it may be made again, its last push held back,
        self.ask_waits = {}         # stream → (head writer, sequence, retry interval) (answered)
        self.request_retry = {}     # CH1: a request's event_key → when (monotonic) it may be asked again
        self.words_kept = {}        # CH2's M6: a kept word's word_key → until when (monotonic) it is good: its event
        #                             is asked about nothing more meanwhile (ask_messages); forgotten at the deadline
        self.message_silent = set()  # CH2's M6: a channel's message whose ask went unanswered, said once in daemon.log
        self.words_due = True     # RL10: the words pass runs at the next react
        self.restating = False    # RL10: this connection's welcome began a restatement not closed by `restated` yet
        self.restate_scanned = False  # RL10: a whole scan (every hub project opened) ran since the welcome
        self.members_whole = False    # RL10: the whole member set was queued since the welcome
        self.logs = logs          # project id → HubLog, kept across streams
        self.generation = None
        self.opened = set()       # the projects `hello`ed on this stream
        self.channels = set()     # the channels' logs among them (CH1), decided once, as each is opened: the passes
        #                           read this set and ask no log's id again, so a machine holding no channel
        #                           pays nothing per pass for channels (the holder's ruling on their idle cost)
        self.parts = Parts()
        self.next_confirm = 0.0   # when the opened projects are `hello`ed again (sminos_archive)
        self.passed = set()
        self.received = None      # when the reader took the frame being dispatched (epoch s), when known
        self.failing = self.plane_failing = ""
        self.plane = plane.Plane(cred["machine"], wake, bridges, warmer=warmer)   # the warmer kept across streams
        self.requests = reqs or requests.Requests(cred["machine"])  # kept across streams by the uplink
        self.requests.wake = wake
        self.rpcs = rpcs or rpc.Rpcs(cred["machine"])  # kept across streams by the uplink
        self.rpcs.wake = wake
        self.waking = {}    # wake? id → this connection’s waiting worker
        self.machine_sent = {}    # project id → the `machine` body last posted on this stream
        self.next_checkouts = 0.0
        self.own = sminos.machine_project_id(cred["org"], cred["machine"])  # always held: its strays are its members
        self.follows = {}         # project id → whether its last `hello` on this stream said `follow`
        self.checkouts = {}       # project id → whether it had a known checkout here when last read
        self.checkouts_from = {}  # project id → the drawn_from its checkouts were last drawn from (draw_machine)
        self.imported = {}        # project id → HubLog: imports not yet delivered (deliver_imports)
        self.log_lane = self.session_lane = None  # the stream's senders, from its welcome on
        self.reporting = collections.Counter()   # project id → frames of its rejections not yet written
        self.delivering = set()   # project ids whose delivery outcomes are in a frame not yet written
        self.unrecorded = {}      # project id → rejections the hub took, their record not yet written
        self.undropped = {}       # project id → (outbox, lines) the hub took, their drop not yet done
        self.unsettled = {}       # (project id, what) → the failure last said (settle_marks)
        self.host_queued = {}     # RL10: project id → {writer: seq} of host events queued on this connection
        self.host_owed = {}       # RL10: project id → {(writer, seq): event} of an open's resend not queued yet
        self.leaving = Leaving()  # the registry's §E.4: the counts and the set, as daemon/leaving.json keeps them
        self.ack_owed = None      # the gen of a frame whose leaving write failed: acknowledged once it is kept
        # The projection (the events spec's M4): the feed (sminos_feed.Feed) is kept across connections; the
        # plane's maps are its rows and records (Plane.feed_rows).
        self.feed = feed
        self.words_index = words_index   # a member layer the words and reach passes read owed events from (E3)
        self.watch = watch               # the uplink's Watch: its subscriptions' transcripts
        self.want = Wants()              # what the next react runs (take_feed, the frames, the deadlines)
        self.fates = sminos.fate_module().Book(log, self.ask_have)   # what became of messages (sminos_fate)
        self.owed = {}            # scope → {"tries", "at" (monotonic)}: dirty until a run of it is clean (E5)
        self.deferred_now = set()   # the scopes this react left undone (defer)
        self.credit = False       # a write of the lane was taken since the last react: what waited for room runs
        self.socks_held = None    # the bridges' sockets as last listed; None: listed again (a bridge-sock fact)
        self.sync_asked = {}      # project id → (the feed's sync id, when asked, {the sessions missed}): members_before's
        self.synced_at = {}       # project id → {the sessions its answered sync was asked for}   fresh read
        self.logs_let_go = time.monotonic()   # when the logs read whole were last let go of (LOGS_KEEP)
        self.next_backstop = 0.0  # monotonic: the whole pass (backstop_every), the first at once
        self.figures = collections.Counter()   # reacts, backstops, rebases, deferrals; in the status file
        self.window = {"deferrals": 0, "waiting": set(), "since": None, "lastDeferred": None, "lastDrained": None}
        self.status_said = None
        self.status_at = 0.0
        self.followups = 0        # reacts in a row run at once for what the one before asked (wait_for)
        self.warm_owed = False    # the warmer was handed the members and its round has not begun since
        self.nudge_at = None      # monotonic: a nudge naming nothing, not accounted for yet (nudged)
        self.specific_at = -1e9   # monotonic: the last specific fact the feed told
        self.fanout_at = -1e9     # monotonic: the last fan-out of a nudge
        self.plane.fresh = self.sync_now
        self.fed_rows(None)
        self.handlers = {"welcome": self.on_welcome, "have": self.on_have,
                         "events": self.on_events, "resend": self.on_resend, "refused": self.on_refused,
                         "part": self.on_part, "subscribe": self.on_subscribe, "unsubscribe": self.on_unsubscribe,
                         "rows": self.on_rows, "diff": self.on_diff, "output": self.on_output, "read": self.on_read,
                         "rpc": self.on_rpc, "wake": self.on_wake,
                         "rpc-ack": self.on_rpc_ack, "org": self.on_org,
                         # The endpoint's own (RL10, O10 Interfaces §D): its policy, its revocations, its ask
                         # for the machine's old desk key, a device's query and tombstone, the verdicts on words
                         # and reach, the positions it spent, an audience change and a snapshots ask.
                         "policy": self.on_policy, "revoked": self.on_revoked,
                         "legacy-key?": self.on_legacy_key, "query": self.on_query,
                         "tombstone": self.on_tombstone, "words": self.on_words, "reach": self.on_reach,
                         "press": self.on_press,
                         "spent": self.on_spent, "audience": self.on_audience,
                         "snapshots?": self.on_snapshots, "ownership?": self.on_ownership,
                         "ownerships?": self.on_ownership}

    def post_session(self, messages):
        if messages:
            self.session_lane.send([plane.frame(m) for m in messages])

    def ran(self, thens):
        """A lane's ("sent", thens): the continuations of what it wrote, in
        order. One that fails is that frame's failure, not the
        connection's. On the projection, room on the lane: what waited for
        it runs at the next react."""
        self.credit = True
        for then in thens:
            try:
                then()
            except EndStream:
                raise
            except (Exception, SystemExit) as e:  # noqa: BLE001 — as a frame handler's
                log("the continuation of a write failed: %r" % e)

    def close_lanes(self):
        """Whether a lane was writing as they closed."""
        lanes = [lane for lane in (self.log_lane, self.session_lane) if lane is not None]
        posting = any(lane.posting() for lane in lanes)
        for lane in lanes:
            lane.close()
        self.log_lane = self.session_lane = None
        return posting

    def close(self):
        if self.close_lanes() and self.ended():
            log("the uplink is ending during a write: the connection is closed")
        self.leaving.ended()
        self.plane.close()

    def dispatch(self, frame, stream):
        t = frame.get("t") if isinstance(frame, dict) else None
        if t not in ("events", "part", "org"):
            # Whatever this frame does comes after what the events before it
            # imported reached their members, as the frames came.
            self.deliver_imports()
        handler = self.handlers.get(t)
        if handler is None:
            if t not in self.passed:
                self.passed.add(t)
                log("%r frames are not handled here yet: passed by" % (t,))
            return
        try:
            handler(frame, stream)
        except EndStream:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — one frame's failure is not the stream's
            log("handling a %r frame failed: %r" % (t, e))
        if isinstance(frame.get("project"), str):
            # What the frame changed of the project (its have, a refusal, a position spent, an import, a resend)
            # is followed by its passes at the next react, whatever the handler asked for itself.
            self.want.projects.add(frame["project"])
            self.want.words.add(frame["project"])

    def log_of(self, pid, known=None):
        """The HubLog of a project known here as a hub project of this org, or None."""
        project = (known or {}).get(pid) or hub_project(pid, self.cred)
        if project is None:
            return None
        hl = self.logs.get(pid)
        if hl is None:
            hl = self.logs[pid] = hublog.HubLog(project, self.cred)
        hl.project = project
        return hl

    # ---------------------------------------------------- frames down

    def on_welcome(self, frame, stream):
        self.generation = self.transport.number
        self.opened.clear()
        self.channels.clear()
        self.machine_sent.clear()
        self.follows.clear()
        self.checkouts.clear()
        self.checkouts_from.clear()
        for hl in self.logs.values():
            hl.reset()
        self.plane.close()
        self.requests.reset()
        self.rpcs.reset()
        sminos.forget_caches()   # a new stream's first scan reads the machine as it is now
        self.next_confirm = time.time() + archive.archive_every()
        self.close_lanes()
        self.reporting.clear()
        self.delivering.clear()
        self.members_sent = {}
        self.members_unsent = set()
        self.asks.clear()         # an ask is answered on its own connection, or never
        self.asked.clear()
        self.reach_silent.clear()
        self.words_due = True
        self.host_queued.clear()
        self.host_owed.clear()
        self.restating = True
        self.restate_scanned = self.members_whole = False
        self.log_lane = self.session_lane = self.transport.lane()
        self.want.everything()   # everything again on this connection (react)
        log("connected to the endpoint (RL10, local-only) as %s (connection %d)"
            % (self.cred["machine"], self.generation))
        self.welcomed_rl10(frame)

    # ---------------------------------------------------- RL10's own frames down

    def welcomed_rl10(self, frame):
        """What an RL10 welcome carries beside the identity (kept before the
        Link was made, sminos_rl10.welcomed): the endpoint's policy, and the
        revocation set when it rides on the welcome; the set that follows
        is kept whole either way."""
        self.policy_asked = None
        self.revoked_whole = True
        # What the endpoint can do beyond RL10's major (OX1): with `access`, member frames carry the sessions'
        # visibility and the CLI's writers choose audience streams (P5 O18 D9), from the capabilities kept here.
        caps = frame.get("capabilities")
        caps = [c for c in caps if isinstance(c, str)] if isinstance(caps, list) else []
        self.visibility = "access" in caps
        self.reach = "reach" in caps
        self.press = "press" in caps   # this link's own, never the kept file's, which can be an earlier link's (G5)
        self.serves_channels = "channels" in caps
        self.takes_moved = "moved" in caps
        self.takes_ledger = "ledger-name" in caps
        self.plane.states = "conversation" in caps
        try:
            audience.keep_capabilities(caps)
        except OSError as e:
            log("the endpoint's capabilities could not be kept (%s): this machine's writers read the last kept" % e)
        if isinstance(frame.get("revoked"), dict):
            self.on_revoked(frame["revoked"], None)
        self.on_policy(frame.get("policy"), None, welcome=True)

    def on_policy(self, frame, _stream, welcome=False):
        """The endpoint's policy, which is the machine's: kept in
        daemon/policy.json, the file deliver_next and the RPCs' admission
        read. A welcome's is not taken over a change made here since the
        endpoint's last word (`sminos daemon policy` while it was away),
        which goes up as policy-set instead and settles on its answer."""
        got = policy.endpoint_policy(frame)
        if got is None:
            if not welcome or frame is not None:
                log("a policy from the endpoint that is no policy: ignored")
            return
        if welcome and policy.unsent_change():
            self.sync_policy()
            return
        self.policy_asked = None
        policy.take_endpoint(got)
        self.next_checkouts = 0.0   # the presence's policy goes again (machine_presence)
        self.want.machine = True

    def sync_policy(self):
        """A change made here (`sminos daemon policy`) that the endpoint has
        not answered, sent up as policy-set with the fields that differ,
        once a connection unless it changes again."""
        change = policy.unsent_change()
        if change and change != self.policy_asked:
            self.policy_asked = change
            self.session_lane.send([{"t": "policy-set", **change}])
            log("the machine's policy changed here: asked the endpoint for %s" % json.dumps(change, sort_keys=True))

    def on_revoked(self, frame, _stream):
        """The endpoint's revocation set, kept in daemon/revoked.json: whole
        the first after a welcome, merged into after that (sminos_rl10);
        the owed events it names are marked at the next react (mark_revoked),
        once the members' rows are read."""
        whole, self.revoked_whole = self.revoked_whole, False
        if rl10.keep_revoked(frame, whole):
            self.revoked_due = True
            self.want.members = True   # mark_revoked reads the rows: run at the next react

    def on_words(self, frame, _stream):
        """The endpoint's verdict on a `words?` (O12 M6), carried out at once
        (sminos.deliver_verdict: still the writer's first owed, its signer
        not revoked since), and the writer's next owed event asked at the next
        tick. An answer to no ask held here — one that expired and was asked
        again, one a revocation dropped — is no answer; one naming no verdict
        consumes nothing: its ask stays held, as if no reply had come, and its
        deadline counts it a failed attempt, as silence is (expire_asks), at
        WORDS_WAIT's pace, never at the reply's speed. Where the endpoint
        decides reach (P5 O18 D8) a `peer` verdict delivers nothing yet: the
        push it calls for asks `reach?` about the same event first
        (ask_peer), and the admission of the words never stands for it. On
        a channel's ask (CH2's M6) the verdict is kept in a file and carried
        out by the daemon (keep_channel_word): nothing is pushed here."""
        pre = self.asks.get(frame.get("id")) if isinstance(frame.get("id"), str) else None
        if pre is not None and pre.get("t", "words?") == "words?" and frame.get("verdict") not in sminos.WORDS_VERDICTS:
            log("the endpoint's answer on %s in %s names no verdict (%r): no answer, counted at its deadline"
                % (sminos.event_ref(pre["event"]), pre["project"].name, frame.get("verdict")))
            return
        held = self.held_ask(frame, "words?")
        if held is None:
            return
        verdict = frame.get("verdict")
        if verdict == "peer" and self.reach:
            self.ask_peer(held)
            return
        if held.get("channel"):
            self.keep_channel_word(frame["id"], held, "words", verdict)   # CH2's M6: kept, the daemon carries it out
            return
        self.answered(held, sminos.deliver_verdict(held["project"], held["member"], held["event"], verdict,
                                                   log=self.delivery_log(held["project"], held["member"].session)))

    def held_ask(self, frame, kind):
        """The ask of this kind an answer names, no longer held (its key's
        ask out cleared, and the next pass due); None for an answer to no ask
        of this kind held here — one past its deadline, one a revocation
        dropped — which is no answer. A channel's (CH2's M6) dispatched past
        its deadline, before expire_asks has run, is none either: its ask is
        dropped, and the event, still owed, is asked afresh (as a channel's
        request's answer is, request_answered)."""
        ask = frame.get("id")
        held = self.asks.get(ask) if isinstance(ask, str) else None
        if held is None or held.get("t", "words?") != kind:
            return None
        del self.asks[ask]
        self.asked.pop(held["key"], None)
        self.words_soon(getattr(held.get("project"), "id", None))
        if held.get("channel") and time.monotonic() > held["deadline"]:
            return None
        return held

    def ask_peer(self, held):
        """A `peer` words verdict's push asked about first (P5 O18 D8: each
        push asks `reach?`, whatever admitted it before): the same event,
        remembered as the words pass's, under a new id. With the lane full
        nothing is asked now, and the event, still owed, is asked `words?`
        again by a later pass. A session that stopped while its words were
        asked about, and that this machine now holds (M3: queue_asks drops
        it), is asked nothing more: the event stays owed until a process of it
        takes it. A channel's event of this machine's own writers is asked
        about only once its position has gone up on this stream (HubLog.sent,
        as ask_messages asks it first): after a resend rewound it, nothing
        is asked now, and a later pass asks it again once its upload is on
        the lane."""
        if self.session_lane.queued() >= UPLOAD_AHEAD:
            return
        e, project = held["event"], held["project"]
        hl = self.logs.get(project.id) if held.get("channel") else None
        if hl is not None and hl.own(e["writer"]) and e["seq"] > hl.sent.get(e["writer"], 0):
            return
        ask = os.urandom(12).hex()
        if held.get("channel"):   # a channel's (CH2's M6): the thread, the session and the reach it was asked for
            whom, session = {"channel": True, "owing": held["owing"]}, held["owing"].session
        else:
            whom, session = {"member": held["member"]}, held["member"].session
        self.queue_asks([(ask, {"key": held["key"], "project": project, "event": e, "t": "reach?", "words": "peer",
                                **whom},
                          {"t": "reach?", "id": ask, "project": project.id, "session": session,
                           "event": {k: v for k, v in e.items() if k != "verified"}})])

    def on_reach(self, frame, _stream):
        """The endpoint's answer on a `reach?` (P5 O18 D3), carried out at
        once (sminos.deliver_reach: still the writer's first owed, the same
        body): `deliver` the push it was asked for, under a permit for that
        push alone; `refuse` settled `refused-reach` here, with no outcome
        back. An answer to no ask held here is no answer: the event stays
        owed, asked again under a new id, no attempt counted. One naming
        neither, a message's or a channel's request's, consumes nothing: its
        ask stays held, as if no reply had come, and is asked again at its
        deadline, the ordinary timer, never at the reply's speed (the
        frontier's second review, C8, A11's rule). On a channel's message
        (CH2's M6) either verdict is kept in a file and carried out by the
        daemon (keep_channel_word): nothing is pushed here."""
        pre = self.asks.get(frame.get("id")) if isinstance(frame.get("id"), str) else None
        if pre is not None and pre.get("t") == "reach?" and frame.get("verdict") not in sminos.REACH_VERDICTS:
            log("the endpoint's answer on the reach of %s in %s names no verdict (%r): no answer, asked again at its "
                "deadline" % (sminos.event_ref(pre["event"]), pre["project"].name, frame.get("verdict")))
            return
        held = self.held_ask(frame, "reach?")
        if held is None:
            return
        self.reach_silent.discard(held["key"])
        verdict = frame.get("verdict")
        if "request" in held:
            self.request_answered(held, verdict)
            return
        reason = frame.get("reason")
        reason = reason if isinstance(reason, str) and re.fullmatch(r"[a-z][a-z-]{0,39}", reason) else None
        if held.get("channel"):
            self.keep_channel_word(frame["id"], held, "reach", verdict, reason)   # CH2's M6: the daemon carries it
            return
        self.answered(held, sminos.deliver_reach(held["project"], held["member"], held["event"], verdict, reason,
                                                 log=self.delivery_log(held["project"], held["member"].session)))

    def on_press(self, frame, _stream):
        """The endpoint's word on a `press?` (H6's §4), carried out at once (sminos.deliver_reply: the reply asked
        about, still owed and its session's first, and nothing else). An answer to no ask held here is no answer,
        nor one dispatched past its ask's deadline before the expiry pass dropped it (the ask is then dropped and
        made again); one naming no verdict consumes nothing: its ask stays held, as if no answer had come, and is asked again
        at its deadline, which counts nothing (expire_asks, G11)."""
        pre = self.asks.get(frame.get("id")) if isinstance(frame.get("id"), str) else None
        if pre is not None and pre.get("t") == "press?" and frame.get("verdict") not in sminos.WORDS_VERDICTS:
            log("the endpoint's answer on reply %s names no verdict (%r): no answer, asked again at its deadline"
                % (pre["reply"], frame.get("verdict")))
            return
        held = self.held_ask(frame, "press?")
        if held is None:
            return
        if time.monotonic() > held["deadline"]:
            return   # past its deadline, before expire_asks ran: no answer; asked again, nothing counted (G11)
        self.press_said.discard(("silent", held["reply"]))
        # The word is for the event asked about, by its identity, never for whatever its key names now (a key
        # forgotten and published again while the ask was out is another reply).
        outcome = sminos.deliver_reply(held["reply"], frame["verdict"],
                                       asked=(held["event"]["writer"], held["event"]["seq"]))
        self.answered(held, outcome)

    def request_answered(self, held, verdict):
        """The endpoint's word on a channel's request (CH1's M7, §6), whichever
        it is, kept under the event it was asked about and the binding it was
        asked for (the session and its reach_token) for the pass that carries
        requests (ask_requests, which held_ask marked due): the receive loop
        waits on no store, finisher or delivery lock. That pass hands it to
        the channel's carry_due once: it answers that event and no other
        request, whatever id another carries, and a binding that no longer
        holds under the record's lock records nothing (pending `moved`). One
        past its REACH_WAIT is none."""
        if time.monotonic() > held["deadline"]:
            return
        self.request_words[held["key"]] = (verdict, held["request"])

    def on_audience(self, frame, _stream):
        """The endpoint's word on one session's audience (P5 O18 D7): its
        owners, its members (none: listed) and policyRev, kept in
        daemon/audiences.json for the CLI's writers (sminos_audience). A
        frame that is no such frame is said and passed by. A local session's
        policy change pending at its policyRev (sminos_visibility) is
        completed around it: its `unlisted` notice before the audience is
        kept, so nothing goes under the new stream ahead of it, its snapshot
        after."""
        try:
            written = setters.notice_before(frame, self.visibility_project)
            if written is not None and written.id in self.logs:
                self.logs[written.id].undraw()   # drawn afresh, the notice's writer first (complete_transitions)
        except (Exception, SystemExit) as e:  # noqa: BLE001 — the next react's completion tries again
            log("the unlisted notice of session %r could not be written (%r): tried again"
                % (str(frame.get("session"))[:40], e))
        sid = frame.get("session")
        before = audience.entry_of(sid)
        try:
            taken = audience.keep_audience(frame)
        except OSError as e:
            log("an audience frame could not be kept (%s): the writers read the last kept" % e)
            return
        if not taken:
            log("an audience frame from the endpoint that is none (session %r): passed by"
                % (str(frame.get("session"))[:40],))
            return
        if audience.entry_of(sid) != before:
            self.fates.moved(sid)
        self.complete_transitions({sid})
        if any(held[2] is not None for held in self.frames.values()):
            # A member whose record names a spawner publishes what the spawner's audience lets it name
            # (fresh_frame reads it again at each publish): the member set looked at now, not at a later fact.
            self.want.members = True

    def visibility_project(self, sid):
        """The project a local session's policy change is told in: the one
        its member frame named, else the first whose rows hold it; None for
        a session that is no member here now."""
        pid = (self.members_sent.get(sid) or {}).get("project")
        if pid is None:
            pid = next((p for p, rows in sorted(self.plane.member_rows.items()) if sid in rows), None)
        if pid is None:
            return None
        return self.member_known.get(pid) or (self.logs[pid].project if pid in self.logs else None)

    def complete_transitions(self, sessions=None):
        """The pending policy changes whose audience the endpoint gave
        written (sminos_visibility.complete), what they wrote uploaded on
        the next pass; a failure said once while it holds, and tried again
        at the next react.

        Each completed session's project has its upload drawn afresh
        (HubLog.undraw): a draw suspended between frames was sorted before
        the notice's writer existed and reads a writer's file only when it
        reaches it, so it could carry the snapshot, under a stream that
        already had events, ahead of the notice. A failure drops every
        project's draw: what it wrote is not known."""
        done = []
        try:
            try:
                # A snapshot is for a joined session. Reading the view to
                # make it must not itself rejoin one awaiting this audience:
                # that is the daemon's guarded append, not a second snapshot.
                with sminos.no_reconcile():
                    done = setters.complete(self.visibility_project, sessions)
            except setters.TransitionFailed as e:
                done = e.done
                raise
            self.transitions_failing = ""
        except (Exception, SystemExit) as e:  # noqa: BLE001
            for hl in self.logs.values():
                hl.undraw()
            if repr(e) != self.transitions_failing:
                self.transitions_failing = repr(e)
                log("a policy change's notice and snapshot could not be written (%r): tried again" % e)
        for sid in done:
            project = self.visibility_project(sid)
            if project is not None and project.id in self.logs:
                self.logs[project.id].undraw()
        if done:
            self.upload_soon()

    def on_snapshots(self, frame, _stream):
        """RL10's `snapshots? {id, project, after?}` (O18 D7): the endpoint
        rebuilding a lost policy cache, one project at a time, page after
        page, answered `snapshots {id, project, events, next, done}` with
        the page past `after` (snapshot_page), `done` on the project's last.
        A project that is no hub project of this org known here has none: one
        page, empty and done, said in daemon.log; so has a channel's log, a
        log with no member (CH1, §7: an older copy's `joined` there is no
        snapshot of one). sminos carries what it stored; the endpoint
        verifies each again before taking it."""
        ask, pid = frame.get("id"), frame.get("project")
        if not isinstance(ask, str):
            log("a snapshots? with no id (%r): not answered" % (ask,))
            return
        hl = self.logs[pid] if isinstance(pid, str) and pid in self.opened else self.log_of(pid)
        if hl is None:
            log("snapshots? for project %r, which is no hub project of org %s known here: answered with none"
                % (pid, self.cred["org"]))
            events, after = [], None
        elif sminos.is_channel_id(pid):
            events, after = [], None
        else:
            events, after = snapshot_page(hl, frame.get("after"), self.takes_moved)
        self.session_lane.send([{"t": "snapshots", "id": ask, "project": pid, "events": events, "next": after,
                                 "done": after is None}])

    def on_ownership(self, frame, _stream):
        """RL10's `ownership? {id, session}`: what this machine holds of whose
        one engine session is (sminos_records.ownership), answered `ownership
        {id, session, ...}` as it is at that moment. The endpoint asks
        before it lets anyone read what an ended session left, and asks
        again before it sends. A search can ask `ownerships? {id, sessions}`
        for a group: `held` by session and whether there are other stores.
        Each kind reads one ask at a time, off the main thread: it opens
        a file for each thread this machine ever had. The
        main thread sends it, on the connection that asked."""
        ask, sid = frame.get("id"), frame.get("session")
        batch = frame.get("t") == "ownerships?"
        sessions = frame.get("sessions") if batch else [sid]
        if not (isinstance(ask, str) and isinstance(sessions, list) and 1 <= len(sessions) <= 1000
                and all(isinstance(s, str) and sminos.UUID_RE.fullmatch(s) for s in sessions)):
            log("an ownership? with no id or for no session (%r, %r): not answered" % (ask, sid))
            return
        lane, items = self.session_lane, self.transport.items

        def run():
            try:
                with BULK_OWNERSHIP if batch else OWNERSHIP:
                    if batch:
                        held = sminos.records_module().ownerships(sessions)
                        try:
                            others = len(sminos.engine_dirs_whole()) > 1
                        except OSError:
                            others = True
                        answer = {"t": "ownerships", "id": ask, "held": held, "otherStores": others}
                    else:
                        answer = {"t": "ownership", "id": ask, "session": sid, **sminos.records_module().ownership(sid)}
            except (Exception, SystemExit) as e:  # noqa: BLE001 — one ask's failure, as a frame handler's
                log("an ownership? for %d sessions could not be answered: %r" % (len(sessions), e))
                return
            items.put(("sent", [lambda: lane.send([answer])]))

        threading.Thread(target=run, name="uplink-ownership", daemon=True).start()

    def on_legacy_key(self, _frame, _stream):
        """`legacy-key?`: hub.json's DX1 key handed to the endpoint, which
        welcomed this machine for the key's own org, as often as it asks
        while hub.json holds it (one logical handover: an endpoint that died
        before keeping it asks again). The key is in no log line."""
        try:
            with open(legacy_key_path()) as f:
                held = json.load(f)
        except FileNotFoundError:
            log("legacy-key?: this machine holds no DX1 key (no hub.json): not answered")
            return
        except (OSError, ValueError) as e:
            log("legacy-key?: hub.json cannot be read (%s): not answered" % type(e).__name__)
            return
        org = held.get("org") if isinstance(held, dict) else None
        key = held.get("key") if isinstance(held, dict) else None
        if not (isinstance(key, str) and codes.b64url_bytes(key, 32) is not None and isinstance(org, str)):
            log("legacy-key?: hub.json holds no DX1 key of 32 bytes: not answered")
            return
        if org != self.cred["org"]:
            log("legacy-key?: refused: the endpoint welcomed this machine for org %s, and hub.json's key is org %s's"
                % (self.cred["org"], org))
            return
        self.session_lane.send([{"t": "legacy-key", "org": org, "key": key}])
        log("legacy-key?: answered with hub.json's DX1 key of org %s" % org)

    def on_query(self, frame, _stream):
        """RL4's `query {opId, opCreated, peer?}`, which the endpoint asks for a
        device or peer machine: the ledger's answer (Rpcs.query), up as `queried`."""
        op = frame.get("opId")
        if not (isinstance(op, str) and rpc.OP_ID_RE.fullmatch(op)):
            log("a query for no operation id (%r): not answered" % (op,))
            return
        peer = frame.get("peer") if isinstance(frame.get("peer"), str) and frame.get("peer") else None
        view = self.rpcs.query(op, rpc.created_at(frame.get("opCreated")), peer=peer)
        out = {"t": "queried", "opId": op, **(view if peer is not None else self.rpcs.named(view))}
        if peer is not None:
            out["peer"] = peer
        self.session_lane.send([out])

    def on_tombstone(self, frame, _stream):
        """RL4's `tombstone {opId, opCreated?, peer?}`: the op given up, so a late
        copy never runs (Rpcs.tombstone), answered `tombstoned`."""
        op = frame.get("opId")
        if not (isinstance(op, str) and rpc.OP_ID_RE.fullmatch(op)):
            log("a tombstone for no operation id (%r): not answered" % (op,))
            return
        peer = frame.get("peer") if isinstance(frame.get("peer"), str) and frame.get("peer") else None
        done = self.rpcs.tombstone(op, rpc.created_at(frame.get("opCreated")), peer=peer)
        out = {"t": "tombstoned", "opId": op, **(done if peer is not None else self.rpcs.named(done))}
        if peer is not None:
            out["peer"] = peer
        self.session_lane.send([out])

    def on_have(self, frame, _stream):
        hl = self.logs.get(frame.get("project"))
        if hl is not None and hl.project.id in self.opened:
            hl.on_have(frame)
            self.fates.answered(hl.project.id)
            if self.move_asks:
                self.want.members = True   # the hub may have taken a session's move: it is no member here then
            self.upload(hl)

    def on_events(self, frame, _stream):
        # A project open on this stream as the scan last registered it: each
        # frame of a burst looking every project over again (hub_projects)
        # was most of an import's cost, and an `org` frame taken ahead of the
        # queue must not drop the events the hub sent before it.
        pid = frame.get("project")
        hl = self.logs[pid] if isinstance(pid, str) and pid in self.opened else self.log_of(pid)
        if hl is None:
            log("events for project %r, which is no hub project of org %s known here: ignored"
                % (frame.get("project"), self.cred["org"]))
            return
        stored = []
        appended, rejections = hl.take(frame.get("events"), kept=stored)
        if appended:
            self.imported[hl.project.id] = hl
            self.fates.heard(hl.project, stored)
            if stored and self.channels:
                self.hear_answers(hl.project, stored)
        if rejections and hl.project.id in self.opened:
            self.report(hl, rejections)

    def hear_answers(self, project, stored):
        """The answers to channels' requests among the events an import of
        `project`'s log stored (sminos_channels.answers_in: never one held
        back, each by answer_of's rule of its writer) kept in ANSWERS_HEARD,
        across the uplink process's connections, each for a request's
        lifetime: what the leaving rule reads of a thread of another machine
        (sminos_channels.outstanding), never every project's log. Run only
        while a channel is open on this stream (a channel with an outstanding
        request of this machine's stays open), so a machine with none pays
        nothing; an uplink started since an answer came does not hear it,
        and its request keeps the channel open until its lifetime is out."""
        now = time.monotonic()
        heard = sminos.channels_module().answers_in(project, stored)
        ttl = sminos.channels_module().request_ttl()
        for k in [k for k, v in ANSWERS_HEARD.items() if now - v[1] > ttl]:
            del ANSWERS_HEARD[k]
        ANSWERS_HEARD.update((k, (thread, now)) for k, thread in heard.items())

    def on_spent(self, frame, _stream):
        """RL10's `spent {project, writer, seq, reason}`: a position the
        endpoint refused for good, in stream order where its event would have
        come (O10 M6), recorded as one refused here (HubLog.spend)."""
        pid = frame.get("project")
        hl = self.logs[pid] if isinstance(pid, str) and pid in self.opened else self.log_of(pid)
        if hl is None:
            log("a spent position in project %r, which is no hub project of org %s known here: ignored"
                % (pid, self.cred["org"]))
            return
        hl.spend(frame.get("writer"), frame.get("seq"), frame.get("reason"))

    def on_resend(self, frame, _stream):
        hl = self.logs.get(frame.get("project"))
        if hl is not None and hl.project.id in self.opened:
            hl.on_resend(frame)
            self.upload(hl)

    def on_refused(self, frame, _stream):
        hl = self.logs.get(frame.get("project"))
        if hl is None:
            log("the hub refused: %s" % json.dumps(frame.get("refusal"), ensure_ascii=False)[:300])
            return
        refusal = frame.get("refusal") if isinstance(frame.get("refusal"), dict) else {}
        if refusal.get("reason") == "not-open":
            # A refusal of a frame whose project this connection did not
            # hold open: passed by.
            return
        hl.on_refused(frame)

    def on_part(self, frame, stream):
        whole = self.parts.add(frame)
        if whole is not None:
            self.dispatch(whole, stream)

    def opened_project(self, frame):
        """The project a session-plane frame names, when this stream opened
        it; else None (said in daemon.log)."""
        pid = frame.get("project")
        if pid in self.opened:
            return self.logs[pid].project
        log("a %r frame for project %r, not open on this stream: passed by" % (frame.get("t"), pid))
        return None

    def on_subscribe(self, frame, _stream):
        project = self.opened_project(frame)
        if project is not None:
            self.post_session(self.plane.subscribe(project, frame, self.received))

    def on_unsubscribe(self, frame, _stream):
        if self.opened_project(frame) is not None:
            self.post_session(self.plane.unsubscribe(frame.get("sub")))

    def on_rows(self, frame, _stream):
        if self.opened_project(frame) is not None:
            self.post_session(self.plane.rows(frame))

    def on_diff(self, frame, _stream):
        if self.opened_project(frame) is not None:
            self.post_session(self.plane.diff(frame))

    def on_output(self, frame, _stream):
        if self.opened_project(frame) is not None:
            self.post_session(self.plane.output(frame))

    def on_read(self, frame, _stream):
        if self.opened_project(frame) is not None:
            self.post_session(self.plane.read(frame))

    def on_rpc(self, frame, _stream):
        self.rpcs.receive(frame.get("rpc"), Here(self), self.received)

    def on_wake(self, frame, _stream):
        key = frame.get("id")
        if isinstance(key, str) and key in self.waking:
            self.waking.pop(key)(frame.get("allow") is True)

    def on_rpc_ack(self, frame, _stream):
        self.rpcs.ack(frame)

    def on_org(self, frame, _stream):
        """The org's directory: kept, every project of it registered, and
        the projects looked over at once — a new one is followed, a retired
        one leaves (tick). A frame carrying `locations` is acknowledged once
        the file holding them is written durably (synced, renamed, its
        directory synced; any failure sends none), `locations-kept` naming
        its `gen`,
        on this connection's lane, in order with the frames before it (§D):
        the endpoint releases what waits on that gen. First, a frame with
        its projects and machines is this connection's last for the leaving
        counts (Leaving.frame), whether or not it can be kept: what it lists
        is at zero, and whether it is complete decides whether the counts of
        what it lacks run. Its ack waits for that change's write as well: a
        failed one holds it until a scan's write succeeds (leave_pass)."""
        kept = not self.leaving.owed
        if isinstance(frame.get("projects"), list) and isinstance(frame.get("machines"), list):
            ago = time.time() - self.received if self.received is not None else 0.0
            kept = self.leaving.frame({p["id"] for p in frame["projects"] if isinstance(p, dict)
                                       and isinstance(p.get("id"), str)}, frame.get("complete"), ago)
        moves = sminos.home_module().hub_takes_moved
        took = moves()
        if not keep_org(frame, self.cred):
            log("an org frame without its projects and machines: passed by")
            return
        if not took and moves():
            self.want.projects |= {x["project"] for _, x, _ in sminos.home_module().untaken()}   # their `moved` waited
        locations = frame_locations(frame)
        if locations is not None:
            # Acknowledged once what the frame reset is kept too: now, or at the scan whose write keeps it
            # (leave_pass). A later gen's ack releases what waits on an earlier one.
            self.ack_owed = locations["gen"]
        if kept and self.ack_owed is not None:
            self.log_lane.send([{"t": "locations-kept", "gen": self.ack_owed}])
            self.ack_owed = None
        self.scan_soon()

    def deliver_imports(self):
        """What the frames handled since the last call imported: each such
        project's upload pass (what delivery made of it, `deliveries`) and
        its words and reach asks, behind it (ask_words), at the next react.
        `daemon run` is the one deliverer: what an import appended pokes it
        (HubLog's append), and it delivers from its own rows. An uplink
        running on a projection of its own (standalone: no provider)
        delivers what it imported from that projection's rows, a read that
        reconciles nothing, and nudges a daemon that may run beside it."""
        if not self.imported:
            return
        imported, self.imported = self.imported, {}
        for pid, hl in imported.items():
            self.words_soon(pid)
            self.upload_soon(pid)
            if self.feed.mode == "standalone":
                try:
                    self.deliver_standalone(hl)
                except (Exception, SystemExit) as e:  # noqa: BLE001 — daemon run delivers what is still owed
                    log("delivering what was imported into %s failed: %r" % (hl.project.name, e))
        if self.feed.mode == "standalone":
            sminos.nudge_daemon()

    # ---------------------------------------------------- frames up

    def holds(self, pid):
        """Whether this machine holds the project rather than follows it: its
        own machine project, or one with a local member (the plane's) or a
        known checkout here (as last read; a location declared here is
        one). What a held project is sent follows from it: the machine's
        presence, its checkouts, its sessions' presence. Never a channel
        (CH1, §7): nothing of this machine is published under one; one not
        open yet has no member and no checkout here, so it reads as none."""
        if pid in self.channels:
            return False
        return pid == self.own or bool(self.plane.members.get(pid)) or self.checkouts.get(pid, False)

    def unfollowed(self, pid):
        """Whether the log's `hello` carries no `follow`: a project this
        machine holds; a channel a thread of this machine that has not ended
        is in, read from its records alone (sminos_channels.opens_unfollowed),
        which MAWS counts as a holder of it. A log not open on this stream
        (one that left, which the leaving rule's come-back asks of) has its
        id looked at here; an open one's kind is `channels`'."""
        if pid in self.channels or pid not in self.opened and sminos.is_channel_id(pid):
            return sminos.channels_module().opens_unfollowed(pid)
        return self.holds(pid)

    def may_leave(self, p):
        """Whether the leaving rule reaches a project (§E.4): one followed
        with no folder here — not held (unfollowed: a channel no thread of
        this machine is in is followed), and no known checkout as it
        is now (sminos_policy.known_checkouts: a registered root or a
        declared location that still resolves to it, a directory a session
        the plane read joined from here), whatever the project was open on
        this stream or not — and no machine's own project, by the
        directory's kind or by its id. A registered root or a declared
        location this process may not look at (sminos.read_refused, macOS's
        protected folders) is an unknown, and an unknown is a folder: the
        project does not leave by it. Nor a channel holding a request this
        machine wrote that is still outstanding (sminos_channels.outstanding:
        not answered, withheld or refused, its lifetime not out): it stays
        open, followed, so the ask pass, which visits open channels alone,
        can carry it (a terminal's `create` over a departed channel's id),
        and one that left comes back for it. Nor a channel where this
        machine's writers hold an event the upstream has not taken, or a
        queued append (sminos_channels.unsent, CH2's M6): a message written
        here goes up whether or not a thread of this machine is in the
        channel, and a write after the channel left brings its log back. A
        channel is told as unfollowed tells one, inline, so a project costs
        no call here."""
        return not self.unfollowed(p.id) and p.id != sminos.machine_project_id(self.cred["org"], p.name) \
            and not ((p.id in self.channels or p.id not in self.opened and sminos.is_channel_id(p.id))
                     and (sminos.channels_module().outstanding(p, {k: v[0] for k, v in ANSWERS_HEARD.items()})
                          or sminos.channels_module().unsent(p))) \
            and (sminos.org_entry(p.id) or {}).get("kind") != "machine" \
            and not (p.root and sminos.read_refused(p.root)) \
            and not any(sminos.read_refused(loc.path) for loc in sminos.declared_here(p.id)) \
            and not policy.known_checkouts(p, self.plane.here.get(p.id) or {})

    def unread(self):
        """What the transport holds that this Link has not handled: (whether
        a close is among it, the receipt time of the oldest frame, epoch s,
        or None). The leaving counts decide nothing past either."""
        items = getattr(self.transport, "items", None)
        if not isinstance(items, queue.Queue):
            return False, None
        with items.mutex:
            held = list(items.queue)
        times = [i[3] for i in held if i[0] == "frame" and len(i) > 3 and isinstance(i[3], (int, float))]
        return any(i[0] == "closed" for i in held), min(times) if times else None

    def leave_pass(self, known):
        """The scan's look at the leaving counts (Leaving.scan), over the hub
        projects `known` lists and the projects known here as last listed
        (members): one that left and is held or has a folder here now comes
        back. (the ids that left at this look, those that came back), each
        said in daemon.log."""
        every = self.member_known
        closing, oldest = self.unread()
        if closing:
            return [], []   # the connection has ended: nothing is counted or decided past its last look

        def stays(pid):
            p = every.get(pid)
            return p is not None and not self.may_leave(p)

        at = None if oldest is None else self.leaving.now() - max(time.time() - oldest, 0.0)
        gone, back = self.leaving.scan([pid for pid, p in known.items() if self.may_leave(p)], stays, at)
        if self.ack_owed is not None and not self.leaving.owed:
            self.log_lane.send([{"t": "locations-kept", "gen": self.ack_owed}])
            self.ack_owed = None
        for pid in gone:
            log("%s has left this machine: complete directories lacked it for %d s of connected time (its log stays; "
                "a directory that lists it follows it again)"
                % (getattr(known.get(pid) or every.get(pid), "name", pid), LEAVE_AFTER_S))
        for pid in back:
            log("%s is followed again: it has a folder or a session here" % getattr(every.get(pid), "name", pid))
        return gone, back

    def draw_machine(self, hl):
        """The project's `machine` presence (HubLog.presence), its checkouts
        drawn from the sessions the plane's last read found joined from here
        (Plane.here), so the view is not read again for them. Whether it has
        a checkout here is kept for holds, and the directories they were
        drawn from for machine_presence."""
        pid = hl.project.id
        here = self.plane.here.get(pid)
        if here is None:
            here = {}   # the feed told no rows of it: nobody joined it from here (never a view read, E1)
        machine = hl.presence(here)
        self.checkouts[pid] = bool(machine["message"]["body"]["checkouts"])
        self.checkouts_from[pid] = drawn_from(pid, here)
        return machine

    def open(self, hl):
        """`hello` for a project on this connection, with what is republished
        after every connect that is this child's — the machine's presence,
        for a project it holds — and the rejections not yet reported. A
        project it neither has a checkout of nor a session in is opened to
        follow (`follow`): no machine presence, and no session presence but
        the leavers'. A live member that joined under a former name of this
        machine joins again first, so the vector and the upload carry it.

        The bundle goes as one entry of the lane, ahead of whatever is queued
        behind it on the one ordered stream. Once it is written its
        continuation runs: the settlements it carried kept as relayed, the
        read its presence's leavers were drawn from marked taken (the
        tombstone mark), its rejections recorded as reported. What
        `deliveries` queues after it follows it on the same connection, so
        the endpoint takes it after the hello, and a write that fails ends
        the connection before any continuation behind it runs.

        A channel's log (CH1, §7) is sent its `hello` (`follow` unless a
        thread of this machine is in it: unfollowed), the rejections not
        yet reported and the RPC results owed, and nothing else: no machine
        presence, no session presence, no pending set, and no former name
        joined again. Its uploads, delivery outcomes and notices go as any
        log's."""
        pid = hl.project.id
        if sminos.is_channel_id(pid):   # the one look at its id: kept in `channels` from here
            self.channels.add(pid)
            self.open_channel(hl)
            return
        unreported = [] if self.reporting[pid] else [f for f in hl.unreported()
                                                       if f not in self.unrecorded.get(pid, ())]
        machine = self.draw_machine(hl)
        follow = not self.holds(hl.project.id)
        sessions = [plane.frame(m) for m in self.plane.presence(hl.project.id, force=True)]
        read = self.plane.take_read(pid)
        # The project's bridges are followed before its set is drawn up: the
        # set goes now if they are read, else once they are (Requests.due).
        self.requests.follow(self.bridged(self.open_projects() | {hl.project.id}))
        self.requests.take()
        owed = self.requests.opening(hl.project.id)
        results = self.rpcs.opening(hl.project.id)
        if unreported:
            self.reporting[pid] += 1
        self.requests.sending(owed)
        self.rpcs.sending(results)

        def answered():
            # Written behind the hello, the project open (a local write that fails is said, and costs a resend).
            self.requests.delivered(owed)
            self.rpcs.delivered(results)
            try:
                if read is not None:
                    self.plane.accepted(pid, read)   # these leavers were written: only later ones are said again
            finally:
                if unreported:
                    self.reported(hl, unreported)

        self.log_lane.send([hl.hello(follow)] + ([] if follow else [machine]) + sessions + unreported + owed + results,
                           then=answered)
        self.opened.add(pid)
        self.follows[pid] = follow
        if not follow:
            self.machine_sent[pid] = machine["message"]["body"]
        self.deliveries(hl)
        self.host_pass(hl, again=True)

    def open_channel(self, hl):
        """open's half for a channel's log."""
        pid = hl.project.id
        unreported = [] if self.reporting[pid] else [f for f in hl.unreported()
                                                       if f not in self.unrecorded.get(pid, ())]
        self.plane.refresh(hl.project)   # a channel has no members: every map of it empty
        follow = not self.unfollowed(pid)
        results = self.rpcs.opening(pid)
        if unreported:
            self.reporting[pid] += 1
        self.rpcs.sending(results)

        def answered():
            self.rpcs.delivered(results)
            if unreported:
                self.reported(hl, unreported)

        self.log_lane.send([hl.hello(follow)] + unreported + results, then=answered)
        self.opened.add(pid)
        self.follows[pid] = follow
        self.deliveries(hl)

    def report(self, hl, rejections):
        """Rejections up, reported once they are written."""
        self.reporting[hl.project.id] += 1
        self.log_lane.send(rejections, then=lambda: self.reported(hl, rejections))

    def reported(self, hl, rejections):
        """The rejections were written: no longer in flight, and recorded
        as reported (settle_marks)."""
        pid = hl.project.id
        self.reporting[pid] -= 1
        owed = self.unrecorded.setdefault(pid, [])
        owed.extend(f for f in rejections if f not in owed)
        self.settle_marks(hl)

    def settle_marks(self, hl):
        """What the hub took and this machine has yet to record, recorded:
        the rejections reported (uplink.json), the outcomes dropped (the
        outbox). A write that fails is said once and kept, and tried again on
        the next pass (`deliveries`, every upload pass); what it keeps is
        never posted again meanwhile."""
        pid = hl.project.id
        if self.unrecorded.get(pid):
            try:
                hl.reported(self.unrecorded[pid])
                del self.unrecorded[pid]
                self.unsettled.pop((pid, "reported"), None)
            except (Exception, SystemExit) as e:  # noqa: BLE001 — kept, and tried again
                self.defer(("project", pid))
                self.unsettled_once((pid, "reported"), "recording the rejections of %s reported failed (%r): "
                                    "tried again" % (hl.project.name, e))
        if pid in self.undropped:
            box, lines = self.undropped[pid]
            try:
                box.drop(lines)
                del self.undropped[pid]
                self.unsettled.pop((pid, "dropped"), None)
            except (Exception, SystemExit) as e:  # noqa: BLE001 — kept, and tried again
                self.defer(("project", pid))
                self.unsettled_once((pid, "dropped"), "dropping the outcomes of %s posted failed (%r): tried again"
                                    % (hl.project.name, e))

    def unsettled_once(self, key, line):
        if self.unsettled.get(key) != line:
            self.unsettled[key] = line
            log(line)

    def upload_pass(self, hl):
        """One open project's turn of the upload pass: its uploads, its
        delivery outcomes, its notices and its host events. uplink.json is
        read once for the upload's fresh draw and the host pass's cursor:
        nothing in the turn moves `host_sent`, which only a write's
        continuation does, run between ticks (`ran`)."""
        state = hl.state()
        # Asked once for the turn's upload and host messages, of the .smns alone while the verdict kept stands
        # (quick): what goes up is asked whole at its boundary (upload's and host_send's own looks), and a
        # registration that leaves the hub leaves the scan's set.
        held = self.held_back(hl, quick=True)
        self.fates.turn(hl, telling=not held)
        if not held:
            self.upload(hl, state, checked=True)
        self.deliveries(hl)
        hl.show_notices()   # what the hub withheld, told its sending session (P5 O18 D5)
        if not held:
            self.host_pass(hl, state=state, checked=True)

    def withdrawn(self, p, quick=False):
        """Why nothing of an open hub project may be published now, "" when
        it may. Leaving the hub is the owner withdrawing consent, and an
        upload cannot be taken back, so it is asked at each upload, of the
        files as they are now, never of the last scan (the events spec's E2,
        applied to publishing; its E8 binds it). First the registration as
        it is now (project.json, read again only when its stat key moved):
        it must name this project (known_projects' rule) and a hub of this
        machine's org — another project's, none, or one that cannot be read,
        withholds. Then, where it names a root, that root's .smns
        (likewise by stat key): one naming another project, no hub, or
        another org withholds; one that cannot be read withholds and is
        never kept as permission. A .smns gone from the registered root is
        a checkout moved out: the registration stands for it (its moved
        retirement still goes up). A rootless registration (a followed
        project), a channel's, a machine project's, and a root this process
        may not look at (withheld) are decided by the registration
        alone. The idle path is two stats. A project that is withdrawn is
        scanned at once, which ends the stream as any project that left
        does, and is opened on no stream while it stays so. A verdict is
        kept with the two stat keys it was decided on (an unsure one never),
        so the idle path is the two stats and a compare. `quick` (a look
        before anything is drawn, which uploads nothing): the .smns alone,
        while a verdict is kept; every look before an enqueue is whole."""
        held = self.verdicts.get(p.id)
        if held is not None:
            reg_path, smns_path, rkey, skey, why = held
            try:
                if not quick:
                    st = os.stat(reg_path)
                if quick or (st.st_ino, st.st_size, st.st_mtime_ns) == rkey:
                    if smns_path is None:
                        return why
                    try:
                        st = os.stat(smns_path)
                        now = (st.st_ino, st.st_size, st.st_mtime_ns)
                    except (FileNotFoundError, NotADirectoryError):
                        now = None
                    if now == skey:
                        return why
            except OSError:
                pass
        self.verdicts.pop(p.id, None)
        why = self._withdrawn(p)
        return why

    def _withdrawn(self, p):
        reg = self._registration(p.id)
        if reg is None:
            return self.UNSURE
        if not reg:
            return self.UNREGISTERED
        if str(reg.get("project") or "") != p.id or not sminos.valid_name(p.id):
            return self.MISREGISTERED   # known_projects' rule (_registered_project): another project's, or none
        hub = reg.get("hub")
        if not sminos.hub_wellformed(hub):
            return sminos.NO_HUB
        if hub.get("org") != self.cred["org"]:
            return sminos.OTHER_ORG
        rkey = self.reg_seen[p.id][0] if p.id in self.reg_seen else None
        reg_path = os.path.join(sminos.projects_root(), p.id, "project.json")
        root = str(reg.get("root") or "")
        if not root or sminos.project_kind(p) in ("channel", "machine") or sminos.withheld(root):
            if rkey is not None:
                self.verdicts[p.id] = (reg_path, None, rkey, None, "")
            return ""
        path = os.path.join(root, sminos.SMNS)
        try:
            st = os.stat(path)
        except (FileNotFoundError, NotADirectoryError):
            if rkey is not None:
                self.verdicts[p.id] = (reg_path, path, rkey, None, "")
            return ""   # gone: a checkout moved out, the registration standing for it
        except OSError:
            return self.UNSURE
        key = (root, st.st_ino, st.st_size, st.st_mtime_ns)
        seen = self.smns_seen.get(p.id)
        if seen is not None and seen[0] == key:
            why = seen[1]
        else:
            smns = sminos.read_smns(path)
            if smns is None:
                return self.UNSURE   # not kept: the next look reads it again
            if smns[0] != p.id:
                why = self.ANOTHER
            elif not sminos.hub_wellformed(smns[3]):
                why = sminos.NO_HUB
            elif smns[3].get("org") != self.cred["org"]:
                why = sminos.OTHER_ORG
            else:
                why = ""
            self.smns_seen[p.id] = (key, why)
        if rkey is not None:
            self.verdicts[p.id] = (reg_path, path, rkey, key[1:], why)
        return why

    UNSURE = "its .smns or registration could not be read"
    UNREGISTERED = "it is registered here no more"
    ANOTHER = "the .smns at its registered root names another project"
    MISREGISTERED = "its registration names another project"

    def _registration(self, pid):
        """The project's registration as it is now, read again only when
        its stat key moved: {} for none, None when it cannot be read (an
        error other than its absence, a file that is no JSON object)."""
        path = os.path.join(sminos.projects_root(), pid, "project.json")
        try:
            st = os.stat(path)
        except (FileNotFoundError, NotADirectoryError):
            self.reg_seen.pop(pid, None)
            return {}
        except OSError:
            return None
        key = (st.st_ino, st.st_size, st.st_mtime_ns)
        held = self.reg_seen.get(pid)
        if held is not None and held[0] == key:
            return held[1]
        try:
            d = sminos.json_at(path)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict):
            return None
        self.reg_seen[pid] = (key, d)
        return d

    def held_back(self, hl, quick=False):
        """withdrawn(), said once in daemon.log, and the scan asked for at once."""
        why = self.withdrawn(hl.project, quick=quick)
        if why:
            self.scan_soon()
            if getattr(hl, "withdrawn_said", "") != why:
                hl.withdrawn_said = why
                log("%s: nothing more is uploaded: its .smns or registration no longer names a hub of org %s (%s)"
                    % (hl.project.name, self.cred["org"], why))
        return bool(why)

    def upload(self, hl, state=None, checked=False):
        """The project's uploads queued, each its own entry, as far as the log
        lane holds less than UPLOAD_AHEAD unsent: the rest go on a later pass,
        so a long backlog paces itself instead of filling the lane past its
        bound. Each frame is drawn only once there is room for it, and the
        rest stays drawn where it was (HubLog.next_upload): a pass while the
        lane is full draws nothing, and no event is sealed twice. On RL10 the
        member frames of the sessions a drawn frame carries go first
        (members_before); while one cannot be queued yet, the frame is drawn
        again on a later pass (HubLog.undraw). `state`: uplink.json as the
        caller read it just now (upload_pass)."""
        if not checked and self.held_back(hl):
            return
        pid = hl.project.id
        while self.log_lane.queued() < UPLOAD_AHEAD:
            retained = getattr(hl, "drawing", None) is not None
            got = hl.next_upload(state)
            state = None   # a later draw in this call reads it as it is then
            if got is None:
                if retained and hl.owes_upload():
                    continue   # a draw kept from an earlier pass ended: what was appended since is drawn afresh
                self.window_deferred(pid, waiting=False)
                return
            frame, reach = got
            try:
                out = self.senders_before(hl.project, {sminos.writer_session(e["writer"]) for e in frame["events"]},
                                          message=hl.project.id in self.channels   # a project's: not asked
                                          and any(e.get("kind") in sminos.CHAT_KINDS for e in frame["events"]))
            except BaseException:
                hl.undraw()
                raise
            if not out or self.held_back(hl):
                hl.undraw()   # its consent asked again as it goes: an edit meanwhile withholds the frame
                if not out:
                    self.defer(("project", pid))   # once its members are queued (or the feed answered for them)
                return
            epochs = {w: hl.epoch(w) for w in reach}
            # Once written, taken (`taken`, what `daemon owed` reads) for each writer the upstream
            # neither refused nor asked again for since it was sent (HubLog.keep_taken's epochs).
            self.log_lane.send([frame], then=lambda reach=reach, epochs=epochs: hl.keep_taken(reach, epochs=epochs))
            self.fates.heard(hl.project, frame["events"])
            hl.took(reach)
        # Stopped at the window: whether anything waits behind it, told by the writers' last seqs, never by a
        # draw (the draw left where it stopped goes on at the next pass), so the window's figures say a deferral
        # only when an upload really waits for room (the events spec's M4).
        if hl.owes_upload():
            self.window_deferred(pid)
        else:
            hl.undraw()   # the draw kept is spent: the next pass draws afresh, whatever is appended meanwhile
            self.window_deferred(pid, waiting=False)

    def deliveries(self, hl):
        """What delivery made of the events from outside, as DX4 `delivery`
        messages as they go; dropped from the outbox once the frame that
        carried them is written, and not taken again meanwhile — nor while a drop that
        failed is still owed (settle_marks)."""
        pid = hl.project.id
        self.settle_marks(hl)
        if pid in self.delivering or pid in self.undropped:
            self.defer(("project", pid))   # once the frame in flight is written, or the failed drop is done
            return
        box = outcomes.Outbox(hl.project)
        if not box.waiting():
            return
        records, lines = box.take()
        frames = [outcomes.message(self.cred["machine"], pid, r) for r in records]
        if not frames:
            self.undropped[pid] = (box, lines)
            self.settle_marks(hl)
            return
        self.delivering.add(pid)

        def answered():
            self.delivering.discard(pid)
            self.undropped[pid] = (box, lines)
            self.settle_marks(hl)

        self.log_lane.send(frames, then=answered)

    def host_pass(self, hl, again=False, state=None, checked=False):
        """RL10: what the project's sessions sent their person (its host
        store, sminos.HOST_STORE) up the session lane, each event a sub-less
        `host` message {id: {writer, seq}, event}, whether or not anyone
        subscribes: the endpoint derives its `wrote` notification from these
        (O10 M3), and a session nobody watches is the one whose person needs
        it. What goes is what is past the project's cursor (HubLog.host_sent),
        which moves once it is written; `again`, on a project opened on a
        connection, owes each session's last plane.HOST_LAST again whatever
        the cursor, so an endpoint that died before keeping what it took
        loses nothing. The endpoint deduplicates by the id. Queued as the
        upload is, in entries of at most LANE_ENTRY, none while the lane holds
        UPLOAD_AHEAD unsent: a backlog (the endpoint was down) goes across
        passes, its cursor moving entry by entry, and never makes one entry
        the lane must refuse. Each writer's events go in seq order
        (sminos.host_order), so a pass that stops never leaves an unsent seq
        behind the cursor. The sessions' member frames go first, as for an
        upload (members_before): the endpoint lists, and notifies for, a
        session by its record. A host file is walked again only once it
        moved or holds a session writer's event past the cursor as it is
        now (HubLog.host_files): one that did neither has nothing to send;
        the store listed again only once its directory moved (host_paths).
        `state`: uplink.json as the caller read it just now. A channel's log
        is passed by: its store holds no host event (sminos.append_host).
        Nothing goes of a project withdrawn from the hub (withdrawn)."""
        pid = hl.project.id
        if pid in self.channels or (not checked and self.held_back(hl)):
            return
        queued = self.host_queued.setdefault(pid, {})
        owed = self.host_owed.setdefault(pid, {})
        sent = hl.host_sent(state)
        by_writer, seen = {}, {}
        for path in hl.host_paths():
            held = hl.host_files.get(path)
            if not again and held is not None and all(seq <= sent.get(w, 0) for w, seq in held[1].items()):
                try:
                    if sminos._log_file_key(path) == held[0]:   # a stat: a file with nothing to send is not read
                        seen[path] = held
                        continue
                except OSError:
                    pass   # read below, as one that cannot be
            key, events = sminos._log_file_held(path)
            tops = {}
            for e in events:
                if sminos.writer_session(e["writer"]):
                    tops[e["writer"]] = max(e["seq"], tops.get(e["writer"], 0))
                    if hl.is_own(e["writer"]):
                        by_writer.setdefault(e["writer"], []).append(e)
            if key is not None:
                seen[path] = (key, tops)
        hl.host_files = seen
        due = dict(owed)
        for writer, events in by_writer.items():
            at = max(sent.get(writer, 0), queued.get(writer, 0))
            due.update(((writer, e["seq"]), e) for e in events if e["seq"] > at)
        if again:
            by_session = {}
            for writer, events in by_writer.items():
                by_session.setdefault(sminos.writer_session(writer), []).extend(events)
            for events in by_session.values():
                last = {(e["writer"], e["seq"]): e for e in sminos.host_order(events)[-plane.HOST_LAST:]}
                owed.update(last)
                due.update(last)
        if due and self.session_lane.queued() >= UPLOAD_AHEAD:
            self.window_deferred(pid)
            return   # on a later pass, once the lane has room
        if due and not self.members_before(hl.project, {sminos.writer_session(w) for w, _ in due}):
            self.defer(("project", pid))
            return   # on a later pass, once its members are queued
        batch, size = [], 0
        for e in sminos.host_order(due.values()):
            if not batch and self.session_lane.queued() >= UPLOAD_AHEAD:
                self.window_deferred(pid)
                return   # the rest on a later pass, owed or past the cursor
            frame = plane.frame(plane.envelope(pid, self.cred["machine"], sminos.writer_session(e["writer"]), "host",
                                               None, None, plane.host_body(e)))
            n = len(json.dumps(frame, ensure_ascii=False).encode("utf-8"))
            if batch and size + n > LANE_ENTRY:
                if not self.host_send(hl, batch):
                    return
                batch, size = [], 0
                if self.session_lane.queued() >= UPLOAD_AHEAD:
                    self.window_deferred(pid)
                    return
            batch.append((e, frame))
            size += n
        if batch:
            self.host_send(hl, batch)

    def host_send(self, hl, batch):
        """One entry of the host pass, [(event, frame)], queued: the events
        no longer owed, their writers queued up to them, and the cursor moved
        once it is written. False, nothing queued and the debt kept, for a
        project withdrawn from the hub as it goes (withdrawn)."""
        if self.held_back(hl):
            return False
        pid = hl.project.id
        queued, owed, reach = self.host_queued[pid], self.host_owed[pid], {}
        for e, _ in batch:
            key = (e["writer"], e["seq"])
            owed.pop(key, None)
            reach[key[0]] = max(key[1], reach.get(key[0], 0))
            queued[key[0]] = max(key[1], queued.get(key[0], 0))
        self.session_lane.send([frame for _, frame in batch], then=lambda: hl.keep_host_sent(reach))
        return True

    def machine_presence(self, now):
        """Each open project held or followed, as it is now, and the machine's
        presence in each it holds. At every scan a project whose local members
        came or went is hello'ed again — `follow` as it is now — with the
        machine's presence when it is held now (a follower posts none: the hub
        drops it); the checkouts are read again every CHECKOUTS_EVERY, or at
        once when the policy changed (a `daemon policy` nudges one), and a
        project's at once when the plane's read moved the directories its
        sessions joined from since they were drawn; `machine` goes again for
        each held project whose body changed. A channel's log is hello'ed
        again when `unfollowed` flips, and never sent a `machine` (CH1, §7)."""
        current = policy.wire_policy()   # as HubLog.presence says it
        projects = self.opened - self.channels if self.channels else self.opened
        fresh = now >= self.next_checkouts or any(self.machine_sent.get(pid, {}).get("policy") != current
                                                  for pid in projects if not self.follows.get(pid))
        if fresh:
            self.next_checkouts = now + CHECKOUTS_EVERY
        for pid in sorted(self.channels):
            hl = self.logs[pid]
            follow = not self.unfollowed(pid)
            if follow != self.follows.get(pid):
                self.log_lane.send([hl.hello(follow)])
                self.follows[pid] = follow
                log("%s: %s" % (hl.project.name, "followed (no thread here is in the channel)" if follow else
                                "opened without follow (a thread here is in the channel)"))
        for pid in sorted(projects):
            hl = self.logs[pid]
            machine = None
            # The checkouts come from the plane's rows (draw_machine), which
            # the feed renews: a session's new directory read since the last
            # draw is drawn at this look, not left until the deadline that
            # may have just gone by.
            if fresh or drawn_from(pid, self.plane.here.get(pid)) != self.checkouts_from.get(pid):
                machine = self.draw_machine(hl)
            follow = not self.holds(pid)
            if follow != self.follows.get(pid):
                frames = [hl.hello(follow)]
                if not follow:
                    machine = machine or self.draw_machine(hl)
                    frames.append(machine)
                self.log_lane.send(frames)
                self.follows[pid] = follow
                if follow:
                    self.machine_sent.pop(pid, None)
                else:
                    self.machine_sent[pid] = machine["message"]["body"]
                log("%s: %s" % (hl.project.name, "followed (no checkout and no session here)" if follow else
                                "held (a checkout or a session here)"))
            elif not follow and machine is not None and machine["message"]["body"] != self.machine_sent.get(pid):
                self.log_lane.send([machine])
                self.machine_sent[pid] = machine["message"]["body"]

    def bridged(self, pids):
        """{session: project id}: the members of these projects with a bridge
        endpoint here, whose requests are read: one listing of the bridges'
        directory, every POLL, rather than a look per member (on the
        projection, the listing held until the directory moves: socks)."""
        socks = self.socks()
        return {sid: pid for pid in pids for sid in self.plane.members.get(pid, ()) if sid in socks}

    def relay_requests(self):
        """The requests of the open projects' bridged sessions: readers for
        them, and what they read, up — one entry per project, so each
        continuation follows the write of its own frames and no other
        project's. A settlement leaves the outbox, relayed, once its frame
        is written; a
        complete set is taken when queued (every connect sends one again).
        No channel's log: no pending set is sent under one (CH1, §7)."""
        projects = self.open_projects()
        self.requests.follow(self.bridged(projects))
        self.requests.take()
        for frames in by_project(self.requests.due(projects)):
            self.requests.sending(frames)
            self.session_lane.send(frames, then=lambda f=frames: self.requests.delivered(f))

    def open_projects(self):
        """The ids of the logs open on this stream that are projects: every
        one but a channel's, whose log has no member and no presence. The
        open set itself while no channel is open (its callers only read it)."""
        return self.opened - self.channels if self.channels else self.opened

    def relay_rpcs(self):
        """The RPCs' results, their compactions' progress and their desk
        commands' runs, up, one entry per project: a result goes again on
        every stream until `rpc-ack`; a compact or op message is owed as a
        settlement is (sminos_owed). A `/reload-plugins` is finished by the
        plane's probe seeing its bridge answer from another child. First, the
        ledger's name, when the hello could not carry it."""
        ledger = self.rpcs.ledger
        if self.takes_ledger and ledger.name not in (None, ledger.said):
            ledger.said = ledger.name
            self.session_lane.send([{"t": "ledger", "name": ledger.name}])
        self.rpcs.compacted(self.requests.take_compacts())
        self.rpcs.ops(self.requests.take_ops())
        self.rpcs.effects(self.plane.bridges.answering)
        for frames in by_project(self.rpcs.due(self.opened)):
            self.rpcs.sending(frames)
            self.session_lane.send(frames, then=lambda f=frames: self.rpcs.delivered(f))

    def publish_members(self, now):
        """RL10's `member` frames up (member_frame): this machine's sessions
        in every project known here (member_known), from the plane's rows as
        the feed last gave them, each with the launch its bridge names. The
        whole set goes after each welcome (members_sent is new with the
        connection), then each frame that differs from the last sent, and
        `{session, gone: true}` for a session no longer among them; a session
        in two projects' rows is sent for the first. Queued as the host pass
        queues, in entries of at most LANE_ENTRY, none while the lane holds
        UPLOAD_AHEAD unsent (a frame carries the record's proofs, which a
        lineage inherits): what is left is due at the next pass
        (members_unsent), and what depends on it waits for it."""
        current = {}
        socks = self.socks()
        records = sminos.records_module()
        where = records.records_dir()
        holders = self.holders() if self.serves_channels else None
        seen = set()
        for pid in sorted(pid for pid, rows in self.plane.member_rows.items() if rows and pid in self.member_known):
            for sid, m in sorted(self.plane.member_rows[pid].items()):
                seen.add(sid)
                if sid not in current:
                    # The bridge's probe keeps its launch (the plane's
                    # presence carries it); asked here too, so a session of
                    # a project not open on the stream has it as well.
                    self.plane.bridges.answers(sid, now, socks)
                    frame = self.fresh_frame(pid, m, records, where, holders)
                    if frame is None:
                        # An established record that cannot be read (P5 O18 D10): its policy is unknown, so no
                        # frame goes, and one sent before is withdrawn (`gone` below), until it reads again.
                        continue
                    current[sid] = frame
        # A private app session automatically retired before MAWS declared it
        # cannot rejoin without this revision's audience. Ask over RL10 alone:
        # no presence, bridge launch or delivery row until it really joins.
        release = sminos.release_module()
        for sid, app in release.apps(fresh=True).items():
            pid = app["project"]
            if sid in seen or pid not in self.member_known or not self.visibility:
                continue
            row = (self.feed.rows.get(pid) or {}).get("recovering", {}).get(sid)
            if row:
                rec = release.recovery_record(self.member_known[pid], sid, row)
                if rec and rec.get("access") == "private":
                    current[sid] = member_frame(pid, feed_mod.member_of(row)._replace(record=rec), visibility=True)
        for sid, x, here in sminos.home_module().untaken():
            # It lives on another machine since its move, which the hub has not confirmed: until then it stays among
            # this machine's members as it left (X1), whatever the rows still say.
            if x.get("member") and not here:
                current[sid] = {k: v for k, v in x["member"].items()
                                if (self.visibility or k not in ("access", "shares", "policyRev"))
                                and (self.serves_channels or k != "channels")}
        if len(self.frames) > len(seen):
            self.frames = {sid: held for sid, held in self.frames.items() if sid in seen}   # those of rows gone
        frames = []
        for sid, f in current.items():
            sent = self.members_sent.get(sid)
            if sent == f:
                continue
            if sent is not None and sent.get("lane") != f.get("lane"):
                # The endpoint withdraws the old listing before it takes the new one (D1: a thread MAWS
                # reopens as lane B is not listed twice).
                frames.append({"t": "member", "session": sid, "gone": True})
            frames.append(f)
        frames += [{"t": "member", "session": sid, "gone": True} for sid in self.members_sent if sid not in current]
        batch, size, unsent = [], 0, set()
        for f in frames:
            n = len(json.dumps(f, ensure_ascii=False).encode("utf-8"))
            if batch and size + n > LANE_ENTRY:
                self.send_members(batch)
                batch, size = [], 0
            if unsent or (not batch and self.session_lane.queued() >= UPLOAD_AHEAD):
                unsent.add(f["session"])
                continue
            batch.append(f)
            size += n
        if batch:
            self.send_members(batch)
        self.members_unsent = unsent
        if not unsent:
            self.members_whole = True

    def ask_have(self, pid):
        """The hub's `have` of a project asked for: it is sent in answer to nothing but its `hello` (X1)."""
        self.log_lane.send([self.logs[pid].hello(self.follows.get(pid, False))])

    def confirm_moves(self, mono):
        """The hub's `have` asked for (a project's `hello`), which is sent in answer to nothing else (X1): where a
        session's move is being checked, and where its `moved` went up and is not confirmed. That after MOVE_ASK, then twice as long each time, up to a minute."""
        for pid in sminos.home_module().have_asked():
            if pid in self.opened:
                self.log_lane.send([self.logs[pid].hello(self.follows.get(pid, False))])
        left = {}
        for sid, x, _ in sminos.home_module().untaken():
            hl = self.logs.get(x["project"]) if x["project"] in self.opened else None
            at = x.get("moved")
            if hl is None or not at or hl.sent.get(at["writer"], 0) < at["seq"] or at["seq"] in hl.withheld().get(at["writer"], ()):
                continue
            due, wait = self.move_asks.get(sid) or (mono + MOVE_ASK, MOVE_ASK)
            if mono >= due:
                self.log_lane.send([hl.hello(self.follows.get(hl.project.id, False))])
                wait = min(2 * wait, 60.0)
                due = mono + wait
            left[sid] = (due, wait)
        self.move_asks = left

    def hear_moves(self):
        """The projects whose own events waited for the `moved` of a session that lives here now, and need not since
        it is in this machine's log (sminos_home.held_from). One whose own step is at work is not waited for: this
        thread answers what the endpoint asks."""
        home = sminos.home_module()
        out, self.hear_again = set(), None
        for sid, m in home.awaiting():
            if m["project"] in self.opened and home.heard(self.logs[m["project"]].project, sid, m["awaits"]):
                try:
                    home.moved_seen(sid, m["op"], wait=0.0)
                except home.Refused:
                    self.hear_again = time.monotonic() + HEAR_AGAIN
                    continue
                out.add(m["project"])
        return out

    def fresh_frame(self, pid, m, records=None, where=None, holders=None):
        """The member frame of a plane row from its session's record as it
        reads now (the row's may be a stale one, from before a repair or a
        policy change), or None while the record file exists and cannot be
        read. One read serves both, so the frame never pairs a fresh check
        with an older record. Built again only once what it is made of
        moved: the record file's stat (inode, size, mtime, ctime, as
        file_bytes reads it: a record is written whole, by rename, and a
        chmod moves the ctime), the project, the row's fields the frame
        carries, the thread's declared set while the welcome listed
        `channels` (sminos_channels.frame_channels, a lookup in what the
        thread stores' index already holds; nothing read without the
        welcome's word; `holders`, Link.holders as a publish read it once
        for every member, none while no channel is registered here; without
        the word the set is (), so
        the tuple stands for the word too), the launch the bridge names and
        the visibility; for a record that names a spawner, what of it is
        published is worked out again at each publish, since the endpoint's
        word moves it. An unchanged member costs a stat at each publish
        (at every publish, every member: their parse and build were most of an
        idle uplink's work, 2026-11-12). The stat is taken before the read, so a record
        rewritten between them is built again at the next publish. Kept
        only when the read agrees with the stat (a record read from a file
        that was there, or none from one that was not), with the launch as
        it stood after the read; an unreadable record is never kept, so it
        is read again at each publish."""
        records = records or sminos.records_module()
        sid = str(m.session or "")
        launch = self.plane.bridges.launch(m.session)
        path = records.record_path(sid, where) if sminos.UUID_RE.fullmatch(sid) else None
        if path is None:
            at = None
        else:
            try:
                st = os.stat(path)
                at = (path, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
            except OSError:
                at = (path, os.path.lexists(path))
        chans = ()
        if self.serves_channels:
            holders = self.holders() if holders is None else holders
            if sid in holders:
                chans = sminos.channels_module().frame_channels(sid, holders)
        made_of = (at, pid, m.session, m.alias, m.state, m.title, m.cwd, m.worktree, chans, launch, self.visibility)
        held = self.frames.get(m.session)
        if held is not None and held[0] == made_of:
            if held[2] is None:
                return held[1]
            # A record that names a spawner: the endpoint's word on audiences moves what of it is published, with
            # the record unchanged (sminos.published_spawn), so that half is read again at each publish.
            origin = sminos.published_spawn(sid, held[2])["origin"]
            if origin != held[1]["origin"]:
                held = self.frames[m.session] = (held[0], {**held[1], "origin": origin}, held[2])
            return held[1]
        rec = records.read(m.session)
        if rec is None and path is not None and os.path.lexists(path):
            self.frames.pop(m.session, None)
            return None
        launch = self.plane.bridges.launch(m.session)
        frame = member_frame(pid, m._replace(record=rec), launch, self.visibility, chans)
        if (at is not None and len(at) == 5) == (rec is not None):
            named = isinstance(sminos.records_module().spawn_origin(rec)[0].get("spawnerSession"), str)
            self.frames[m.session] = (made_of[:-2] + (launch, self.visibility), frame, rec if named else None)
        else:
            self.frames.pop(m.session, None)
        return frame

    def holders(self):
        """The threads of this machine that hold a declared set, for the
        member frames (sminos_threads.set_holders), asked only while the
        welcome listed `channels`; none while no channel is registered here
        (sminos.channels_here, one stat a cache generation: a thread's set
        names channels registered here), so a machine that knows no channel
        reads no thread's set at a publish (the holder's ruling on the idle
        cost)."""
        return sminos.threads_module().set_holders() if sminos.channels_here() else {}

    def send_members(self, batch):
        """One entry of member frames queued, and taken as sent."""
        self.session_lane.send(batch)
        for f in batch:
            if f.get("gone"):
                self.members_sent.pop(f["session"], None)
            else:
                self.members_sent[f["session"]] = f

    def members_before(self, project, sessions):
        """Whether each of these sessions' `member` frame is on the lane, its
        record as it is now, so what of theirs depends on it may follow: the
        endpoint signs an upload when its `events` frame arrives, attesting
        it from the record its `member` frames gave it, and keeps that
        signature (O10 M6); it lists a host message's session, and decides a
        `words?`, by the same record. A session that joined since its project
        was last read, or whose record changed since, would otherwise go up
        attested from no record or an older one. A session among no member
        sent is looked for in the project's rows, which the feed is asked to
        read for it (ask_sync); one not there once it answered (it left) has
        none to give. False while that answer or a frame is due and not
        queued (publish_members): the caller holds what depends on it for a
        later pass."""
        sessions = {sid for sid in sessions if sid}
        if not sessions:
            return True
        pid = project.id
        missing = {sid for sid in sessions if sid not in self.members_sent
                   and not (self.unlisted.get((pid, sid)) is not None
                            and self.unlisted[(pid, sid)] == writer_files(project, sid))}
        if missing:
            # A session the rows lack may be one whose join the feed has not told yet (E5's causality rule: not
            # yet seen is not absent): the project's rows are asked for as its files give them now, and what
            # depends on them waits for that answer (the caller defers); after it, one still not there is no
            # member here.
            absent = {sid for sid in missing if sid not in self.plane.member_rows.get(pid, {})}
            answered = {}
            if absent:
                answered = self.ask_sync(project, absent)
                if not answered:
                    return False
            self.member_known.setdefault(pid, project)
            # Kept with the writer files as they were when the read was asked: it stands only while they do.
            self.unlisted.update(((pid, sid), answered.get(sid)) for sid in missing
                                 if sid not in self.plane.member_rows.get(pid, {}))
        changed = bool(missing)
        for sid in sessions:
            at = self.members_sent[sid]["project"] if sid in self.members_sent else pid
            rows = self.plane.member_rows.get(at, {})
            if sid in rows:
                rows[sid] = rows[sid]._replace(record=sminos.session_record(sid))
                changed = changed or self.members_sent.get(sid) != self.fresh_frame(at, rows[sid])
        if changed or sessions & self.members_unsent:
            self.publish_members(time.monotonic())
        return not sessions & self.members_unsent

    def senders_before(self, log, sessions, message=False):
        """members_before for the sessions an upload of `log` carries. A
        channel's rows are empty by design (its view has no members), so
        each sender is asked of its own project now (member_project_now):
        its frame there, current and on the lane (member_under, as a
        request's target's is for its ask), goes first, and while it is not
        (not queued yet, or its row or record cannot make one yet) nothing
        of the channel's goes. The sender's project and its membership
        there are read together, fresh (sminos.member_project_now: a
        generation's last_project may predate a move), and a sender that is
        a member of no project now owes no frame (a `retire` since it
        wrote, a move into nothing, a move whose `joined` is not written
        yet). A project's log is members_before's alone.

        `message`: the frame carries a `say` or a `human` (CH2's M6). Its
        senders' frames are then looked for in the plane's rows as they are
        (member_on_lane): while the plane holds none for a sender that is a
        member of a project now, the frame waits for the plane's next
        ordinary read, and no view is read and no reconciliation run for it
        on the consumer's thread. A frame of CH1's kinds alone keeps this
        path (member_under)."""
        if log.id not in self.channels:
            return self.members_before(log, sessions)
        for sid in sorted(s for s in sessions if s):
            own = sminos.member_project_now(sid)
            if own is not None and not (self.member_on_lane(own, sid) if message else self.member_under(own, sid)):
                return False
        return True

    def mark_revoked(self, known):
        """The revocation set kept since the last tick applied to what is
        owed here: every event owed to a local member (the plane's rows) whose
        stored signer it names is marked revoked, its `refused-revoked`
        outcome recorded for the next upload pass (sminos.revoke_owed), and
        every `words?` out for an event it names dropped, so a verdict for
        it is no answer. The deliverers check the set themselves before each
        push; this is what stops an owed event at once, asked or not."""
        self.revoked_due = False
        try:
            revoked = rl10.revoked()
        except rl10.RevokedUnreadable as e:
            log("the revocation set cannot be read (%s): nothing owed is marked until the endpoint's next" % e)
            return
        if not any(revoked[k] for k in rl10.REVOKED_SETS):
            return
        for ask, held in list(self.asks.items()):
            if rl10.event_revoked(held["event"], revoked):
                del self.asks[ask]   # a verdict for it is no answer now
                self.asked.pop(held["key"], None)
        try:
            for pid, project in sorted(known.items()):
                for sid, m in sorted(self.plane.member_rows.get(pid, {}).items()):
                    for e in sminos.revoke_owed(project, m, revoked):
                        log("%s in %s is signed by a revoked key: marked refused-revoked for %s, never delivered"
                            % (sminos.event_ref(e), project.name, sid[:8]))
                        self.upload_soon(pid)
        except BaseException:
            self.revoked_due = True   # the next react tries again
            raise

    def ask_delayed(self, key, event, now):
        """One outstanding ask per stream, but only the same head inherits a failed push's wait and deadline."""
        last = self.ask_waits.get(key)
        if last is not None and last[:2] != (event["writer"], event["seq"]):
            self.ask_waits.pop(key)
            self.ask_retry.pop(key, None)
        return self.ask_retry.get(key, 0.0) > now

    def answered(self, held, outcome):
        """A failed or held push, replies included, would otherwise be asked about again at the endpoint's speed.
        Each key has its own retry deadline. Retry failures sooner: the bridge may be about to come up."""
        key = held["key"]
        # "recorded" settles a log event, but a reply still waits for its inbox (G15).
        missing = held.get("t") == "press?" and outcome == "recorded"
        if missing or isinstance(outcome, str) and outcome.startswith(("held:", "failed")):
            first, most = (ASK_FIRST, ASK_MOST) if outcome.startswith("held:") else (FAIL_FIRST, FAIL_MOST)
            event = held["event"]
            last = self.ask_waits.get(key)
            wait = first if last is None else min(most, 2 * last[2])
            self.ask_waits[key] = (event["writer"], event["seq"], wait)
            self.ask_retry[key] = time.monotonic() + wait
        else:
            self.ask_waits.pop(key, None)
            self.ask_retry.pop(key, None)
        if held.get("t") != "press?":   # a reply is no log's; it has no outcome to upload
            self.upload_soon(held["project"].id)   # its outcome goes up on the next pass

    def ask_words(self, known, only=None):
        """The words pass (RL10, O12 M6), after the react's upload pass, so an
        own event that could go up has gone up on this socket before its
        `words?`: for each local member of every project known here, the
        first owed event of each words-gated writer not yet asked
        (sminos.words_due) is sent as `words? {id, project, session, event}`,
        `project` the one whose log holds it (a `say` copies one message into
        two projects' logs), the event as stored with the endpoint's verdict
        left out, its session's
        member frame first (members_before). Queued as the host pass queues,
        in entries of at most LANE_ENTRY, none while the lane holds
        UPLOAD_AHEAD unsent: a broadcast to many sessions is asked across
        passes, never in one entry the lane must refuse. Each ask is held
        from when it is queued, with a WORDS_WAIT deadline; one not queued
        yet is not held, and is no attempt. A deadline passed is a failed
        attempt (sminos.words_unanswered), the event asked again under a new
        id. One whose signer is revoked is marked instead
        (sminos.revoke_owed), and one carrying a signer is not asked while
        the set cannot be read.

        Where the welcome advertised `reach` (P5 O18 D3, D8) the same pass
        asks `reach? {id, project, session, event}` alike about the first owed
        event of each writer a push would hand over as a peer frame
        (sminos.reach_due), the sending session's member frame first too when
        it is this machine's; one key's one ask out at a time, of either
        kind, so no writer has both. Its deadline is REACH_WAIT, and passing
        it counts nothing (expire_asks)."""
        now = time.monotonic()
        self.words_due, self.next_words = False, now + WORDS_EVERY
        try:
            self.expire_asks(now)
            if self.session_lane.queued() >= UPLOAD_AHEAD:
                self.words_due = True   # asked once the lane has room
                return
            try:
                revoked = rl10.revoked()
            except rl10.RevokedUnreadable:
                revoked = None
            batch, size = [], 0
            for pid, project in sorted(known.items()):
                if only is not None and pid not in only:
                    continue   # on the projection: the projects a fact named (react's Wants)
                rows = self.plane.member_rows.get(pid) or {}
                if not rows:
                    continue
                members = [m for _, m in sorted(rows.items())]
                log_ = self.words_log(project)   # on the projection: owed events from the addressed index (E3)
                owed = [(sid, e, "words?") for sid, due in sorted(sminos.words_due(project, members, log=log_).items())
                        for e in due]
                if self.reach:
                    owed += [(sid, e, "reach?") for sid, due in
                             sorted(sminos.reach_due(project, members, log=log_).items()) for e in due]
                # The endpoint decides by the recipient's record, a reach by the sending session's of this machine too.
                sessions = {sid for sid, _, _ in owed} | {
                    sminos.writer_session(e["writer"]) for _, e, kind in owed if kind == "reach?"
                    and sminos.writer_base(e["writer"]) == "%s/%s" % (sminos.host_name(),
                                                                      sminos.writer_session(e["writer"]))}
                if owed and not self.members_before(project, sessions):
                    if batch:
                        self.queue_asks(batch)
                    self.words_due = True   # asked once their members are queued
                    return
                for sid, e, kind in owed:
                    key = (pid, sid, e["writer"])
                    if key in self.asked or sminos.hold_for(sid):   # held (M3); queue_asks asks it last, afresh
                        continue
                    if self.ask_delayed(key, e, now):
                        continue
                    if isinstance(e.get("verified"), dict) and (revoked is None or rl10.event_revoked(e, revoked)):
                        if revoked is not None:
                            for x in sminos.revoke_owed(project, rows[sid], revoked):
                                log("%s in %s is signed by a revoked key: marked refused-revoked for %s, never "
                                    "delivered" % (sminos.event_ref(x), project.name, sid[:8]))
                                self.upload_soon(pid)
                        continue
                    ask = os.urandom(12).hex()
                    frame = {"t": kind, "id": ask, "project": pid, "session": sid,
                             "event": {k: v for k, v in e.items() if k != "verified"}}
                    n = len(json.dumps(frame, ensure_ascii=False).encode("utf-8"))
                    if batch and size + n > LANE_ENTRY:
                        self.queue_asks(batch)
                        batch, size = [], 0
                        if self.session_lane.queued() >= UPLOAD_AHEAD:
                            self.words_due = True   # the rest on a later pass
                            return
                    batch.append((ask, {"key": key, "project": project, "member": rows[sid], "event": e, "t": kind},
                                  frame))
                    size += n
            if batch:
                self.queue_asks(batch)
            if self.channels:
                self.ask_requests()
                self.ask_messages()
        except BaseException:
            self.words_due = True   # the next react tries again
            raise

    def ask_requests(self):
        """The ask pass's requests (CH1's M7, §6), behind its message asks:
        where the welcome listed both `reach` and `channels`, each open
        channel's pass (sminos_channels.carry_due, which carries out what
        needs no word, only trying each thread's wake lock), and each request
        it left pending `endpoint` asked `reach? {id, project: the channel,
        session: the thread's current session, event: the request, its
        verified left out}`, the thread's member frame first under its own
        project, as the plane last read it (member_on_lane: no view read, so
        nothing reconciled on the consumer's thread). One ask out at a time
        for a request, held under the event it asks about (sminos_channels.event_key) with the session and
        reach it was put for (ask_of). Not through queue_asks' hold filter:
        a stopped thread is asked about and placed while it stays stopped.
        Called only while a channel is open on this stream (Link.channels),
        so a machine that holds none pays nothing for it."""
        if not (self.reach and self.serves_channels):
            return
        chans = sminos.channels_module()
        for key in [k for k in self.request_words if k[0] not in self.channels]:
            del self.request_words[key]   # a word for a channel no longer open here: asked again once it is
        begun = time.monotonic()
        for key in [k for k, until in self.request_retry.items() if k[0] not in self.channels or until <= begun]:
            del self.request_retry[key]   # its channel closed, or its interval over (nothing it holds back now)
        for pid in sorted(self.channels):
            hl = self.logs.get(pid)
            if hl is None:
                continue
            channel = hl.project
            # The endpoint's words kept for this channel (request_answered), each used by this pass once: a request
            # its word could not commit (a wake in flight, a busy lock, an unreadable file) is asked about again
            # at the ordinary interval, never at the endpoint's reply speed.
            words = {k: self.request_words.pop(k) for k in [k for k in self.request_words if k[0] == pid]}
            try:
                # On the consumer's thread: every lock only tried (the wake lock, the store's, a finisher's), a busy
                # one left to a later pass, so a frame behind this tick is never held past its deadline.
                now = time.time()
                carried = chans.carry_due(channel, words=words, lock_until=now, wake_until=now, finishes=False)
            except (Exception, SystemExit) as e:  # noqa: BLE001 — one channel's failure is not the pass's
                failed = repr(e)
                if self.requests_failing.get(pid) != failed:
                    log("the requests of channel %s could not be carried out: %s" % (channel.name, failed))
                self.requests_failing[pid] = failed
                carried = []
            else:
                self.requests_failing.pop(pid, None)
            if any(o.state in chans.CARRIED for _, o in carried):
                self.upload_soon(pid)   # its statement goes up on the next pass
            at = time.monotonic()
            # A word whose request the pass could not evaluate (its input unreadable, the pass failed: no outcome
            # for it) could not commit either: asked again at the ordinary interval, as one whose outcome says so.
            evaluated = {chans.event_key(channel, r) for r, _ in carried}
            for key in words.keys() - evaluated:
                self.request_retry[key] = at + WORDS_EVERY
            for r, outcome in carried:
                key = chans.event_key(channel, r)
                if key in words and outcome.state not in chans.CARRIED and outcome.why != "moved":
                    # Its word could not commit (a wake in flight, a busy lock, an unreadable file): asked again at
                    # the ordinary interval, whatever other reply makes a pass due before it.
                    self.request_retry[key] = at + WORDS_EVERY
                elif outcome.state != "pending":
                    self.request_retry.pop(key, None)   # carried out, or ignored: nothing to ask again
                if (outcome.state, outcome.why) != ("pending", "endpoint"):
                    continue
                if key in self.asked or self.request_retry.get(key, 0.0) > at:
                    continue
                self.request_retry.pop(key, None)
                asked = chans.ask_of(channel, r)
                if asked is None:
                    continue
                if self.session_lane.queued() >= UPLOAD_AHEAD:
                    self.words_due = True   # asked once the lane has room
                    return
                if not self.member_on_lane(asked["project"], asked["session"]):
                    if asked["session"] in self.members_unsent:
                        self.words_due = True   # its frame waits for lane capacity: asked once it is queued
                    continue   # a row not there yet, or under another project: asked after the plane's next read
                ask = os.urandom(12).hex()
                # Under the channel's id, never the thread's project: the log a request is in is the scope the
                # endpoint verifies its signature under.
                self.hold_asks([(ask, {"key": key, "project": channel, "event": r, "t": "reach?",
                                       "request": {"session": asked["session"], "reach": asked["reach"]}},
                                 {"t": "reach?", "id": ask, "project": pid, "session": asked["session"],
                                  "event": {k: v for k, v in r.items() if k != "verified"}})])

    def plane_rows(self):
        """{session: (its project, its row)} as the plane last read them,
        over the projects known here (never a channel, whose view has no
        member): what a channel's choice of what to ask takes its rows from,
        so nothing on the consumer's thread reads a view for it. A session
        in two projects' rows (the plane read it across a move) is left out,
        asked about after the plane's next read."""
        rows, twice = {}, set()
        for pid, ms in self.plane.member_rows.items():
            p = self.member_known.get(pid)
            if p is None or pid in self.channels:
                continue
            for sid, m in ms.items():
                if sid in rows:
                    twice.add(sid)
                rows[sid] = (p, m)
        for sid in twice:
            del rows[sid]
        return rows

    def ask_messages(self):
        """The ask pass's channel messages (CH2's M6, the plan's §4), behind
        its message asks and beside ask_requests: where the welcome listed
        `channels`, for each open channel a thread of this machine is in
        (Link.channels and sminos_channels.held_channels, so a machine that
        holds none, or only follows channels, reads no channel's log for
        it), what sminos_channels.asks_due chooses (the first owed event of
        each writer of each such thread, by M2's selection, its row the
        plane's), each asked `words? | reach? {id, project: the channel,
        session: the thread's current session, event: as stored, its
        verified left out}`, its recipient's member frame first under its
        own project as the plane last read it (member_on_lane; for a
        `reach?`, the sending session's too when it is this machine's, under
        the project it is a member of now, sminos.member_project_now, as an
        upload's senders are read), else asked once the plane's next read
        has it. One ask out at a time for a thread and a writer, held under
        (channel id, thread, writer), marked a channel's, with its Owing (the
        thread, the session and the reach it was put for) and the event. An
        event of this machine's own writers is asked about only once its
        position has gone up on this stream (HubLog.sent: held by the
        endpoint, or its upload queued on the lane ahead of the ask), never
        while the upload waits for the endpoint's `have` or its frame is
        undrawn. An event whose word is kept and still good (words_kept) is
        asked about nothing more; one whose signer is revoked, or that carries a signer
        while the revocation set cannot be read, is not asked (the daemon's
        pass marks it). The answer is kept in a file and carried out by the
        daemon (on_words, on_reach): nothing here pushes, launches, or waits
        on a lock without a bound."""
        if not self.serves_channels:
            return
        now = time.monotonic()
        for key in [k for k, until in self.words_kept.items() if until <= now or k[0] not in self.channels]:
            del self.words_kept[key]
        chans = sminos.channels_module()
        held = self.channels & chans.held_channels()
        if not held:
            return
        rows = self.plane_rows()
        try:
            revoked = rl10.revoked()
        except rl10.RevokedUnreadable:
            revoked = None
        here = sminos.host_name()
        for pid in sorted(held):
            hl = self.logs.get(pid)
            if hl is None:
                continue
            channel = hl.project
            try:
                due = chans.asks_due(channel, rows, kept=set(self.words_kept), reach=self.reach)
            except (Exception, SystemExit) as e:  # noqa: BLE001 — one channel's failure is not the pass's
                failed = repr(e)
                if self.requests_failing.get(("messages", pid)) != failed:
                    log("the messages of channel %s could not be asked about: %s" % (channel.name, failed))
                self.requests_failing[("messages", pid)] = failed
                continue
            self.requests_failing.pop(("messages", pid), None)
            batch, size = [], 0
            for o, e, kind in due:
                key = (pid, o.thread, e["writer"])
                if key in self.asked:
                    continue
                if isinstance(e.get("verified"), dict) and (revoked is None or rl10.event_revoked(e, revoked)):
                    continue
                if hl.own(e["writer"]) and e["seq"] > hl.sent.get(e["writer"], 0):
                    continue   # this machine's own, not gone up on this stream yet: asked once its upload is queued
                if not self.member_on_lane(o.project, o.session):
                    if o.session in self.members_unsent:
                        self.words_due = True   # its frame waits for lane capacity: asked once it is queued
                    continue   # a row not there yet, or under another project: asked after the plane's next read
                sender = sminos.writer_session(e["writer"])
                if kind == "reach?" and sender and sminos.writer_base(e["writer"]) == "%s/%s" % (here, sender):
                    # The endpoint decides a reach by the sending session's record too, when it is this machine's:
                    # its frame under the project it is a member of now, read fresh as the upload path reads it
                    # (senders_before), never the plane's row from before a move; while the plane holds none
                    # there, asked after its next read. One a member of no project now owes no frame.
                    now_in = sminos.member_project_now(sender)
                    if now_in is not None and not self.member_on_lane(now_in, sender):
                        if sender in self.members_unsent:
                            self.words_due = True
                        continue
                ask = os.urandom(12).hex()
                frame = {"t": kind, "id": ask, "project": pid, "session": o.session,
                         "event": {k: v for k, v in e.items() if k != "verified"}}
                n = len(json.dumps(frame, ensure_ascii=False).encode("utf-8"))
                if batch and size + n > LANE_ENTRY:
                    self.queue_asks(batch)
                    batch, size = [], 0
                if self.session_lane.queued() >= UPLOAD_AHEAD:
                    self.words_due = True   # the rest on a later pass
                    return
                batch.append((ask, {"key": key, "project": channel, "event": e, "t": kind, "channel": True,
                                    "owing": o}, frame))
                size += n
            if batch:
                self.queue_asks(batch)

    def keep_channel_word(self, ask, held, kind, verdict, reason=None):
        """The endpoint's answer on a channel's message (CH2's M6, the plan's
        §4) kept, and nothing else done on the consumer's thread: one file
        (sminos_channels.keep_word), bound to the thread, the session and
        the reach the ask was put for and to the event; its key noted good
        for WORD_KEPT (words_kept); the daemon nudged, whose channel pass
        carries it out (carry_words). Its age is counted from when the
        reader took the frame (Link.received), so a consumer that dispatches
        it late buys it no more time. A file that cannot be written is said,
        and the event, still owed, is asked again by a later pass."""
        chans = sminos.channels_module()
        o, e = held["owing"], held["event"]
        self.message_silent.discard((held["key"], e["seq"]))
        now = time.time()
        at = min(self.received, now) if self.received is not None else now
        word = {"kind": kind, "verdict": verdict, "reason": reason, "thread": o.thread, "session": o.session,
                "reach": o.reach, "writer": e["writer"], "seq": e["seq"], "hash": sminos.event_hash(e),
                "at": at}
        try:
            chans.keep_word(o.channel.id, o.thread, ask, word)
        except OSError as err:
            log("the endpoint's word on %s in %s could not be kept (%s): asked again" % (
                sminos.event_ref(e), o.channel.name, err.strerror or type(err).__name__))
            return
        self.words_kept[chans.word_key(o, e)] = time.monotonic() + chans.WORD_KEPT - (now - at)
        sminos.nudge_daemon()

    def member_on_lane(self, project, session):
        """Whether the session's member frame is on the lane under `project`,
        its own project now, and current, as a request's ask needs it first
        (CH1's M7), read with no view: the row the plane last read there,
        its record read now (no lock), sent again when its frame changed
        (publish_members). False while the plane has no row for it there, or
        its frame names another project (it moved since the plane read it):
        the request stays pending and is asked by a later words pass, once
        the feed's rows have the row. A view
        reconciles, and a reconciliation replays the project's open entries,
        whose locks (a hand-off's cursor lock among them) no deadline bounds:
        nothing on the consumer's thread for a request waits on one (the
        frontier's second review, C1)."""
        rows = self.plane.member_rows.get(project.id, {})
        if session not in rows or project.id not in self.member_known:
            return False
        rows[session] = rows[session]._replace(record=sminos.session_record(session))
        if session in self.members_unsent or self.members_sent.get(session) != self.fresh_frame(project.id,
                                                                                              rows[session]):
            self.publish_members(time.monotonic())
        return session not in self.members_unsent \
            and (self.members_sent.get(session) or {}).get("project") == project.id

    def member_under(self, project, session):
        """Whether the session's member frame on the lane is its frame under
        `project`, its own project now, as an upload of a channel's log needs
        its sender's first (senders_before): members_before, and when the
        frame it leaves names another project or none (the plane read the session before it
        moved), that project's rows and those of the project the frame
        named read again and the members published; False while the frame
        is not there, the ask left to the next pass."""
        if not self.members_before(project, {session}):
            return False

        def under():
            return session not in self.members_unsent \
                and (self.members_sent.get(session) or {}).get("project") == project.id
        if under():
            return True
        sent = (self.members_sent.get(session) or {}).get("project")
        for p in ([self.member_known[sent]] if sent in self.member_known and sent != project.id else []) + [project]:
            self.plane.read_now(p)   # the feed's rows of it after a sync (its own reconciliation is daemon run's)
            self.member_known.setdefault(p.id, p)
        self.unlisted.pop((project.id, session), None)
        self.publish_members(time.monotonic())
        return under()

    def words_pass(self, known, only=None):
        """ask_words, timed into WORDS_TIMES's file when it names one."""
        path = os.environ.get(WORDS_TIMES)
        if not path:
            return self.ask_words(known, only)
        at, wall, cpu = time.time(), time.perf_counter(), time.thread_time()   # the main thread's own CPU
        try:
            self.ask_words(known, only)
        finally:
            with open(path, "a") as f:
                f.write(json.dumps({"at": at, "wall": time.perf_counter() - wall, "cpu": time.thread_time() - cpu,
                                    "asks": len(self.asks)}) + "\n")

    def queue_asks(self, batch):
        """One entry of the words pass, [(id, what it asks, frame)], queued,
        and each ask held from now until its answer or its deadline
        (WORDS_WAIT for a `words?`, REACH_WAIT for a `reach?`). An ask whose
        recipient this machine holds now (sminos.hold_now, read here, the
        last step before it goes: T1's M3), or about an event held for a
        thread whose record cannot be read (sminos.held_unreadable: T2's M3,
        which no pass asks about either), is dropped, neither sent nor held
        open; the pass that finds it deliverable asks it. A channel's ask
        (CH2's M6) is dropped too when the last check (sminos_channels.
        still_owed) no longer holds for its event: a removal, a hand-off,
        an end between the selection and the queuing sends no question."""
        held_now = {}
        for sid in dict.fromkeys(frame["session"] for _, _, frame in batch):
            held_now[sid] = sminos.hold_now(sid)

        def deferred(held, sid):
            e, project = held.get("event"), held.get("project")
            if held.get("channel"):
                # A channel's (CH2's M6): its membership and boundary read again, last before the frame goes, as
                # the selection read them; a hold's mark there is the thread's own, never a session's record.
                return not sminos.channels_module().still_owed(held["owing"], e)
            return e is not None and project is not None \
                and bool(sminos.held_unreadable(sminos.delivered_load(project, sid), e))
        batch = [(ask, held, frame) for ask, held, frame in batch
                 if not held_now[frame["session"]] and not deferred(held, frame["session"])]
        if batch:
            self.hold_asks(batch)

    def hold_asks(self, batch):
        """[(id, what it asks, frame)] sent, each ask held from now until its
        answer or its deadline (WORDS_WAIT for a `words?`, REACH_WAIT for a
        `reach?`, PRESS_WAIT for a `press?`), one out under its key."""
        self.session_lane.send([frame for _, _, frame in batch])
        now = time.monotonic()
        for ask, held, _ in batch:
            wait = {"reach?": REACH_WAIT, "press?": PRESS_WAIT}.get(held.get("t"), WORDS_WAIT)
            self.asks[ask] = {**held, "deadline": now + wait}
            self.asked[held["key"]] = ask

    def expire_asks(self, now):
        """Each ask past its deadline dropped; its event is asked again. A
        `words?` is counted a failed attempt (said in daemon.log at the
        first); a `reach?` is none: its delivery stays owed, never given up
        (P5 O18 D3, acceptance 5), said once while it goes unanswered. A
        channel's message's ask (CH2's M6), of either kind, counts nothing
        and writes nothing: it is asked again, never given up."""
        for ask, held in sorted(self.asks.items(), key=lambda kv: kv[1]["deadline"]):
            if held["deadline"] > now:
                break
            del self.asks[ask]
            self.asked.pop(held["key"], None)
            if held.get("channel"):
                # A channel's (CH2's M6), of either kind: dropped and asked again at the ordinary interval, and that
                # is all: no attempt counted, no member read, no lock, no record written, so never given up.
                said = (held["key"], held["event"]["seq"])
                if said not in self.message_silent:
                    self.message_silent.add(said)
                    log("the endpoint gave no answer on %s in %s within %g s: it stays owed, asked again each pass"
                        % (sminos.event_ref(held["event"]), held["project"].name,
                           REACH_WAIT if held.get("t") == "reach?" else WORDS_WAIT))
                continue
            if held.get("t") == "press?":
                # H6's G11: dropped and asked again, never counted and never given up: an endpoint answers nothing
                # about a press until it has read the org's state afresh on its link.
                if ("silent", held["reply"]) not in self.press_said:
                    self.press_said.add(("silent", held["reply"]))
                    log("the endpoint gave no answer on reply %s within %g s: it stays owed, asked again each pass"
                        % (held["reply"], PRESS_WAIT))
                continue
            if held.get("t") == "reach?":
                if held["key"] not in self.reach_silent:
                    self.reach_silent.add(held["key"])
                    log("the endpoint gave no answer on the reach of %s in %s within %g s: it stays owed, asked "
                        "again each pass" % (sminos.event_ref(held["event"]), held["project"].name, REACH_WAIT))
                continue
            attempts = sminos.words_unanswered(held["project"], held["member"], held["event"],
                                               "the endpoint gave no verdict within %g s" % WORDS_WAIT,
                                               log=self.delivery_log(held["project"], held["member"].session))
            if attempts == 1:
                log("the endpoint gave no verdict on %s in %s within %g s: it stays owed, asked again each pass"
                    % (sminos.event_ref(held["event"]), held["project"].name, WORDS_WAIT))
            self.upload_soon(held["project"].id)   # an attempt given up has its outcome to send

    def ask_presses(self, known):
        """The press pass (H6's G4, G5, §4), after the words pass: for each session of a project known here whose
        first owed reply (sminos_words.seen's `firsts`, the store read again only once it changed) the endpoint may
        be asked about now, `press? {id, project, session, reply: {key, text, at, proof}}`, its session's member
        frame first, current and on the lane under the reply's project (members_before, member_on_lane: a frame an
        unreadable record withheld is none), one ask out a session. Only on a link whose own welcome listed `press`
        (self.press, read here and again where the ask is queued); on any other a reply waits, said once. Asked:
        a session of this machine's rows there, not held (hold_for, and hold_now afresh last), its reply askable
        (sminos.reply_askable: no receipt of it awaiting its admission) and at none of G14's ends (sminos.reply_end,
        last: an end is the daemon's pass's to settle, and a read that cannot tell asks nothing). Each ask is its own lane entry, held
        PRESS_WAIT; past it, dropped and asked again, nothing counted (expire_asks, G11)."""
        words = sminos.words_module()
        try:
            owed = words.seen().firsts
        except words.Unreadable as e:
            if ("unread", str(e)) not in self.press_said:
                self.press_said.add(("unread", str(e)))
                log("the replies cannot be read (%s): none is asked about until they read" % e)
            return
        if owed and not self.press:
            if "no-press" not in self.press_said:
                self.press_said.add("no-press")
                log("the endpoint does not list `press`: %d repl%s wait%s for one that answers it" % (
                    len(owed), "y" if len(owed) == 1 else "ies", "s" if len(owed) == 1 else ""))
            return
        for (pid, sid), r in sorted(owed.items()):
            key = (pid, sid, "press?")
            # A session that lives on another machine since its move: the endpoint here judges the reply still, by the
            # owners it left with (the session move's X1), and it is passed on; no row or frame of it is asked for.
            left = sminos.home_module().left_for(sid) is not None
            if key in self.asked or self.ask_delayed(key, r["event"], time.monotonic()) or not left and sminos.hold_for(sid):
                continue
            project = known.get(pid)
            if left and project is not None:
                if sminos.reply_askable(r) and self.press and sminos.reply_end(r) == "":
                    self.ask_press(key, project, sid, r, sminos._reply_member(project, sid, r))
                continue
            if project is not None and sid not in (self.plane.member_rows.get(pid) or {}):
                self.members_before(project, {sid})   # a session the plane has not read there yet: read for it
            if project is None or sid not in (self.plane.member_rows.get(pid) or {}):
                if ("away", r["key"]) not in self.press_said:
                    self.press_said.add(("away", r["key"]))
                    log("reply %s waits: its session %s is no member of a project here the endpoint is told of"
                        % (r["key"], sid[:8]))
                continue
            if not sminos.reply_askable(r):
                continue
            if self.session_lane.queued() >= UPLOAD_AHEAD:
                self.words_due = True   # asked once the lane has room
                return
            if not self.members_before(project, {sid}) or not self.member_on_lane(project, sid):
                self.words_due = True   # asked once its member frame is queued, current, under this project
                continue
            if not self.press or sminos.reply_end(r) != "":
                continue   # G14's ends the daemon's to settle; the link's own `press` read again (G5)
            if sminos.hold_now(sid):
                continue   # read last, immediately before the frame goes (T1's M3)
            self.ask_press(key, project, sid, r, self.plane.member_rows[pid][sid])

    def ask_press(self, key, project, sid, r, member):
        ask, e = os.urandom(12).hex(), r["event"]
        frame = {"t": "press?", "id": ask, "project": project.id, "session": sid,
                 "reply": {"key": r["key"], "text": e["text"], "at": r["press"]["at"], "proof": r["press"]["proof"]}}
        self.hold_asks([(ask, {"key": key, "project": project, "member": member,
                               "event": e, "t": "press?", "reply": r["key"]}, frame)])

    def restated_due(self):
        """RL10: whether the restatement this connection's welcome began is
        whole on the lane, so `restated {}` may follow it (O10 M6: at
        `restated` the endpoint withdraws every session held before the
        welcome that the restatement left out, so it must never come early):
        the whole member set queued (members_whole, nothing of it waiting
        for room), every hub project known here opened by a scan — each
        `open` queues its hello, its machine and sessions' presence, its
        pending set when its bridges are read, and every result not yet
        acknowledged — each project's pending set that waited for its
        bridges sent since (Requests.stale), and the host events owed again
        at the open queued (host_owed)."""
        return self.restate_scanned and self.members_whole and not self.members_unsent \
            and not (self.requests.stale & self.opened) and not any(self.host_owed.values())

    # ---------------------------------------------------- on the projection (the events spec's M4)
    #
    # The uplink's work runs when a fact names it (react): the feed's rows, records and touches, the endpoint's
    # frames, the lane's writes, its deadlines. Every scope left undone keeps a reason to run again (defer: dirty
    # until a run of it is clean, at a pace, doubling up to the backstop; a scope that waited for the lane's room
    # runs again as soon as a write is taken), and a whole pass over everything runs every backstop_every() and at
    # each baseline and welcome: what a fact never named is found within it, from the files and the feed's rows,
    # never by a reconciliation (E1: that is daemon run's alone).

    def upload_soon(self, pid=None):
        """The project's upload pass (its outcomes and host messages too) at
        the next look; every open project's for None."""
        if pid is None:
            self.want.projects |= set(self.opened)
        else:
            self.want.projects.add(pid)

    def scan_soon(self):
        self.want.scan = True

    def words_soon(self, pid=None):
        """The words and reach asks of the project (every project's for None) at the next look."""
        if pid is None:
            self.words_due = True
        else:
            self.want.words.add(pid)

    def defer(self, scope):
        """A run of `scope` left work undone (the lane full, a frame its
        members must precede, a read the feed has not answered yet, a write
        that failed): it stays owed and runs again at its pace (RETRY_FIRST,
        doubling up to the backstop), or at once when the lane takes a write."""
        if scope in self.deferred_now:
            return
        self.deferred_now.add(scope)
        held = self.owed.get(scope) or {"tries": 0}
        tries = held["tries"] + 1
        self.owed[scope] = {"tries": tries,
                            "at": time.monotonic() + min(RETRY_FIRST * 2 ** min(tries - 1, 16), backstop_every())}
        self.figures["deferrals"] += 1

    def rerun(self, scope):
        """What an owed scope runs again (react)."""
        what = scope[0]
        if what == "project":
            self.want.projects.add(scope[1])
        elif what == "members":
            self.want.members = True
        elif what == "scan":
            self.want.scan = True
        elif what == "machine":
            self.want.machine = True
        elif what == "checkouts":
            self.want.checkouts = True
        elif what == "words":
            self.want.words_all = True
        elif what == "revoked":
            self.revoked_due = True
        else:
            self.want.everything()

    def words_log(self, project):
        """The project's log as the words and reach passes read it (E3): a
        projected log of the uplink's words index, its owed events from the
        addressed index, never the whole log; None with no words index."""
        logs = self.words_index
        if logs is None or sminos.is_channel_id(project.id):
            return None
        home = os.path.abspath(project.home)
        if logs.partial:
            if home not in logs.projects:
                logs.sync(project)   # first asked about: read whole once, by its files
            logs.drain()   # what the feed's touches noted since
        elif self.feed.mode == "standalone":
            self.feed.source.drain()   # what the uplink's own waiter noted since its step (a touch follows its note)
        return sminos.sibling_module("sminos_members").ProjectedLog(logs, project)

    def delivery_log(self, project, sid):
        """What a verdict's delivery reads of the project's log for `sid`
        (sminos_members.DeliveryLog), or None with no words index."""
        log_ = self.words_log(project)
        return log_.for_delivery(sid) if log_ is not None and sid else None

    def deliver_standalone(self, hl):
        """What an import made owed to this machine's members, delivered once
        from the uplink's own projection (standalone): its rows as the files
        give them (Members.drawn), nothing reconciled. Retries are `daemon run`'s: it runs beside a
        standalone uplink (whose parent it is) and delivers from the import's
        log poke with its own pacing, so nothing is kept owed here. A
        channel's is the daemon's."""
        if sminos.is_channel_id(hl.project.id):
            return
        local = self.feed.source
        local.step()
        # The import's append is read by its files now: the waiter's note of it may not have come yet, and nothing
        # else delivers it here (the delivery itself runs once, on this import).
        local.p.logs.sync(hl.project)
        sminos.forget_caches()
        view = local.members.drawn(hl.project, sminos.seats())
        total, reached = daemon.deliver_owed(hl.project, view)
        if total:
            log("delivered %d in %s to %s" % (total, hl.project.name, ", ".join(reached)))

    def fed_rows(self, pids=None):
        """The feed's rows of these projects (every one: None) into the
        plane's maps, and its records as the plane's `live`."""
        if pids is None:
            pids = set(self.feed.rows) | set(self.plane.member_rows) | set(self.plane.here)
        for pid in pids:
            self.plane.feed_rows(pid, self.feed.rows.get(pid), feed_mod.member_of)
        self.plane.live = self.feed.live

    def sessions_projects(self, sids):
        """The projects whose members, or whose presence last sent, hold these sessions."""
        out = {pid for pid, ms in self.plane.members.items() if ms & sids}
        out |= {pid for pid, sid in self.plane.sent if sid in sids}
        return out

    def take_feed(self):
        """What the feed brought since the last take, applied to the plane,
        and the work it names wanted. A new baseline is everything again,
        against what was already published (E8): a member it lacks goes up
        `gone`, a session no longer here as not running, and every
        file-backed pass runs from the files."""
        if self.feed.mode == "standalone":
            self.feed.source.step()
        ch = self.feed.take()
        if not ch:
            return ch
        w = self.want
        if ch.refused:
            raise FeedLost("the provider refused the feed: %s" % ch.refused)
        if ch.rebased:
            self.figures["rebases"] += 1
            # A miss and its answer were read against the history this baseline replaces: asked again (E5).
            self.unlisted.clear()
            self.synced_at.clear()
            self.sync_asked.clear()
            self.fed_rows(None)
            w.everything()
            self.socks_held = None
            self.resync_words()
        if ch.rows and not ch.rebased:
            # New evidence of these projects' members: a session found unlisted there is looked for again.
            self.unlisted = {k: v for k, v in self.unlisted.items() if k[0] not in ch.rows}
            self.fed_rows(ch.rows)
            w.presence |= ch.rows
            w.words |= ch.rows
            w.members = w.machine = w.warm = True
        if ch.live:
            self.plane.live = self.feed.live
            w.presence |= self.sessions_projects(ch.live)
            w.warm = True
            if self.requests.followed or ch.live & set(self.plane.bridges.held):
                w.members = True   # a bridge's launch rides its frame
        for t in ch.touches:
            self.touched(t)
        if any(t.get("cls") == "nudge" for t in ch.touches):
            # `daemon profile`: one look a take, its window beginning after this react. One nudge is two
            # touches (its poke, and daemon/nudge's write), which a take holds together once both have come.
            profile.noticed("uplink")
        for ident in ch.synced:
            for pid, (asked, _, sids) in list(self.sync_asked.items()):
                if asked == ident:
                    self.synced_at[pid] = sids
                    del self.sync_asked[pid]
                    w.projects.add(pid)
                    w.words.add(pid)
                    w.members = True
        return ch

    def nudged(self, pid):
        """A nudge (sminos.nudge_daemon, an older copy's only hint). Naming a
        project: that project's passes (a scan when it is not open here).
        Naming none: what it asks for is the writes beside it, which come as
        facts of their own (this version's pokes; an older copy's write,
        found by `daemon run`'s writer pass on the nudge), so it fans out to
        every project only when no specific fact comes within NUDGE_QUIET
        of it, either side (nudge_due), and at most every FANOUT_EVERY."""
        mono = time.monotonic()
        if pid:
            self.figures["nudges, a project"] += 1
            self.want.projects.add(pid)
            self.want.words.add(pid)
            if pid not in self.opened:
                self.want.scan = True
            self.specific_at = mono
            return
        self.figures["nudges"] += 1
        if mono - self.specific_at <= NUDGE_QUIET:
            return   # accounted for by what came just before it
        if self.nudge_at is None:
            self.nudge_at = mono

    def nudge_due(self, mono):
        """When the nudge held unaccounted fans out (None: none held); a
        specific fact since it accounts for it."""
        if self.nudge_at is None:
            return None
        if self.specific_at >= self.nudge_at:
            self.nudge_at = None
            return None
        return max(self.nudge_at + NUDGE_QUIET, self.fanout_at + FANOUT_EVERY)

    def touched(self, t):
        """A fact the feed told (a hint: the file is read here)."""
        cls, pid, path = t.get("cls"), t.get("project"), t.get("path") or ""
        w = self.want
        if cls != "nudge":
            self.specific_at = time.monotonic()   # what a nudge beside it asks for (nudged)
        if cls == "log":
            if pid:
                w.projects.add(pid)
                w.words.add(pid)
                if self.unlisted:
                    # A session found no member here was found so before this write: a write of its own (a
                    # join) is newer evidence, so it is looked for again, its upload waiting for a fresh read.
                    name = path.rsplit("/", 1)[-1]
                    self.unlisted = {k: v for k, v in self.unlisted.items() if k[0] != pid or k[1] not in name}
                answered = self.synced_at.get(pid)
                if answered:
                    # An answer not yet spent, about a session that wrote since: no longer one that it is absent.
                    self.synced_at[pid] = {sid: keys for sid, keys in answered.items()
                                           if sid not in path.rsplit("/", 1)[-1]}
                if pid not in self.opened and sminos.is_channel_id(pid):
                    # A channel this machine left: a request or a message written in it brings it back
                    # (may_leave), which only a scan decides; nothing else names it (the high review, M4).
                    w.scan = True
                if self.words_index is not None and self.words_index.partial:
                    self.words_index.note(os.path.join(sminos.root(), *path.split("/")), t.get("kind") or "changed")
        elif cls in ("host", "outcomes"):
            if pid:
                w.projects.add(pid)
        elif cls in ("project", "org"):
            w.scan = True
            w.checkouts = cls == "project" or w.checkouts   # a registration's root: what is held here, and followed
        elif cls == "policy":
            w.machine = w.checkouts = True
            self.next_checkouts = 0.0
        elif cls in ("session-record", "thread"):
            w.members = True
            w.words_all = True   # a hold or a record that reads again: what was held is asked now
            if cls == "thread" and self.serves_channels:
                w.scan = True    # a thread's channels: which channel logs are held here and which followed
        elif cls == "words":
            w.words_all = True
        elif cls == "bridge-sock":
            self.socks_held = None
            name = path.rsplit("/", 1)[-1]
            sid = name[:-len(".sock")] if name.endswith(".sock") else ""
            w.presence |= self.sessions_projects({sid})
            w.members = True
        elif cls == "bridge-kept":
            self.rpcs.reconcile_soon()
        elif cls == "delivered":
            if pid:
                w.words.add(pid)   # a head moved: what the record owes next is asked (a kept verdict's successor)
        elif cls == "nudge":
            self.nudged(pid)   # and `daemon profile`'s look, once for the take (take_feed)

    def resync_words(self):
        """The words index's projects read again by their files (a baseline,
        the backstop): what a lost touch would have told is read."""
        logs = self.words_index
        if logs is not None and logs.partial:
            for home in sorted(logs.projects):
                logs.sync_home(home)

    def sync_now(self, project):
        """The project's rows as its files give them now, waited for (a
        subscribe of a session the rows lack, an RPC's check): at most
        SYNC_WAIT, the rows held meanwhile standing after it."""
        ident = self.feed.sync(project.id)
        began = time.monotonic()
        deadline = began + SYNC_WAIT
        self.figures["syncsWaited"] += 1   # the hold this costs its thread (M8 measures it on the fleet)
        while time.monotonic() < deadline:
            ch = self.take_feed()
            if ident in ch.synced:
                held = int((time.monotonic() - began) * 1000)
                self.figures["syncWaitMs"] += held
                self.figures["syncWaitMaxMs"] = max(self.figures["syncWaitMaxMs"], held)
                return True
            if self.feed.mode == "standalone":
                # The uplink's own projection reads at once (Local.sync): no answer is a read that was not whole,
                # which waiting does not change. The rows as last told stand; the project's passes run again at
                # their pace, which read it again.
                self.defer(("project", project.id))
                return False
            self.feed.inbox.wait(max(0.0, min(0.1, deadline - time.monotonic())))
        self.figures["syncWaitMs"] += int(SYNC_WAIT * 1000)
        self.figures["syncWaitMaxMs"] = max(self.figures["syncWaitMaxMs"], int(SYNC_WAIT * 1000))
        log("the feed did not answer a read of %s within %g s: its rows as last told" % (project.name, SYNC_WAIT))
        return False

    def ask_sync(self, project, sessions):
        """members_before's fresh read, not waited for: {session: its writer
        files (writer_files) when the read was asked} once the feed has
        answered a read asked for these sessions (then one still not in the
        rows is no member there); else False, and one is asked (once, for
        every session missed so far), the caller deferring until its
        `synced`. The answer is bound to the read it asked for: it holds only
        for the sessions it was asked for, only while their writer files are
        as they were when it was asked (a join written meanwhile may postdate
        the read), and is spent by the check it answers."""
        pid = project.id

        def standing(answered):
            return answered is not None and sessions <= set(answered) and all(
                answered[sid] is not None and answered[sid] == writer_files(project, sid) for sid in sessions)

        answered = self.synced_at.pop(pid, None)
        if standing(answered):
            return answered
        asked = self.sync_asked.get(pid)
        if asked is None or not sessions <= set(asked[2]) or time.monotonic() - asked[1] > SYNC_WAIT \
                or not all(asked[2][sid] is not None and asked[2][sid] == writer_files(project, sid)
                           for sid in sessions):
            keys = dict(asked[2]) if asked is not None else {}
            keys.update({sid: writer_files(project, sid) for sid in sessions})   # taken before the read is asked
            self.sync_asked[pid] = (self.feed.sync(pid), time.monotonic(), keys)
            if self.feed.mode == "standalone":
                self.take_feed()
                answered = self.synced_at.pop(pid, None)
                if standing(answered):
                    return answered
        return False

    def socks(self):
        """The bridges' sockets (plane.bridge_socks), listed again only after
        a fact of the bridges' directory, a baseline or the backstop."""
        if self.socks_held is None:
            self.socks_held = plane.bridge_socks()
        return self.socks_held

    def window_deferred(self, pid, waiting=True):
        """An upload or host message of the project held at UPLOAD_AHEAD
        (`waiting`), or sent with no project waiting any more: the window's
        figures (the status file), and a daemon.log line at each start and
        end of a full window."""
        win = self.window
        if waiting:
            win["deferrals"] += 1
            win["lastDeferred"] = time.time()
            if not win["waiting"]:
                win["since"] = time.time()
                log("the upload window is full (%d bytes unsent on the lane): uploads wait for its room"
                    % self.log_lane.queued())
            win["waiting"].add(pid)
            self.defer(("project", pid))
        elif pid in win["waiting"]:
            win["waiting"].discard(pid)
            if not win["waiting"]:
                win["lastDrained"] = time.time()
                log("the upload window drained after %.1f s" % (time.time() - (win["since"] or time.time())))

    def wait_for(self):
        """How long serve_link waits for its next item: until the next
        deadline (None: none, it waits for a fact)."""
        if self.generation is None:
            return None
        mono = time.monotonic()
        if self.want.any():
            # Asked for during the last react (a withheld upload's scan, a transition's upload, a nested sync's
            # facts): run at once, a few times running; a pass that keeps asking for itself goes at RETRY_FIRST,
            # never a spin (its work is owed scopes' then).
            self.followups += 1
            return 0.0 if self.followups <= FOLLOWUPS else RETRY_FIRST
        self.followups = 0
        cands = [self.next_backstop]
        cands += [held["at"] for held in self.owed.values()]
        cands += [at for pid, at in self.fates.next.items() if pid in self.opened]
        if self.asks:
            cands.append(min(held["deadline"] for held in self.asks.values()))
        # A channel request held back until its interval is over, a kept word until it goes stale: each is asked
        # again by a words pass then (react's words_due), which no fact would run (the high review, M4).
        later = [*self.request_retry.values(), *self.words_kept.values(), *self.ask_retry.values()]
        if later:
            cands.append(min(later))
        if self.plane.subs:
            cands.append(mono + SUBS_EVERY)
        if self.plane.warmer.round:
            cands.append(mono + plane.WARM_EVERY)
        if self.warm_owed and self.plane.warmer.next_round is not None:
            cands.append(self.plane.warmer.next_round)
        _, probe = self.plane.bridges.due(mono, self.rpcs.evidence())
        if probe is not None:
            cands.append(probe)
        due = self.nudge_due(mono)
        if due is not None:
            cands.append(due)
        reqs = self.requests
        cands += [reqs.retry_at[sid] for sid in reqs.followed if sid not in reqs.readers and sid in reqs.retry_at]
        cands += [since + requests.HOLD_MAX for pid, since in reqs.holding.items() if pid in reqs.stale]
        cands += [due for due, _ in self.move_asks.values()] + ([self.hear_again] if self.hear_again else [])
        due = self.rpcs.next_due()
        if due is not None:
            # The RPCs' own clock (wall time by default): how long until then, on this one.
            cands.append(mono + max(0.0, due - self.rpcs.clock()))
        if archive.archive_every() > 0:
            cands.append(mono + max(0.0, self.next_confirm - time.time()))
        if self.status_said is not None and self.status_said != self.status_now():
            cands.append(self.status_at + STATUS_EVERY)
        return max(0.0, min(cands) - mono)

    def step(self):
        """After each batch: a react."""
        self.react()

    def paced_reruns(self, rerun, mono):
        """After the passes: a scope this react ran again that no pass
        cleared or deferred anew, and that is still due, is next due one
        backoff later (its tries one more: 0.5, 1, 2, 4 s ... up to the
        backstop), never at once again: a scope nothing clears waits, it does
        not spin."""
        for scope in rerun:
            held = self.owed.get(scope)
            if held is not None and scope not in self.deferred_now and held["at"] <= mono:
                held["tries"] += 1
                held["at"] = mono + min(RETRY_FIRST * 2 ** min(held["tries"] - 1, 16), backstop_every())

    def ran_credit(self):
        """A write of the lane was taken: what waits for its room may run."""
        self.credit = True

    def react(self):
        """Between frames, on the projection: the feed taken, then what the
        facts, the deadlines due and the owed scopes ask for, and nothing
        else (the module docstring's passes, scoped: Wants). Every backstop
        it is everything."""
        if self.generation is None:
            return
        mono = time.monotonic()
        self.figures["reacts"] += 1
        self.take_feed()
        if self.feed.mode == "provider" and self.feed.source.lost_for() > feed_mod.LOST_AFTER:
            raise FeedLost("the provider's feed has been gone %.0f s (%s)" % (
                self.feed.source.lost_for(), self.feed.source.why))
        if self.feed.mode == "standalone" and self.feed.source.p.recovered:
            # Its own projection ran blind (no kernel waiter at its start) and can have one now: only daemon
            # run's loop restarts a projection in place, so this one ends, and the restart builds it on a waiter.
            raise FeedLost("the uplink's own projection can have a kernel waiter again (it was refused: %s)"
                           % self.feed.source.p.blind)
        changed = self.plane.bridges.take_changed()
        if changed:
            self.want.presence |= self.sessions_projects(changed)
            self.want.members = True
        # P5 O9: a bridge's mode re-read every BRIDGE_RECHECK where it pushes no status line (one older than
        # M5) and where a reload's evidence is owed; an answer that moved comes back as take_changed's.
        evidence = self.rpcs.evidence()
        probe, _ = self.plane.bridges.due(mono, evidence)
        if probe:
            socks = self.socks()
            for sid in probe:
                self.plane.bridges.answers(sid, mono, socks)
                if sid in evidence:
                    self.plane.bridges.evidence_probe(sid, mono)
        due = self.nudge_due(mono)
        if due is not None and mono >= due:
            # A nudge nothing specific accounted for: every open project's upload pass, every words and reach
            # ask and a scan.
            self.nudge_at = None
            self.fanout_at = mono
            self.figures["fan-outs"] += 1
            self.upload_soon(None)
            self.want.words_all = True
            self.want.scan = True
        if mono >= self.next_backstop:
            self.next_backstop = mono + backstop_every()
            self.figures["backstops"] += 1
            self.want.everything()
            self.socks_held = None
            self.rpcs.reconcile_soon()
            if self.feed.mode == "standalone":
                self.feed.source.backstop()
                self.take_feed()
            self.resync_words()
        rerun = []
        for scope, held in list(self.owed.items()):
            if held["at"] <= mono or (self.credit and scope[0] in ("project", "members", "words", "scan", "machine",
                                                                   "checkouts")):
                self.rerun(scope)
                rerun.append(scope)
        self.credit = False
        self.want.projects |= self.fates.ripe(self.opened)
        w, self.want = self.want, Wants()
        if w.whole:
            w.everything()
        # A request's interval or a kept word that ran out: dropped here, as the words pass drops them, and that
        # pass run, so it is asked again now and never wakes this loop twice.
        over = [k for k, until in self.request_retry.items() if until <= mono]
        for k in over:
            del self.request_retry[k]
        stale = [k for k, until in self.words_kept.items() if until <= mono]
        for k in stale:
            del self.words_kept[k]
        again = [k for k, until in self.ask_retry.items() if until <= mono]
        for k in again:
            del self.ask_retry[k]
        over += again
        if self.words_due or (self.asks and min(h["deadline"] for h in self.asks.values()) <= mono) or over or stale:
            w.words_all = True
        # The invocation's caches are this thread's (sminos.forget_caches): each react reads the files as they
        # are now; where a directory resolves to is kept but for a scan or a whole pass, which a registration, a
        # .smns or a nudge asks for.
        sminos.forget_caches(keep_resolution=not (w.whole or w.scan))
        self.deferred_now = set()
        ran = set()
        try:
            self.react_passes(w, ran)
        finally:
            for scope in ran - self.deferred_now:
                self.owed.pop(scope, None)
            self.paced_reruns(rerun, mono)
            if self.watch is not None:
                now = time.monotonic()
                self.watch.want({p for p in (s.path(now) for s in self.plane.subs.values()) if p})
            self.write_status()
            if time.monotonic() - self.logs_let_go >= LOGS_KEEP:
                self.logs_let_go = time.monotonic()
                sminos.forget_logs()
            profile.after_pass()

    def react_passes(self, w, ran):
        """react's passes, in order: the member set first, and while it is
        unsent every scan, hello, upload and host message is held behind it
        (owed); then the scan, the projects' upload passes; the plane; the
        words asks behind the upload pass."""
        now = time.time()
        held = True
        if w.whole:
            ran.add(("passes",))   # a whole pass is what a failed one owes: kept owed only if this one fails too
        try:
            if w.whole or w.scan:
                self.member_known = {p.id: p for p in sminos.known_logs()}
            if w.whole or w.members or self.members_unsent:
                ran.add(("members",))
                self.publish_members(time.monotonic())
            held = bool(self.members_unsent)
            if held:
                self.defer(("members",))
            self.complete_transitions()
            if held and (w.machine or w.checkouts):
                # Behind the member set, like the scan: a held project's presence or a policy change kept owed.
                ran.add(("machine",))
                self.defer(("machine",))
                if w.checkouts:
                    ran.add(("checkouts",))
                    self.defer(("checkouts",))
            if w.whole or w.scan:
                ran.add(("scan",))
                if held:
                    self.defer(("scan",))
                else:
                    if w.whole or w.checkouts:
                        self.next_checkouts = 0.0
                    self.scan_now()
                    ran.add(("machine",))   # a scan's machine presence
                    if w.whole or w.checkouts:
                        ran.add(("checkouts",))   # read afresh (next_checkouts 0); a scan on cached ones owes them still
            elif (w.machine or w.checkouts) and not held:
                self.sync_policy()   # a policy file moved: a change made here is asked of the endpoint
                if w.checkouts:
                    self.next_checkouts = 0.0
                self.machine_presence(time.monotonic())
                ran.add(("machine",))
                if w.checkouts:
                    ran.add(("checkouts",))
            every = archive.archive_every()
            if every > 0 and now >= self.next_confirm and not held:
                self.next_confirm = now + every
                for pid in sorted(self.opened):
                    self.log_lane.send([self.logs[pid].hello(self.follows.get(pid, False))])
            projects = set(self.opened) if w.whole else (w.projects & self.opened)
            projects |= self.hear_moves()
            for pid in sorted(projects):
                ran.add(("project", pid))
                if held:
                    self.defer(("project", pid))
                    continue
                self.upload_pass(self.logs[pid])
            self.confirm_moves(time.monotonic())
            self.failing = ""
        except EndStream:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — said once while it keeps failing; owed meanwhile
            ran.add(("passes",))
            self.defer(("passes",))
            if repr(e) != self.failing:
                self.failing = repr(e)
                log("syncing failed: %r" % e)
        try:
            opened = self.open_projects()
            due = set(opened) if w.whole else (w.presence & set(opened))
            # The warmer's round begins WARM_EVERY after it is handed the members: a hand-over owes that round.
            warmer = self.plane.warmer
            self.warm_owed = self.warm_owed or w.warm
            began = warmer.next_round is not None and time.monotonic() >= warmer.next_round
            warm = w.warm or (self.warm_owed and began)
            self.post_session(self.plane.tick_fed({pid: self.logs[pid].project for pid in opened}, due,
                                                  warm=warm, socks=self.socks()))
            if warm and began:
                self.warm_owed = False
            self.relay_requests()
            self.relay_rpcs()
            if self.revoked_due:
                ran.add(("revoked",))
                self.mark_revoked(self.member_known)
                if self.revoked_due:
                    self.defer(("revoked",))
            if w.words_all or w.words:
                ran.add(("words",))
                if held:
                    # Behind the member set no ask goes, but one past its deadline is dropped now (and asked again
                    # when the lane has room): an expired deadline left in place would make every wait zero.
                    self.expire_asks(time.monotonic())
                    self.defer(("words",))
                else:
                    self.words_pass(self.member_known, only=None if w.words_all else w.words)
                    self.ask_presses(self.member_known)
                    if self.words_due:
                        self.defer(("words",))
            if self.restating and self.restated_due():
                self.session_lane.send([{"t": "restated"}])
                self.restating = False
            self.plane_failing = ""
        except EndStream:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — said once while it keeps failing
            ran.add(("passes",))
            self.defer(("passes",))
            if repr(e) != self.plane_failing:
                self.plane_failing = repr(e)
                log("the session plane failed: %r" % e)

    def scan_now(self):
        """The scan, on the projection: the hub projects known here
        looked over (registrations, the org's directory, the leaving counts,
        each one's consent at its files), a new one opened, one gone ending
        the stream, and the machine's presence."""
        self.sync_policy()
        register_own(self.cred)
        known = hub_projects(self.cred)
        left, back = self.leave_pass(known)
        if back:
            known = hub_projects(self.cred)
        for pid in left:
            known.pop(pid, None)
        for pid in sorted(known):
            if self.withdrawn(known[pid]):
                known.pop(pid)
        gone = sorted(self.opened - set(known))
        if gone:
            raise EndStream("no longer a hub project of org %s here: %s" % (
                self.cred["org"], ", ".join(self.logs[pid].project.name for pid in gone)))
        for pid in self.opened:
            self.logs[pid].project = known[pid]
        for pid in sorted(set(known) - self.opened):
            self.open(self.log_of(pid, known))
        self.machine_presence(time.monotonic())
        self.restate_scanned = True

    def status_now(self):
        """What the status file says, but its time."""
        feed = self.feed
        win = self.window
        return {"mode": feed.mode, "epoch": feed.epoch, "gen": feed.gen, "feed": dict(feed.stats),
                "window": {"deferrals": win["deferrals"], "waiting": len(win["waiting"]),
                           "since": win["since"] if win["waiting"] else None, "lastDeferred": win["lastDeferred"],
                           "lastDrained": win["lastDrained"]},
                "reconciles": sminos.RECONCILES[0], "figures": dict(self.figures), "owed": len(self.owed),
                "logs": dict(self.words_index.stats) if self.words_index is not None else None,   # E3: "whole" reads
                "connection": self.generation, "bridges": self.plane.bridges.counts()}

    def write_status(self, force=False):
        """daemon/uplink-status.json, when what it says moved, at most every
        STATUS_EVERY (the bench's saturation scenario reads the window;
        the tests read the reconciliations, none on the projection)."""
        body = self.status_now()
        # A wake for the write (wait_for's status deadline) may come a hair early: within STATUS_SLACK it writes,
        # rather than leave the write to one more wake a few milliseconds later.
        if not force and (body == self.status_said or time.monotonic() - self.status_at < STATUS_EVERY - STATUS_SLACK):
            return
        self.status_said, self.status_at = body, time.monotonic()
        try:
            sminos.write_json(status_path(), {"pid": os.getpid(), "at": time.time(), **body})
        except OSError:
            pass


def serve(stream, cred, ended, kept):
    """Handle one connection's frames until it closes, a write is not
    delivered, or the uplink ends; whether the endpoint welcomed it. A wake
    (the session plane's readers, the feed, the watch) is a react after the
    batch in hand; at most one waits. `stream` is RL10's SocketTransport,
    its welcome first; `kept` what the uplink keeps across connections."""
    woken = threading.Event()

    def wake():
        if not woken.is_set():
            woken.set()
            stream.items.put(("wake",))

    link = Link(cred, kept.logs, ended, wake, kept.bridges, kept.reqs, kept.rpcs, kept.warmer, transport=stream,
                feed=kept.feed, words_index=kept.words_index, watch=kept.watch)
    kept.wake = wake
    WAKES.append(wake)
    try:
        return serve_link(link, stream, ended, woken)
    finally:
        WAKES.remove(wake)
        kept.wake = lambda: None
        link.close()


def serve_link(link, stream, ended, woken):
    """serve's loop: the connection's frames, the wakes and the lane's
    answers in arrival order — ("sent", thens) runs the continuations of what
    was written, ("closed", NotDelivered) ends the connection. What is queued
    when the main thread looks up is one batch (DRAIN_FRAMES, DRAIN_FOR), its
    imports delivered once, then one react: a react can be slow (a whole
    pass, a delivery to a slow session), and one a frame would let a burst
    queue for minutes."""
    welcomed = False

    while True:
        # Before every frame, not only when the stream is quiet: a hub that
        # never pauses must not keep an orphan or a stopped uplink alive.
        if ended():
            return welcomed
        try:
            item = stream.items.get(timeout=link.wait_for())
        except queue.Empty:
            item = None
        try:
            try:
                taken, until = 0, time.monotonic() + DRAIN_FOR
                while item is not None:
                    if item[0] == "closed":
                        if isinstance(item[1], EndStream):
                            raise item[1]   # a lane's write not delivered
                        log("the stream closed: %s" % item[1])
                        return welcomed
                    if item[0] == "sent":
                        link.ran(item[1])
                    elif item[0] == "wake":
                        woken.clear()
                    else:
                        try:
                            frame = codes.loads(item[2])
                        except ValueError as e:
                            log("a frame that is not JSON (%s): ignored" % e)
                            frame = None
                        if isinstance(frame, dict) and frame.get("t") == "welcome":
                            welcomed = True
                        if frame is not None:
                            link.received = item[3] if len(item) > 3 else None
                            link.dispatch(frame, stream)
                    taken += 1
                    if taken >= DRAIN_FRAMES or time.monotonic() >= until or ended():
                        break
                    try:
                        item = stream.items.get_nowait()
                    except queue.Empty:
                        item = None
            finally:
                # What the batch imported reaches its members whatever ended
                # it: a write that failed, the connection's close, the uplink's end.
                link.deliver_imports()
            link.step()
        except FeedLost:
            raise
        except NotDelivered as e:
            log("a write was not delivered (%s): reconnecting, to redo the handshake" % e)
            return welcomed
        except Stopping as e:
            log("%s: the stream is closed" % e)
            return welcomed
        except EndStream as e:
            log("%s: reconnecting" % e)
            return welcomed


def take_lock():
    lf = open(daemon.daemon_path("uplink.lock"), "a+")
    try:
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lf.seek(0)
        sminos.die("an uplink already runs for %s (%s)" % (sminos.root(), lf.read().strip() or "pid unknown"), 1)
    lf.seek(0)
    lf.truncate()
    lf.write("pid %d since %s" % (os.getpid(), sminos.now()))
    lf.flush()
    return lf


PARENT = [0]   # the `daemon run` this uplink ends with (cmd_uplink), its Watch's exit watch
WAKES = []     # the wake of the connection being served (serve): a SIGTERM wakes it (stop_on)


def supervisor():
    """The pid of the `daemon run` that spawned this uplink, as it said at
    spawn; for an uplink started by hand, this process's parent now."""
    said_ = os.environ.pop(daemon.UPLINK_PARENT_ENV, "")
    return int(said_) if said_.isdigit() else os.getppid()


class Kept:
    """What the uplink keeps across its connections: the projects' log
    planes, the bridges' followers, the plane's warmer, the requests and the
    RPCs, for the identity `cred` names. `adopt` takes another (RL10: a
    welcome that renamed the machine): the log planes, which hold no thread
    and no file of their own beyond each project's, start over under the new
    name; the requests and the RPCs are renamed in place, never replaced,
    since each is the one owner of its file under daemon/ (the RPC ledger,
    what is owed) and of the threads that write it — an RPC's worker may be
    inside its checks across the welcome, and a second owner would run its
    op again. `ledger`: the RPCs', read before the first hello, which tells
    its name."""

    def __init__(self, cred, feed, words_index=None, watch=None, ledger=None):
        # Each bridge's pushed status line is followed (M5, E8); one that pushes none is probed (Bridges).
        self.bridges, self.warmer = plane.Bridges(), plane.Warmer()
        self.feed, self.words_index, self.watch = feed, words_index, watch   # the projection (M4)
        self.wake = lambda: None   # the connection's in hand (serve)
        self.cred = None
        self.reqs = requests.Requests(cred["machine"])
        self.rpcs = rpc.Rpcs(cred["machine"], ledger=ledger)
        self.adopt(cred)

    def adopt(self, cred):
        if self.cred is not None and (self.cred["machine"], self.cred["org"]) == (cred["machine"], cred["org"]):
            self.cred = cred
            return
        self.cred, self.logs = cred, {}
        self.reqs.rename(cred["machine"])
        self.rpcs.rename(cred["machine"])

    def close(self):
        self.reqs.close()
        self.feed.close()
        if self.watch is not None:
            self.watch.close()


def rl10_connection(info, kept, ended, setup, ledger):
    """One connection to the endpoint (RL10): dialled, `hello` and its
    welcome, the identity kept (sminos_rl10.welcomed: the cutover), then its
    frames served until it closes; what the uplink keeps, or False when it
    was not welcomed. `kept` is adopted for the identity the welcome gave;
    with none yet, it is made, over `setup()`'s (feed, words index, watch)."""
    try:
        conn = rl10.Connection.dial(info["socket"])
    except OSError as e:
        log("the endpoint does not answer at %s (%s)" % (info["socket"], " ".join(str(e).split()) or type(e).__name__))
        return False
    try:
        ledger.readable()   # one that could not be read or named is tried again
        ledger.said = ledger.name
        welcome = conn.handshake(rl10.hello_frame(info["token"], hublog.desk()["sminos"], policy.wire_policy(),
                                                  ledger.said))
        identity = rl10.welcomed(welcome)
    except (rl10.Refused, ValueError) as e:
        log("the endpoint did not welcome this machine: %s" % e)
        conn.close()
        return False
    except OSError as e:
        log("the endpoint's welcome could not be kept (%s): the connection is closed" % e)
        conn.close()
        return False
    cred = rl10.credential(identity)
    if kept is None:
        kept = Kept(cred, *setup(), ledger=ledger)
    else:
        kept.adopt(cred)
    transport = SocketTransport(conn, welcome, ended)
    transport.start()
    try:
        serve(transport, cred, ended, kept)
    finally:
        transport.close()
    return kept


def run_rl10(ended, halt):
    """The endpoint's connections (RL10), one at a time, reconnecting with
    backoff from 1 s to BACKOFF_MAX (reset by a welcome), while rl10.json
    names an endpoint; the uplink ends once it names none (the supervisor
    says what follows: waiting for it). The daemon runs it on a cut-over
    machine only; its welcome would cut one over, as a probe's does."""
    log("started (pid %d) for the endpoint (RL10, local-only)" % os.getpid())
    plane.sweep_builds()
    backoff, kept = 1, None
    held = {}
    ledger = rpc.Ledger(time.time)   # this process's one owner of the file, from the first hello on

    def setup():
        # The projection's feed (sminos_feed: daemon run's when it answers, else one of this uplink's own), the
        # words index, the watch: made once, before the first connection is served, and kept across them.
        if "feed" not in held:
            feed = feed_mod.Feed(wake=lambda: kept_wake())
            feed_mod.connect(feed, ended=ended)
            log("on the projection: %s (feed epoch %s, generation %s)" % (
                "daemon run's feed" if feed.mode == "provider" else "a projection of its own (no provider)",
                feed.epoch, feed.gen))
            words = feed.source.p.logs if feed.mode == "standalone" else \
                sminos.sibling_module("sminos_members").Logs(partial=True)
            watch = Watch(PARENT[0], watched)
            watch.start()
            held["feed"] = (feed, words, watch)
        return held["feed"]

    def kept_wake():   # the connection being served, if any (WAKES): between connections, nothing waits
        for wake in list(WAKES):
            wake()

    def watched(kind, _path):
        if kind == "parent":
            halt.set()
        kept_wake()
    while not ended():
        info, why = rl10.check()   # the supervisor says what is wrong with it
        if info is None:
            log("no endpoint (%s): nothing to connect" % (why or "none at %s" % rl10.path()))
            break
        try:
            got = rl10_connection(info, kept, ended, setup, ledger)
        except FeedLost as e:
            log("%s: the uplink ends, for its supervisor to start it again" % e)
            break
        if got:
            kept, backoff = got, 1
        else:
            backoff = min(backoff * 2, BACKOFF_MAX)
        deadline = time.time() + backoff
        while not ended() and time.time() < deadline:
            halt.wait(max(0.0, deadline - time.time()))
    return kept


def cmd_probe(_a):
    """`daemon probe`, the supervisor's look at an endpoint before the
    cutover, while no uplink runs: the endpoint
    rl10.json names dialled, `hello`, and its welcome; a whole welcome cuts
    the machine over (sminos_rl10.welcomed) and exits 0, anything else exits
    1, and nothing else is done on the connection either way. The outcome is
    one line on stdout, which the supervisor says in daemon.log."""
    if rl10.cut_over():
        print("this machine is cut over already")
        return
    info, why = rl10.check()
    if info is None:
        print("no endpoint: %s" % (why or "none at %s" % rl10.path()))
        sys.exit(1)
    try:
        conn = rl10.Connection.dial(info["socket"])
    except OSError as e:
        print("it does not answer at %s (%s)" % (info["socket"], " ".join(str(e).split()) or type(e).__name__))
        sys.exit(1)
    try:
        welcome = conn.handshake(rl10.hello_frame(info["token"], hublog.desk()["sminos"], policy.wire_policy()))
        identity = rl10.welcomed(welcome)
    except rl10.NotEnrolled as e:
        print("present but not enrolled (%s): this machine is not cut over" % e)
        sys.exit(1)
    except (rl10.Refused, ValueError, OSError) as e:
        print("it did not welcome this machine (%s): this machine is not cut over" % e)
        sys.exit(1)
    finally:
        conn.close()
    try:
        # What it can do, kept as the uplink keeps it at every welcome: a CLI
        # reads `locations` from it before any uplink runs (locations_unknown).
        audience.keep_capabilities(welcome.get("capabilities"))
    except OSError as e:
        log("the endpoint's capabilities could not be kept (%s): the next welcome keeps them" % e)
    print("welcomed as %s of org %s: this machine is cut over" % (identity["name"], identity["org"]))


def stop_on(signals, halt):
    """One of `signals` sets `halt` and wakes the connection being served, so that a serve waiting for its next item
    (on the projection, with no poll) looks up now. A thread does it, told by a byte the signal writes: a handler
    runs on the main thread wherever that is, and both take a lock the main thread may hold there (the queue's as
    it takes a frame, the event's as it waits), which would wait for itself for good."""
    r, w = os.pipe()
    os.set_blocking(w, False)

    def told():
        while os.read(r, 1)[0] not in signals:   # the byte is the signal's number, any signal's with a handler
            pass
        halt.set()
        for wake in list(WAKES):
            wake()

    threading.Thread(target=told, name="stop", daemon=True).start()
    signal.set_wakeup_fd(w, warn_on_full_buffer=False)
    for sig in signals:
        signal.signal(sig, lambda *_: None)


def cmd_uplink(_a):
    """The uplink's process: one connection at a time, reconnecting with
    backoff (from 1 s, doubling to a minute, reset by a welcome), until
    SIGTERM or until its parent is not the `daemon run` that spawned it — an
    uplink outlives no `daemon run`, even one gone before this process could
    look. It speaks RL10 to the endpoint of a machine cut over to it
    (sminos_rl10), and runs on nothing before: a machine not cut over has
    nothing to connect to (its endpoint is the supervisor's to probe,
    cmd_probe, and only a whole welcome cuts it over); a hub.json changes
    nothing."""
    parent = supervisor()
    PARENT[0] = parent
    if os.getppid() != parent:
        log("not started (pid %d): its daemon (pid %d) is gone" % (os.getpid(), parent))
        return
    lock = take_lock()   # held for the process's life, released as it ends (below)
    if not rl10.cut_over():
        log("this machine is not cut over to an endpoint (no %s): nothing to connect" % rl10.identity_path())
        return
    if rl10.check()[0] is None:
        log("this machine is cut over to its endpoint, which is not running (no endpoint at %s): nothing to "
            "connect" % rl10.path())
        return
    halt = threading.Event()
    # SIGTERM from its supervisor; SIGINT from a terminal's ^C, which reaches a
    # foreground `daemon run`'s whole process group.
    stop_on((signal.SIGTERM, signal.SIGINT), halt)

    def ended():
        return halt.is_set() or os.getppid() != parent

    kept = run_rl10(ended, halt)
    if kept is not None:
        kept.close()
    at = time.monotonic()
    saved, held = plane.TRANSCRIPTS.save_all()
    if held:
        log("the builds held: %d of %d saved or already current in %.2f s" % (saved, held, time.monotonic() - at))
    log("stopped (pid %d)%s" % (os.getpid(), ": its daemon is gone" if os.getppid() != parent else ""))
    lock.close()
