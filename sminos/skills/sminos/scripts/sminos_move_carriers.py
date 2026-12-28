#!/usr/bin/env python3
"""sminos_move_carriers — what other programs of a machine keep for a session, taken along when it moves (D4 of
docs/doperpowers/specs/2026-12-26-session-move-design.md). Imports nothing of sminos.py.

A **carrier** is an executable that the owner of a machine puts at `$SMINOS_HOME/moves/carriers/<name>`, under the same
name at both ends. sminos knows nothing of what it carries.

    <it> export <session>    writes what its program keeps for the session to standard output
    <it> import <session>    reads that from standard input

- Exit 0: done; an export that wrote nothing has nothing to carry, and nothing is imported then. 75: busy, it is asked
  again shortly. 69: its program is not there, or cannot do it. Any other: it failed, and the last line of its standard
  error says why, for the person.
- An export takes nothing away and may be asked at any time, at either end, also for a session the machine does not
  know: the check asks both ends for one, to know what would stay behind, and throws what it gives away.
- An import can be cut short, its input with it, where a process or a machine goes down: what is carried must itself show that it is
  whole, and is put in place only then.
- An import may come more than once, and may be followed by none of the session: a move that is undone afterwards takes
  nothing back. Which of two states is the newer one is the carrier's to know.
- The bytes go from one to the other through the memory of the two ends and ssh: never to a disk, a log, the journal or
  an argument. What it writes to standard error is no secret: it is kept and shown.
- An import runs in the shell that ssh opened (a Mac's login keychain is shut there), an export under sminos's daemon.
- It is ended, with what it started in its process group, once its time is over or the move is called off. It counts as
  under way until everything it started has ended or closed the files it was given.

**When.** The session's process is gone at the old machine and none is started at the new one: `carry` runs beside the
last pass of the cargo, and `place`, which lets the other end begin, waits for it. At the other end one import runs at a
time and none begins once `place` was said (`at_it`), since a call whose connection broke may run on there: the import
itself holds the lock, so it is held for as long as that runs, whatever became of who started it.

**What stops a move.** One that fails, or is busy past the time that all of them have together, undoes it: the session
goes on where it was. One that is missing at the other end, or says 69 at either, does not: the check has said by name
what stays behind.
"""
import contextlib
import fcntl
import os
import re
import signal
import subprocess
import threading
import time

import sminos_move_journal as J
from sminos_move_process import Refused

BUSY, ABSENT = 75, 69    # sysexits' EX_TEMPFAIL and EX_UNAVAILABLE
AGAIN = 0.5              # between two questions to a busy one
LOOK = 0.3               # between two looks at whether the move was called off
ASKED_S = 20.0           # what the check gives each
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
J.declare("a.carriers.exported", "b.carriers.imported")


def folder():
    return os.path.join(J.folder(), "carriers")


def names():
    try:
        there = os.listdir(folder())
    except (FileNotFoundError, NotADirectoryError):
        return []
    except OSError as e:
        raise Refused("the carriers of this machine could not be listed (%s)" % e.strerror)
    paths = {n: os.path.join(folder(), n) for n in sorted(there) if NAME.fullmatch(n)}
    return [n for n, p in paths.items() if os.path.isfile(p) and os.access(p, os.X_OK)]


def _once(name, verb, session, data, until, cancelled, lock=()):
    """One run: (exit code, what it wrote, why where it failed). None for the code where its time was over."""
    try:
        p = subprocess.Popen([os.path.join(folder(), name), verb, session], stdin=subprocess.DEVNULL if data is None else subprocess.PIPE,
                             stdout=subprocess.PIPE if data is None else subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True, pass_fds=lock, bufsize=0)
    except OSError as e:
        return 1, b"", "it could not be run: %s" % e.strerror
    if data is not None:   # by a thread: a `communicate` that is called again leaves off writing in older Pythons
        threading.Thread(target=_feed, args=(p.stdin, data), daemon=True).start()
        p.stdin = None
    with p:
        try:
            while True:
                try:
                    out, err = p.communicate(timeout=max(0.0, min(LOOK, until - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    if cancelled():
                        raise Refused("it was called off")
                    if time.monotonic() >= until:
                        raise
        except BaseException as e:
            with contextlib.suppress(OSError):
                os.killpg(p.pid, signal.SIGKILL)   # nobody has waited for it yet, so the number is still its own; what it started may hold the pipes open
            if not isinstance(e, subprocess.TimeoutExpired):
                raise
            return None, b"", "it did not end in its time"
    lines = err.decode("utf-8", "replace").strip().splitlines()
    return p.returncode, out or b"", " ".join(lines[-1].split())[:300] if lines else \
        "it ended with %s" % ("signal %d" % -p.returncode if p.returncode < 0 else "code %d" % p.returncode)


def _feed(pipe, data):
    with contextlib.suppress(OSError), pipe:   # it may end without having read it
        left = memoryview(data)
        while left:
            left = left[pipe.write(left):]


def ask(name, verb, session, data, seconds, cancelled, lock=()):
    """_once, asked again while it is busy, for `seconds`. `lock`: descriptors it holds open for as long as it runs."""
    until = time.monotonic() + seconds
    while True:
        if cancelled():
            raise Refused("it was called off")
        code, out, why = _once(name, verb, session, data, until, cancelled, lock)
        if code != BUSY:
            return code, out, why
        if time.monotonic() + AGAIN >= until:
            return None, b"", "it stayed busy"
        time.sleep(AGAIN)


# ------------------------------------------------------------ the check


def kept(session):
    """{name: {"state": "kept" | "nothing" | "absent" | "failed", "why"}} of this machine's carriers, by an export thrown away."""
    out = {}
    for name in names():
        code, data, why = _once(name, "export", session, None, time.monotonic() + ASKED_S, lambda: False)
        state = {0: "kept" if data else "nothing", ABSENT: "absent", BUSY: "kept", None: "kept"}.get(code, "failed")
        out[name] = {"state": state, "why": why if state == "failed" else ""}
    return out


# ------------------------------------------------------------ the move


def carry(session, op, send, seconds, cancelled):
    """What each carrier here keeps for the session, given to its namesake at the other end: `send(name, bytes, seconds)`
    does that, and gives back `take`'s answer. A sentence for each whose own stayed here."""
    stayed, left = [], seconds

    def failed(name, where, why):
        return Refused("what %s keeps for the session could not be %s: %s" % (name, where, (why or "no reason given").rstrip(".")))
    for name in names():
        began = time.monotonic()
        code, data, why = ask(name, "export", session, None, left, cancelled)
        left -= time.monotonic() - began
        if code == ABSENT:
            stayed.append("%s could not say what it keeps for the session: its program is not there" % name)
            continue
        if code != 0:
            raise failed(name, "read", why)
        if not data:
            continue
        J.fault("a.carriers.exported")
        if cancelled():
            raise Refused("it was called off")
        got = send(name, data, max(left, 0.0))
        left -= got["took"]
        if got["code"] == ABSENT:
            stayed.append("what %s keeps for the session stayed here: %s" % (name, got["why"]))
        elif got["code"] != 0:
            raise failed(name, "put in place at the other machine", got["why"])
    return stayed


@contextlib.contextmanager
def at_it(op, seconds):
    """Alone with what is imported here for this move; Refused where another still is at it after `seconds`."""
    if J.read(op) is None:
        raise Refused("no move %s is known here" % op)
    until = time.monotonic() + seconds
    with open(J.files(op, ".carriers.lock"), "a") as f:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise Refused("an import of the session's is still under way")
            time.sleep(0.05)
        yield f.fileno()


def frame(data):
    return b"%d\n" % len(data) + data


def take(op, name, seconds, stream):
    """The far half of `send`: {code, why, took: seconds}."""
    head = stream.readline(20)
    data = stream.read(int(head)) if head.strip().isdigit() else b""
    if not head.strip().isdigit() or len(data) != int(head):
        raise Refused("what %s keeps arrived cut short" % name)
    began = time.monotonic()
    with at_it(op, seconds) as lock:
        rec = J.read(op)
        if rec["side"] != J.DESTINATION or rec["state"] != "receiving" or J.words(op):
            raise Refused("move %s takes nothing more here" % op)
        if name not in names():
            return {"code": ABSENT, "why": "%s is not set up there" % name, "took": 0.0}
        code, _, why = ask(name, "import", rec["session"], data, seconds - (time.monotonic() - began), lambda: J.decision(op) == "undone", (lock,))
    J.fault("b.carriers.imported")
    return {"code": code, "why": "its program is not there" if code == ABSENT else "" if code == 0 else why,
            "took": time.monotonic() - began}
