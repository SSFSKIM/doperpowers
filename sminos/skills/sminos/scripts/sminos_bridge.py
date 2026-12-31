"""The bridge's session endpoint and its local client (DC2, contract DX5).

`sminos bridge --session <id>` is the child the bridge mod
(hooks/mods/bridge.tsx) spawns for the life of a session. It serves the
session's endpoint, HTTP over the Unix socket $SMINOS_HOME/bridge/<id>.sock
in an owner-only directory:

    GET  /status          who serves here: session, pid, protocol, the mod's last word, the
                          session's permission mode as the mod last posted it, and `turn`, the
                          running main turn's id (null: none runs; absent while not known)
    POST /events          the mod's events, a JSON array in the order they happened, with
                          the hello's nonce (X-Bridge-Nonce; 409 without it)
    GET  /events          a subscription: one snapshot line, then every event, numbered n from 1
    GET  /agents          the session's subagents as the child keeps them (`sminos list`'s tree)
    POST /command[?wait=ms]  a command for the mod: relayed as one line on stdout

The mod reads the child's stdout line by line: first `{"op": "hello", ...}`
once the socket answers, then one JSON object per command, `id` first. It
answers a command with a `result` event carrying the same id, which the child
hands back to the client that waited for it. The socket answering is the
bridge-presence signal; a socket file nobody answers is stale, and whoever
finds it removes it (remove_stale). A newer child for the session takes the
path over (a module reload spawns one before the old one is gone), and the
older one, finding the path no longer its own, exits without removing it.

`sminos watch <member>` subscribes and prints the stream: the conversation as
it streams, subagents labelled; `--json`, the lines as they come.

Row order (DC2 M4): the hello's `seed` is each loop's last row in the
session's transcripts as the child read them, which the mod's first resync
carries as each loop's cut; the mod's row notices move it from there. A
block a `block-row` named stays in the snapshot's `streaming`, its text kept
and marked with its row's `uuid` and `namedAt`, until its step ends: the
engine flushes a message's rows only at its end, and until then the text the
mod streamed is the only copy outside the engine. The snapshot says so
(`namedBlocks: true`) only when the mod's last resync declared it keeps them
too: a mod from before that resyncs copies without the blocks it named, and
a reader of a snapshot that does not say so waits for the cut's row on disk.
A block's kept text is its last BLOCK_TAIL characters once it passes that,
marked `truncated: true`, as the mod keeps it: the chunk events carry every
chunk whole, so only the catch-up copy a snapshot gives is the tail, and a
resync (which the mod posts alone, bounded under the engine's limit on a
body) is taken as it comes, cut the same way. A resync that bound shortened
(`truncated`) cuts pending permissions' inputs too: a request this child
already holds keeps the input its own raise carried. Questions it would not
fit with go ahead of it whole, each as its own `raised`, and the resync
names them (`pendingAhead`): each is kept as that raise left it.
The rows no hook of the mod's sees (a manual compaction's) it reads here too:

    GET  /rows?loop=&after=<uuid>      a loop's whole rows on disk past <uuid> (404 while it is not)

What must outlive a module reload, which kills the child — the model chosen
for the session and the delivery keys already submitted — the child keeps in
$SMINOS_HOME/bridge/<id>.json from the mod's events, and hands back in its
hello. The file outlives the process too, so a session resumed under its id
(a seat's `--resume`) goes on with both. A command that carries a desk RPC's
nonce (`rpc`) has the mod's answer kept there under it (`rpcs`, the last
RPCS_KEPT): what the daemon reads after a stop between sending the command
and reading its answer (sminos_rpc's trace). An op answered at once whose
outcome follows on the stream (a desk `command` answered `queued`, a side
question `btw` answered `started`, DX5) keeps its nonce here past that
answer, until its end (OUTCOME_EVENTS: the `run` or `btw` event of phase
`end`; the session manager's `ask`, answered `started` too, is one such op,
though no desk RPC carries it): every such event of it is relayed carrying `rpc`, and the end is kept
beside the answer (`end`, its texts cut to END_TEXT_KEPT, a side question's
answer marked `truncated` when cut), for a daemon that was stopped when it
came. The mod posts an op's end again when it cannot tell a child took it (a
post lost, a child replaced): the child relays each end once, by the op's id,
those kept beside an answer counting as relayed.
A desk upload (op `media`, answered `queued` once the mod holds it) is named
by the RPC's nonce itself (`upload`): each `media` event is relayed carrying
it as `rpc`, once by its (upload, index, state), and the upload's end (the
event of `phase: "end"`) is kept beside the answer under that nonce.
A `/reload-plugins` run's start is relayed naming this child (`child`: its
socket's inode and its pid), the one the reload replaces: the daemon finishes
the op by the session's bridge answering from another.
A delivery the engine dropped after the mod answered `submitted` is kept
there with its key and reason (`refused`, the last REFUSED_KEPT), which the
daemon's delivery pass reports as a `failed` outcome
(sminos_outcomes.report_refused). A person's send (SEND_WRITER) that entered
is kept there too, its key and its row's uuid (`entered`, the last
ENTERED_KEPT), for the daemon that answered it before its row came
(sminos_rpc.delivery_fate).

The mod's `inbox` event asks the child for a frame on the session's own
inbox socket (the engine's messaging socket): after an Esc the engine refuses
the mod's prompts until the human sends input, not a message to the session,
so this is how a delivered row the session has not read while stopped wakes
it. The frame is the bridge's own wake: the engine delivers whatever the
inbox carries as another session's message, so a delivery's words go in as
a row and never through it.

Requests from outside (DC2 M3): the mod raises a permission prompt or a
question as `raised` and settles it as `settled`; the child keeps the pending
set and the recent settlements for the snapshot, takes a client's decision
(POST /requests/<id>/decision), and hands it to the mod's long-poll
(GET /requests/<id>/wait). The session record leaving `waiting` while a
request's dialog is drawn is the terminal's answer: the poll ends, and a
decision after it is refused. An async question's answer goes to the mod as
an `answer` command, and its dismissal (`behavior: "dismiss"`: closed
unanswered, as the terminal's own `[ dismiss ]` closes it) as a `dismiss`
command.

    GET  /requests                     the pending set and the recent settlements
    GET  /requests/<id>                one pending request (404 none, 410 settled)
    GET  /requests/<id>/wait?ms=       the mod's poll (200 a decision, 204 none yet, 410 ended)
    POST /requests/<id>/decision       a client's decision (200, 409 too late, 400, 404)

The mod names each raise of a request (`appearance`, a fresh id), since a call
asked again comes back under the same id with the same input: a raise under
another name starts with nothing decided, a decision naming one is taken for
that raise alone (409, code `appearance`, when it is not the one pending, or
the one pending has none), and a poll naming one is handed no other's.

A MAWS lane B session (O12 M3; the remote layer's §3.1) has MAWS's engine
host as its controller: it launches each `claude -p` with MAWS_LANE=B beside
SMNS_MEMBER, its own pid. The child tells such a session from a `claude` its
Bash started (which inherits both variables, under another parent) by
sminos's parent check, which the mod cannot make: its hello carries the
verdict (`lane`), `match`, `mismatch` (positive evidence of another spawner:
the host alive, older than the session, and not its parent), or `unresolved`
(the session's registry record or `ps` not answering yet, or the host gone),
which
it retries, every LANE_RETRY_S for LANE_RETRY_FOR_S, then every
LANE_RETRY_LATER_S, saying the resolved verdict on a line of its own
(`{"op": "lane", "lane": ...}`). The verdict is the process's: a module
that holds one starts every later child with it (`--lane`), which that
child takes as its own. Until a verdict of `mismatch` the session is
an observer's: the mod refuses every control, and this child refuses every
client's decision (409, code `lane-b`). Each launch's lane, B for `match`, A
for `mismatch` or an unmarked session, is relayed to the session's record
(sminos.set_session_controller, O12 M1) once the record exists; desk Resume
reads it.

The launch (O12 M7) is the process holding the session, as its module names
it (`--launch=<id>`, minted once per process and kept across a reload): the
hello and GET /status carry it, and POST /command and the decision route
refuse a body naming another (409, code `launch`) before anything reaches
the mod. A remote desk action names the launch it was sealed for, so one
sealed before a relaunch is refused here, at the effect; a body naming none
is a local caller's.

In a marked session whose launch names MAWS_HOLDER_SOCKET, the child is also
the session's observer on the engine host's holder socket (O12 M4a, OX10):
sminos_holder.py's gate client, with a private route of its own (POST
/holder on another socket) and stdout lines of its own (`{"op": "holder",
...}`), started before anything else here, so neither waits on this child's
ordinary startup (the seed's read), its server, its lock or its exports. Its
first line, the bootstrap, precedes the ordinary hello; its docstring is the
contract the mod consumes. Every stdout line, the holder's and this
module's, is written whole under one lock (write_line).

Every session keeps one child for its life, so what the child loads is paid
some forty times over on a busy machine: it runs without sminos.py
(sminos_light, `main`), http.client or http.server (sminos_http), and what
needs sminos.py is done by `daemon run`'s executor, or here when that does
not take it (work_done). tests/test_light_bridge.py names what an ordinary
child must not load.
"""

import collections
import glob
import json
import os
import queue
import signal
import socket
import socketserver
import subprocess
import sys
import threading
import time
import uuid as uuidlib
from urllib.parse import parse_qs, unquote, urlparse

import sminos_http
import sminos_light

if "sminos" in sys.modules:
    import sminos as S
else:   # a session's child, started by sminos_cli.py ahead of sminos.py: its small functions alone, the rest on demand
    S = sminos_light

PROTOCOL = 1
SOCKET_PATH_MAX = 103          # sun_path on macOS (104 with the NUL); Linux allows 107
BODY_MAX = 32 * 1024 * 1024
SUBSCRIBER_BACKLOG = 10000     # a subscriber this far behind is cut off and resubscribes
COMMAND_WAIT_MAX = 25000       # ms: under the 30 s an engine fetch waits
ANSWER_SENT_S = 2.0             # s: the child's end waits this long for an answer the mod gave to go out to its asker
MOVE_WAIT_MAX = 60000          # ms: a move's questions, which no fetch asks: a session on a busy machine takes its time
AGENTS_KEPT = 200
RPCS_KEPT = 100                # the mod's answers to commands a desk RPC sent, kept by its nonce
END_TEXT_KEPT = 4096           # characters of a kept end's texts (a run's readback and settled, a side question's answer)
OUTCOME_EVENTS = {"run": "command", "btw": "btw", "ask": "ask"}   # an op's outcome on the stream → the op it ends
ENDED_KEPT = 1000              # ids of ops whose end was relayed, kept so an end the mod posts again is dropped
MEDIA = "media"                # a desk upload's event: an attachment's state, the upload the RPC's nonce
REFUSED_KEPT = 100             # deliveries the engine dropped after `submitted`, kept for the daemon to report
SEND_WRITER = "rl10-send"      # a person's send's delivery key (sminos_rpc): no log writer (each is `<machine>/…`,
#                                `hub/…` or `legacy/…`)
ENTERED_KEPT = 100             # a person's sends that entered, kept for the daemon to answer a later query from
REASON_MAX = 1000              # characters of a refusal's reason kept
PATH_EVERY = 60.0              # s: the lease on which the child looks whether its path is still its own (a newer
#                                child says so at once: POST /superseded; one of an older version does not)
PARENT_EVERY = 1.0             # s: its parent looked at this often only where no exit watch can be had
STATUS_LEASE = 30.0            # s: a status line said again, at the mod's next heartbeat, once this old (E8)
SUBSCRIBER_LEASE = 60.0        # s: a quiet subscription looks once this long whether its subscriber went away
POLL_HOLD_MAX = 20000          # ms: the mod's poll is held this long at most, under its 30 s fetch bound
SETTLED_KEPT = 100             # recent settlements a late subscriber still sees
PRESENCE_EVERY = 0.25          # s: the session record read this often while a dialog is drawn and no watch on it
#                                can be had
WINDOW_MARGIN_MS = 200         # a background window's decision must reach the mod before its deadline
ANSWER_WAIT_MS = 5000          # an async question's answer or dismissal, relayed to the mod
EXPORTS_QUEUED = 1000          # the mod's exports waiting for the log; past it, the Stop hook's export has them
STALE_TRIES, STALE_PAUSE = 3, 0.1  # a socket refused this many times, this far apart, is stale
TAIL_BLOCK = 65536             # a transcript's tail is read backward this many bytes at a time
BLOCK_TAIL = 65536             # characters of a streaming block's text a snapshot carries: past it, its tail, `truncated`
ROWS_SCAN_MAX = 4 << 20        # bytes: how far back from its end GET /rows looks for the row it reads past
NOTICES = ("block-row", "row-seen")  # each row the session keeps is named by one, in write order (the cut)
NONCE_HEADER = "X-Bridge-Nonce"       # this child's, from its hello: a post without it is another module's
QUESTION_TOOLS = ("AskUserQuestion",)
# Who answered, as a client may not claim it: the terminal and the bridge settle on their own.
RESERVED_BY = ("terminal", "bridge")
CHILD_LINES = ("hello", "lane", "holder")   # what only the child says to the mod: never a client's command
LANE_MARK = "MAWS_LANE"        # MAWS's lane B marker, beside SMNS_MEMBER (sminos.MEMBER_MARK)
INTERRUPT_TURN = "interrupt.turn"   # the mod's control: an interrupt that names its turn aborts that one alone
LANE_B = "lane-b"              # an observer's refusal's code
LAUNCH = "launch"              # a command or decision sealed for another launch of the session: its refusal's code
APPEARANCE = "appearance"      # a decision for another raise of its request: its refusal's code
UNCONFIRMED = "unconfirmed"    # an op or a delivery the mod cannot vouch for: its call broke, and may have run
TURN_UNSAID = object()         # the main turn while the mod has not said it, or says it does not know
MODE_FIELDS = ("permissionMode", "permissionModeAt", "permissionModeFrom")   # the mod's report of the mode (1.27.14)
OBSERVER_REASON = "MAWS controls this session"
LANE_RETRY_S, LANE_RETRY_FOR_S, LANE_RETRY_LATER_S = 2, 60, 30   # an unresolved verdict's retries, and the relay's
# The rules a scoped allow adds at most (DX5's decision POST): the bound of
# the suggestions a request carries, from which the daemon resolves them.
PERMISSIONS_MAX = 8


STDOUT = threading.Lock()   # one line at a time on fd 1, whoever writes it (the bridge, the holder's relay)


def write_line(obj):
    """One JSON line on stdout, whole, under the lock every writer shares.
    Raises OSError once stdout is gone (the mod with it)."""
    data = (json.dumps(obj) + "\n").encode()
    with STDOUT:
        while data:
            data = data[os.write(1, data):]


def _lease(name, default):
    """A lease in seconds, or the environment's `name` where a test sets it."""
    try:
        v = float(os.environ.get(name) or default)
        return v if v > 0 else default
    except ValueError:
        return default


def _status_lease():
    return _lease("SMINOS_BRIDGE_STATUS_LEASE", STATUS_LEASE)


def _ready_wait():
    """How long a subscription waits for the mod's first resync (s)."""
    try:
        return float(os.environ.get("SMINOS_BRIDGE_READY_WAIT") or 5)
    except ValueError:
        return 5.0


def _loop(agent):
    """A loop's key in the cut: `main`, or the subagent's id."""
    return "main" if agent is None else str(agent)


def bridge_dir():
    return os.path.join(S.root(), "bridge")


def endpoint(session):
    return os.path.join(bridge_dir(), session + ".sock")


def kept_path(session):
    return os.path.join(bridge_dir(), session + ".json")


def parent_path(session):
    """Where the child names its parent's engine record (presence_path),
    written before its socket is moved into place: a reader that finds the
    socket answering reads whose session process it serves, in whatever
    config dir that process runs (sminos.bridge_spare)."""
    return os.path.join(bridge_dir(), session + ".parent")


def _no_kept():
    return {"override": None, "delivered": {}}


def load_kept(session):
    """What a child kept for the session: {"override": {model, effort} | None,
    "delivered": {mark: seq}}, a mark as _mark gives it, and, once a command
    sent for a desk RPC was answered, "rpcs": {nonce: the answer's op, ok,
    result, error, code, coded (_coded), and, for a command, its run's end once it came};
    once the engine dropped a delivery the mod had submitted,
    "refused": [{"key": {project?, writer, seq}, "reason", "code"?}], oldest first, the
    last REFUSED_KEPT, which the daemon reports
    (sminos_outcomes.report_refused); once a person's send entered,
    "entered": [{"key": {writer, seq}, "uuid"}], oldest first, the last
    ENTERED_KEPT; nothing kept reads as none."""
    try:
        d = S.json_at(kept_path(session))   # written whole, by rename (_save)
    except (OSError, ValueError):
        return _no_kept()
    if not isinstance(d, dict):
        return _no_kept()
    o = d.get("override")
    delivered = d.get("delivered")
    out = {"override": o if isinstance(o, dict) else None,
           "delivered": {str(w): s for w, s in delivered.items() if type(s) is int}
           if isinstance(delivered, dict) else {}}
    rpcs = d.get("rpcs")
    if isinstance(rpcs, dict) and rpcs:
        out["rpcs"] = {str(n): a for n, a in rpcs.items() if isinstance(a, dict)}
    refused = [r for r in d.get("refused") or [] if _refusal(r)] if isinstance(d.get("refused"), list) else []
    if refused:
        out["refused"] = refused
    entered = [r for r in d.get("entered") or [] if _entry(r)] if isinstance(d.get("entered"), list) else []
    if entered:
        out["entered"] = entered
    return out


def _refusal(r):
    """Whether `r` is a refusal as the child keeps it."""
    key = r.get("key") if isinstance(r, dict) else None
    return isinstance(key, dict) and isinstance(key.get("writer"), str) and type(key.get("seq")) is int \
        and isinstance(key.get("project", ""), str) and isinstance(r.get("reason"), str)


def _entry(r):
    """Whether `r` is a person's send that entered, as the child keeps it."""
    key = r.get("key") if isinstance(r, dict) else None
    return isinstance(key, dict) and set(key) == {"writer", "seq"} and key["writer"] == SEND_WRITER \
        and type(key["seq"]) is int and isinstance(r.get("uuid"), str)


def _kept_end(e):
    """An op's end as the child keeps it beside its RPC's answer: its fields
    but the stream's own, its texts cut, a settled run's context left out, a
    side question's answer cut and said to be."""
    end = {k: v for k, v in e.items() if k not in ("type", "n")}
    if isinstance(end.get("text"), str) and len(end["text"]) > END_TEXT_KEPT:
        end["text"], end["truncated"] = end["text"][:END_TEXT_KEPT], True
    for k in ("settled", "readback"):
        if isinstance(end.get(k), dict):
            part = {f: v for f, v in end[k].items() if f != "context"}
            for f in ("text", "error"):
                if isinstance(part.get(f), str) and len(part[f]) > END_TEXT_KEPT:
                    part[f] = part[f][:END_TEXT_KEPT]
            end[k] = part
    return end


def _media_key(upload, index, state):
    """An upload's attachment in one state, as the child relays it once."""
    return "media|%s|%s|%s" % (upload, index, state)


def _mark(key):
    """The mark a delivery key raises, as the mod's: every project numbers a
    writer's events on its own, so `<project>/<writer>`, or the bare writer
    for a key naming no project (a CLI older than the project in the key)."""
    project, writer = key.get("project"), key.get("writer")
    return "%s/%s" % (project, writer) if isinstance(project, str) else writer


# ------------------------------------------------------------------ the client


def __getattr__(name):
    """What only a client of an endpoint uses, made when first asked for: a child, which serves one, never loads
    http.client (sminos_http says what that costs). `H`, the holder's gate client, is MAWS's lane B's alone."""
    if name == "_UnixConnection":
        import http.client

        class _UnixConnection(http.client.HTTPConnection):
            def __init__(self, path, timeout):
                super().__init__("bridge", timeout=timeout)
                self._path = path

            def connect(self):
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(self.timeout)
                self.sock.connect(self._path)
        return globals().setdefault(name, _UnixConnection)
    if name == "H":
        import sminos_holder
        return globals().setdefault(name, sminos_holder)
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


def _lazy(name):
    """A name of __getattr__'s, as this module itself asks for it."""
    return globals().get(name) or __getattr__(name)


class Unreached(OSError):
    """No bridge took the connection: nothing was asked of one."""


def request(path, method, url, body=None, timeout=10):
    """One request to an endpoint: (status, parsed JSON or None). Raises
    OSError when nothing answers: Unreached when nothing was asked."""
    c = _lazy("_UnixConnection")(path, timeout)
    try:
        try:
            c.connect()
        except OSError as e:
            raise Unreached(str(e)) from e
        data = None if body is None else json.dumps(body).encode()
        c.request(method, url, body=data, headers={"content-type": "application/json"})
        r = c.getresponse()
        text = r.read().decode()
        try:
            return r.status, json.loads(text) if text else None
        except ValueError:
            return r.status, None
    finally:
        c.close()


def probe(path):
    """The endpoint's /status when a bridge answers there, else None."""
    import http.client
    try:
        status, body = request(path, "GET", "/status", timeout=3)
    except (OSError, http.client.HTTPException):
        return None
    return body if status == 200 and isinstance(body, dict) else None


def remove_stale(path):
    """Removes a socket file nobody listens on, and only that file: the inode
    is read before the connect and checked again before the unlink, so a
    child that moved its socket into place meanwhile keeps it."""
    try:
        before = os.lstat(path).st_ino
    except OSError:
        return
    # A listener whose backlog is full refuses a connect too: only a socket
    # refused every time over a few tenths of a second is taken as dead.
    for attempt in range(STALE_TRIES):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(2)
        try:
            s.connect(path)
            return  # someone listens: not stale
        except OSError:
            pass
        finally:
            s.close()
        if attempt + 1 < STALE_TRIES:
            time.sleep(STALE_PAUSE)
    try:
        if os.lstat(path).st_ino == before:
            os.unlink(path)
    except OSError:
        pass


class NotReady(OSError):
    """The endpoint answers but has not had the session's state from the mod yet (503)."""


def subscribe(path, opened=None):
    """The endpoint's stream: yields each line, parsed, until it ends. Raises
    OSError when nothing answers, NotReady when the child has not had the
    mod's first resync within its wait. `opened`, when given, is called with
    the connection once its socket is connected, so a caller can shut it to
    end the stream from another thread."""
    c = _lazy("_UnixConnection")(path, timeout=None)
    try:
        c.request("GET", "/events")
        if opened is not None:
            opened(c)
        r = c.getresponse()
        if r.status == 503:
            raise NotReady("the bridge has not had the session's state yet")
        if r.status != 200:
            raise OSError("the bridge refused the subscription (%d)" % r.status)
        while True:
            line = r.readline()
            if not line:
                return
            line = line.strip()
            if line:
                yield json.loads(line)
    finally:
        c.close()


# ------------------------------------------------------------------ the child


def _key(e):
    return "%s|%s|%s" % (e.get("turnId"), e.get("agentId"), e.get("step"))


def _mode_of(fields):
    """The mode fields a heartbeat's state or a resync carries, as they are;
    none when it carries no `permissionMode` (no report yet, or a mod older
    than the report). The daemon judges their shape (sminos_plane)."""
    fields = fields if isinstance(fields, dict) else {}
    return {k: fields[k] for k in MODE_FIELDS if k in fields} if "permissionMode" in fields else {}


# Who the bridge's wake is from, as its inbox frame's envelope names it.
WAKE_SENDER = "sminos bridge"


def _turn_of(fields):
    """The main turn as a heartbeat's state or a resync says it: its id, None
    when none runs, TURN_UNSAID when it says nothing or does not know."""
    turn = fields.get("mainTurn", TURN_UNSAID) if isinstance(fields, dict) and not fields.get("isTurnUnknown") \
        else TURN_UNSAID
    return turn if turn is None or (isinstance(turn, str) and turn) else TURN_UNSAID


def _waits_of(fields):
    """The deliveries a resync or a heartbeat's state names as given to the engine and not yet in the conversation
    (`waits`), by _wait; None from a mod that does not say (an older one)."""
    waits = fields.get("waits") if isinstance(fields, dict) else None
    return {_wait(k) for k in waits if isinstance(k, dict)} if isinstance(waits, list) else None


def _wait(key):
    return "%s:%s" % (_mark(key), key.get("seq"))


def _refused(kept, key, reason, code=None):
    """`kept` with a refusal of the delivery `key` added, once per key, the
    last REFUSED_KEPT, its reason cut to REASON_MAX, with `code` when it may
    have entered (UNCONFIRMED); as it was for a key that is not one. One that
    had entered is refused when the conversation lost its row and it could not
    be given again (bridge.tsx, recheckDeliveries): the session may have read
    it and acted on it before, so it is one that may have entered."""
    key = key if isinstance(key, dict) else {}
    key = {k: key[k] for k in ("project", "writer", "seq") if k in key}
    refused = kept.get("refused") or []
    if not _refusal({"key": key, "reason": ""}) or any(r["key"] == key for r in refused):
        return kept
    had_entered = any(r["key"] == key for r in kept.get("entered") or [])
    entry = {"key": key, "reason": str(reason or "")[:REASON_MAX],
             **({"code": UNCONFIRMED} if had_entered or code == UNCONFIRMED else {})}
    out = {**kept, "refused": (refused + [entry])[-REFUSED_KEPT:]}
    if had_entered:
        out["entered"] = [r for r in kept["entered"] if r["key"] != key]
    return out


def _entered(kept, key, uuid):
    """`kept` with a person's send named as entered, once per key under its
    latest row (one given again has a new one), the last ENTERED_KEPT; as it
    was for any other delivery."""
    entry = {"key": key, "uuid": uuid}
    if not _entry(entry):
        return kept
    others = [r for r in kept.get("entered") or [] if r["key"] != key]
    return {**kept, "entered": (others + [entry])[-ENTERED_KEPT:]}


def _now_ms():
    return int(time.time() * 1000)


def config_dir():
    """The session's config dir, which the child inherits (sminos.config_dir)."""
    return S.config_dir()


def presence_path(session_pid):
    """The session record the engine writes for the session process."""
    return os.path.join(config_dir(), "sessions", "%d.json" % session_pid)


def is_lane_marked():
    return os.environ.get(LANE_MARK) == "B"


def lane_verdict(session, session_pid):
    """Whether the marked session `session`, whose process is `session_pid`
    (this child's parent), is the one MAWS's engine host launched, by
    sminos's parent rule (sminos.member_mark's) on one observation of its
    parent: `match` when it is the SMNS_MEMBER pid. `mismatch` only on
    positive evidence of another spawner: no mark to check it against, or
    the mark's process running (alive, and not an exited, unreaped zombie),
    started in an earlier whole second than the session, and not its parent
    (a `claude` a lane B session's Bash started). Anything less is
    `unresolved`, which keeps the session an observer: a parent that is
    merely not the mark proves nothing (once the host exits the engine is
    re-parented, to PID 1 or a subreaper, and a pid the mark names may be
    reused by a younger process), nor does a state or a start that cannot
    be read, a registry record that does not name the session yet, or a
    `ps` that cannot tell. The start is compared in whole seconds, strictly:
    a host started in the session's own second is no evidence. That loses
    no real case, since a `claude` a lane B session's Bash starts exists
    only after the host spawned the engine, the engine booted, ran a model
    turn and called Bash, seconds at the least; and were one ever that
    quick, it would be held an observer, the safe side."""
    mark = os.environ.get(S.MEMBER_MARK, "")
    if not (mark.isdigit() and int(mark) > 1):
        return "mismatch"
    try:
        with open(presence_path(session_pid)) as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return "unresolved"
    if not isinstance(rec, dict) or rec.get("sessionId") != session:
        return "unresolved"
    parent = S.parent_pid(session_pid)
    if parent is None:
        return "unresolved"
    if parent == int(mark):
        return "match"
    if not S.pid_alive(int(mark)) or process_state(int(mark)) in (None, "Z", "X"):
        return "unresolved"
    host, session_started = process_started(int(mark)), process_started(session_pid)
    if host is None or session_started is None or host >= session_started:
        return "unresolved"
    return "mismatch"


class LaneVerdict:
    """The marked session's verdict, resolved once on a thread of its own
    from the child's start: a sticky one its module holds (`--lane`) at
    once, else lane_verdict's, an `unresolved` one retried every
    LANE_RETRY_S for LANE_RETRY_FOR_S, then every LANE_RETRY_LATER_S, until
    it resolves. Nothing of the child's ordinary startup (its kept state,
    the seed, the hello) stands before it, so the gate client (O12 M4a)
    learns `match` whatever that startup waits on. Each listener hears the
    verdict once known and at its one change, from `unresolved`."""

    def __init__(self, session, session_pid, given=None):
        self.session = session
        self.session_pid = session_pid
        self.value = given if given in ("match", "mismatch") else None
        self.cond = threading.Condition()
        self.listeners = []

    def listen(self, fn):
        with self.cond:
            self.listeners.append(fn)
            value = self.value
        if value is not None:
            fn(value)

    def _set(self, value):
        with self.cond:
            if value == self.value:
                return
            self.value = value
            listeners = list(self.listeners)
            self.cond.notify_all()
        for fn in listeners:
            fn(value)

    def run(self, stop):
        started = time.monotonic()
        while self.value in (None, "unresolved"):
            self._set(lane_verdict(self.session, self.session_pid))
            if self.value != "unresolved":
                return
            wait = LANE_RETRY_S if time.monotonic() - started < LANE_RETRY_FOR_S else LANE_RETRY_LATER_S
            if stop.wait(wait):
                return

    def first(self):
        """The verdict once its first observation is made."""
        with self.cond:
            self.cond.wait_for(lambda: self.value is not None)
            return self.value

    def resolved(self, seconds):
        """The verdict once it is match or mismatch, or None after `seconds`."""
        with self.cond:
            self.cond.wait_for(lambda: self.value in ("match", "mismatch"), seconds)
            return self.value if self.value in ("match", "mismatch") else None


def process_started(pid):
    """When a live process started, in epoch seconds (ps's whole second),
    or None when that cannot be read."""
    st = S._parse_lstart(S.read_proc_start(pid))
    return time.mktime(st) if st else None


def process_state(pid):
    """A process's state as `ps -o stat=` opens it (R, S, Z, ...), or None
    when there is no such process or ps cannot tell."""
    try:
        out = subprocess.run(["ps", "-o", "stat=", "-p", str(int(pid))], capture_output=True, text=True,
                             timeout=5).stdout.strip()
    except (TypeError, ValueError, OSError, subprocess.SubprocessError):
        return None
    return out[:1] or None


def relay_controller(session, lane):
    """The session's record says `lane` as its controller (O12 M1): True
    once it does, False while the session has no record yet (or it could
    not be written). A record already saying it is left alone, its `since`
    the launch that first said so."""
    said = sminos_light.session_lane(session)
    if said is None:
        return False   # no record yet
    return said == lane or work_done(session, {"op": "controller", "lane": lane}) == 0


# ------------------------------------------------------------ what needs the whole of sminos.py


# A child has sminos_light in sminos.py's place (S), so what needs more is a piece of work: one JSON object
# `{v, op, ...}`, done by `work` in a process with sminos.py loaded. work_done asks `daemon run`'s executor for it
# (`sminos bridge-work`, in a fork of the executor: some tens of ms), and does it here, as every child did before,
# when the executor does not take it: no daemon, one from before this verb, one too busy to answer in READY_WAIT.
# Doing it here imports sminos.py, which then stays, so the child asks the executor for nothing more.
#
# The executor is the daemon's version and the child its session's, which a session keeps for days: this form is a
# contract between versions. A new `op`, or a field that changes what an old one means, raises WORK_V; a reader
# answers one it does not know with WORK_UNKNOWN, having done nothing.
#
#     {"v": 1, "op": "export", "cwd": the session's directory, "records": [transcript rows]}   sminos.export_live
#     {"v": 1, "op": "inbox", "text": ..., "sender"?: ...}   a frame on the session's own inbox socket: the bridge's
#                                                        wake, or what `sender` names (a subagent's message after a
#                                                        Stop, hooks/mods/stopped.tsx); an older reader names the bridge
#     {"v": 1, "op": "controller", "lane": "A" | "B"}    the lane on the session's record; 1 while it has none
WORK_V = 1
WORK_UNKNOWN = 64
AGAIN = ("export", "controller")   # ops whose doing twice is their doing once: an export appends what the log lacks


def work_done(session, order):
    """The order carried out: its exit code (0 done, 1 not). One whose
    outcome was lost with the executor's process is done again here where
    twice is the same as once (AGAIN); a wake is not sent twice, and stderr
    says so."""
    order = {"v": WORK_V, **order}
    if S is sminos_light and "sminos" not in sys.modules:
        import sminos_thin
        taken, code = sminos_thin.work([sminos_thin.WORK, "--session", session], json.dumps(order).encode())
        if taken and code is None and order["op"] not in AGAIN:
            sys.stderr.write("sminos bridge: the wake may not have arrived: the executor ended before it said\n")
            return 1
        if taken and code is not None and code != WORK_UNKNOWN:
            return code
    return work(session, order)


def work(session, order):
    """One order, in a process with sminos.py loaded: its exit code."""
    import sminos   # by name: `S` may be sminos_light still
    if not isinstance(order, dict) or order.get("v") != WORK_V:
        return WORK_UNKNOWN
    if order.get("op") == "export":
        try:
            sminos.export_live(order["cwd"], session, order["records"])
        except (Exception, SystemExit) as err:  # noqa: BLE001 — the next export must still run
            sys.stderr.write("sminos bridge: export to the log failed: %s: %s\n" % (type(err).__name__, err))
            return 1
        finally:
            sminos.forget_logs()   # a log the export read whole is not kept for the session's life
        return 0
    if order.get("op") == "inbox":
        sminos.forget_caches()   # the registry as it is now: a child lives as long as its session
        peer = sminos.peer_for_session(session)
        if peer is None:
            sys.stderr.write("sminos bridge: no inbox socket of the session answers: the wake did not go\n")
            return 1
        try:
            sminos.send_frame(sminos.socket_path_of(peer), order["text"], order.get("sender") or WAKE_SENDER)
        except sminos.SendFailed as err:
            sys.stderr.write("sminos bridge: the wake %s: %s\n" % (
                "may not have arrived" if err.phase == "after" else "did not go", err))
            return 1
        return 0
    if order.get("op") == "controller":
        try:
            return 0 if sminos.set_session_controller(session, order["lane"]) else 1
        except (OSError, ValueError) as e:
            sminos.warn("the session's controller was not recorded (%s): tried again" % e)
            return 1
    return WORK_UNKNOWN


def cmd_bridge_work(a):
    """`sminos bridge-work`: the order on stdin (work_done's), carried out for the session named."""
    try:
        order = json.loads(sys.stdin.buffer.read())
    except ValueError:
        order = None   # cut off with the child that was writing it: nothing is done
    sys.exit(work(a.session, order) if S.UUID_RE.fullmatch(a.session or "") else WORK_UNKNOWN)


def transcripts(session):
    """The session's transcripts by loop: its own (`main`), and each
    subagent's beside it (<id>/subagents/agent-<agentId>.jsonl). None yet for
    a session that has written no row."""
    hits = glob.glob(os.path.join(glob.escape(config_dir()), "projects", "*", session + ".jsonl"))
    if not hits:
        return {}
    main = max(hits, key=S._mtime)
    found = {"main": main}
    for path in glob.glob(os.path.join(glob.escape(main[:-len(".jsonl")]), "subagents", "agent-*.jsonl")):
        found[os.path.basename(path)[len("agent-"):-len(".jsonl")]] = path
    return found


def last_row(path):
    """The uuid of a transcript's last whole row (its last complete line that
    carries one), read backward from its end; None when it has none."""
    try:
        with open(path, "rb") as f:
            at = f.seek(0, os.SEEK_END)
            buf = b""
            while at > 0:
                start = max(0, at - TAIL_BLOCK)
                f.seek(start)
                buf = f.read(at - start) + buf
                at = start
                newline = buf.rfind(b"\n")
                if newline < 0:
                    continue
                # Whole lines only: what follows the last newline is a line
                # still being written, and the first piece, unless the file
                # starts there, a line the block's start cut.
                lines = buf[:newline].split(b"\n")
                cut = lines.pop(0) if at > 0 else None
                for line in reversed(lines):
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and isinstance(row.get("uuid"), str):
                        return row["uuid"]
                if cut is None:
                    return None
                buf = cut + b"\n"
            return None
    except OSError:
        return None


def _uuid_of(line):
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row["uuid"] if isinstance(row, dict) and isinstance(row.get("uuid"), str) else None


def rows_after(path, uuid):
    """The uuids of a transcript's whole rows after the row `uuid`, in disk
    order, read backward from its end; None while that row is not among its
    whole lines (not flushed yet), or lies further back than ROWS_SCAN_MAX."""
    key = uuid.encode()
    try:
        with open(path, "rb") as f:
            end = at = f.seek(0, os.SEEK_END)
            buf = b""
            while at > 0 and end - at < ROWS_SCAN_MAX:
                start = max(0, at - TAIL_BLOCK)
                f.seek(start)
                buf = f.read(at - start) + buf
                at = start
                if key not in buf:
                    continue
                # Whole lines only, as last_row reads them.
                lines = buf[:buf.rfind(b"\n") + 1].split(b"\n")[:-1]
                if at > 0 and lines:
                    lines.pop(0)
                for i in range(len(lines) - 1, -1, -1):
                    if key in lines[i] and _uuid_of(lines[i]) == uuid:
                        return [u for u in map(_uuid_of, lines[i + 1:]) if u is not None]
            return None
    except OSError:
        return None


def read_seed(session):
    """Each loop's last row now, by loop (`main`, or the subagent's id): the
    mod's first resync carries it as the cut, every row up to it accounted
    for. A loop with no row is left out (its cut is null: it had none)."""
    seed = {}
    for loop, path in transcripts(session).items():
        uuid = last_row(path)
        if uuid is not None:
            seed[loop] = uuid
    return seed


def presence_status(path, session):
    """The session record's `status` (idle, busy, shell, waiting), or None
    when no record of this session can be read there, or the record is a
    spare's (sminos.engine_spare: no one's session until its first frame
    drops the flag; read again at each call)."""
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("sessionId") != session or S.engine_spare(d):
        return None
    return d.get("status") if isinstance(d.get("status"), str) else None


# A block's kind as its chunks name it: an `input` chunk belongs to a tool call.
_BLOCK_KIND = {"text": "text", "thinking": "thinking", "tool": "tool", "input": "tool"}


def _message(e):
    """A streaming message as the snapshot carries it, from a step's start or
    a resync's entry: its blocks by index — a settled one only while it is
    named (it carries its row's `uuid`: the text the engine has not flushed
    yet) — the ones a block-row settled (a resync names them, so their late
    chunks stay ignored), and `upTo`, the last chunk applied to it."""
    settled = {i for i in e.get("settled") or [] if type(i) is int}
    blocks = {}
    for b in e.get("blocks") or []:
        if isinstance(b, dict) and isinstance(b.get("index"), int) and (
                b["index"] not in settled or isinstance(b.get("uuid"), str)):
            blocks[b["index"]] = _bounded(dict(b))
    m = {"turnId": e.get("turnId"), "agentId": e.get("agentId"), "step": e.get("step"), "model": e.get("model"),
         "upTo": e.get("upTo") if isinstance(e.get("upTo"), int) else -1, "blocks": blocks, "settled": settled}
    return m


def _shown(m):
    """A streaming message as a snapshot shows it: its blocks in index order,
    a named one with its row's `uuid` and `namedAt`."""
    return {"turnId": m["turnId"], "agentId": m["agentId"], "step": m["step"], "model": m.get("model"),
            "upTo": m["upTo"], "blocks": [dict(m["blocks"][i]) for i in sorted(m["blocks"])]}


def _bounded(b):
    """A block whose text passed BLOCK_TAIL characters keeps its tail, marked
    `truncated`: the catch-up copy a snapshot gives. A subscriber that
    streamed from the start has every chunk whole."""
    if isinstance(b.get("text"), str) and len(b["text"]) > BLOCK_TAIL:
        b["text"], b["truncated"] = b["text"][-BLOCK_TAIL:], True
    return b


def _fold(m, index, e):
    """Applies a chunk that follows its message's upTo to its block."""
    chunk = e.get("chunk") or {}
    m["upTo"] = index
    block_index, kind = chunk.get("index"), _BLOCK_KIND.get(chunk.get("kind"))
    if not isinstance(block_index, int) or kind is None or block_index in m["settled"]:
        return
    b = m["blocks"].setdefault(block_index, {"index": block_index, "kind": kind, "text": "", "upTo": -1})
    if chunk.get("kind") in ("text", "thinking"):
        b["text"] += str(chunk.get("text") or "")
    elif chunk.get("kind") == "tool":
        b["id"], b["name"] = chunk.get("id"), chunk.get("name")
    else:
        b["text"] += str(chunk.get("json") or "")
    b["upTo"] = index
    _bounded(b)


def is_question(raised):
    return raised.get("tool") in QUESTION_TOOLS or bool(raised.get("async"))


def _check_decision(raised, body):
    """Why a client's decision cannot be taken for this request, or None.
    A permission is allowed or denied as asked, its allow adding at most
    PERMISSIONS_MAX rules (`updatedPermissions`, a scoped allow's); a
    question's allow carries its answers, keyed by the questions it asks, and
    no rules; an async question is answered or dismissed, never denied. A
    dismissal is an async question's alone, and carries only who made it."""
    if not isinstance(body, dict):
        return "a decision is an object"
    if body.get("behavior") not in ("allow", "deny", "dismiss"):
        return "behavior is allow, deny or dismiss"
    by = body.get("by")
    if not isinstance(by, str) or not by.strip():
        return "by names who decided (cli, or the member's id)"
    if by in RESERVED_BY:
        return "%r is the bridge's own; a client answers as itself" % by
    if "message" in body and not isinstance(body["message"], str):
        return "message is text"
    if body["behavior"] == "dismiss":
        if not raised.get("async"):
            return "only an async question is dismissed: %s" % (
                "a question in the dialog is declined with a deny" if is_question(raised)
                else "a permission is allowed or denied")
        if any(k in body for k in ("message", "updatedInput", "updatedPermissions")):
            return "a dismissal carries no message, answers or rules: the model is told only that no answer will come"
        return None
    rules = body.get("updatedPermissions")
    if rules is not None:
        if is_question(raised):
            return "a question is answered: updatedPermissions goes with a permission's allow only"
        if body["behavior"] != "allow":
            return "updatedPermissions goes with an allow, never a deny"
        if not (isinstance(rules, list) and len(rules) <= PERMISSIONS_MAX and all(isinstance(r, dict) for r in rules)):
            return "updatedPermissions is a list of at most %d rules, each an object" % PERMISSIONS_MAX
    updated = body.get("updatedInput")
    if not is_question(raised):
        if updated is not None:
            return "a permission is allowed or denied as asked: updatedInput carries a question's answers only"
        return None
    if body["behavior"] == "deny":
        return "an async question is answered or dismissed; it cannot be denied" if raised.get("async") else None
    answers = updated.get("answers") if isinstance(updated, dict) else None
    if not isinstance(answers, dict) or not answers:
        return "a question is allowed with its answers: updatedInput.answers, keyed by the question"
    asked = [q.get("question") for q in ((raised.get("input") or {}).get("questions") or []) if isinstance(q, dict)]
    for q, a in answers.items():
        if q not in asked:
            return "the request asks no question %r" % q
        if not isinstance(a, str):
            return "the answer to %r is not text" % q
    return None


class Bridge:
    """The session's live state as the mod's events build it, and the
    subscribers and command waiters it serves. One lock: an event is applied
    and handed to every subscriber in one step, and a snapshot is taken and a
    subscriber added in one step, so a subscriber misses nothing and sees
    nothing twice (subscribe before snapshot, DX4)."""

    def __init__(self, session, sock):
        self.session = session
        self.socket = sock
        self.started = time.time()
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)   # a request was decided, settled, or closed
        self.subscribers = set()
        self.pending = {}        # request id → {"raised", "decided", "handed", "closed", "saw_waiting", "drawn"}
        # Each read of the session record is numbered as it begins (observe); a dialog keeps the number current
        # when it was drawn (`drawn`), and a read applies to it only when it began later (E4's binding).
        self.obs_gen = 0
        self.waiter = None       # serve()'s: the child's one kernel queue (its socket, its parent, the dialogs' watch)
        self.status_said = None  # the status line last said to status subscribers, and when (push_status)
        self.status_at = 0.0
        self.settled = collections.OrderedDict()   # request id → its settlement, the last SETTLED_KEPT
        self.presence = None     # the session record's path, once serve() knows the session's process
        self.streaming = {}      # turnId|agentId|step → the message as streamed so far, by block
        self.broken = set()      # messages a chunk was missing from: left out until a resync
        self.turns = {}          # turnId → the open turn
        self.agents = {}         # agentId → what its spawn said, and whether it runs
        self.session_info = None
        self.catalog = None       # the latest live commands/models (DX5 M1)
        self.capabilities = None  # what the loaded mod can do (DX5), as its last resync said
        # The session's permission mode as the mod's last heartbeat or resync
        # carried it (MODE_FIELDS, sminos 1.27.14's report): the daemon's
        # probe reads it here for the session's presence (P5 O9).
        self.mode = {}
        self.waits = None        # the deliveries given to the engine and not yet in the conversation (_waits_of)
        self.turn = TURN_UNSAID  # the running main turn's id, None when none runs (`turn` on the status line)
        self.child = None        # [its socket's inode, its pid]: this child, as a reload's start names it
        self.usage = None
        self.mod_events = 0
        self.mod_last = None
        self.waiters = {}        # command id → [threading.Event, result event]
        self.answered = set()    # the ids of commands whose waiter has its answer and has not yet sent it on
        self.rpc_of = {}         # command id → the nonce of the desk RPC it carries (`rpc`), until answered or ended
        self.closing = threading.Event()
        self.told = False        # a stop signal came (serve's handler)
        # The session's observer on the engine host's holder socket (O12
        # M4a), when serve() started one: told the verdict, read for /status.
        self.holder = None
        self.kept = load_kept(session)
        self.saved = self.kept    # what the file holds: kept is written until it is
        # A command a child before this one carried, answered `queued` and
        # not ended, still runs in the mod (that child crashed, and the module
        # spawned this one): its end carries its nonce, and is kept, here too.
        self.rpc_of = {a["result"]["id"]: n for n, a in self.kept.get("rpcs", {}).items()
                       if a.get("op") in OUTCOME_EVENTS.values() and a.get("ok") is True and "end" not in a
                       and isinstance(a.get("result"), dict) and isinstance(a["result"].get("id"), str)}
        # The ops whose end went out, oldest first: one a child before this
        # one kept beside its answer went out with it, and an upload's end
        # with every state it names.
        self.ended = collections.OrderedDict()
        for a in self.kept.get("rpcs", {}).values():
            end = a.get("end")
            if isinstance(end, dict) and end.get("type", a.get("op")) == MEDIA and isinstance(end.get("upload"), str):
                for x in end.get("attachments") or [end]:
                    if isinstance(x, dict):
                        self.ended[_media_key(end["upload"], x.get("index"), x.get("state"))] = None
            elif isinstance(end, dict) and isinstance(end.get("id"), str):
                self.ended[end["id"]] = None
        # Minted for this child and said only in its hello, which only the
        # module that spawned it reads: every post of the mod's carries it, so
        # an older module instance still posting to the path (a reload keeps
        # the session id, so the path) is turned away (409) and stops.
        self.nonce = uuidlib.uuid4().hex
        self.exports = queue.Queue(EXPORTS_QUEUED)   # (cwd, records) for the log, appended in order (run_exports)
        # The mod's first resync applied: until then the state is not the
        # session's, and a subscription waits for it (DX5's readiness).
        self.ready = False
        # Per loop, the uuid of the last row whose notice was applied (null:
        # none since the module loaded), under the lock that guards streaming.
        self.cut = {"main": None}
        # Whether the mod's last resync declared that it keeps a block after
        # its block-row, as this child does (open-fast M5): a mod from before
        # it sends copies without them, so a block this child named is gone
        # after such a resync. The snapshot says it (`namedBlocks`).
        self.named_blocks = False
        self.failing = False     # the last write failed (said once, and again when one succeeds)
        # The lane verdict (match | mismatch | unresolved) for a session
        # MAWS marked as its lane B; None for one it did not (serve).
        self.lane = None
        # The launch: the process holding the session, as its module names
        # it (`--launch`, O12 M7); None from a module that names none.
        self.launch = None

    def fenced(self, body):
        """The refusal of a command or decision sealed for another launch of
        the session (a remote RPC's `launch`, O12 M7), or None: one naming no
        launch is a local caller's. This child is its process's (it ends
        with it), so a launch that matches here is the launch it names."""
        if not isinstance(body, dict) or "launch" not in body or body["launch"] == self.launch:
            return None
        return 409, {"ok": False, "code": LAUNCH,
                     "error": "sealed for launch %s of the session; it runs as launch %s now" % (
                         body["launch"], self.launch or "unnamed")}

    def observing(self):
        """Whether the session is an observer's (a MAWS lane B session, or a
        marked one not yet known otherwise): no client decides for it."""
        return self.lane is not None and self.lane != "mismatch"

    def settle_lane(self, verdict):
        """Says an unresolved verdict to the mod on a line of its own once
        its resolver (LaneVerdict) resolves it; and relays the launch's lane
        to the session's record until the record holds it (a record the hook
        writes after this child's hello): A for an unmarked session (no
        verdict). Never a lane for an unresolved verdict."""
        started = time.monotonic()
        relayed = False
        while True:
            wait = LANE_RETRY_S if time.monotonic() - started < LANE_RETRY_FOR_S else LANE_RETRY_LATER_S
            if self.lane == "unresolved":
                resolved = verdict.resolved(wait)
                if self.closing.is_set():
                    return
                if resolved is None:
                    continue
                self.lane = resolved
                with self.lock:
                    self.push_status()
                try:
                    self.emit({"op": "lane", "lane": resolved})
                except OSError:
                    return
            relayed = relayed or relay_controller(self.session, "B" if self.lane == "match" else "A")
            if relayed:
                return
            if self.closing.wait(wait):
                return

    # -- the mod's events

    def ingest(self, events):
        with self.lock:
            self.mod_events += len(events)
            self.mod_last = time.time()
            for e in events:
                if e.get("type") == "export":
                    self._export(e)
                    continue
                if e.get("type") == "inbox":
                    self._inbox(e)
                    continue
                if self._is_repeated_end(e):
                    continue
                self._apply(e)
                if e.get("type") == "resync":
                    # The first makes the child ready; any later one replaced
                    # what every subscriber's snapshot was built from, so each
                    # subscription ends and takes a fresh snapshot: the stream
                    # ending is the one discontinuity a subscriber sees.
                    if self.ready:
                        self._end_subscribers(resync=True)
                    self.ready = True
                    self.changed.notify_all()
                    continue
                self._fan_out(e)
            # Whatever the batch did, what is kept and not yet on disk is
            # written now: an event that moves nothing still retries a failed
            # write.
            note = self._save()
            if note is not None:
                self._fan_out(note)
            beat = any(e.get("type") == "heartbeat" for e in events)
            self.push_status(lease=beat)
            dialogs = any(e.get("type") in ("raised", "settled", "resync") for e in events)
            if dialogs:
                self._mark_drawn(_now_ms())
        if dialogs:
            self.kick()

    # -- the status line (E8: pushed on GET /events to the subscribers that ask for it)

    def status_line(self):
        """What the daemon's presence reads of this child (sminos_plane.Bridges): who serves, its launch and lane,
        what its mod can do, the session's permission mode as the mod last reported it, its main turn (absent
        while not known), whether it is at rest (_rest). Under the lock."""
        return {"type": "status", "session": self.session, "pid": os.getpid(), "protocol": PROTOCOL,
                **({"launch": self.launch} if self.launch is not None else {}),
                **({"lane": self.lane} if self.lane is not None else {}),
                **({"capabilities": self.capabilities} if self.capabilities is not None else {}),
                **self.mode, **self._turn(), **self._rest()}

    def _turn(self):
        return {} if self.turn is TURN_UNSAID else {"turn": self.turn}

    def _rest(self):
        """`rest`: whether no turn runs, nothing given to the engine waits to enter, and the session has not left this
        process (sminos_point's mark stands on it). Absent while the mod does not say one of these."""
        if self.turn is TURN_UNSAID or self.waits is None:
            return {}
        return {"rest": self.turn is None and not self.waits and "moved" not in (self.session_info or {})}

    def push_status(self, lease=False):
        """Under the lock: the status line said to its subscribers when it changed, and, with `lease` (a mod's
        heartbeat came), again once STATUS_LEASE old, so a subscriber that hears nothing for longer knows the
        stream is stale (the daemon's expiry)."""
        line = self.status_line()
        now = time.monotonic()
        if line == self.status_said and not (lease and now - self.status_at >= _status_lease()):
            return
        self.status_said, self.status_at = line, now
        self._fan_out(dict(line, t=_now_ms()))

    def _is_repeated_end(self, e):
        """An op's end the mod posted again (it could not tell this child, or
        the one before, took it): dropped. A first one is noted. An upload's
        every state is one such: the mod says each again until it is taken."""
        if e.get("type") == MEDIA and isinstance(e.get("upload"), str):
            key = _media_key(e["upload"], e.get("index"), e.get("state"))
        elif e.get("type") not in OUTCOME_EVENTS or e.get("phase") != "end" or not isinstance(e.get("id"), str):
            return False
        else:
            key = e["id"]
        if key in self.ended:
            return True
        self.ended[key] = None
        while len(self.ended) > ENDED_KEPT:
            self.ended.popitem(last=False)
        return False

    def _end_subscribers(self, resync=False):
        for sub in list(self.subscribers):
            if resync and sub.only is not None and sub.only <= {"status"}:
                continue   # it holds nothing a resync replaces: its line, if moved, is pushed (push_status)
            self.subscribers.discard(sub)
            sub.cut = True
            try:
                sub.put_nowait(None)   # its writer stops here, after what came before
            except queue.Full:
                pass                   # it drains the backlog, then ends on the cut

    def kick(self):
        """Wakes the child's waiter, which looks at the dialogs again (dialog_step)."""
        w = self.waiter
        if w is not None:
            w.wake()

    def close(self):
        """The child ends: every thread waiting on its state let go. An answer the mod has given goes out to its
        asker first (the mod ends this child right after some, a reload's among them)."""
        self.closing.set()
        with self.lock:
            self._end_subscribers()
            self.changed.notify_all()
            self.changed.wait_for(lambda: not self.answered, ANSWER_SENT_S)
        try:
            self.exports.put_nowait(None)
        except queue.Full:
            pass   # its thread is busy and finds closing set before it waits again
        self.kick()

    def sent(self, cid):
        """A command's answer went out, or its asker was gone (close)."""
        with self.lock:
            self.answered.discard(cid)
            self.changed.notify_all()

    def wait_ready(self, seconds):
        with self.lock:
            return self.changed.wait_for(lambda: self.ready, seconds)

    def _fan_out(self, e):
        for sub in list(self.subscribers):
            # A subscription that named the types it takes (GET /events?only=) gets those alone; one that named
            # none gets every event but the status line, which is said only to those that ask (E8).
            if (e.get("type") not in sub.only) if sub.only is not None else e.get("type") == "status":
                continue
            try:
                sub.put_nowait(e)
            except queue.Full:   # its writer drains the backlog, then ends it
                self.subscribers.discard(sub)
                sub.cut = True

    def _apply(self, e):
        kind, phase = e.get("type"), e.get("phase")
        if kind == "delivered" and self.waits is not None and isinstance(e.get("key"), dict):
            if e.get("outcome") == "submitted":
                self.waits.add(_wait(e["key"]))
            elif e.get("outcome") in ("entered", "refused"):
                self.waits.discard(_wait(e["key"]))
        if kind == "chunk":
            # A message's blocks are only ever whole up to its upTo: a chunk
            # that does not follow the last one (a post lost, a start missed)
            # takes the message out of the snapshot until the mod's resync.
            k = _key(e)
            m = self.streaming.get(k)
            index = e.get("chunkIndex")
            if k in self.broken:
                return
            if m is None and index == 0:
                m = self.streaming[k] = _message(e)
            if m is None or index != m["upTo"] + 1:
                self.streaming.pop(k, None)
                self.broken.add(k)
                return
            _fold(m, index, e)
        elif kind in NOTICES:
            # A row is about to be written: its loop's cut moves to it. A
            # response row's notice (block-row) also settles its block under
            # this same lock: the block takes no chunk more, and stays in the
            # snapshot named by its row (`uuid`, `namedAt` the notice's
            # stamp) until its step ends, since the engine flushes a
            # message's rows only at its end. Every block still streaming
            # unnamed has its row past the cut.
            if isinstance(e.get("uuid"), str) and e["uuid"]:
                self.cut[_loop(e.get("agentId"))] = e["uuid"]
            m = self.streaming.get(_key(e)) if kind == "block-row" else None
            if m is not None and isinstance(e.get("index"), int):
                b = m["blocks"].get(e["index"])
                if b is not None and isinstance(e.get("uuid"), str) and e["uuid"]:
                    b["uuid"], b["namedAt"] = e["uuid"], e.get("t")
                else:
                    m["blocks"].pop(e["index"], None)
                m["settled"].add(e["index"])
        elif kind == "raised":
            rid = e.get("request")
            if isinstance(rid, str) and not self._is_settled(rid, e):
                old = self._held(rid, e)
                self.settled.pop(rid, None)   # an earlier raise's: this one is open
                self.pending[rid] = {**self._fresh_request(), **old,
                                     "raised": {k: v for k, v in e.items() if k not in ("type", "n")}}
                self.changed.notify_all()
        elif kind == "settled":
            rid = e.get("request")
            if isinstance(rid, str):
                self.pending.pop(rid, None)
                self._remember(rid, {k: v for k, v in e.items() if k not in ("type", "n")})
                self.changed.notify_all()
        elif kind == "catalog":
            self.catalog = {k: e[k] for k in ("fingerprint", "commands", "skills", "models", "measured") if k in e}
        elif kind == "resync":
            # The mod's own copy of the live state, whole: it replaces this one,
            # and what is kept for the session with it. Its sessionInfo is what
            # the session started as, so a child whose session start was lost
            # (the first post failed) still knows it (the export's cwd).
            if isinstance(e.get("sessionInfo"), dict):
                ended = (self.session_info or {}).get("ended")
                # A move (bridge-moved.tsx) the resync does not carry, a module's from before one that lost it, is kept.
                moved = (self.session_info or {}).get("moved")
                self.session_info = {**({"moved": moved} if moved is not None else {}), **e["sessionInfo"],
                                     **({"ended": ended} if ended is not None else {})}
            # What the mod can do: none from a mod that does not say (one
            # from before sminos 1.7.0), since a resync is its whole state.
            self.catalog = e["catalog"] if isinstance(e.get("catalog"), dict) else None
            self.capabilities = e["capabilities"] if isinstance(e.get("capabilities"), dict) else None
            self.mode = _mode_of(e)
            self.turn = _turn_of(e)
            self.waits = _waits_of(e)
            self.turns = {t.get("turnId"): dict(t) for t in e.get("turns") or []}
            streaming = {}
            for entry in e.get("streaming") or []:
                m = _message(entry)
                # A block this child saw settled stays settled, whatever the
                # copy says: its late chunks stay ignored, and an unnamed copy
                # of it is stale. A named copy is kept: the mod names a block
                # before it queues the notice, so its copy is at least as new.
                old = self.streaming.get(_key(entry))
                if old is not None:
                    m["settled"] |= old["settled"]
                    for i in old["settled"]:
                        if not isinstance((m["blocks"].get(i) or {}).get("uuid"), str):
                            m["blocks"].pop(i, None)
                streaming[_key(entry)] = m
            self.streaming = streaming
            self.agents = {a.get("agentId"): dict(a) for a in e.get("agents") or []}
            self.named_blocks = e.get("namedBlocks") is True
            self.broken = set()
            cut = e.get("cut") if isinstance(e.get("cut"), dict) else {}
            self.cut = {"main": None, **{str(k): v for k, v in cut.items() if v is None or isinstance(v, str)}}
            if isinstance(e.get("pending"), list):
                pending = {}
                for r in e["pending"]:
                    rid = r.get("request") if isinstance(r, dict) else None
                    if isinstance(rid, str):
                        old = self._held(rid, r)
                        raised = {k: v for k, v in r.items() if k not in ("type", "n")}
                        held = old.get("raised")
                        if e.get("truncated") is True and r.get("truncated") is True and isinstance(held, dict) \
                                and held.get("tool") == r.get("tool"):
                            # A resync shortened past the engine's limit cuts
                            # pending inputs: a request this child holds keeps
                            # what its raise carried — the input the session
                            # holds and the hub drew — so a decision's digest
                            # made from that draw still finds it pending.
                            raised = held
                        pending[rid] = {**self._fresh_request(), **old, "raised": raised}
                # Questions whose whole entries went ahead of the resync as
                # their own `raised`, since with them it would not fit the
                # engine's limit on a body: kept as those raises left them.
                ahead = e.get("pendingAhead")
                for rid in ahead if isinstance(ahead, list) else []:
                    if isinstance(rid, str) and rid not in pending and rid in self.pending:
                        pending[rid] = self.pending[rid]
                self.pending = pending
                for rid, p in pending.items():
                    if rid in self.settled and not self._is_settled(rid, p["raised"]):
                        del self.settled[rid]
            for s in e.get("settled") or []:
                if isinstance(s, dict) and isinstance(s.get("request"), str) \
                        and not self._is_settled(s["request"], s) and not self._is_raised_since(s):
                    self._remember(s["request"], {k: v for k, v in s.items() if k not in ("type", "n")})
            self.changed.notify_all()
            kept = dict(self.kept)
            if "override" in e:
                kept["override"] = e["override"] if isinstance(e["override"], dict) else None
            if isinstance(e.get("delivered"), dict):
                kept["delivered"] = {str(w): s for w, s in e["delivered"].items() if type(s) is int}
            # Refusals whose own post may have been lost: kept beside those
            # this child holds, which the mod's copy never replaces.
            for r in e.get("refused") or []:
                if isinstance(r, dict):
                    kept = _refused(kept, r.get("key"), r.get("reason"), r.get("code"))
            self._keep(kept)
        elif kind == "model":
            o = {"model": e.get("model"), "effort": e.get("effort")}
            self._keep({**self.kept, "override": o if o["model"] is not None or o["effort"] is not None else None})
        elif kind == "delivered" and e.get("outcome") == "submitted":
            key = e.get("key") or {}
            mark, seq = _mark(key), key.get("seq")
            if isinstance(mark, str) and type(seq) is int and seq > self.kept["delivered"].get(mark, 0):
                self._keep({**self.kept, "delivered": {**self.kept["delivered"], mark: seq}})
        elif kind == "delivered" and e.get("outcome") == "refused":
            # The engine dropped what the mod submitted: kept with its key,
            # for the daemon's next delivery pass to report `failed` (DC8.G5).
            self._keep(_refused(self.kept, e.get("key"), e.get("reason"), e.get("code")))
        elif kind == "delivered" and e.get("outcome") == "entered":
            self._keep(_entered(self.kept, e.get("key"), e.get("uuid")))
        elif kind == "step" and phase == "start":
            self.broken.discard(_key(e))
            self.streaming[_key(e)] = _message({k: v for k, v in e.items() if k in ("turnId", "agentId", "step", "model")})
        elif kind == "step" and phase == "end":
            self.streaming.pop(_key(e), None)
            self.broken.discard(_key(e))
        elif kind == "turn" and phase == "start":
            self.turns[e.get("turnId")] = {"turnId": e.get("turnId"), "agentId": e.get("agentId"), "t": e.get("t")}
            if e.get("agentId") is None:
                self.turn = _turn_of({"mainTurn": e.get("turnId")})
        elif kind == "turn" and phase == "complete":
            self.turns.pop(e.get("turnId"), None)
            if e.get("agentId") is None and self.turn in (TURN_UNSAID, e.get("turnId")):
                self.turn = None
            for k in [k for k, m in self.streaming.items() if m["turnId"] == e.get("turnId")]:
                del self.streaming[k]
            self.broken = {k for k in self.broken if not k.startswith("%s|" % e.get("turnId"))}
        elif kind == "agent":
            a = self.agents.setdefault(e.get("agentId"), {"agentId": e.get("agentId")})
            a.update({k: v for k, v in e.items() if k not in ("type", "phase", "n")})
            a["running"] = phase != "stop"
            if len(self.agents) > AGENTS_KEPT:
                done = [k for k, v in self.agents.items() if not v["running"]]
                for k in done[:len(self.agents) - AGENTS_KEPT]:
                    del self.agents[k]
        elif kind == "session" and phase == "start":
            self.session_info = {k: v for k, v in e.items() if k not in ("type", "phase")}
        elif kind == "session" and phase == "moved":
            # ← put the session in the background host (bridge-moved.tsx): the snapshot says where it went.
            self.session_info = {**(self.session_info or {}),
                                 "moved": {k: e[k] for k in ("successor", "alias", "socket") if k in e}}
        elif kind == "session":
            self.session_info = {**(self.session_info or {}), "ended": e.get("reason")}
        elif kind == "usage":
            self.usage = dict(e)
        elif kind == "heartbeat":
            self.mode = _mode_of(e.get("state"))
            self.turn = _turn_of(e.get("state"))
            self.waits = _waits_of(e.get("state"))
        elif kind == "result":
            r = e.get("result") if isinstance(e.get("result"), dict) else {}
            # An op answered at once, its outcome to follow, keeps its nonce
            # until that outcome's end (DX5: `run`, `btw`); an upload's events
            # carry the nonce themselves.
            follows = e.get("ok") is True and (r.get("queued") is True or r.get("started") is True) and e.get("op") != MEDIA
            rpc = self.rpc_of.get(e.get("id")) if follows else self.rpc_of.pop(e.get("id"), None)
            if rpc is not None:
                # Kept by the RPC's nonce, written with this batch: the trace
                # a daemon that stopped before it read the answer finds.
                answers = {n: a for n, a in (self.kept.get("rpcs") or {}).items() if n != rpc}
                answers[rpc] = {**{k: e[k] for k in ("op", "ok", "result", "error", "code", "successor") if k in e},
                                **self._coded()}
                self._keep({**self.kept, "rpcs": dict(list(answers.items())[-RPCS_KEPT:])})
            w = self.waiters.get(e.get("id"))
            if w is not None:
                w[1] = e
                self.answered.add(e["id"])
                w[0].set()
        elif kind == MEDIA and isinstance(e.get("upload"), str) and e["upload"]:
            e["rpc"] = e["upload"]   # the upload is the RPC's nonce: the daemon names the op by it
            answers = dict(self.kept.get("rpcs") or {})
            if phase == "end" and e["upload"] in answers:
                answers[e["upload"]] = {**answers[e["upload"]], "end": _kept_end(e)}
                self._keep({**self.kept, "rpcs": answers})
        elif kind in OUTCOME_EVENTS:
            if kind == "run" and phase == "start" and e.get("name") == "reload-plugins" and self.child is not None:
                e["child"] = list(self.child)
            rpc = self.rpc_of.get(e.get("id"))
            if rpc is not None:
                e["rpc"] = rpc   # relayed with it: the daemon names the op's outcome by it
                if phase == "end":
                    del self.rpc_of[e["id"]]
                    answers = dict(self.kept.get("rpcs") or {})
                    if rpc in answers:
                        answers[rpc] = {**answers[rpc], "end": _kept_end(e)}
                        self._keep({**self.kept, "rpcs": answers})

    def _held(self, rid, raised):
        """What this child holds of the request beside its raise ({} for one
        raised again: nothing decided of the raise before is this one's)."""
        old = self.pending.get(rid) or {}
        return old if (old.get("raised") or {}).get("appearance") == raised.get("appearance") else {}

    def _is_settled(self, rid, raised):
        """Whether the settlement held for the request is of this raise of it (one call may be asked again under
        its id; a mod from before `appearance` names neither)."""
        s = self.settled.get(rid)
        return s is not None and s.get("appearance") == raised.get("appearance")

    def _is_raised_since(self, settlement):
        """Whether the request pends again, by another raise than the one settled."""
        p = self.pending.get(settlement["request"])
        return p is not None and p["raised"].get("appearance") != settlement.get("appearance")

    def _export(self, e):
        """Rows the mod hands over for the project's log (DC2 G4): queued for
        run_exports, in the order they came; never handed to subscribers, who
        have the same text from the stream, and the log has the result."""
        records = e.get("records")
        cwd = (self.session_info or {}).get("cwd")
        if not (isinstance(records, list) and all(isinstance(r, dict) for r in records) and isinstance(cwd, str) and cwd):
            return
        try:
            self.exports.put_nowait((self._export_now, cwd, records))
        except queue.Full:
            sys.stderr.write("sminos bridge: an export was dropped (%d waiting); the Stop hook's export has it\n"
                             % EXPORTS_QUEUED)

    def _inbox(self, e):
        """The bridge's wake the mod asks for, as a frame on the session's own
        inbox socket (the engine's messaging socket), which starts a turn
        where the engine refuses the mod's prompt (after an Esc): it points
        the session at a delivered row it has not read, which is already in
        the conversation. Sent from the export thread, the one that reads
        sminos's caches; never handed to subscribers."""
        text = e.get("text")
        if not (isinstance(text, str) and text.strip()):
            return
        try:
            self.exports.put_nowait((self._send_inbox, text))
        except queue.Full:
            sys.stderr.write("sminos bridge: an inbox frame was dropped (%d waiting)\n" % EXPORTS_QUEUED)

    def _send_inbox(self, text):
        work_done(self.session, {"op": "inbox", "text": text})

    def run_exports(self):
        """Appends what the mod exports through the record path's own writer
        (sminos.export_live), one export at a time and in order, apart from the
        lock that serves the stream: the log's locks may be held a while (the
        daemon's sync), and a slow append must not hold up the session's events.
        A failure is the Stop hook's to make good: its export appends whatever
        of the same rows the log does not hold. It is work of sminos.py's,
        which `daemon run`'s executor does when it can (work_done); where it is
        done here, this thread is the only one in the child that reads
        sminos's caches, which each export clears, so it also sends the inbox
        frames the mod asks for (_inbox)."""
        while not self.closing.is_set():
            item = self.exports.get()   # no timeout: close() puts None
            if item is None:
                break
            work, *args = item
            try:
                work(*args)
            except (Exception, SystemExit) as err:  # noqa: BLE001 — the next one must still run
                sys.stderr.write("sminos bridge: %s failed: %s: %s\n" % (work.__name__.strip("_"), type(err).__name__, err))

    def _export_now(self, cwd, records):
        work_done(self.session, {"op": "export", "cwd": cwd, "records": records})

    def _keep(self, kept):
        """What is kept for the session: the mod's copy, written at the end of
        the batch that changed it (_save)."""
        self.kept = kept

    @staticmethod
    def _fresh_request():
        # decided: a client's decision, not yet handed to the mod's poll (or
        # handed: then the engine has it); closed: the terminal answered it.
        # drawn: the read number current when its dialog was drawn (None: not drawn yet, a background window).
        return {"raised": {}, "decided": None, "handed": False, "closed": False, "saw_waiting": False, "drawn": None}

    def _remember(self, rid, settlement):
        self.settled.pop(rid, None)
        self.settled[rid] = settlement
        while len(self.settled) > SETTLED_KEPT:
            self.settled.popitem(last=False)

    def _save(self):
        """Writes what is kept, whole, while it differs from what the file
        holds (under the lock, at the end of each batch of the mod's events).
        `saved` moves only once a write succeeded, so a failed write is tried
        again with the next batch, whatever it carries. The child's own `kept`
        event says when writing starts to fail and when it works again; None
        when there is nothing to say."""
        if self.kept == self.saved:
            return None
        path = kept_path(self.session)
        tmp = "%s.%d.tmp" % (path, os.getpid())
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(self.kept, f)
            os.replace(tmp, path)
        except OSError as err:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            sys.stderr.write("sminos bridge: %s not kept: %s\n" % (path, err))
            if self.failing:
                return None
            self.failing = True
            return {"type": "kept", "ok": False, "error": "%s not written: %s" % (path, err),
                    "t": int(time.time() * 1000)}
        self.saved = self.kept
        if not self.failing:
            return None
        self.failing = False
        return {"type": "kept", "ok": True, "t": int(time.time() * 1000)}

    def snapshot(self):
        return {"type": "snapshot", "session": self.session, "protocol": PROTOCOL, "pid": os.getpid(),
                "sessionInfo": self.session_info, "turns": list(self.turns.values()),
                "streaming": [_shown(m) for m in self.streaming.values()],
                "agents": list(self.agents.values()), "usage": self.usage,
                "override": self.kept["override"],
                "capabilities": self.capabilities,
                **({"catalog": self.catalog} if self.catalog is not None else {}),
                # Per loop, the last row whose notice is applied: every row up
                # to it is the transcript's (on disk, or due at its step's
                # end), none of them still streaming unnamed.
                "cut": dict(self.cut),
                # True when a block stays here after its block-row, carrying
                # its uuid, until its step ends: this child keeps them, and
                # the mod's last resync declared that it does too. A
                # subscriber that reads no true here (a bridge from before
                # open-fast M5) waits for the cut's row before its history.
                "namedBlocks": self.named_blocks,
                # The requests pending in the session, and the ones settled
                # recently, so a subscriber that arrives after a request
                # settled sees it settled rather than still raised.
                "pending": [dict(p["raised"]) for p in self.pending.values()],
                "settled": list(self.settled.values())}

    # -- requests from outside

    def _dialog_drawn(self, raised, now_ms):
        """Whether the request's dialog is drawn in the terminal: always, but
        for a background subagent's window, before whose deadline the engine
        awaits the hooks and draws nothing."""
        deadline = raised.get("deadline")
        return not isinstance(deadline, (int, float)) or now_ms >= deadline

    def requests(self):
        with self.lock:
            return {"pending": [dict(p["raised"]) for p in self.pending.values()],
                    "settled": list(self.settled.values())}

    def request_info(self, rid):
        with self.lock:
            p = self.pending.get(rid)
            if p is not None:
                return 200, {**p["raised"], "session": self.session}
            if rid in self.settled:
                return 410, {"error": "settled", "settled": self.settled[rid]}
        return 404, {"error": "no request %s is pending in this session" % rid}

    def _watched(self, p):
        """A dialog whose terminal answer is looked for: open, not an async question's, drawn."""
        return not p["closed"] and not p["raised"].get("async") and p["drawn"] is not None

    def _mark_drawn(self, now_ms):
        """Under the lock: each dialog drawn by now takes the read number current (E4: a read that began before
        never applies to it). The earliest background window still to start, or None."""
        nxt = None
        for p in self.pending.values():
            if p["closed"] or p["raised"].get("async") or p["drawn"] is not None:
                continue
            if self._dialog_drawn(p["raised"], now_ms):
                p["drawn"] = self.obs_gen
            elif nxt is None or p["raised"]["deadline"] < nxt:
                nxt = p["raised"]["deadline"]
        return nxt

    def observe(self):
        """One read of the session record, numbered as it begins, applied to each dialog drawn before it began:
        `waiting` seen during a dialog is kept across gaps (an unreadable read, a torn one, another state), and a
        later read that is not `waiting` is the terminal's answer, which ends the mod's poll. A read from before
        a dialog was drawn never applies to it, so an earlier dialog's waiting never closes a later one. A
        record that does not read as this session's (gone, torn, a spare's, another session's after a /clear)
        is no observation."""
        with self.lock:
            self.obs_gen += 1
            gen = self.obs_gen
        status = presence_status(self.presence, self.session) if self.presence else None
        if status is None:
            return
        with self.lock:
            for p in self.pending.values():
                if not self._watched(p) or p["drawn"] >= gen:
                    continue
                if status == "waiting":
                    p["saw_waiting"] = True
                elif p["saw_waiting"]:
                    # Closed here only: the mod's poll ends (410) and a client's decision is refused (409). No
                    # decision of any kind goes to the engine for it; its dialog stays the terminal's.
                    p["closed"] = True
                    self.changed.notify_all()

    def wait_decision(self, rid, ms, appearance=None):
        """The mod's poll: a client's decision once there is one (handed out
        once), 410 once the request is settled or the terminal answered it,
        204 when the hold runs out. A request not raised yet (its `raised`
        still on its way) is waited for, and so is the raise the poll names
        (`appearance`; none from a mod older than it), which another raise's
        settlement does not answer."""
        deadline = time.monotonic() + max(0, min(ms, POLL_HOLD_MAX)) / 1000.0
        with self.lock:
            while True:
                p = self.pending.get(rid)
                if p is None and rid in self.settled and (appearance is None or self._is_settled(
                        rid, {"appearance": appearance})):
                    return 410, {"reason": "settled", "settled": self.settled[rid]}
                if p is not None and appearance in (None, p["raised"].get("appearance")):
                    if p["decided"] is not None and not p["handed"]:
                        p["handed"] = True
                        return 200, dict(p["decided"])
                    if p["closed"] and not p["handed"]:
                        return 410, {"reason": "terminal"}
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.closing.is_set():
                    return 204, None
                self.changed.wait(remaining)   # notified on a decision, a settlement, a close, the child's end

    def decide(self, rid, body):
        """A client's decision: (status, answer). Taken once, while the
        request is pending, its dialog not answered in the terminal, and a
        background window not past its deadline; an async question's answer,
        or its dismissal, goes to the mod at once."""
        refused = self.fenced(body)
        if refused is not None:
            return refused
        # A session MAWS controls answers its own prompts: no client's
        # decision, whatever the mod raised.
        if self.observing():
            return 409, {"error": OBSERVER_REASON, "code": LANE_B}
        # The record is read before the lock, numbered as observe numbers
        # its reads: a dialog the terminal closed since the last look is the
        # terminal's, and a read that began before the dialog was drawn says
        # nothing of it.
        with self.lock:
            self.obs_gen += 1
            gen = self.obs_gen
        status = presence_status(self.presence, self.session) if self.presence else None
        with self.lock:
            p = self.pending.get(rid)
            if p is None:
                if rid in self.settled:
                    return 409, {"error": "already settled", "settled": self.settled[rid]}
                return 404, {"error": "no request %s is pending in this session" % rid}
            raised = p["raised"]
            if isinstance(body, dict) and "appearance" in body and \
                    (body["appearance"] is None or body["appearance"] != raised.get("appearance")):
                return 409, {"error": "the request was raised again since it was shown", "code": APPEARANCE}
            why = _check_decision(raised, body)
            if why:
                return 400, {"error": why}
            if p["decided"] is not None:
                return 409, {"error": "already answered by %s; its settlement follows" % p["decided"]["by"],
                             "by": p["decided"]["by"]}
            deadline = raised.get("deadline")
            if isinstance(deadline, (int, float)):
                if _now_ms() >= deadline - WINDOW_MARGIN_MS:
                    return 409, {"error": "the window for answering it from outside closed; the terminal answers it",
                                 "terminalOnly": True}
            elif not raised.get("async") and status is not None and p["drawn"] is not None and p["drawn"] < gen:
                # Its dialog is drawn: a record seen waiting since the request
                # was raised, and waiting no more, is the terminal's answer.
                if status == "waiting":
                    p["saw_waiting"] = True
                elif p["saw_waiting"]:
                    p["closed"] = True
                    self.changed.notify_all()
            if p["closed"]:
                return 409, {"error": "the terminal answered it; its settlement follows", "winner": "terminal",
                             "by": "terminal"}
            decision = {"behavior": body["behavior"]}
            for k in ("message", "updatedInput", "updatedPermissions"):
                if k in body:
                    decision[k] = body[k]
            decided = p["decided"] = {"decision": decision, "by": body["by"]}
            if not raised.get("async"):
                self.changed.notify_all()
                return 200, {"accepted": True, "request": rid}
        # An async question has no hook polling for it: its answer, or its
        # dismissal, goes to the mod as a command, which hands it to the ask mod.
        dismissed = body["behavior"] == "dismiss"
        relayed = {"op": "dismiss"} if dismissed else {"op": "answer", "answers": body["updatedInput"]["answers"]}
        try:
            code, out = self.command({**relayed, "request": rid, "by": body["by"],
                                      **({"appearance": body["appearance"]} if "appearance" in body else {})},
                                     ANSWER_WAIT_MS)
        except OSError:
            code, out = 503, {"error": "the session is gone"}
        if code == 200 and out.get("ok"):
            return 200, {"accepted": True, "request": rid}
        with self.lock:
            p = self.pending.get(rid)
            if p is not None and p["decided"] is decided:
                p["decided"] = None
        if code == 200:
            return 409, {"error": out.get("error") or "the session refused the %s" % (
                "dismissal" if dismissed else "answer"),
                         **({"code": APPEARANCE} if out.get("code") == APPEARANCE else {})}
        return code, out

    def subscribe(self, only=None):
        """A subscriber's snapshot and queue. `only`: the event types it takes (GET /events?only=a,b), its
        snapshot carrying the status line when `status` is one; None, every event but the status line."""
        q = queue.Queue(SUBSCRIBER_BACKLOG)
        q.cut = False
        q.only = frozenset(only) if only is not None else None
        with self.lock:
            snap = self.snapshot()
            if q.only is not None and "status" in q.only:
                snap["status"] = dict(self.status_line(), t=_now_ms())
            self.subscribers.add(q)
        return snap, q

    def unsubscribe(self, q):
        with self.lock:
            self.subscribers.discard(q)

    def _coded(self):
        """`coded` on an answer of a mod that gives a call that broke once made its code (UNCONFIRMED), so that a
        failure of its without one certainly did not run: every mod that offers INTERRUPT_TURN, which came with it."""
        controls = (self.capabilities or {}).get("controls")
        return {"coded": True} if isinstance(controls, dict) and INTERRUPT_TURN in controls else {}

    def status(self):
        with self.lock:
            return {"session": self.session, "pid": os.getpid(), "protocol": PROTOCOL, "socket": self.socket,
                    "started": self.started, "ready": self.ready, "subscribers": len(self.subscribers),
                    "mod": {"events": self.mod_events, "last": self.mod_last},
                    **({"lane": self.lane} if self.lane is not None else {}),
                    **({"launch": self.launch} if self.launch is not None else {}),
                    **({"capabilities": self.capabilities} if self.capabilities is not None else {}),
                    **({"holder": self.holder.status()} if self.holder is not None else {}),
                    **self.mode, **self._turn(), **self._rest()}

    def superseded(self):
        """POST /superseded: a newer child says it moved its socket onto the path. Believed only as the path
        says it now (its inode no longer this child's), and then this child ends, its path left to that one."""
        try:
            ours = os.lstat(self.socket).st_ino == self.child[0]
        except OSError:
            ours = False
        if not ours:
            self.close()
        return 200, {"ended": not ours}

    def agents_now(self):
        """GET /agents: the session's subagents as this child keeps them —
        each one's spawn and whether it runs — and whether the mod's first
        resync has come (before it, the list may be empty for want of it)."""
        with self.lock:
            return {"ready": self.ready, "agents": [dict(a) for a in self.agents.values()]}

    # -- the mod's input: one line on stdout

    def emit(self, obj):
        try:
            write_line(obj)
        except OSError:   # the mod is gone: so is the session
            self.closing.set()
            raise

    def command(self, body, wait_ms):
        refused = self.fenced(body)
        if refused is not None:
            return refused
        cid = uuidlib.uuid4().hex
        line = {"id": cid, **{k: v for k, v in body.items() if k not in ("id", "launch")}}
        w = [threading.Event(), None]
        rpc = body.get("rpc")
        with self.lock:
            if wait_ms > 0:
                self.waiters[cid] = w
            if isinstance(rpc, str) and rpc:
                # Kept past the wait, until the answer comes (_apply): an
                # answer after a 504 is still kept under its nonce.
                self.rpc_of[cid] = rpc
                while len(self.rpc_of) > RPCS_KEPT:
                    del self.rpc_of[next(iter(self.rpc_of))]
        try:
            self.emit(line)
            self.ingest([{"type": "command", "id": cid, "op": body["op"], "t": int(time.time() * 1000)}])
            if wait_ms <= 0:
                return 202, {"id": cid, "status": "sent"}
            if not w[0].wait(wait_ms / 1000.0):
                return 504, {"id": cid, "error": "the session did not answer within %d ms" % wait_ms}
            r = w[1]
            with self.lock:
                out = {"id": cid, "ok": bool(r.get("ok")), **self._coded()}
            for k in ("result", "error", "code", "successor"):
                if k in r:
                    out[k] = r[k]
            return 200, out
        finally:
            with self.lock:
                self.waiters.pop(cid, None)


class _Handler(sminos_http.Handler):
    server_version = "sminos-bridge/%d" % PROTOCOL

    def _send(self, status, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > BODY_MAX:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"null")

    def do_GET(self):
        bridge = self.server.bridge
        url = urlparse(self.path)
        route = url.path
        if route == "/status":
            return self._send(200, bridge.status())
        if route == "/events":
            only = parse_qs(url.query).get("only")
            return self._stream(bridge, None if only is None else {t for o in only for t in o.split(",") if t})
        if route == "/requests":
            return self._send(200, bridge.requests())
        if route == "/agents":
            return self._send(200, bridge.agents_now())
        if route == "/rows":
            q = parse_qs(url.query)
            loop, after = (q.get("loop") or ["main"])[0], (q.get("after") or [""])[0]
            if not after:
                return self._send(400, {"error": "after names a row"})
            path = transcripts(bridge.session).get(loop)
            rows = rows_after(path, after) if path else None
            if rows is None:
                return self._send(404, {"error": "row %s is not on %s's transcript yet" % (after, loop)})
            return self._send(200, {"rows": rows})
        parts = route.split("/")
        if len(parts) == 3 and parts[1] == "requests" and parts[2]:
            return self._send(*bridge.request_info(unquote(parts[2])))
        if len(parts) == 4 and parts[1] == "requests" and parts[2] and parts[3] == "wait":
            q = parse_qs(url.query)
            try:
                ms = int((q.get("ms") or [str(POLL_HOLD_MAX)])[0])
            except ValueError:
                return self._send(400, {"error": "ms is milliseconds"})
            return self._send(*bridge.wait_decision(unquote(parts[2]), ms, (q.get("appearance") or [None])[0]))
        return self._send(404, {"error": "no route %s" % route})

    def do_POST(self):
        bridge = self.server.bridge
        url = urlparse(self.path)
        try:
            body = self._body()
        except ValueError as e:
            return self._send(400, {"error": "the body is not JSON: %s" % e})
        if url.path == "/events":
            if self.headers.get(NONCE_HEADER) != bridge.nonce:
                return self._send(409, {"error": "this child is another module's: its posts carry its own nonce"})
            events = body if isinstance(body, list) else [body]
            if not all(isinstance(e, dict) and isinstance(e.get("type"), str) for e in events):
                return self._send(400, {"error": "each event is an object with a type"})
            bridge.ingest(events)
            return self._send(204)
        if url.path == "/superseded":
            return self._send(*bridge.superseded())
        if url.path == "/command":
            if not isinstance(body, dict) or not isinstance(body.get("op"), str) or not body["op"] \
                    or body["op"] in CHILD_LINES:
                return self._send(400, {"error": "a command is an object with an op (not %s: the child's own lines)"
                                        % " or ".join(CHILD_LINES)})
            try:
                wait = int((parse_qs(url.query).get("wait") or ["0"])[0])
            except ValueError:
                return self._send(400, {"error": "wait is milliseconds"})
            try:
                most = MOVE_WAIT_MAX if body["op"].startswith("move-") else COMMAND_WAIT_MAX
                status, out = bridge.command(body, max(0, min(wait, most)))
            except OSError:
                return self._send(503, {"error": "the session is gone"})
            try:
                return self._send(status, out)
            finally:
                bridge.sent(out.get("id"))
        parts = url.path.split("/")
        if len(parts) == 4 and parts[1] == "requests" and parts[2] and parts[3] == "decision":
            return self._send(*bridge.decide(unquote(parts[2]), body))
        return self._send(404, {"error": "no route %s" % url.path})

    def _stream(self, bridge, only=None):
        """Close-delimited NDJSON: the snapshot line, then each event with its
        n. Held until the mod's first resync is applied (503 past the wait).
        A subscriber that falls SUBSCRIBER_BACKLOG events behind is cut off,
        and every subscription ends when a later resync replaces the state;
        it subscribes again for a fresh snapshot (DX4's rule on a gap)."""
        if not bridge.wait_ready(_ready_wait()):
            return self._send(503, {"error": "the session's state has not reached its bridge yet"})
        snap, q = bridge.subscribe(only)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write((json.dumps(snap) + "\n").encode())
            self.wfile.flush()
            n = 0
            # The stream's end is a None put by the cut of a resync or the
            # child's end (close); a subscriber cut for its backlog (queue
            # full) drains it and ends. A subscriber that went away while
            # nothing was said (the daemon expiring a stream a session with
            # no heartbeat leaves silent) is found once SUBSCRIBER_LEASE
            # passes with nothing to say: a lease, not a poll.
            while not bridge.closing.is_set():
                try:
                    e = q.get(timeout=_lease("SMINOS_BRIDGE_SUBSCRIBER_LEASE", SUBSCRIBER_LEASE))
                except queue.Empty:
                    if _peer_gone(self.connection):
                        return
                    continue
                if e is None:
                    return
                n += 1
                self.wfile.write((json.dumps({"n": n, **e}) + "\n").encode())
                self.wfile.flush()
                if q.cut and q.empty():
                    return
        except OSError:
            pass
        finally:
            bridge.unsubscribe(q)


def _peer_gone(conn):
    """Whether a subscriber's end of its connection is closed (an EOF waiting, or the socket in error)."""
    try:
        return conn.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b""
    except BlockingIOError:
        return False
    except OSError:
        return True


class _Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = False
    # Every subscriber reconnects at once when a resync ends the streams; a
    # full backlog refuses a connect as a dead socket would (remove_stale).
    request_queue_size = 128

    def get_request(self):
        # The listening socket is non-blocking (Idle accepts on its readiness),
        # and on macOS an accepted socket inherits that: each connection is
        # made blocking again for its handler.
        conn, addr = self.socket.accept()
        conn.setblocking(True)
        return conn, addr

    def handle_error(self, request, client_address):
        # A client that hung up mid-answer (a watcher closed, a session that
        # ended mid-post) is no error of the bridge's.
        if isinstance(sys.exc_info()[1], OSError):
            return
        super().handle_error(request, client_address)


def serve(session, lane=None, launch=None):
    """The child's life: bind beside the endpoint, listen, move the socket
    into place (so the path never names a socket nobody listens on yet), say
    hello, serve until the parent (the session) is gone, the path is another
    child's, or a signal; then remove the socket if it is still this child's."""
    path = endpoint(session)
    if len(path.encode()) > SOCKET_PATH_MAX:
        S.die("the endpoint's path is too long for a Unix socket (%d bytes, at most %d): %s — "
              "a shorter SMINOS_HOME fixes it" % (len(path.encode()), SOCKET_PATH_MAX, path), 1)
    d = bridge_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    parent = os.getppid()
    # A marked session's verdict is resolved from here on, on its own
    # thread, apart from the startup below (LaneVerdict).
    stop = threading.Event()
    verdict = LaneVerdict(session, parent, lane) if is_lane_marked() else None
    # The observer first (O12 M4a): its route answers and its bootstrap is
    # said before any of the child's ordinary startup, which it never waits
    # on. Not for a session its module already knows is not MAWS's own.
    # One that cannot serve its route leaves the session unobserved, as
    # before M4a, never without its bridge.
    holder = None
    if is_lane_marked() and lane != "mismatch" and _lazy("H").gate_path():
        H = _lazy("H")
        try:
            holder = H.Holder(session, H.gate_path(), os.path.join(d, "h%d.sock" % os.getpid()), write_line,
                              launch=launch or None).start()
        except OSError as err:
            sys.stderr.write("sminos bridge: holder: no route, so no observer: %s\n" % err)
    if verdict is not None:
        if holder is not None:
            verdict.listen(holder.set_lane)
        threading.Thread(target=verdict.run, args=(stop,), daemon=True).start()
    tmp = os.path.join(d, ".%s.%d.sock" % (session[:8], os.getpid()))
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    server = _Server(tmp, _Handler, bind_and_activate=False)
    server.server_bind()
    os.chmod(tmp, 0o600)
    server.server_activate()
    # This child's identity is its own socket's inode, read before the move:
    # read after it, a newer child that moved its socket in meanwhile would
    # pass for this one, which would then take its path at exit.
    mine = os.lstat(tmp).st_ino
    S.write_json(parent_path(session), {"record": presence_path(parent), "child": os.getpid()})
    # The child whose path this takes is told once the move is made, on a
    # connection made to it before (after the move the path is this one's).
    older = _connected(path)
    os.replace(tmp, path)
    if older is not None:
        threading.Thread(target=_tell_superseded, args=(older,), daemon=True).start()
    bridge = server.bridge = Bridge(session, path)
    bridge.child = [mine, os.getpid()]
    bridge.presence = presence_path(parent)
    bridge.launch = launch or None
    if is_lane_marked():
        # The process's verdict, when its module holds one (`--lane`): a
        # replacement child after the engine host exited would find the
        # engine re-parented, and its own check would say mismatch.
        bridge.lane = verdict.first()
    bridge.holder = holder

    def on_signal(_signum, _frame):
        # A mark, never a raise: a raise between a `with` taking its lock and its block leaves the lock held for good,
        # and close() below would wait for it.
        bridge.told = True

    for sig in (signal.SIGTERM, signal.SIGHUP) + ((signal.SIGINT,) if signal.getsignal(signal.SIGINT)
                                                  is not signal.SIG_IGN else ()):
        signal.signal(sig, on_signal)
    try:
        # The seed is read last, so the mod reads the hello after the read
        # returned: a model request it saw begin before then never streams.
        bridge.emit({"op": "hello", "session": session, "pid": os.getpid(), "socket": path, "protocol": PROTOCOL,
                     "nonce": bridge.nonce, "kept": bridge.kept, "seed": read_seed(session),
                     # The session's engine record, which the mod reads for an idle
                     # session while it cannot know (a reload) whether a turn runs.
                     "presence": bridge.presence,
                     **({"lane": bridge.lane} if bridge.lane is not None else {}),
                     **({"launch": bridge.launch} if bridge.launch is not None else {})})
        threading.Thread(target=bridge.settle_lane, args=(verdict,), daemon=True).start()
        threading.Thread(target=bridge.run_exports, daemon=True).start()
        idle = Idle(bridge, server, parent, path, mine)
        idle.w.wake_on_signals()   # a TERM ends its sleep whenever it comes, not at the next PATH_EVERY
        idle.run()
    except OSError:
        pass
    finally:
        bridge.close()
        stop.set()
        if holder is not None:
            holder.close()
        try:
            if os.lstat(path).st_ino == mine:
                os.unlink(path)
                if S.json_at(parent_path(session)).get("child") == os.getpid():
                    os.unlink(parent_path(session))
        except (OSError, ValueError, AttributeError):
            pass
        server.server_close()


def _connected(path):
    """A connection to the child serving `path` now, or None (none there, or none answering at once)."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        s.connect(path)
        return s
    except OSError:
        s.close()
        return None


def _tell_superseded(s):
    """POST /superseded to the child this one replaced, on the connection made to it before the move: it
    looks at the path itself, and ends. One of an older version answers 404 and finds it at its own look."""
    try:
        s.settimeout(2.0)
        s.sendall(b"POST /superseded HTTP/1.1\r\nHost: bridge\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        while s.recv(4096):
            pass
    except OSError:
        pass
    finally:
        s.close()


class Idle:
    """The child's main thread, on one kernel queue (sminos_waiter, its inotify instance taken only while a
    dialog's watch stands; E4 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md): it accepts on the
    listening socket, ends with its parent's exit (EVFILT_PROC, a pidfd), looks whether its path is still its own
    every PATH_EVERY (a newer child says so at once), and keeps the dialogs' observation. Nothing else wakes it:
    no timer runs while no dialog is drawn.

    The observation (Bridge.observe) is armed only while a dialog is drawn: a watch on the session's own record,
    armed before the read it is armed for, the record read at once when a dialog is drawn (a raise, or a
    background window's start, a deadline here) and again at each hint the watch gives; a record replaced (its
    watch gone) is watched again by path and read. Where no watch can be had (an error)
    it is read every PRESENCE_EVERY, for as long as a dialog is drawn, trying the watch again each time."""

    def __init__(self, bridge, server, parent, path, mine):
        self.b, self.server, self.parent, self.path, self.mine = bridge, server, parent, path, mine
        # Imported here, by the child alone: the modules that import this one for its helpers (the manager,
        # the uplink) never load the waiter's platform half (ctypes, libc) for it.
        import sminos_waiter as W
        self.w = W.Waiter(lazy_inotify=True)
        self.armed = False       # the watch on the record stands
        self.polling = False     # its PRESENCE_EVERY read is due instead
        self.window = None       # the earliest background window still to start (epoch ms)
        self.parent_watched = False

    def run(self):
        b, w = self.b, self.w
        try:
            self.server.socket.setblocking(False)
            w.add_reader(self.server.fileno(), "accept")
            try:
                self.parent_watched = w.watch_pid(self.parent)
                if not self.parent_watched:
                    b.closing.set()   # gone already
            except OSError:
                w.call_at(time.monotonic() + PARENT_EVERY, "parent")   # no exit watch: looked at instead
            if os.getppid() != self.parent:
                b.closing.set()
            w.call_at(time.monotonic() + PATH_EVERY, "path")
            b.waiter = w
            self.timer("path")   # once at the start: a child that moved its socket over this one's meanwhile
            self.step()
            while not (b.closing.is_set() or b.told):
                for kind, token, _ in w.wait(None):
                    if kind == "read" and token == "accept":
                        self.server._handle_request_noblock()
                    elif kind == "pid":
                        b.closing.set()
                    elif kind == "timer":
                        self.timer(token)
                    elif kind == "file" and token == b.presence:
                        b.observe()
                    elif kind == "gone" and token == b.presence:
                        self.armed = False   # replaced or removed: watched again by path (step), and read
                    elif kind == "overflow":
                        b.observe()
                self.step()
        finally:
            b.waiter = None
            w.close()

    def timer(self, token):
        b, w = self.b, self.w
        if token == "parent":
            if os.getppid() != self.parent:
                b.closing.set()
            else:
                w.call_at(time.monotonic() + PARENT_EVERY, "parent")
        elif token == "path":
            try:
                ours = os.lstat(self.path).st_ino == self.mine
            except OSError:
                ours = False
            if not ours:
                b.closing.set()
            else:
                w.call_at(time.monotonic() + PATH_EVERY, "path")
        elif token == "poll":
            self.polling = False
            b.observe()
        elif token == "window":
            self.window = None   # a background window's start: step marks it drawn, or sets the timer again

    def step(self):
        """The dialogs looked at again: each newly drawn takes its read number, the watch armed or let go,
        the background window's start and the fallback read set as they stand."""
        b, w = self.b, self.w
        if b.presence is None:
            return
        with b.lock:
            nxt = b._mark_drawn(_now_ms())
            drawn = [p for p in b.pending.values() if b._watched(p)]
            fresh = [p for p in drawn if p.get("seen") is None]
            for p in fresh:
                p["seen"] = True
        if nxt != self.window:
            self.window = nxt
            w.cancel("window")
            if nxt is not None:
                w.call_at(time.monotonic() + max(0.0, (nxt - _now_ms()) / 1000.0), "window")
        if not drawn:
            if self.armed:
                w.unwatch(b.presence)
                self.armed = False
            if self.polling:
                w.cancel("poll")
                self.polling = False
            return
        read = bool(fresh)
        if not self.armed:
            try:
                w.watch_own_file(b.presence)   # armed before the read it is armed for (E6)
                self.armed = True
                read = True
                if self.polling:
                    w.cancel("poll")
                    self.polling = False
            except OSError:
                pass
        if not self.armed and not self.polling:
            self.polling = True
            w.call_at(time.monotonic() + PRESENCE_EVERY, "poll")
        if read:
            b.observe()


def cmd_bridge(a):
    if not S.UUID_RE.fullmatch(a.session or ""):
        S.die("bridge: %r is not a session id" % (a.session or ""))
    serve(a.session, getattr(a, "lane", None), getattr(a, "launch", None))


def main(argv):
    """`sminos bridge <argv>` without sminos.py and its parser (sminos_cli): serves, then exits. Returns when `argv`
    is not `--session`, `--lane` and `--launch` with a value each, which sminos.py's parser is to read."""
    given = {}
    rest = list(argv)
    while rest:
        name, eq, value = rest.pop(0).partition("=")
        if name not in ("--session", "--lane", "--launch"):
            return
        if not eq:
            if not rest or rest[0].startswith("-"):
                return
            value = rest.pop(0)
        given[name] = value
    if not S.UUID_RE.fullmatch(given.get("--session") or ""):
        return
    os.umask(0o077)   # as importing sminos.py sets it: a state root the child is the first to make is its user's alone
    serve(given["--session"], given.get("--lane"), given.get("--launch"))
    sys.exit(0)


# ------------------------------------------------------------------ watch


def watch_session(q, target=None):
    """The session a member name names here, or exit 4 saying why not. A full
    session id is taken as given, or, when the harness sent it to the
    background and it no longer runs, as the session it continues in.
    `target` is find_target's answer for `q` when the caller looked it up
    already (it reconciles projects: once is enough)."""
    if S.UUID_RE.fullmatch(q):
        return successor(q)
    if target is None:
        target = S.find_target(q)
    if target[0] == "none":
        S.die("no member matching '%s'" % q, S.EXIT_UNKNOWN)
    if target[0] == "seat":
        s = target[1]
        session = target[2] or s.get("current") or ""
        if not session:
            S.die("%s/%s holds no session" % (s["group"], s["alias"]), S.EXIT_UNKNOWN)
        return session
    m = target[2]
    if not m.local:
        S.die("%s runs on %s; its bridge is that machine's" % (q, m.machine or "another machine"), S.EXIT_UNKNOWN)
    return m.session


def successor(session):
    """The session that goes on for `session`: itself while it runs or was
    never handed off, else the end of its chain of hand-offs (continued_in)."""
    seen = {session}
    while not S.session_running(session) and (nxt := S.continued_in(session)) and nxt not in seen:
        seen.add(nxt)
        session = nxt
    return session


def _first_line(text, width=160):
    line = str(text or "").strip().split("\n", 1)[0]
    return line if len(line) <= width else line[:width - 1] + "…"


def _tool_summary(tool, value):
    if isinstance(value, dict):
        for k in ("command", "file_path", "path", "pattern", "url", "query", "description", "prompt"):
            if isinstance(value.get(k), str) and value[k]:
                return _first_line(value[k], 120)
        return _first_line(json.dumps(value, ensure_ascii=False), 120)
    return ""


class Renderer:
    """The stream as a person reads it: text as it streams under its loop's
    label, one line for each thing that happened between."""

    def __init__(self, out):
        self.out = out
        self.at_start = True
        self.source = None
        self.thinking = set()
        self.moved = None   # the move last said (bridge-moved.tsx), so a snapshot and its live event say it once
        self.labels = {}

    def label(self, agent):
        if agent is None:
            return "main"
        return self.labels.get(agent) or "agent %s" % str(agent)[:12]

    def write(self, text):
        self.out.write(text)
        self.out.flush()
        if text:
            self.at_start = text.endswith("\n")

    def line(self, text):
        if not self.at_start:
            self.write("\n")
        self.source = None
        self.write(text + "\n")

    def stream(self, key, agent, text):
        if self.source != key:
            if not self.at_start:
                self.write("\n")
            self.write("[%s] " % self.label(agent))
            self.source = key
        self.write(text)

    def feed(self, e):
        kind, phase, agent = e.get("type"), e.get("phase"), e.get("agentId")
        if kind == "snapshot":
            for a in e.get("agents") or []:
                self._name(a)
            self.line("· watching session %s (bridge pid %s)" % (e.get("session"), e.get("pid")))
            moved = (e.get("sessionInfo") or {}).get("moved")
            if isinstance(moved, dict):
                self._moved(moved)
            for r in e.get("pending") or []:
                self._raised(r)
            for m in e.get("streaming") or []:
                text = "".join(b.get("text") or "" for b in m.get("blocks") or [] if b.get("kind") == "text")
                if text:
                    self.stream(_key(m), m.get("agentId"), text)
        elif kind == "chunk":
            chunk = e.get("chunk") or {}
            if chunk.get("kind") == "text" and chunk.get("text"):
                self.stream(_key(e), agent, chunk["text"])
            elif chunk.get("kind") == "thinking" and (_key(e), chunk.get("index")) not in self.thinking:
                self.thinking.add((_key(e), chunk.get("index")))
                self.line("· [%s] thinking…" % self.label(agent))
        elif kind == "turn" and phase == "start":
            if agent is None:
                self.line("» %s" % (_first_line(e.get("text")) or "(a turn with no prompt)"))
            else:
                self.line("· [%s] turn started" % self.label(agent))
        elif kind == "turn" and phase == "complete":
            self.line("· [%s] turn ended: %s" % (self.label(agent), e.get("reason")))
        elif kind == "tool" and phase == "call":
            self.line("· [%s] %s %s" % (self.label(agent), e.get("tool"), _tool_summary(e.get("tool"), e.get("input"))))
        elif kind == "tool" and phase == "result" and (e.get("isError") or e.get("denied")):
            self.line("  ⎿ [%s] %s failed: %s" % (self.label(agent), e.get("tool"),
                                                  _first_line(e.get("denied") or e.get("text"))))
        elif kind == "agent" and phase == "spawn":
            self._name(e)
            self.line("· agent %s started: %s" % (self.label(agent), _first_line(e.get("description"), 100)))
        elif kind == "agent" and phase == "stop":
            self.line("· agent %s stopped" % self.label(agent))
        elif kind == "session":
            if phase == "start":
                self.line("· session started · %s" % (e.get("model") or "?"))
            elif phase == "moved":
                self._moved(e)
            else:
                self.line("· session ended (%s)" % e.get("reason"))
        elif kind == "usage":
            c = e.get("context") or {}
            if c.get("tokens") is not None and c.get("window"):
                self.line("· context %s of %s tokens" % (format(c["tokens"], ","), format(c["window"], ",")))
        elif kind == "result":
            self.line("· %s → %s" % (e.get("op"), "ok" if e.get("ok") else "refused: %s" % e.get("error")))
        elif kind == "model":
            self.line("· model %s, effort %s (this session)" % (e.get("model") or "the session's own",
                                                                e.get("effort") or "the session's own"))
        elif kind == "compact":
            self.line("· compaction %s" % ("started" if phase == "start" else _compact_outcome(e)))
        elif kind == "delivered" and e.get("outcome") == "held":
            k = e.get("key") or {}
            hold = e.get("hold")
            self.line("· delivered %s:%s %s" % (_mark(k), k.get("seq"),
                                                "held: a panel open in the terminal holds it" if hold == "panel" else
                                                "held: waiting for the terminal, past the time a prompt takes" if hold == "stalled" else
                                                "no longer held"))
        elif kind == "delivered" and e.get("outcome") != "duplicate":
            k = e.get("key") or {}
            self.line("· delivered %s:%s %s" % (_mark(k), k.get("seq"), e.get("outcome")))
        elif kind == "gap":
            self.line("· %s events were lost on the way from the session" % e.get("dropped"))
        elif kind == "kept":
            self.line("· the bridge keeps its state on disk again" if e.get("ok") else
                      "· the bridge could not keep its state on disk: %s" % e.get("error"))
        elif kind == "raised":
            self._raised(e)
        elif kind == "settled":
            self.line("· request %s settled: %s (%s)" % (e.get("request"), e.get("outcome"), e.get("by")))

    def _moved(self, e):
        """A move to the background host, said once per state of it: a snapshot carrying
        one and the live event that follows it are one telling."""
        said = (e.get("successor"), e.get("alias"))
        if said == self.moved:
            return
        self.moved = said
        where = e.get("alias") or (e.get("successor") or "")[:8]
        self.line("· session moved to the background (← in the terminal)%s"
                  % ("; it continues as %s" % where if where else ""))

    def _raised(self, e):
        """A pending request: what it asks, and its id to answer it by."""
        agent = e.get("agentId")
        value = e.get("input") if isinstance(e.get("input"), dict) else {}
        if is_question(e):
            asked = "; ".join("%s [%s]" % (q.get("question"), " / ".join(str(o.get("label")) for o in q.get("options") or []))
                              for q in value.get("questions") or [] if isinstance(q, dict))
            what = "%squestion: %s" % ("async " if e.get("async") else "", _first_line(asked, 160))
        else:
            what = "permission: %s %s" % (e.get("tool"), _tool_summary(e.get("tool"), value))
        window = ""
        if isinstance(e.get("deadline"), (int, float)):
            window = ", answerable from outside until %s" % time.strftime("%H:%M:%S", time.localtime(e["deadline"] / 1000))
        self.line("· [%s] %s — request %s%s" % (self.label(agent), what, e.get("request"), window))

    def _name(self, a):
        if a.get("agentId"):
            self.labels[a["agentId"]] = "%s %s" % (a.get("subagentType") or "agent", str(a["agentId"])[:12])


def _compact_outcome(e):
    if e.get("error"):
        return "failed: %s" % e["error"]
    if e.get("skip"):
        return "skipped: %s" % e["skip"]
    if e.get("tokensBefore") is not None and e.get("tokensAfter") is not None:
        return "done: %s → %s tokens" % (format(e["tokensBefore"], ","), format(e["tokensAfter"], ","))
    return "done"


def _reconnect_window():
    try:
        return float(os.environ.get("SMINOS_BRIDGE_RECONNECT") or 5)
    except ValueError:
        return 5.0


def _follow_window():
    """How long a watch waits for the bridge of the session its session was
    handed to: that process starts, loads its plugins, and only then serves."""
    try:
        return float(os.environ.get("SMINOS_BRIDGE_FOLLOW") or 60)
    except ValueError:
        return 60.0


def cmd_watch(a):
    import http.client
    session = watch_session(a.member)
    path = endpoint(session)
    if probe(path) is None:
        remove_stale(path)
        S.die("%s has no bridge on this machine (no session endpoint answers at %s)" % (a.member, path),
              S.EXIT_UNKNOWN)
    render = None if a.json else Renderer(sys.stdout)

    def show(e):
        if render is None:
            sys.stdout.write(json.dumps(e) + "\n")
            sys.stdout.flush()
        else:
            render.feed(e)

    def say(text):
        (render.line if render else lambda t: sys.stderr.write(t + "\n"))(text)

    ended = False
    pid = None
    try:
        while True:
            lost = False
            try:
                for e in subscribe(path):
                    if e.get("type") == "snapshot":
                        pid = e.get("pid")
                    show(e)
                    if e.get("type") == "session" and e.get("phase") == "end" and e.get("reason") != "clear":
                        ended = True
                    # What was printed misses the lost events: a fresh snapshot
                    # (DX4's rule on a gap) prints each message whole again.
                    # --json passes the gap on; its stream ends at the resync.
                    if e.get("type") == "gap" and render is not None:
                        lost = True
                        break
            except (OSError, http.client.HTTPException, ValueError):
                pass
            if ended:
                # Sent to the background: the conversation goes on in another
                # session, whose bridge answers once its process is up.
                nxt = S.continued_in(session)
                deadline = time.time() + _follow_window()
                while nxt and time.time() < deadline and probe(endpoint(nxt)) is None:
                    time.sleep(0.2)
                if nxt and probe(endpoint(nxt)) is not None:
                    say("· sent to the background, continued in %s; following" % nxt[:8])
                    session, path, ended, pid = nxt, endpoint(nxt), False, None
                    continue
                say("· the session ended")
                return
            if lost and probe(path) is not None:
                continue
            # The stream ended: the child replaced its state from the mod (a
            # resync), restarted (a module reload), or is gone. Followed while
            # an endpoint answers there again within the window.
            deadline = time.time() + _reconnect_window()
            while time.time() < deadline and probe(path) is None:
                time.sleep(0.1)
            now = probe(path)
            if now is None:
                remove_stale(path)
                say("· the bridge ended")
                sys.exit(1)
            say("· the session's state was sent again; resubscribed" if now.get("pid") == pid
                else "· the bridge restarted; reconnected")
    except KeyboardInterrupt:
        return
