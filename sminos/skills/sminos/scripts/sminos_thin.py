"""sminos_thin — the CLI's own half of the thin path (the events spec's E7, M6:
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md).

`sminos_cli.py` asks `call` first for the common verbs (VERBS; `mine`, a thread's checklist, is there for its
latency: the thread checklist spec's 0.3 s, docs/doperpowers/specs/2026-12-21-thread-checklist-design.md). It imports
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

`SMINOS_THIN=0` in the caller's environment takes today's path whole (the
rollback lever; `daemon run` started with it serves none). `SMINOS_THIN_TRACE`
names a file this appends one line to for each call: whether the executor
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
VERBS = ("say", "who", "list", "record", "mine")
READY_WAIT = 2.0          # seconds for `ready`: past it the call is today's (the child acts on nothing before `go`)
EXIT_UNKNOWN = 4          # sminos.EXIT_UNKNOWN
LINE_MAX = 1 << 16       # an answer longer than this is no answer
FORWARDED = ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT")


def home(env):
    """The state root as sminos.root() reads it, or None where today's path
    is the one to say what is wrong (AGORA_HOME set)."""
    if env.get("AGORA_HOME") is not None:
        return None
    return env.get("SMINOS_HOME") or env.get("DAEMON_HOME") or os.path.join(os.path.expanduser("~"), ".claude",
                                                                               "sminos")


def wanted(argv, env=None):
    """Whether `argv` goes to the executor first: a served verb, the lever
    not pulled, an interpreter sminos runs on."""
    env = os.environ if env is None else env
    return bool(argv) and argv[0] in VERBS and env.get("SMINOS_THIN") != "0" and sys.version_info >= (3, 10)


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


def call(argv):
    """Runs `argv` through the executor. False, having done nothing, when
    today's path is to run it; else it never returns (exits with the verb's
    code, or with an unknown outcome)."""
    root = home(os.environ)
    if root is None:
        return False
    fds = _fds()   # before the socket, which takes the lowest free number: a closed 0 would be it
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(READY_WAIT)
        s.connect(os.path.join(root, "daemon", SOCKET))
        req = {"t": "call", "v": PROTOCOL, "argv": list(argv), "env": dict(os.environ), "cwd": _cwd(), "ppid": os.getppid(),
               "scripts": os.path.dirname(os.path.realpath(__file__)), "executable": sys.executable,
               "argv0": sys.argv[0] if sys.argv else "", "stdio": _stdio()}
        req["fds"] = fds
        data = (json.dumps(req, separators=(",", ":"), ensure_ascii=False, default=str) + "\n").encode(
            "utf-8", "surrogateescape")
        sent = s.sendmsg([data], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))])
        if sent < len(data):
            s.sendall(data[sent:])
        lines = _Lines(s)
        got = lines.next(READY_WAIT)
    except (OSError, TimeoutError, ValueError, UnicodeError) as e:
        s.close()
        _trace(argv, False, "no executor (%s)" % type(e).__name__)
        return False
    if not got or got.get("t") != "ready" or got.get("v") != PROTOCOL or not isinstance(got.get("pid"), int):
        s.close()   # a refusal, another protocol, or nothing: the child acts on nothing without `go`
        _trace(argv, False, str((got or {}).get("why") or "no answer"))
        return False
    child = got["pid"]
    _trace(argv, True, "")
    # The acceptance boundary: from the moment `go` may have left, the verb may run, and today's path never does.
    for name in FORWARDED:
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, lambda n, _f: _forward(child, n))
            except (OSError, ValueError):
                pass
    try:
        s.sendall(b'{"t":"go"}\n')
        while True:
            msg = lines.next()
            if msg is None:
                break
            if msg.get("t") == "exit" and isinstance(msg.get("code"), int):
                sys.exit(msg["code"])
    except (OSError, TimeoutError):
        pass
    _unknown(root, argv)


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
         "before you run it again (sminos chat shows what was recorded)" % what)
    sys.exit(EXIT_UNKNOWN)


def _cwd():
    try:
        return os.getcwd()
    except OSError:
        return os.environ.get("PWD", "")
