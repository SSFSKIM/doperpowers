"""sminos_thin — the CLI's own half of the thin path (the events spec's E7, M6:
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md).

`sminos_cli.py` asks `call` first for the common verbs (VERBS). It imports
nothing of sminos.py: Python's startup and these few standard modules are
the whole cost of a call that `daemon run`'s executor serves
(sminos_executor). The executor runs today's verb, today's code, in the
caller's context, and this process waits for it.

The exchange on `$SMINOS_HOME/daemon/cli.sock` (protocol PROTOCOL; one JSON
object a line):

- this side: `call {v, argv, env, cwd, ppid, scripts, executable, argv0,
  stdio, fds}` with those of descriptors 0, 1 and 2 that are open (`fds`) passed
  beside it (SCM_RIGHTS), so the verb reads and writes the caller's own;
- the executor: `refuse {why}`, or `ready {pid}` from the process that will
  run the verb, which acts on nothing yet;
- this side: `go`, **the acceptance boundary**. Before it, anything that
  goes wrong (no socket, no answer in READY_WAIT, a refusal, an unknown
  answer, another protocol) is today's path: `call` returns False and the
  caller imports sminos.py. After it, nothing is ever sent again and today's
  path is never taken: the verb may have acted.
- the executor: `exit {code}`, after the verb's output is written.

After `go` the catchable signals a terminal or the engine sends (INT, TERM,
HUP, QUIT) are passed to the verb's process; this process dying ends that
process too (the executor's child watches the connection). A connection
that ends before `exit` is an outcome nobody knows: said on stderr with exit
EXIT_UNKNOWN, as today's CLI says an unknown outcome, never resubmitted;
`record`, a hook's, stays quiet (a hook prints nothing and never fails a
turn) and says it in daemon.log.

A bridge child's work goes the same way (`work`, the verb WORK): its data on the verb's stdin, its outcome returned
to the child, which decides what an unknown one means (sminos_bridge.work_done).

`SMINOS_THIN_TRACE` names a file this appends one line to for each call: whether the executor
took it, else why not (the tests' and the bench's).
"""

import array
import json
import os
import signal
import socket
import sys
import time

PROTOCOL = 1
SOCKET = "cli.sock"
VERBS = ("say", "who", "list", "record", "registry")
WORK_WAIT = 30.0          # seconds for a taken piece of work to end: past it its outcome is unknown
READY_WAIT = 2.0          # seconds for `ready`: past it the call is today's (the child acts on nothing before `go`)
WORK = "bridge-work"      # a bridge child's (sminos_bridge.work_done): never a typed verb
# Served whatever version asks, by the number of the verb's form: a session keeps its version across the daemon's
# updates, for days, and every other verb of it takes today's path meanwhile. `registry` reads one JSON object and
# prints text for a model, which no mod parses. Raise a verb's number with any change to what it takes (a key or a value
# added, or read otherwise): a caller of another number, either way, takes today's path. One that names none is of 1.
# `say` is served so in one shape alone, MessageAgent's (any_version): `--to` with `--json`, whose arguments and report
# cmd_say_to's docstring states as a contract. Any other say, `who` and `list` stay the caller's own code's.
ANY_VERSION = {WORK: 1, "registry": 1, "say": 1}
EXIT_UNKNOWN = 4          # sminos.EXIT_UNKNOWN
LINE_MAX = 1 << 16       # an answer longer than this is no answer
FORWARDED = ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT")


def any_version(argv):
    """The number of the form in which `argv` is served whatever version asks, or None: only the caller's own code
    runs it."""
    if argv[0] == "say":
        head = argv[:argv.index("--")] if "--" in argv else argv
        if "--json" not in head or "--to" not in head:
            return None
    return ANY_VERSION.get(argv[0])


def home(env):
    """The state root as sminos.root() reads it, or None where today's path
    is the one to say what is wrong (AGORA_HOME set)."""
    if env.get("AGORA_HOME") is not None:
        return None
    return env.get("SMINOS_HOME") or env.get("DAEMON_HOME") or os.path.join(os.path.expanduser("~"), ".claude",
                                                                               "sminos")


def wanted(argv):
    """Whether `argv` goes to the executor first: a served verb, on an
    interpreter sminos runs on."""
    return bool(argv) and argv[0] in VERBS and sys.version_info >= (3, 10)


def _stdio():
    out = {}
    for name in ("stdin", "stdout", "stderr"):
        f = getattr(sys, name, None)
        out[name] = {"encoding": getattr(f, "encoding", None), "errors": getattr(f, "errors", None)} if f else None
    return out


def _fds():
    """The caller's 0, 1 and 2 that are open, to pass."""
    out = []
    for fd in (0, 1, 2):
        try:
            os.fstat(fd)
            out.append(fd)
        except OSError:
            pass
    return out


class _Lines:
    def __init__(self, sock):
        self.sock, self.buf = sock, b""

    def next(self, timeout=None):
        """The next message, None at the end of the connection (or past `timeout`: TimeoutError)."""
        deadline = None if timeout is None else time.monotonic() + timeout
        while b"\n" not in self.buf:
            if deadline is not None:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                self.sock.settimeout(left)
            else:
                self.sock.settimeout(None)
            try:
                chunk = self.sock.recv(65536)
            except InterruptedError:
                continue
            except socket.timeout:
                raise TimeoutError
            if not chunk:
                return None
            self.buf += chunk
            if len(self.buf) > LINE_MAX:
                return None
        line, _, self.buf = self.buf.partition(b"\n")
        try:
            msg = json.loads(line)
        except ValueError:
            return {}
        return msg if isinstance(msg, dict) else {}


def _say(text):
    try:
        sys.stderr.write("sminos: %s\n" % text)
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


def _log(root, line):
    """A line in daemon.log, as sminos.daemon_log writes one (the hook's quiet failure)."""
    try:
        fd = os.open(os.path.join(root, "daemon.log"), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, ("%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), line)).encode())
        finally:
            os.close(fd)
    except OSError:
        pass


def _accepted(argv, passed):
    """(the connection, its lines, the child's pid) once the executor has a
    process ready to run `argv` with `passed` ({0, 1 or 2: a descriptor
    here}) as its descriptors, which acts on nothing before `go`; None,
    nothing done, when today's path is to run it."""
    root = home(os.environ)
    if root is None:
        return None
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(READY_WAIT)
        s.connect(os.path.join(root, "daemon", SOCKET))
        req = {"t": "call", "v": PROTOCOL, "argv": list(argv), "env": dict(os.environ), "cwd": _cwd(), "ppid": os.getppid(),
               "scripts": os.path.dirname(os.path.realpath(__file__)), "executable": sys.executable,
               "argv0": sys.argv[0] if sys.argv else "", "stdio": _stdio()}
        req["fds"] = list(passed)
        if any_version(argv) is not None:
            req["form"] = any_version(argv)
        data = (json.dumps(req, separators=(",", ":"), ensure_ascii=False, default=str) + "\n").encode(
            "utf-8", "surrogateescape")
        sent = s.sendmsg([data], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", passed.values()))])
        if sent < len(data):
            s.sendall(data[sent:])
        lines = _Lines(s)
        got = lines.next(READY_WAIT)
    except (OSError, TimeoutError, ValueError, UnicodeError) as e:
        s.close()
        _trace(argv, False, "no executor (%s)" % type(e).__name__)
        return None
    if not got or got.get("t") != "ready" or got.get("v") != PROTOCOL or not isinstance(got.get("pid"), int):
        s.close()   # a refusal, another protocol, or nothing: the child acts on nothing without `go`
        _trace(argv, False, str((got or {}).get("why") or "no answer"))
        return None
    _trace(argv, True, "")
    return s, lines, got["pid"]


def _exit_code(s, lines, wait=None):
    """`go`, then the call's exit code; None when nobody knows it, or none
    came within `wait` seconds."""
    try:
        s.sendall(b'{"t":"go"}\n')
        while True:
            msg = lines.next(wait)
            if msg is None:
                return None
            if msg.get("t") == "exit" and isinstance(msg.get("code"), int):
                return msg["code"]
    except (OSError, TimeoutError):
        return None


def work(argv, data):
    """A bridge child's piece of work, `data` on its stdin, run by the
    executor: (True, its exit code, or None when it ended, or WORK_WAIT
    did, before it said one: the work may have been done), or (False,
    None) when it was not taken and nothing was done. Its stderr is this
    process's; what it prints goes nowhere, since this process's stdout is
    the bridge mod's. Any thread's: it touches no signal."""
    import threading   # a CLI's call, which never comes here, does not pay for it
    fds = []
    try:
        r, w = os.pipe()
        fds += [r, w]
        null = os.open(os.devnull, os.O_WRONLY)
        fds.append(null)
        got = _accepted(argv, {0: r, 1: null, 2: 2})
        if got is None:
            return False, None
        s, lines, _ = got
        os.close(fds.pop(0))
        # Its stdin is written beside the wait: more than a pipe holds is read only once it runs.
        fds.remove(w)
        threading.Thread(target=_feed, args=(w, data), daemon=True).start()
        try:
            return True, _exit_code(s, lines, WORK_WAIT)
        finally:
            s.close()
    except OSError:
        return False, None
    finally:
        for fd in fds:
            os.close(fd)


def _feed(fd, data):
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    except OSError:
        pass   # its reader is gone: the wait says so


def call(argv):
    """Runs `argv` through the executor. False, having done nothing, when
    today's path is to run it; else it never returns (exits with the verb's
    code, or with an unknown outcome)."""
    got = _accepted(argv, {fd: fd for fd in _fds()})
    if got is None:
        return False
    s, lines, child = got
    # The acceptance boundary: from the moment `go` may have left, the verb may run, and today's path never does.
    for name in FORWARDED:
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, lambda n, _f: _forward(child, n))
            except (OSError, ValueError):
                pass
    code = _exit_code(s, lines)
    if code is not None:
        sys.exit(code)
    _unknown(home(os.environ), argv)


def _trace(argv, served, why):
    path = os.environ.get("SMINOS_THIN_TRACE")
    if not path:
        return
    try:
        with open(path, "a") as f:
            f.write(json.dumps({"verb": argv[0] if argv else "", "served": served, "why": why, "pid": os.getpid()})
                    + "\n")
    except OSError:
        pass


def _forward(pid, sig):
    try:
        os.kill(pid, sig)
    except OSError:
        pass


def _unknown(root, argv):
    what = argv[0] if argv else "the call"
    if what == "record":
        _log(root, "record: daemon run's executor ended before the hook's call finished: what it recorded is not "
                   "known (the next Stop or SessionStart records again)")
        sys.exit(0)
    _say("%s: daemon run's executor ended before the call finished, so whether it took effect is not known: check "
         "before you run it again" % what)
    sys.exit(EXIT_UNKNOWN)


def _cwd():
    try:
        return os.getcwd()
    except OSError:
        return os.environ.get("PWD", "")
