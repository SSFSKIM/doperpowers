"""sminos_executor — the thin CLI's server side (the events spec's E7, M6:
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md).

Three parts, one module:

**The executor** (`python3 sminos_executor.py serve <fd>`, a child of
`daemon run`, kept by `Supervisor`). One thread, sminos imported once and
its stat-keyed caches warmed read-only, serving `daemon/cli.sock` (owner-
only). Each connection is forked at once into a **child** that runs one
call of sminos_thin's exchange and exits; the executor itself reads nothing
from a client, so no client can hold it up. It exits when `daemon run` goes
(its pipe's end), a restart in place included.

**The child** runs today's verb, today's code, in the caller's context:
- refused (the caller takes today's path, whole) unless every input it
  cannot carry is equal: the peer's uid this process's; the caller's state
  root and HOME this one's; each environment variable sminos read while it
  was imported (IMPORT_ENV, recorded by a spy as the executor imported it)
  and every `PYTHON*` that shapes an interpreter equal; the caller's
  scripts the same code as these (a digest of their `*.py`, kept by their
  stat keys in daemon/executor-digests.json), but for what has a form of its
  own, the same at both (thin.any_version: a bridge child's work,
  sminos_bridge.work_done, `registry -` and MessageAgent's `say --to
  --json`), since a session keeps its version across the daemon's updates; its directory one this process can
  enter;
- then `ready`, and nothing is done without the caller's `go`;
- then the caller's descriptors 0-2 (its streams rebuilt with its
  encodings), directory, environment, `sys.argv` and `sys.executable`;
  its own pid (`os.getpid`, from the socket's peer credentials, never the
  caller's word: what today's process would write as a lock's holder or a
  temporary file's name) and its parent's (`os.getppid`, the client's
  word of its own parent) — no verb served reads its own ancestry (a
  getppid, a process walk; test_thin's static guard): what names a session
  or an engine is the environment (CLAUDE_CODE_SESSION_ID, SMNS_MEMBER of
  the engine's parent); every module path that names this
  copy's scripts named as the caller's (SCRIPT_DIR and its kin, so a reply
  line names the CLI the caller ran); sminos's per-invocation caches
  forgotten, so what it computes is what a fresh process computes;
- then `sminos.main(argv)`; its exit code is answered once its output is
  written. If the caller goes (its connection ends) the child ends at
  once, as today's process ends when its hook's timeout kills it.

**Served listings** (`list`, `who`, `registry -`): the executor keeps the
member layer (`Layer`: every project's log folded into rows, read on from
its cursors), which each child inherits with the fork. The child draws every
project's view from it (sminos.VIEW_SERVED) after a stat of the project's
files, under no_reconcile: fresh against every write completed before the
call, at the cost of what was written since and not of the logs whole
(#934).

**Served say** (the latency path): in a child, sminos.SERVED holds a
`Served`, which asks `daemon run` (`daemon/query.sock`, `Queries` on its
loop) for what today's say reads from the whole fleet or the whole log:
- `names_channel(q)`: whether a tag's qualifier names a channel, from the
  daemon's index of the registrations;
- `resolve(project, tag)`: the one (project, member) an `@alias` (the
  sender's project, a sender in no channel) or `@<q>/<alias>` reaches, by
  `_resolve_tag`'s own tiers and `match_members` over the projection's
  rows, fresh against every write made before the ask: a barrier on the
  waiter (every hint the kernel holds read), then each candidate project's
  files re-read by stat key (an older copy's append to a cold writer, which
  no hint announces on macOS); refused while coverage is degraded or a
  candidate's file is unread. Anything but one member — none, several,
  another tier, an org-wide name — is "today": the child runs today's
  resolution itself, so a refusal is worded and coded as today's, and a
  name the projection has not seen can only send the call down today's
  path. A bare alias from a sender in channels is resolved by its child
  over its own layer, on the daemon's word (`Served.here`);
- `deliver(dest, member, event)`: the recipient's delivery pass, run by
  the daemon's workers (sminos_loop.Deliveries) as the sender's own call
  runs it (`due`, no pacing) from the member layer's index, the child
  told its result once a pass begun after the ask is done, within
  DELIVER_WAIT (today's inline push's bound): past it, or with no daemon
  to ask, the child runs today's deliver_next itself.

What the child does not do is reconcile: the rows it resolves against are
the log as it stands (fresh) and `daemon run`'s reconciliation with its
graces (E2), never a reconciliation of the call's own. So within
ABSENT_GRACE of a member's process ending, a say can still reach it where
today's CLI would first have retired it; a session not yet joined resolves
through "today".
"""

import base64
import collections
import ctypes
import ctypes.util
import errno
import gc
import hashlib
import io
import json
import marshal
import os
import select
import signal
import socket
import struct
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos_thin as thin  # noqa: E402

PROTOCOL = thin.PROTOCOL
QUERY_SOCKET = "query.sock"
DIGESTS = "executor-digests.json"
REQUEST_WAIT = 2.0       # the call's line, after the connection
GO_WAIT = 10.0           # `go`, after `ready`: past it the child acts on nothing
RESOLVE_WAIT = 2.0       # a resolution's answer: past it, today's resolution in the child
RECENT = 10.0            # a pass's result kept this long for the call whose event it decided
DELIVER_WAIT = 10.0      # a delivery's answer: today's push waits its inbox 5 s, behind a pass that may have too
REWARM_IDLE = 1.0        # the executor warms its caches again once quiet this long after serving
LAYER_EVERY = 60.0       # the member layer read on again at most this often, and only after a call drew from it
LAYER_STEP = 0.005       # CPU seconds of a warm-up of it between two looks at the socket
LAYER_FILES = 16         # writer files looked at between two looks at that clock
LINE_MAX = 1 << 20
SAME_PYTHON = ("PYTHONPATH", "PYTHONHOME", "PYTHONSAFEPATH", "PYTHONSTARTUP", "PYTHONNOUSERSITE",
               "PYTHONUSERBASE", "PYTHONPLATLIBDIR", "PYTHONWARNINGS", "PYTHONDEVMODE", "PYTHONUTF8",
               "PYTHONHASHSEED", "PYTHONINTMAXSTRDIGITS")
SIBLINGS = ("sminos_threads", "sminos_records", "sminos_audience", "sminos_channels", "sminos_sheet", "sminos_tasks",
            "sminos_holder_deliveries", "sminos_outcomes", "sminos_policy", "sminos_rl10", "sminos_visibility",
            "sminos_wake", "sminos_release", "sminos_subagents", "sminos_jobs", "sminos_control", "sminos_doors",
            "sminos_words", "sminos_marks", "sminos_codes", "sminos_owed", "sminos_task_files", "sminos_task_links",
            "sminos_fork", "sminos_chart", "sminos_members", "sminos_registry", "sminos_spawned")

IMPORT_ENV = {}          # each variable sminos read while the executor imported it: its value then (None: unset)
STATUS = "executor.json"
# What would make a fork unsafe on macOS once loaded here (Objective-C and CoreFoundation initialised in the parent
# abort a child that touches them; urllib's proxy lookup loads them through _scproxy): never loaded before a fork.
FORK_UNSAFE = ("_scproxy", "objc", "Foundation", "CoreFoundation", "AppKit", "tkinter", "_tkinter")


# ------------------------------------------------------------ shared


def sock_path(home, name):
    return os.path.join(home, "daemon", name)


def peer(conn):
    """(uid, pid) of the process at the other end of a Unix stream socket,
    each None where the platform does not say (Linux: SO_PEERCRED; macOS:
    getpeereid and LOCAL_PEERPID)."""
    try:
        if hasattr(socket, "SO_PEERCRED"):
            pid, uid, _gid = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                                                                 struct.calcsize("3i")))
            return uid, pid
        uid = None
        libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        u, g = ctypes.c_uint32(), ctypes.c_uint32()
        if libc.getpeereid(conn.fileno(), ctypes.byref(u), ctypes.byref(g)) == 0:
            uid = u.value
        pid = struct.unpack("i", conn.getsockopt(0, 0x002, 4))[0] if sys.platform == "darwin" else None  # SOL_LOCAL,
        return uid, pid                                                                          # LOCAL_PEERPID
    except (OSError, AttributeError, struct.error):
        return None, None


def _send(conn, msg):
    """One line of JSON, ASCII alone: every str goes as written, a path
    that is not UTF-8 too (a str with surrogate escapes, as os gives it,
    each one a \\u escape that json.loads gives back exactly, and that os
    takes back as the same bytes); no str can fail to encode (the events
    spec's M8)."""
    conn.sendall((json.dumps(msg, separators=(",", ":")) + "\n").encode("ascii"))


def pack(value):
    """A row or a Project as the wire carries it: its fields, builtins all."""
    return base64.b64encode(marshal.dumps(tuple(value))).decode()


def unpack(cls, data):
    return cls(*marshal.loads(base64.b64decode(data)))


def bind(path):
    """A listening stream socket at `path`, owner-only from its creation,
    put in place by a rename so a caller never finds no socket where one
    serves."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = os.path.join(os.path.dirname(path), ".s%d" % os.getpid())   # no longer than the name: AF_UNIX's bound
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o177)
    try:
        s.bind(tmp)
    except OSError:
        s.close()
        raise
    finally:
        os.umask(old)
    os.chmod(tmp, 0o600)
    s.listen(64)
    os.rename(tmp, path)
    return s


# ------------------------------------------------------------ daemon run's keeper of the executor


class Supervisor(threading.Thread):
    """`daemon run`'s keeper of its executor: one child while the loop runs on
    the projection, started again with backoff (1 s, doubling to a minute)
    whenever it exits; `stop` ends it (its pipe closed, then SIGTERM). The
    pipe's write end is this process's alone and closed at an exec, so a
    restart in place ends the executor too."""

    def __init__(self, log):
        super().__init__(name="executor-supervisor", daemon=True)
        self.log = log
        self.halt = threading.Event()
        self.proc = None
        self.wfd = None
        self.starts = 0

    def run(self):
        import subprocess
        backoff = 1.0
        while not self.halt.is_set():
            rfd, wfd = os.pipe()
            os.set_inheritable(rfd, True)
            try:
                self.proc = subprocess.Popen([sys.executable, os.path.realpath(__file__), "serve", str(rfd)],
                                             pass_fds=(rfd,), stdin=subprocess.DEVNULL)
            except OSError as e:
                os.close(rfd)
                os.close(wfd)
                self.log("executor: could not start (%s); again in %gs" % (e, backoff))
                self.halt.wait(backoff)
                backoff = min(backoff * 2, 60.0)
                continue
            os.close(rfd)
            self.wfd = wfd
            self.starts += 1
            began = time.monotonic()
            while self.proc.poll() is None and not self.halt.wait(1.0):
                pass
            if self.halt.is_set():
                return
            code = self.proc.wait()
            self._close()
            if time.monotonic() - began > 60:
                backoff = 1.0
            self.log("executor exited (%s); started again in %gs" % (code, backoff))
            self.halt.wait(backoff)
            backoff = min(backoff * 2, 60.0)

    def _close(self):
        if self.wfd is not None:
            try:
                os.close(self.wfd)
            except OSError:
                pass
            self.wfd = None

    def stop(self, wait=3.0):
        self.halt.set()
        self._close()
        p = self.proc
        if p is not None and p.poll() is None:
            try:
                p.wait(wait)
            except Exception:  # noqa: BLE001 — subprocess.TimeoutExpired
                p.terminate()
                try:
                    p.wait(wait)
                except Exception:  # noqa: BLE001
                    p.kill()


# ------------------------------------------------------------ the executor


def _import_spied():
    """sminos and the siblings a served verb loads, imported with every
    environment read noted (IMPORT_ENV): what the module keeps from this
    process's environment, which a caller's must match."""
    E = type(os.environ)
    real = E.__getitem__

    def getitem(self, key):
        try:
            v = real(self, key)
        except KeyError:
            IMPORT_ENV.setdefault(key, None)
            raise
        IMPORT_ENV.setdefault(key, v)
        return v
    E.__getitem__ = getitem
    try:
        import sminos
        for name in SIBLINGS:
            try:
                sminos.sibling_module(name)
            except Exception:  # noqa: BLE001 — a sibling that cannot load here is loaded by the verb, as today
                pass
    finally:
        E.__getitem__ = real
    return sminos


def _warm(sminos):
    """The stat-keyed caches a verb reads first, read once here: a child then
    stats what this read and reads only what moved (forget_caches' rule).
    Nothing here writes. Its time in ms."""
    began = time.monotonic()
    try:
        sminos.forget_caches()
        sminos.known_logs()
        sminos.seats()
        for path in sminos.record_files():   # migrate's input, kept by stat key (migrate_record_json)
            try:
                sminos.migrate_record_json(path)
            except (OSError, ValueError):
                pass
        time.strptime("2026-01-01T00:00:00", "%Y-%m-%dT%H:%M:%S")   # _strptime's import and its locale tables
        sminos.forget_caches()
    except BaseException:  # noqa: BLE001 — warmth is an optimisation; a child reads what it needs
        pass
    return round((time.monotonic() - began) * 1000, 1)


def _status(home, fields):
    """daemon/executor.json: this executor's pid, start, warm-ups, and any
    fork-unsafe module loaded here (FORK_UNSAFE: none, or it refuses to serve)."""
    path = sock_path(home, STATUS)
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w") as f:
            json.dump(dict(fields, v=PROTOCOL, pid=os.getpid()), f)
        os.rename(tmp, path)
    except OSError:
        pass


def unsafe_loaded():
    return sorted(m for m in FORK_UNSAFE if m in sys.modules)


class Layer:
    """The member layer (sminos_members.Logs) the executor keeps for its
    children: every project's log folded into rows once, and read on from
    its cursors since. A fork inherits it, so a child's listing costs what
    was written since and not the logs whole.

    The executor reads it in steps (`step`): at its start, then again once
    a child said it drew a view (`told`, a pipe) and LAYER_EVERY has
    passed; its socket is looked at between two steps, so no call waits for
    a warm-up. A machine nobody lists on pays the start's read alone.
    Between two steps the layer is whole for the files it has read
    (Logs.sync_steps), so a child forked there reads the rest itself.

    A child draws with `served` (sminos.VIEW_SERVED): the project's files
    read by stat key now — fresh against every write completed before the
    call (E7), whatever the executor had read — then view_of's own rule
    (Members.drawn) over this child's own read of the seats, the engine's
    records and the transcripts. What cannot be read, and any error here,
    is view_of's own read of the files."""

    def __init__(self, sminos):
        self.sminos = sminos
        self.logs = self.members = self.steps = None
        self.owed, self.at = True, 0.0   # a warm-up owed, not before (monotonic)
        self.figures = {"ready": False, "warmups": 0, "warmMs": 0.0}
        self.spent = 0.0
        self.drew = False                # a child's: it told the executor
        self.told, self._tell = os.pipe()
        os.set_blocking(self.told, False)
        os.set_blocking(self._tell, False)
        try:
            M = sminos.sibling_module("sminos_members")
            self.logs = M.Logs(partial=True)
            self.members = M.Members(self.logs)
        except Exception as e:  # noqa: BLE001 — a child reads the files itself
            self.lost(e)

    # ------------------------------------------------ the executor's

    def lost(self, e):
        self.sminos.daemon_log("executor: the member layer is dropped (each listing reads the logs itself): %r" % (e,))
        self.logs = self.members = self.steps = None
        self.figures["ready"] = False

    def wait(self):
        """Seconds until there is a step to run (0: now), None while none is owed."""
        if self.logs is None or not (self.steps or self.owed):
            return None
        return 0.0 if self.steps else max(0.0, self.at - time.monotonic())

    def hear(self):
        """A child drew from it."""
        try:
            while os.read(self.told, 4096):
                self.owed = True
        except OSError:
            pass

    def step(self):
        """LAYER_STEP of the warm-up under way, or of a new one; whether it ended."""
        if self.steps is None:
            self.steps, self.owed, self.spent = self._steps(), False, 0.0
        began = time.process_time()
        try:
            while time.process_time() - began < LAYER_STEP:
                if next(self.steps, self) is self:
                    self.steps = None
                    break
        except Exception as e:  # noqa: BLE001
            self.lost(e)
            return True
        self.spent += time.process_time() - began
        if self.steps is not None:
            return False
        self.at = time.monotonic() + LAYER_EVERY
        self.figures.update(ready=True, warmups=self.figures["warmups"] + 1, warmMs=round(self.spent * 1000, 1))
        return True

    def _steps(self):
        S = self.sminos
        S.forget_caches()
        homes = [os.path.abspath(p.home) for p in S.known_logs() if not S.is_channel_id(p.id)]
        yield
        for home in dict.fromkeys(homes + sorted(self.logs.projects)):
            yield from self.logs.sync_steps(home, LAYER_FILES)
            yield
        # What a row reads beside the log and keeps by its file's stat key past forget_caches: the transcripts'
        # index, launch directories, records, titles.
        S.transcripts_now()
        yield
        for s in S.seats():
            S.seat_cwd(s)
            yield
        for rec in S.peer_records():
            if isinstance(rec.get("sessionId"), str) and S.UUID_RE.fullmatch(rec["sessionId"]):
                S.launch_cwd(rec["sessionId"], fallback=str(rec.get("cwd") or ""))
                yield
        for p in list(self.logs.projects.values()):
            for sid, r in list(p.info.items()):
                if not (r["latest"] and r["latest"]["kind"] == "joined" and S.UUID_RE.fullmatch(sid)
                        and S.is_self(str((r["joined"] or {}).get("machine") or ""), sid)):
                    continue
                S.session_record(sid)
                if not r["in_charge"]:
                    S.transcript_title(sid)
                yield
        S.forget_caches()

    # ------------------------------------------------ a child's

    def enter(self):
        """In a forked child, before its verb: its collector passes over what it inherited, whose pages stay
        shared, its views come from here, and the transcripts' indexes, which a long-lived process may believe
        for TRANSCRIPT_FRESH, are listed again at its first ask (a stat a directory), as a process that just
        started lists them."""
        gc.freeze()
        for index in [self.sminos._TINDEX, *self.sminos._TINDEXES.values()]:
            index.expire()
        if self.logs is not None:
            self.sminos.VIEW_SERVED[:] = [self.served]

    def served(self, project, titles):
        S = self.sminos
        if S.is_channel_id(project.id):
            return None
        if not self.drew:
            self.drew = True
            try:
                os.write(self._tell, b".")
            except OSError:
                pass   # full: it is owed already
        try:
            return self.members.drawn(project, S.seats(), titles) if self.logs.sync(project) else None
        except Exception as e:  # noqa: BLE001 — view_of reads the files itself
            S.daemon_log("a served view of %s failed, its log read whole: %r" % (project.id, e))
            return None


def serve(pipe_fd):
    sminos = _import_spied()
    sminos._PARSER[:] = [sminos.build_parser()]
    home = os.path.abspath(sminos.root())
    figures = {"started": time.time(), "warmMs": _warm(sminos), "warmups": 1, "accepted": 0}
    own = _digest(os.path.dirname(os.path.realpath(__file__)))
    layer = Layer(sminos)
    figures["layer"] = layer.figures
    figures["unsafe"] = unsafe_loaded()
    _status(home, figures)
    if figures["unsafe"]:
        sminos.daemon_log("executor: %s loaded before any fork: serving none (every CLI takes today's path)"
                          % ", ".join(figures["unsafe"]))
        os.read(pipe_fd, 1)   # until daemon run goes: its keeper would only start another
        return
    listener = bind(sock_path(home, thin.SOCKET))
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)   # children reaped by the kernel; a child sets it back first
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
    served_since, served_at = 0, 0.0
    try:
        while True:
            quiet = served_at + REWARM_IDLE - time.monotonic() if served_since else None
            waits = [max(0.0, x) for x in (quiet, layer.wait()) if x is not None]
            try:
                ready, _, _ = select.select([listener, pipe_fd, layer.told], [], [], min(waits) if waits else None)
            except InterruptedError:
                continue
            if pipe_fd in ready:
                return   # daemon run is gone
            if layer.told in ready:
                layer.hear()
            if listener not in ready:
                if served_since and time.monotonic() - served_at >= REWARM_IDLE:
                    figures["warmMs"] = _warm(sminos)
                    figures["warmups"] += 1
                    served_since = 0
                elif layer.wait() != 0.0 or not layer.step():
                    continue
                figures["unsafe"] = unsafe_loaded()
                _status(home, figures)
                if figures["unsafe"]:
                    return
                continue
            try:
                conn, _ = listener.accept()
            except OSError:
                continue
            try:
                pid = os.fork()
            except OSError:
                conn.close()
                continue
            if pid == 0:
                try:
                    listener.close()
                    os.close(pipe_fd)
                    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
                    signal.signal(signal.SIGTERM, signal.SIG_DFL)
                    signal.signal(signal.SIGINT, signal.default_int_handler)
                    code = _child(sminos, conn, home, own, layer)
                except BaseException:  # noqa: BLE001
                    code = 70
                os._exit(code)
            conn.close()
            served_since, served_at = served_since + 1, time.monotonic()
            figures["accepted"] += 1
    finally:
        try:
            if os.path.exists(sock_path(home, thin.SOCKET)) and os.stat(sock_path(home, thin.SOCKET)).st_ino == \
                    os.fstat(listener.fileno()).st_ino:
                os.unlink(sock_path(home, thin.SOCKET))
        except OSError:
            pass


def _digest(scripts):
    """The scripts' code: their `*.py`, by name and content."""
    h = hashlib.sha256()
    for name in sorted(n for n in os.listdir(scripts) if n.endswith(".py")):
        with open(os.path.join(scripts, name), "rb") as f:
            h.update(os.fsencode(name) + b"\0" + f.read() + b"\0")
    return h.hexdigest()


def _same_code(home, scripts, own):
    """Whether the caller's scripts are these: their digest, kept in
    daemon/executor-digests.json under the files' stat keys and computed
    again when any moved."""
    try:
        names = sorted(n for n in os.listdir(scripts) if n.endswith(".py"))
        sig = []
        for n in names:
            st = os.stat(os.path.join(scripts, n))
            sig.append([n, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns])
    except OSError:
        return False
    path = sock_path(home, DIGESTS)
    try:
        with open(path) as f:
            held = json.load(f)
    except (OSError, ValueError):
        held = {}
    held = held if isinstance(held, dict) else {}
    kept = held.get(scripts)
    if isinstance(kept, dict) and kept.get("sig") == sig:
        return kept.get("digest") == own
    try:
        digest = _digest(scripts)
    except OSError:
        return False
    held[scripts] = {"sig": sig, "digest": digest}
    tmp = "%s.%d.tmp" % (path, os.getpid())
    try:
        with open(tmp, "w") as f:
            json.dump(held, f)
        os.rename(tmp, path)
    except OSError:
        pass
    return digest == own


def _recv_call(conn):
    """(the call, its descriptors) as the client sent them, or (None, [])."""
    conn.settimeout(REQUEST_WAIT)
    buf, fds = b"", []
    maxfds = 8
    while b"\n" not in buf and len(buf) < LINE_MAX:
        data, anc, _flags, _addr = conn.recvmsg(65536, socket.CMSG_SPACE(maxfds * 4))
        for level, typ, cdata in anc:
            if level == socket.SOL_SOCKET and typ == socket.SCM_RIGHTS:
                n = len(cdata) - len(cdata) % 4
                fds += list(struct.unpack("%di" % (n // 4), cdata[:n]))
        if not data:
            break
        buf += data
    line = buf.partition(b"\n")[0]
    try:
        req = json.loads(line.decode("utf-8", "surrogateescape"))
    except ValueError:
        return None, fds
    return (req if isinstance(req, dict) else None), fds


def refusal(req, home, peer_uid, peer_pid, scripts_ok):
    """Why this child cannot run the call as today's process would, or ""."""
    if req.get("t") != "call" or req.get("v") != PROTOCOL:
        return "protocol %d only" % PROTOCOL
    if peer_uid != os.getuid():
        return "not this machine's user"   # or not known: the socket's mode is the first check, this the second
    if not isinstance(peer_pid, int) or peer_pid <= 0:
        return "the caller's pid cannot be read"
    env, argv = req.get("env"), req.get("argv")
    if not (isinstance(env, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())):
        return "no environment"
    if not (isinstance(argv, list) and argv and all(isinstance(a, str) for a in argv)) \
            or argv[0] not in thin.VERBS + (thin.WORK,):
        return "not a served verb"
    root = thin.home(env)
    if root is None or os.path.abspath(root) != home:
        return "another state root"
    if os.path.expanduser("~") != (env.get("HOME") or os.path.expanduser("~")):
        return "another HOME"
    for key, value in IMPORT_ENV.items():
        if env.get(key) != value:
            return "%s differs from the executor's" % key
    for key in SAME_PYTHON:
        if env.get(key) != os.environ.get(key):
            return "%s differs from the executor's" % key
    if not scripts_ok and req.get("form", 1) != thin.any_version(argv):
        return "the caller's scripts are not the executor's code"
    return ""


def _child(sminos, conn, home, own, layer):
    """One call (the module docstring); the process's exit status."""
    try:
        uid, ppid_ = peer(conn)
        req, fds = _recv_call(conn)
        if req is None:
            return 0
        scripts = req.get("scripts") if isinstance(req.get("scripts"), str) else ""
        why = refusal(req, home, uid, ppid_, bool(scripts) and _same_code(home, os.path.realpath(scripts), own))
        cwd = req.get("cwd") if isinstance(req.get("cwd"), str) else ""
        if not why:
            try:
                os.chdir(cwd)
            except OSError as e:
                why = "the caller's directory cannot be entered here (%s)" % e.strerror
        if why:
            _send(conn, {"t": "refuse", "v": PROTOCOL, "why": why})
            return 0
        _send(conn, {"t": "ready", "v": PROTOCOL, "pid": os.getpid()})
        conn.settimeout(GO_WAIT)
        got = b""
        while b"\n" not in got:
            chunk = conn.recv(64)
            if not chunk:
                return 0   # no `go`: nothing was done
            got += chunk
        if json.loads(got.partition(b"\n")[0]).get("t") != "go":
            return 0
    except (OSError, ValueError, AttributeError):
        return 0
    conn.settimeout(None)
    threading.Thread(target=_watch, args=(conn, os.getpid()), name="caller", daemon=True).start()
    _context(sminos, req, fds, ppid_)
    layer.enter()
    answering = threading.Lock()

    def leave(code):
        """The call's exit code answered once, by whichever thread ends it: `_run`'s, or a say's whose time is up."""
        answering.acquire()   # never released: the process ends with it
        try:
            _send(conn, {"t": "exit", "code": code})
        except OSError:
            pass
        os._exit(0)
    sminos.LEAVE[:] = [leave]
    code = _run(sminos, req["argv"])
    answering.acquire()
    try:
        _send(conn, {"t": "exit", "code": code})
    except OSError:
        pass
    return 0


def _watch(conn, me):
    """The caller gone (its connection ended before the answer): this process
    (`me`, its own pid: os.getpid names the caller's once _context ran)
    ends as today's would have with it."""
    try:
        while conn.recv(4096):
            pass
    except OSError:
        pass
    if not _ANSWERED:
        os.kill(me, signal.SIGKILL)


_ANSWERED = []
_SCRIPTS = []            # the caller's scripts directory (a child's): what its delivery's frames name as the CLI


def _stream(fd, mode, spec, tty):
    if fd is None:
        return None
    raw = io.FileIO(fd, mode, closefd=False)
    buffered = io.BufferedReader(raw) if mode == "r" else io.BufferedWriter(raw)
    spec = spec if isinstance(spec, dict) else {}
    return io.TextIOWrapper(buffered, encoding=spec.get("encoding") or "utf-8", errors=spec.get("errors") or "strict",
                            line_buffering=tty, write_through=False)


def _context(sminos, req, fds, peer_pid):
    """The caller's context made this process's (the module docstring).

    `os.getpid` answers the caller's pid from here on: right wherever the
    pid names "the CLI's process" (a lock's holder, a temporary name, a
    poke's sender), as today's process is the caller. Wrong wherever code
    needs the process actually running: a signal to itself, a wait on
    itself, a read of its own state by pid (`ps -p`, its start time,
    /proc/<pid>). Such code in a served path takes this process's real pid
    from before this call, as `_watch` does; test_thin's static guard
    lists the places that do either."""
    named = req.get("fds") if isinstance(req.get("fds"), list) else []
    passed = dict(zip(named, fds)) if len(named) == len(fds) and all(x in (0, 1, 2) for x in named) else {}
    for target in (0, 1, 2):
        src = passed.get(target)
        if src is not None:
            os.dup2(src, target)
        else:
            try:
                os.close(target)
            except OSError:
                pass
    for src in fds:
        if src not in (0, 1, 2):
            try:
                os.close(src)
            except OSError:
                pass
    stdio = req.get("stdio") if isinstance(req.get("stdio"), dict) else {}

    def tty(fd):
        try:
            return os.isatty(fd)
        except OSError:
            return False
    sys.stdin = sys.__stdin__ = _stream(0 if 0 in passed else None, "r", stdio.get("stdin"), False)
    sys.stdout = sys.__stdout__ = _stream(1 if 1 in passed else None, "w", stdio.get("stdout"), tty(1))
    sys.stderr = sys.__stderr__ = _stream(2 if 2 in passed else None, "w", stdio.get("stderr"), True)
    os.environ.clear()
    os.environ.update(req["env"])
    sys.argv = [req.get("argv0") or "sminos"] + list(req["argv"])
    if isinstance(req.get("executable"), str) and req["executable"]:
        sys.executable = req["executable"]
    os.getpid = lambda: peer_pid
    ppid = req.get("ppid")
    if isinstance(ppid, int) and ppid > 0:
        os.getppid = lambda: ppid   # the client's own word, of its own parent: nothing served reads it today
    here = os.path.dirname(os.path.realpath(sminos.__file__))
    # What is served whatever version asks is this copy's work, so its paths stay this copy's.
    _SCRIPTS[:] = [here if thin.any_version(req["argv"]) is not None else os.path.realpath(req["scripts"])]
    _reroot(here, _SCRIPTS[0])
    sminos.forget_caches()
    sminos.SERVED[:] = [Served(os.path.abspath(sminos.root()))]


def _reroot(here, there):
    """Every path a loaded module took from this copy's location named at
    the caller's copy instead (SCRIPT_DIR, a template, a CLI's argv)."""
    if here == there:
        return

    def moved(v):
        if isinstance(v, str) and (v == here or v.startswith(here + os.sep)):
            return there + v[len(here):]
        if isinstance(v, list) and v and all(isinstance(x, str) for x in v):
            return [moved(x) for x in v]
        return v
    for name, mod in list(sys.modules.items()):
        if not (name == "sminos" or name.startswith("sminos_")) or mod is None:
            continue
        for k, v in list(vars(mod).items()):
            if k.isupper() or k == "SCRIPT_DIR":
                nv = moved(v)
                if nv is not v and nv != v:
                    setattr(mod, k, nv)


def _run(sminos, argv):
    code = 0
    try:
        sminos.main(list(argv))
    except SystemExit as e:
        c = e.code
        if c is None:
            code = 0
        elif isinstance(c, int):
            code = c
        else:
            try:
                sys.stderr.write("%s\n" % c)
            except (OSError, ValueError, AttributeError):
                pass
            code = 1
    except KeyboardInterrupt:
        traceback.print_exc()
        code = 130
    except BaseException:  # noqa: BLE001 — as the interpreter says an uncaught one
        try:
            traceback.print_exc()
        except (OSError, ValueError, AttributeError):
            pass
        code = 1
    for f in (sys.stdout, sys.stderr):
        try:
            if f is not None:
                f.flush()
        except (OSError, ValueError):
            pass
    _ANSWERED.append(True)
    return code


# ------------------------------------------------------------ the child's asks of daemon run


class Served:
    """sminos.SERVED in a child: the daemon's answers for what today's say
    reads from the whole fleet or log (the module docstring). Each method
    answers None for "today's code here": no daemon, a refusal, or no
    answer in time."""

    def __init__(self, home):
        self.home = home
        self.sock = None
        self.buf = b""
        self.dead = False
        self.rows = {}           # (project id, session) → the Member the daemon resolved
        self.n = 0
        self.late = False        # an ask went unanswered past its wait
        self.look = {}           # what this call's own resolutions read, kept across its tags (here, resolve)
        self.stats = collections.Counter()

    def _ask(self, msg, wait):
        if self.dead:
            return None
        try:
            if self.sock is None:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.settimeout(wait)
                s.connect(sock_path(self.home, QUERY_SOCKET))
                self.sock = s
            self.n += 1
            msg = dict(msg, v=PROTOCOL, id=self.n)
            self.sock.settimeout(wait)
            _send(self.sock, msg)
            deadline = time.monotonic() + wait
            while True:
                while b"\n" not in self.buf:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise TimeoutError
                    self.sock.settimeout(left)
                    chunk = self.sock.recv(65536)
                    if not chunk:
                        raise OSError(errno.ECONNRESET, "closed")
                    self.buf += chunk
                line, _, self.buf = self.buf.partition(b"\n")
                got = json.loads(line)
                if isinstance(got, dict) and got.get("id") == self.n:
                    return got
        except (TimeoutError, socket.timeout):
            self.late = True
            self._drop()
            return None
        except (OSError, ValueError):
            self._drop()
            return None

    def _drop(self):
        """Answered late or not at all: no later ask on this connection could tell its answer from this one's."""
        self.dead = True
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass

    def names_channel(self, q):
        """False when `q` names no channel and no clash a channel is in
        (names_channel's None); None for today's code."""
        got = self._ask({"t": "channel", "q": q}, RESOLVE_WAIT)
        self.stats["channel"] += 1
        if got is None or got.get("t") != "none":
            return None
        return False

    def resolve(self, sminos, project, t, sid):
        """(Project, Member) one tag reaches, or None for today's code,
        which reconciles: what it appends moves what this call's look read,
        so a later tag looks again."""
        found = self._resolve(sminos, project, t, sid)
        if found is None:
            self.look.clear()
        return found

    def _resolve(self, sminos, project, t, sid):
        if not t.get("name"):
            return None
        if not t.get("project") and project is None and not t.get("short"):
            return None   # a bare name from no project: every project's aliases (today's code)
        msg = {"t": "resolve", "sid": sid, "name": t["name"], "q": t.get("project") or "",
               "short": t.get("short") or "", "home": pack(project) if project is not None else None}
        got = self._ask(msg, RESOLVE_WAIT)
        if got is not None and got.get("t") == "today" and got.get("why") == IN_CHANNELS:
            found = self.here(sminos, project, t)
            if found is not None:
                return found
        if got is None or got.get("t") != "one":
            self.stats["today"] += 1
            return None
        try:
            p = unpack(sminos.Project, got["project"])
            m = unpack(sminos.Member, got["member"])
        except (KeyError, TypeError, ValueError, EOFError):
            return None
        if self.by_former(sminos, m, t):
            self.stats["today"] += 1
            return None
        self.rows[(p.id, m.session)] = m
        self.stats["one"] += 1
        return p, m

    @staticmethod
    def by_former(sminos, m, t):
        """Whether the tag reaches `m` by a name it held before or an id it
        continues, not by its alias now or its own session's id: right only
        when nothing holds the name now, and a session that has not joined
        yet, which may, is in no log. Today's code reconciles first."""
        name, short = t["name"], t.get("short") or ""
        return sminos.alias_reach(m, name, short) != "alias" and (bool(short) or sminos.id_reach(m, name) != "id")

    def here(self, sminos, project, t):
        """A bare alias of a sender in channels, whose rosters are looked up
        too (every project's rows: too much for the daemon's loop), by
        today's tiers over the views this child draws from the executor's
        layer (Layer.served: fresh, the log as it stands). Only on the
        daemon's own word that this is why it does not answer: that word
        comes behind its barrier, under full coverage, so its
        reconciliation is at work, which is what a resolution with none of
        its own rests on (E7). None, today's code: any refusal, and a member
        by_former reaches. One look for the call's tags, until one of them
        is today's code (resolve)."""
        if not sminos.VIEW_SERVED:
            return None
        with sminos.no_reconcile(self.look), sminos.unworded():
            try:
                p, m = sminos._resolve_tag(project, t)
            except SystemExit:
                return None
        if self.by_former(sminos, m, t):
            return None
        self.rows[(p.id, m.session)] = m
        self.stats["here"] += 1
        return p, m

    def row(self, project, session):
        return self.rows.get((project.id, session))

    def deliver(self, project, member, writer, seq):
        """deliver_next's result for the sender's own call, or None."""
        self.late = False
        got = self._ask({"t": "deliver", "project": pack(project), "session": member.session, "writer": writer,
                         "seq": seq, "scripts": _SCRIPTS[0] if _SCRIPTS else ""}, DELIVER_WAIT)
        if got is None and self.late:
            # Past today's bound for a push (a blocked recipient): what is said of a pass not done, never a wait
            # longer than today's, nor a pass of its own that would queue behind the daemon's on the lock.
            return {"delivered": 0, "pending": 1, "outcomes": []}
        if got is None or got.get("t") != "result" or not isinstance(got.get("result"), dict):
            return None
        return got["result"]


# ------------------------------------------------------------ daemon run's side: the children's asks


class Link:
    """One child's connection on daemon run's side: answers queued by any
    thread (the loop's, never blocked by a child that does not read) and
    written by its own writer thread; reads stay the reader's alone."""

    def __init__(self, conn):
        self.conn = conn
        self.out = collections.deque()
        self.cv = threading.Condition()
        self.closed = False
        threading.Thread(target=self._write, name="query-write", daemon=True).start()

    def put(self, msg):
        with self.cv:
            if not self.closed:
                self.out.append(msg)
                self.cv.notify()

    def close(self):
        with self.cv:
            self.closed = True
            self.cv.notify()

    def _write(self):
        try:
            while True:
                with self.cv:
                    while not self.out and not self.closed:
                        self.cv.wait()
                    if not self.out:
                        return
                    msg = self.out.popleft()
                _send(self.conn, msg)
        except (OSError, ValueError):
            pass
        finally:
            with self.cv:
                self.closed = True
                self.out.clear()
            try:
                self.conn.close()
            except OSError:
                pass


class QueryServer:
    """`daemon/query.sock` in `daemon run`: one thread accepts, one reads
    each child's asks and posts each to the loop (`post(("query", link,
    ask))`), which answers through `answer` (a Link's queue) from its own
    thread or a delivery's done. Owner-only; another uid, or one not
    known, is refused."""

    def __init__(self, home, post):
        self.path = sock_path(home, QUERY_SOCKET)
        self.post = post
        self.sock = None
        self.closing = False

    def start(self):
        self.sock = bind(self.path)
        threading.Thread(target=self._accept, name="query-accept", daemon=True).start()
        return self

    def close(self):
        self.closing = True
        try:
            if self.sock is not None:
                self.sock.close()
            os.unlink(self.path)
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
            threading.Thread(target=self._serve, args=(conn,), name="query-serve", daemon=True).start()

    def _serve(self, conn):
        link = None
        try:
            uid, _pid = peer(conn)
            if uid != os.getuid():
                conn.close()
                return
            link = Link(conn)
            f = conn.makefile("rb")
            while True:
                line = f.readline(LINE_MAX)
                if not line:
                    return
                try:
                    ask = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ask, dict):
                    if ask.get("v") != PROTOCOL:
                        answer(link, ask, {"t": "today", "why": "protocol %d only" % PROTOCOL})
                        continue
                    self.post(("query", link, ask))
        except OSError:
            pass
        finally:
            if link is not None:
                link.close()   # its writer closes the socket once what is queued is written


def answer(link, ask, msg):
    """Any thread: an answer to one ask, queued on its child's Link."""
    link.put(dict(msg, id=ask.get("id")))


IN_CHANNELS = "in channels"   # why a bare alias's resolution is its child's (Served.here)
CALL_KEEP = 10.0     # seconds a call's seat check serves its later asks (Queries.checked): past RESOLVE_WAIT's reach


class Queries:
    """The loop's side (sminos_loop.Loop.query, on its thread): each
    resolution after a barrier on the waiter, each delivery as its
    recipient's pass. Figures in `stats` (daemon/waiter.json's loop)."""

    def __init__(self, loop):
        self.loop = loop
        self.waiting = {}        # barrier token → [(link, ask)]
        self.names = None        # the registrations, indexed by id and name (_names), until one moves
        self.seat_names = {}     # (session, cwd) → the seat's launch directory at the last ask
        self.delivering = collections.defaultdict(list)   # (project id, session) → [(link, ask, after, writer, seq)]
        self.recent = {}         # (project id, session) → [(monotonic, a pass's result that decided anything)]
        self.stats = collections.Counter()
        self.n = 0
        self.seats_seen = None   # the loop's seat list the checks on the links were made over (checked)
        self.seats_gen = 0       # moves each time the loop reads its seats again

    def ask(self, link, ask):
        t = ask.get("t")
        if t in ("resolve", "channel"):
            self.n += 1
            token = ("query", self.n)
            self.waiting[token] = (link, ask)
            self.loop.p.barrier(token)
        elif t == "deliver":
            self.deliver(link, ask)
        else:
            answer(link, ask, {"t": "today", "why": "unknown ask"})

    def barrier(self, token, coverage):
        """On the loop's thread, every fact before the ask taken (the batch
        drained them first)."""
        held = self.waiting.pop(token, None)
        if held is None:
            return
        link, ask = held
        if coverage != "full":
            self.stats["today: coverage"] += 1
            answer(link, ask, {"t": "today", "why": "coverage %s" % coverage})
            return
        try:
            got = self.channel(ask, link) if ask.get("t") == "channel" else self.resolve(ask, link)
        except SystemExit:
            got = {"t": "today", "why": "refused"}
        except Exception as e:  # noqa: BLE001 — the child resolves today's way
            import sminos
            sminos.daemon_log("query: %s failed: %r" % (ask.get("t"), e))
            got = {"t": "today", "why": "failed"}
        self.stats[got["t"] if got["t"] != "today" else "today: " + got.get("why", "")] += 1
        answer(link, ask, got)

    def moved(self):
        """A registration moved, or a pass looked: the registrations' half of the name index drawn again."""
        self.names = None

    def generation(self):
        """The seats' generation: moves when the loop reads its seats again
        (a new list), so no check made over the old list stands."""
        if self.loop.inputs.seats is not self.seats_seen:
            self.seats_seen = self.loop.inputs.seats
            self.seats_gen += 1
        return self.seats_gen

    def checked(self, link):
        """Whether the call on `link` (one child's connection: one call,
        Served) had the seats' directories checked whole at an earlier ask,
        over the seats the loop holds now and within CALL_KEEP: E7's
        freshness is against every write completed before the call, and
        that check, made after the call began, saw them; a write after it
        is the call's own race, as it is for today's CLI. Kept on the link
        alone, so it is never another call's and goes with the
        connection."""
        held = getattr(link, "seats_checked", None) if link is not None else None
        return held is not None and held[0] == self.generation() and time.monotonic() - held[1] < CALL_KEEP

    def _names(self, q=None, link=None):
        """known_logs' answer as a fresh process would give it now: the
        registrations (watched: a registration's fact calls moved) as the
        loop holds them, and each seat's project as the loop resolves it,
        after the loop's own check of what that rests on (its launch
        directory as the transcript has it now, and resolution_sig there:
        the .smns and git a T1 change moves with no hint). A move found is
        the loop's (drop_resolutions: its seats' and sessions' evidence
        owed again at its next batch), never a resolution of this side's
        that the loop would not know of. `q`: only the logs whose id or name
        is `q` in any letter case, or the name of a `<name>#<short>` it spells, in the same
        order — all sminos._name_tiers reads of them for `q` — taken from
        an index of the registrations, so an ask costs the seats' check and
        nothing a project (M7 of the events spec). `link`: the asking call's
        connection; its seats are checked once a call (checked), the check
        kept only once it finished whole."""
        import sminos
        loop_mod = sys.modules.get("sminos_loop") or sminos.sibling_module("sminos_loop")
        if self.names is None:
            projects, channels = sminos._known([])
            index = ({}, {})
            for half, logs in zip(index, (projects.values(), channels.values())):
                for i, p in enumerate(logs):
                    for k in {p.id.casefold(), p.name.casefold()}:
                        half.setdefault(k, []).append(i)
            self.names = (projects, list(projects.values()), list(channels.values()), index)
        projects, plist, clist, index = self.names
        seats = [s for s in self.loop.inputs.seats or () if isinstance(s, dict)]
        memo, stale, wheres, unseen, signed = {}, set(), {}, [], set()
        again = self.checked(link)
        gen = self.generation()
        self.stats["names: checked by the call"] += again
        for s in seats if not again else ():
            cwd = str(s.get("cwd") or "")
            if not cwd:
                continue   # a seat with no cwd is its group's local project: nothing on disk to look at
            key = (str(s.get("current") or ""), cwd)
            where = wheres[key] = sminos.seat_cwd(s, fresh=True)
            if key not in self.seat_names:
                unseen.append((s, key))   # which directory its kept project came from is not known here
            elif self.seat_names[key] != where:
                stale.add(where)   # its launch directory moved: what the seat resolved to was another's
            for d in (where, cwd):
                if d in signed or d not in sminos._PROJECTS:
                    continue   # signed once an ask: most seats were launched where they are, many in one checkout
                signed.add(d)
                if sminos._PROJECT_SIGS.get(d) != loop_mod.resolution_sig(d, memo):
                    stale.add(d)
        if stale:
            self.loop.drop_resolutions(sorted(stale))
        for s, key in unseen:
            # Resolved again from its launch directory as it is now; one that differs from the loop's kept one
            # is a move the loop takes again too.
            kept = sminos._SEAT_PROJECTS.pop(key, None)
            try:
                moved = kept is not None and sminos.seat_project(s) != kept
            except BaseException:
                # Its kept project is gone and nothing took its place: the loop takes the seat again, whatever it
                # resolves to (a later ask finds no kept project to compare with).
                self.loop.drop_resolutions([wheres[key]])
                raise
            if moved:
                self.loop.drop_resolutions([wheres[key]])
        if not again:
            self.seat_names = wheres
        extra = {}   # the seats' projects no registration is, after the registrations' (known_logs' order)
        for s in seats:
            p = sminos.seat_project(s)
            if p and p.id not in projects:
                extra.setdefault(p.id, p)
        if not again and link is not None:
            link.seats_checked = (gen, time.monotonic())   # whole: every seat checked and its project drawn
        if q is None:
            return plist + list(extra.values()) + clist
        keys = {k.casefold() for k in ((q, q.rpartition("#")[0]) if "#" in q else (q,))}

        def named(half, logs):
            return [logs[i] for i in sorted({i for k in keys for i in index[half].get(k, ())})]
        return named(0, plist) + [p for p in extra.values() if p.id.casefold() in keys or p.name.casefold() in keys] + named(1, clist)

    def channel(self, ask, link=None):
        import sminos
        q = ask.get("q")
        if not isinstance(q, str) or not q or sminos.is_channel_id(q):
            return {"t": "today", "why": "channel id"}
        out, clash = sminos._name_tiers(q, self._names(q, link))
        if clash or (out and sminos.is_channel_id(out[0].id)):
            return {"t": "today", "why": "channel or clash"}
        return {"t": "none"}

    def _view(self, p):
        v = self.loop.members.view(p, self.loop.inputs.seats, fresh=True)
        return None if v.unread else v

    def resolve(self, ask, link=None):
        """_resolve_tag's tiers over fresh rows: `@project/alias` (and
        `#short` behind it), `@alias` in the sender's project, and the
        org-wide forms, `@alias#short` and a bare `@short` (or session id)
        no alias of the sender's project answers to (org_ids)."""
        import sminos
        name, q, sid = ask.get("name"), ask.get("q"), ask.get("sid") or ""
        short = ask.get("short") or ""
        if not (isinstance(name, str) and name and isinstance(q, str) and isinstance(sid, str)
                and isinstance(short, str)):
            return {"t": "today", "why": "form"}
        if q:
            if sminos.is_channel_id(q):
                return {"t": "today", "why": "channel id"}
            tiers, clash = sminos._name_tiers(q, self._names(q, link))
            if clash or not tiers or sminos.is_channel_id(tiers[0].id):
                return {"t": "today", "why": "name"}
            tiers = [p for p in tiers if not sminos.org_retired(p.id)]
            for p in tiers:
                v = self._view(p)
                if v is None:
                    return {"t": "today", "why": "unread"}
                found = sminos.match_members(name, short, [p], members_of=lambda _p, v=v: v.members)
                if found:
                    return self._one(found)
            return {"t": "today", "why": "none"}
        if short:
            return self.org_ids(name, short, link)
        if not ask.get("home"):
            return {"t": "today", "why": "no project"}
        home = unpack(sminos.Project, ask["home"])
        if sminos.is_channel_id(home.id):
            return {"t": "today", "why": "channel"}
        if sid and any(sminos.is_channel_id(c) for c in sminos.channels_module().channels_of(sid)):
            # Its channels' rosters are looked up too (shared_rows): today's code in the child, never a sweep of
            # every roster on this thread.
            return {"t": "today", "why": IN_CHANNELS}
        v = self._view(home)
        if v is None:
            return {"t": "today", "why": "unread"}
        found = sminos.match_members(name, "", [home], ids=False, members_of=lambda _p: v.members)
        if found:
            return self._one(found)
        # No alias of the sender's project: today's code reads the name as a short or a session id across every
        # project known here next (alias=False).
        return self.org_ids(name, "", link)

    def org_ids(self, name, short, link=None):
        """`@alias#short` (`short`), or a bare `@short` or session id
        (`name`, no `short`) that no alias of the sender's project answers
        to: _resolve_tag's org-wide lookup (one_per_session of match_members
        over org_scope), served from the projects that may hold such a
        member alone (the events spec's M8; today's read of every project
        cost seconds at a thousand).

        Why the answer is today's, fresh against every write completed
        before the call (E7). A member answers here only by its own
        session's id ("alias" with `#short`, "id" for a bare one); one
        reached through another id (a session it continues, its thread's:
        "former-id") or an alias it held before ("former") answers only when
        no member answers by its own, so only answers by a session's own id
        are served, and any other outcome is today's code. A session's row
        is folded from its own events, and its `joined`, `renamed`,
        `retired` and continuations are written under its own writer (by
        this machine or another, which the hub's files keep by name), so
        the members that can answer by their own id are in the projects
        that hold a row of a session whose id starts so, or a writer file
        of its own (Logs.short_homes). The waiter barrier before this ask
        took every fact before it: a new file is a directory fact on both
        platforms; each of those projects is read afresh by stat key here,
        so an append to one of their files that no fact announced (an
        older copy's on macOS) is read too. A project that cannot be read,
        or a member layer that has not read every project, is today's code.
        One answer, or today's code."""
        import sminos
        want = short or name
        ids = name if not short else ""
        if len(short) > 8 or not short and not (8 <= len(name) and all(c in "0123456789abcdef-" for c in name)):
            return {"t": "today", "why": "none"}   # neither a short nor a session id: no member answers by id
        logs = self.loop.logs
        if logs.synced:
            logs.drain()   # what the barrier's facts noted, folded before the candidates are drawn
        got = logs.short_homes(want[:8] if not short else want)
        if got is None:
            return {"t": "today", "why": "unread"}
        homes, _sessions = got
        self.stats["org ids"] += 1
        # The seats' launch directories and their .smns checked as every ask's are (_names): a seat whose
        # project moved is resolved again before the views say whom its members shadow.
        self._names(None, link)
        pids = {os.path.basename(home) for home in homes}
        views = {}
        for p in sminos.org_scope():   # in its own order: one_per_session keeps the first of a tie, as today's
            if p.id not in pids or p.id in views:
                continue   # no member there answers by its id; or retired by the org, left this machine
            v = self._view(p)
            if v is None:
                return {"t": "today", "why": "unread"}
            views[p.id] = (p, v)
        hits = []
        for p, v in views.values():
            for m in v.members:
                if m.state == "retired" or sminos.has_ended(m):
                    continue
                how = sminos.alias_reach(m, name, short) if short else sminos.id_reach(m, ids)
                if how in ("alias", "id"):
                    hits.append((p, m))
        if not hits:
            return {"t": "today", "why": "none"}
        best = {}
        for p, m in hits:   # one_per_session: a dual membership answers in the project it joined last
            ts = str(((views[p.id][1].info.get(m.session) or {}).get("joined") or {}).get("ts") or "")
            if m.session not in best or ts > best[m.session][0]:
                best[m.session] = (ts, p, m)
        return self._one([(p, m) for _, p, m in best.values()])

    def _one(self, found):
        if len(found) != 1:
            return {"t": "today", "why": "several"}
        p, m = found[0]
        return {"t": "one", "project": pack(p), "member": pack(m)}

    # --------------------------------------------------- delivery

    def deliver(self, link, ask):
        """The recipient's pass for the sender's own call. The pass that
        settles the call's event answers it, whoever asked for that pass:
        the append's own poke has most often started one before the ask
        comes, which is that event's delivery as today's inline call would
        have made it. So: a pass done in the last RECENT seconds that
        decided the event answers at once; else the files are read (the
        append's poke may not have been told yet), the recipient's next pass
        runs `due`, and the first pass done that decided the event, or that
        was made after the ask, answers; "today" when no pass is to run
        (nothing of it owed here: turned)."""
        import sminos
        try:
            p = unpack(sminos.Project, ask["project"])
            sid, writer, seq = ask["session"], ask["writer"], ask["seq"]
        except (KeyError, TypeError, ValueError, EOFError):
            answer(link, ask, {"t": "today"})
            return
        key = (p.id, sid)
        self.stats["deliver"] += 1
        for at, result, due in reversed(self.recent.get(key, ())):
            if time.monotonic() - at < RECENT and _mentions(result, writer, seq):
                if _decides(result, writer, seq, due):   # the newest pass that met the event, and settled it
                    answer(link, ask, {"t": "result", "result": result})
                    return
                break
        d = self.loop.deliveries
        self.delivering[key].append((link, ask, d.made, writer, seq))
        d.due_keys.add(key)
        if isinstance(ask.get("scripts"), str) and ask["scripts"]:
            d.scripts[key] = ask["scripts"]
        self.loop.logs.sync(p)
        self.loop.dirty(p.id, "log")   # sminos_loop.LOG

    def turned(self, pid):
        """After a project's log turn on the loop's thread: an asked
        recipient whose pass neither runs nor waits to run was given none
        (nothing of it owed here: settled meanwhile, or words the endpoint
        decides), answered "today": the child's own pass says what today's
        says of it (sent elsewhere, or recorded for the endpoint's verdict),
        at the cost of a pass that finds nothing to push."""
        d = self.loop.deliveries
        for key in [k for k in self.delivering if k[0] == pid]:
            if not d.busy(key) and key not in d.again:
                d.due_keys.discard(key)
                d.scripts.pop(key, None)
                for link, ask, _after, _w, _s in self.delivering.pop(key):
                    answer(link, ask, {"t": "today", "why": "no pass owed"})

    def done(self, job, result, error, number, due):
        """A pass's done, on the loop's thread: kept a while (RECENT) when it
        decided anything, and the answer of each ask it decided (a hold
        only from a sender's own pass, `due`: today's call is not held by a
        failed wake's schedule) or that was made before its snapshot."""
        ok = error is None and isinstance(result, dict)
        if ok:
            result = _slim(result)
        if ok and (result.get("outcomes") or result.get("gated")):
            now = time.monotonic()
            kept = [x for x in self.recent.get(job.key, ()) if now - x[0] < RECENT][-7:]
            self.recent[job.key] = kept + [(now, result, due)]
            for k in [k for k, v in self.recent.items() if not v or now - v[-1][0] >= RECENT]:
                del self.recent[k]
        held = self.delivering.get(job.key)
        if not held:
            return
        keep = []
        for item in held:
            link, ask, after, writer, seq = item
            if ok and (_decides(result, writer, seq, due) or number > after):
                answer(link, ask, {"t": "result", "result": result})
            elif not ok and number > after:
                answer(link, ask, {"t": "today"})
            else:
                keep.append(item)
        if keep:
            self.delivering[job.key] = keep
            self.loop.deliveries.due_keys.add(job.key)
        else:
            # Every ask answered (an earlier pass may have settled it): no later pass of this recipient is a
            # sender's, nor names a sender's CLI.
            del self.delivering[job.key]
            self.loop.deliveries.due_keys.discard(job.key)
            self.loop.deliveries.scripts.pop(job.key, None)

    def figures(self):
        return dict(self.stats)


def _mentions(result, writer, seq):
    return any(isinstance(ev, dict) and ev.get("writer") == writer and ev.get("seq") == seq
               for ev, _o in result.get("outcomes") or ()) or _gated(result, writer, seq)


def _gated(result, writer, seq):
    """The event left to the endpoint's verdict by this pass (words or reach gate, whoever's pass it was): what
    the sender's own pass would have found, though the verdict may settle it before the sender looks."""
    return any(isinstance(ev, dict) and ev.get("writer") == writer and ev.get("seq") == seq
               for ev in result.get("gated") or ())


def _decides(result, writer, seq, due):
    """Whether a pass's result says what became of the event (writer, seq)
    as the sender's own pass would: any outcome from a `due` pass; from
    another, only one that settled it — a hold (a failed wake's schedule)
    or a failed push (its paced retry) is what today's inline call would
    have tried again at once."""
    return _gated(result, writer, seq) or any(
        isinstance(ev, dict) and ev.get("writer") == writer and ev.get("seq") == seq
        and (due or not str(o).startswith(("held:", "failed"))) for ev, o in result.get("outcomes") or ())


def _slim(result):
    """What deliver_say reads of a pass's result, and no more (no event's
    body crosses the socket): counts, each outcome's event by writer and
    seq, the gated events likewise."""
    def ref(ev):
        return {"writer": ev.get("writer"), "seq": ev.get("seq")} if isinstance(ev, dict) else {}
    out = {k: result[k] for k in ("delivered", "pending") if isinstance(result.get(k), int)}
    out["outcomes"] = [[ref(ev), str(o)] for ev, o in result.get("outcomes") or ()]
    if result.get("gated"):
        out["gated"] = [ref(ev) for ev in result["gated"]]
    if result.get("agent_paths"):
        out["agent_paths"] = dict(result["agent_paths"])
    return out


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "serve":
        serve(int(sys.argv[2]))
    else:
        sys.stderr.write("usage: sminos_executor.py serve <fd> (daemon run starts it)\n")
        sys.exit(2)
