#!/usr/bin/env python3
"""sminos_move_journal — the journal of a session's move to another machine
(D1 of docs/doperpowers/specs/2026-12-26-session-move-design.md): what is
decided, what was done, and which process may go on with it. Imports nothing
of sminos.py, so that every part of the move, and a verb answering over ssh,
can use it at the cost of a file read.

**The store.** `$SMINOS_HOME/moves/<op>.json` (0600), one a move and side,
`<op>` sixteen hex digits, the same at both ends; beside it `<op>.lock`, held
(flock) by the one worker that carries the move for as long as it lives, and
the folder `<op>/` for what is too large or not the journal's: the words
below, the worker's log, a subfolder a part of the move names after itself.

**One writer.** Only the holder of `<op>.lock` writes the journal, and each
write is whole and on the disk before it returns (a temporary file synced,
renamed, its directory synced), so what a worker did next was preceded by
the state that names it. Whoever else has something to say leaves a *word*:
a file `<op>/word.<name>.json`, made once and never changed. `cancel` is one
at A; at B `place` (everything has arrived), and `committed` or `undone`,
A's decision, of which only one can ever exist (say_word).

**The states** are the spec's tables, and only their transitions exist
(NEXT). Two writes decide, and each shuts out the other because both are
made by the lock's holder on the record as the disk has it: the state
`committed`, and `undo` (why, when, by whom), after which nothing but the
state that closes an undone move can follow. At B the decision is A's: B
writes `heard` with A's word, and `live` needs `committed` there.

**After a crash** the disk is the truth: whoever caught an exception calls
`reload` before it judges, since a write can have landed and still raised.

**Owed.** A move whose state is final can still owe something (`owed`: the
word to B, the telling of the asker, the hub's answer); `due` says whether a
worker has anything to do now: not before `wait_until`, unless a word lies
there that the last worker had not seen (`words_seen`).

**Fault points** (tests alone). `SMINOS_MOVE_FAULT=<point>:<kill|raise|exit|
pause=<seconds>>` acts once a store at the named point: `a.` or `b.` for the
side, `write.<name>.before` and `.after` around each durable write, and what
the other modules `declare`. `pause` stops the whole process, its lease
thread included. `SMINOS_MOVE_FAULT_TRACE=<file>` appends each point passed;
`points()` lists every declared one, and a point passed that is not declared
is an error while either variable is set, so the list cannot go stale.
"""
import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

MOVE_V = 2                 # the journal's and the far verbs' form; both ends of a move speak the same one
SOURCE, DESTINATION = "source", "destination"
TAG = {SOURCE: "a", DESTINATION: "b"}
OP_RE = re.compile(r"[0-9a-f]{16}")
NEXT = {
    SOURCE: {"checking": "copying", "copying": "resting", "resting": "stopping", "stopping": "stopped",
             "stopped": "offered", "offered": "committed", "committed": "done"},
    DESTINATION: {"receiving": "ready", "ready": "live"},
}
FIRST = {SOURCE: "checking", DESTINATION: "receiving"}
UNDONE = {SOURCE: "undone", DESTINATION: "dropped"}      # the state that closes an undone move
FINAL = {SOURCE: ("done", "undone"), DESTINATION: ("live", "dropped")}
DECIDED = ("committed", "undone")                        # A's words at B, one of which can ever exist
WORDS = ("cancel", "place") + DECIDED


class Refused(Exception):
    """A step that cannot be done; its text is one plain sentence for the person."""


class Fault(RuntimeError):
    """What a fault point raises (tests)."""


# ------------------------------------------------------------ fault points

_POINTS = set()


def declare(*names):
    """Name fault points this module will pass (at import)."""
    _POINTS.update(names)


def points():
    return sorted(_POINTS)


def fault(name):
    want, trace = os.environ.get("SMINOS_MOVE_FAULT"), os.environ.get("SMINOS_MOVE_FAULT_TRACE")
    if not want and not trace:
        return
    if name not in _POINTS:
        raise AssertionError("the fault point %s is not declared" % name)
    if trace:
        with open(trace, "a") as f:
            f.write(name + "\n")
    point, _, act = (want or "").rpartition(":")
    if point != name:
        return
    try:
        os.close(os.open(os.path.join(folder(), ".fault-fired"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        return
    if act == "kill":
        os.kill(os.getpid(), signal.SIGKILL)
    elif act == "exit":
        os._exit(70)
    elif act.startswith("pause="):
        subprocess.Popen(["/bin/sh", "-c", "sleep %f; kill -CONT %d" % (float(act[6:]), os.getpid())],
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        os.kill(os.getpid(), signal.SIGSTOP)
    else:
        raise Fault("the fault at %s" % name)


# ------------------------------------------------------------ files


def home():
    return os.environ.get("SMINOS_HOME") or os.environ.get("DAEMON_HOME") \
        or os.path.join(os.path.expanduser("~"), ".claude", "sminos")


def folder():
    return os.path.join(home(), "moves")


def path(op, ext="json"):
    if not OP_RE.fullmatch(op or ""):
        raise Refused("%r names no move" % (op,))
    return os.path.join(folder(), "%s.%s" % (op, ext))


def files(op, *parts):
    """A path in the move's own folder, which is made."""
    d = path(op, "json")[:-len(".json")]
    os.makedirs(d, mode=0o700, exist_ok=True)
    return os.path.join(d, *parts)


def sync(fd):
    if os.environ.get("SMINOS_MOVE_NO_SYNC"):
        return   # tests: hundreds of moves at once, no power loss among what they check
    if sys.platform == "darwin":
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)   # fsync there leaves the bytes in the drive's cache
            return
        except (OSError, AttributeError):
            pass
    os.fsync(fd)


def sync_dir(d):
    fd = os.open(d, os.O_RDONLY)
    try:
        sync(fd)
    finally:
        os.close(fd)


def put(p, data, durable=True):
    """Write JSON whole; `durable`: on the disk when this returns."""
    d = os.path.dirname(p)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False)
            f.write("\n")
            f.flush()
            if durable:
                sync(f.fileno())
        os.replace(tmp, p)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
    if durable:
        sync_dir(d)


def get(p):
    """The JSON object at `p`, or None where there is none; an unreadable one raises Refused."""
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError) as e:
        raise Refused("%s cannot be read (%s)" % (p, e))
    if not isinstance(data, dict):
        raise Refused("%s is not a record" % p)
    return data


# ------------------------------------------------------------ reading


def read(op):
    """The journal's record, or None where this machine knows no such move."""
    rec = get(path(op))
    if rec is not None and rec.get("v") != MOVE_V:
        raise Refused("the journal of move %s was written by another version of sminos (%s)" % (op, rec.get("v")))
    return rec


def ops():
    try:
        names = os.listdir(folder())
    except (FileNotFoundError, NotADirectoryError):
        return []
    return sorted(n[:-5] for n in names if n.endswith(".json") and OP_RE.fullmatch(n[:-5]))


def records(unread=None):
    """Every journal here, oldest first; of one that does not read, `unread` hears: (op, why)."""
    out = []
    for op in ops():
        try:
            rec = read(op)
        except Refused as e:
            if unread:
                unread(op, e)
            continue
        if rec is not None:
            out.append(rec)
    return sorted(out, key=lambda r: r.get("created") or 0)


def final(rec):
    return rec["state"] in FINAL[rec["side"]]


def active_for(session):
    """The journal of the move the session is in on this machine now (its state not final), or None. One of another
    version of sminos counts too; one that cannot be read is Refused, since it may be the session's."""
    for op in ops():
        rec = get(path(op))
        if rec is not None and rec.get("session") == session and not final(rec):
            return rec
    return None


def nudge():
    """Ask this machine's `daemon run` to look now (sminos.nudge_daemon, without sminos.py)."""
    p = os.path.join(home(), "daemon", "nudge")
    with contextlib.suppress(OSError):
        with open(p, "a"):
            pass
        os.utime(p)
        import sminos_poke
        sminos_poke.send("nudge", root=home())


def owes(rec):
    return any((rec.get("owed") or {}).values())


def words(op):
    return sorted(w for w in WORDS if os.path.exists(files(op, "word.%s.json" % w)))


def due(rec, now=None):
    """Whether a worker has something to do for this move now."""
    if final(rec) and not owes(rec):
        return False
    if (now or time.time()) >= (rec.get("wait_until") or 0):
        return True
    return words(rec["op"]) != (rec.get("words_seen") or [])


# ------------------------------------------------------------ words


def word(op, name):
    return get(files(op, "word.%s.json" % name))


def decision(op):
    """A's decision as this machine heard it: "committed", "undone" or ""."""
    return next((w for w in DECIDED if word(op, w) is not None), "")


def say_word(op, name, data=None):
    """Leave a word for the move's worker, once: whether it is new. A decision whose opposite was said is refused."""
    if name not in WORDS:
        raise Refused("%r is no word of a move" % (name,))
    rec = read(op)
    if rec is None:
        raise Refused("no move %s is known here" % op)
    with open(files(op, ".words.lock"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        if word(op, name) is not None:
            sync_dir(files(op, ""))   # who asks again may be told so by one whose write was cut short
            return False
        if name in DECIDED and decision(op):
            raise Refused("move %s was already %s" % (op, decision(op)))
        fault("%s.word.%s.before" % (TAG[rec["side"]], name))
        put(files(op, "word.%s.json" % name), {**(data or {}), "said": time.time()})
        fault("%s.word.%s.after" % (TAG[rec["side"]], name))
    return True


declare(*("b.word.%s.%s" % (w, x) for w in ("place",) + DECIDED for x in ("before", "after")))
declare("a.word.cancel.before", "a.word.cancel.after")


# ------------------------------------------------------------ the lock and the writer


def lock(op, wait=0.0):
    """The move's lock, as a file descriptor whose closing lets it go; None while a worker has it."""
    os.makedirs(folder(), mode=0o700, exist_ok=True)
    fd = os.open(path(op, "lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    until = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if time.monotonic() >= until:
                os.close(fd)
                return None
            time.sleep(0.01)


@contextlib.contextmanager
def admission(session):
    """No move of the session is under way on this machine, and none begins while this is held: of two begun at once the
    second sees the first's journal, and what is done to its files here on the strength of that is done alone."""
    os.makedirs(folder(), mode=0o700, exist_ok=True)
    fd = os.open(os.path.join(folder(), ".admit.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        other = active_for(session)
        if other is not None:
            raise Refused("the session is in another move here (%s, %s)" % (other["op"], other["state"]))
        yield
    finally:
        os.close(fd)


def create(op, side, **fields):
    """The journal of a new move, in its first state. Refused when the op is known here, or the session is in
    another move."""
    fd = lock(op, wait=5)
    if fd is None:
        raise Refused("move %s is in hand here already" % op)
    try:
        if read(op) is not None:
            raise Refused("move %s is known here already" % op)
        with admission(fields["session"]):
            now = time.time()
            files(op)
            j = Journal({"v": MOVE_V, "op": op, "side": side, "state": FIRST[side], "at": {FIRST[side]: now}, "created": now,
                         "begun": None, "undo": None, "heard": None, "owed": {}, "wait_until": None, "words_seen": [],
                         "did": [], "problems": [], **fields}, fd)
            j.save("create")
            return j.rec
    finally:
        os.close(fd)


class Journal:
    """The journal in the hands of its worker. `rec` is what the disk holds."""

    def __init__(self, rec, fd):
        self.rec, self.fd = rec, fd
        self._said = []   # problems not yet written

    @classmethod
    def take(cls, op, fd=None):
        """The journal with its lock (`fd`, one handed over, or taken now); None while another worker has it, or
        where there is no such move."""
        if fd is None:
            fd = lock(op)
            if fd is None:
                return None
        rec = read(op)
        if rec is None:
            os.close(fd)
            return None
        return cls(rec, fd)

    op = property(lambda self: self.rec["op"])
    side = property(lambda self: self.rec["side"])
    state = property(lambda self: self.rec["state"])
    tag = property(lambda self: TAG[self.rec["side"]])
    final = property(lambda self: final(self.rec))

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def reload(self):
        self.rec = read(self.op)

    def save(self, point, check=None, **fields):
        """One durable write of the record with `fields` put in; `check()` is asked last, right before the write."""
        if self.fd is None:
            raise RuntimeError("the journal of %s is written without its lock" % self.op)
        rec = {**self.rec, **fields}
        rec["problems"] = (rec["problems"] + [p for p in self._said if p not in rec["problems"]])[-50:]
        fault("%s.write.%s.before" % (self.tag, point))
        if check is not None:
            check()
        put(path(self.op), rec)
        self.rec, self._said = rec, []
        fault("%s.write.%s.after" % (self.tag, point))

    def to(self, state, check=None, **fields):
        """The next state of the move, or the one that closes an undone one."""
        rec = self.rec
        if state == UNDONE[self.side]:
            if not rec["undo"]:
                raise RuntimeError("%s without a decision to undo" % state)
        elif rec["undo"] or NEXT[self.side].get(self.state) != state:
            raise RuntimeError("a move that is %s%s cannot become %s"
                               % (self.state, " and undone" if rec["undo"] else "", state))
        elif state == "live" and (rec["heard"] or {}).get("word") != "committed":
            raise RuntimeError("live without A's word")
        self.save(state, check, state=state, at={**rec["at"], state: time.time()}, **fields)

    def undo(self, why, by):
        """The decision to undo; nothing where it stands already. Never after the commit."""
        if self.rec["undo"]:
            return
        if self.final or self.side == SOURCE and self.state == "committed":
            raise RuntimeError("a move that is %s cannot be undone" % self.state)
        if self.side == DESTINATION and (self.rec["heard"] or {}).get("word") != "undone":
            raise RuntimeError("the decision is the source's")
        self.save("undo", undo={"why": why, "at": time.time(), "by": by})

    def begin(self):
        self.save("begin", begun={"pid": os.getpid(), "at": time.time()})

    def hear(self, name):
        """A's decision, at B."""
        if not self.rec["heard"]:
            self.save("heard", heard={"word": name, "at": time.time()})

    def did(self, step, settles=(), **fields):
        """A step of the way on or the way back that needs no doing again; `settles`: what is owed no more."""
        if step not in self.rec["did"]:
            self.save("did-" + step, did=self.rec["did"] + [step],
                      owed={k: v for k, v in self.rec["owed"].items() if k not in settles}, **fields)

    def problem(self, text):
        """What went wrong, kept with the next write."""
        text = " ".join(str(text).split())[:500]
        if text not in self.rec["problems"] and text not in self._said:
            self._said.append(text)

    def park(self, seconds, seen):
        """Leave the move to a later worker: at that time, or once a word lies there that is not among `seen`, the ones
        there were when the worker last looked what to do. One that came since is not seen, though it lies there now."""
        self.save("park", wait_until=time.time() + seconds, words_seen=seen)


def declare_writes(side, *names):
    declare(*("%s.write.%s.%s" % (TAG[side], n, x) for n in names for x in ("before", "after")))


for _side in NEXT:
    declare_writes(_side, *NEXT[_side].values(), UNDONE[_side], "undo")
declare_writes(SOURCE, "begin")
declare_writes(DESTINATION, "create", "heard")


def forget(op):
    """The journal and its folder removed: a move that never began, or one long undone."""
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path(op))
    shutil.rmtree(path(op)[:-len(".json")], ignore_errors=True)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path(op, "lock"))


# ------------------------------------------------------------ the way in

FAR = """#!/bin/sh
# The way in for a session's move from another machine (sminos_move_link); written by `sminos daemon run`.
%sexec %s %s "$@"
"""


def write_far():
    """`$SMINOS_HOME/moves/far`: this process's interpreter, PATH and home for a shell opened by ssh."""
    keep = {"SMINOS_HOME": home(), "PATH": os.environ.get("PATH") or os.defpath}
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        keep["CLAUDE_CONFIG_DIR"] = os.environ["CLAUDE_CONFIG_DIR"]
    text = FAR % ("".join("%s=%s\nexport %s\n" % (k, shlex.quote(v), k) for k, v in keep.items()),
                  shlex.quote(sys.executable),
                  shlex.quote(os.path.join(os.path.dirname(os.path.realpath(__file__)), "sminos_move_far.py")))
    p = os.path.join(folder(), "far")
    with contextlib.suppress(OSError):
        with open(p, encoding="utf-8") as f:
            if f.read() == text and os.access(p, os.X_OK):
                return p
    os.makedirs(folder(), mode=0o700, exist_ok=True)
    tmp = p + ".tmp-%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, 0o700)
    os.replace(tmp, p)
    return p
