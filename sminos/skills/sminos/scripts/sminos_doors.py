"""A keyed door's ledger: what every door that applies a surface's acts once a key shares (FV3's execution document,
docs/doperpowers/plans/2026-12-03-fleet-view-fv3-channel-act.md, K1 to K5, §3 and §4). `sminos channel act`
(sminos_channel_act) is the first door; `sminos words act` (sminos_words_act, the store's H6) the second. A door supplies
its line check, its plan and its apply; the ledger and K2's table live here once.

A door's ledger is $SMINOS_HOME/doors/<door>/ledger.json, mode 0600 in a directory of mode 0700, replaced whole
(a synced temporary file in the same directory, os.replace, the directory synced; `doors/` and `doors/<door>/`
synced into their parents when they are made):

    {"v": 1, "door": "<door>", "pruned": "<time>",
     "keys": {"<key>": {"digest": "<sha256>", "at": "<time>", "intent": {...}, "verdict": {...}}}}

A key is absent, begun (an entry with no `verdict`) or answered (one with a `verdict`). An `intent` is what the
apply needs to find its own effect again (K1), written and made durable before the effect is made; it is absent for
a key refused at its plan. A reader keeps a field it does not know.

One call holds the door's lock, `.lock` beside the ledger (an exclusive flock, LOCK_WAIT seconds, the file never
unlinked), from before its first line to after its last verdict: it is the outermost lock, taken before any other
lock of sminos's, and nothing that holds another lock calls a door (K3). Under it, at most once a day, entries older
than KEPT are pruned, begun ones included (K5).

    serve(door, lines, plan, apply, order, signed=None)    K2's table for each line, printing each verdict

K2's table, for each line in the call's order:

    the key's entry  the line's digest  the door
    none             -                  plan(line). An answer there (a dict holding `verdict`) is kept in one write.
                                        Otherwise the plan's intent is written, the act applied, the verdict kept
    begun            the same           apply(line, stored intent, again=True): no plan, no new id
    begun            another            refused `key-reused`, kept nowhere
    answered         the same           the kept verdict printed; nothing else read or written
    answered         another            refused `key-reused`, kept nowhere

No answer, with nothing kept and the key left as it was (K4), is what a plan or an apply raises Unanswered for: it
cannot tell whether its own effect is there (K10), or found an effect it could not finish. The lines before it stay
answered, the ones after it are not started, and the call exits 1. A plan raises Unkept for an answer that is printed
and kept nowhere (a door's act not served yet: the next delivery decides afresh). Standard output holds verdict
lines alone: what a plan or an apply prints goes to standard error.
"""

import calendar
import contextlib
import hashlib
import json
import os
import re
import sys
import tempfile
import time

import sminos

V = 1
KEPT = 45 * 86400       # a key is remembered this long from its first write (K5): 30 days of a press, and a clock
PRUNE_EVERY = 86400
LINES_MAX = 50
LOCK_WAIT = 10.0
EXIT_FAIL, EXIT_USAGE, EXIT_REFUSED, EXIT_BUSY = 1, 2, 3, 75
KEY_REUSED = "this key was sent before with another line: nothing was applied; a new act takes a new key"


class Refused(Exception):
    """The call refused: its exit code and what it says, on standard error."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


class Unanswered(Exception):
    """A plan or an apply that cannot tell (K10), or cannot finish an effect it found (K4): no answer, nothing kept."""


class Unkept(Exception):
    """A plan's answer that is printed and kept nowhere: its verdict's fields (`verdict`, `words`, ...)."""

    def __init__(self, fields):
        super().__init__(fields.get("words", ""))
        self.fields = fields


def clock():
    return time.time()


def stamp(t):
    """ISO-8601 in UTC with milliseconds, as the log's `ts`."""
    ms = int(t * 1000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms // 1000)) + ".%03dZ" % (ms % 1000)


def epoch(ts):
    m = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,6}))?Z", str(ts or ""))
    if not m:
        return None
    whole = calendar.timegm(time.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S"))
    return whole + (int(m.group(2)) / 10 ** len(m.group(2)) if m.group(2) else 0)


# ------------------------------------------------------------ a call's lines


def refuse_session(words):
    """The call refused (exit 3) where CLAUDE_CODE_SESSION_ID is set: a door takes the person's acts, never a
    session's. Nothing else of the caller is asked."""
    if os.environ.get("CLAUDE_CODE_SESSION_ID"):
        raise Refused(EXIT_REFUSED, words)


def _refuse_constant(name):
    raise ValueError("%s is no JSON value" % name)


def read_lines(raw, check):
    """The call's lines: UTF-8, one JSON object a line, blank lines skipped, 1 to LINES_MAX, each passed through
    check(obj, "line <n>"), which raises Refused(EXIT_USAGE) for a line it does not take. Every line is checked
    before any is applied, so one bad line refuses the call with nothing applied."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(EXIT_USAGE, "standard input is not UTF-8")
    lines = [(i, s) for i, s in enumerate(text.split("\n"), 1) if s.strip()]
    if not lines:
        raise Refused(EXIT_USAGE, "no line on standard input")
    if len(lines) > LINES_MAX:
        raise Refused(EXIT_USAGE, "%d lines: at most %d a call" % (len(lines), LINES_MAX))
    out = []
    for i, s in lines:
        try:
            obj = json.loads(s, parse_constant=_refuse_constant)
        except ValueError:
            raise Refused(EXIT_USAGE, "line %d: not JSON" % i)
        out.append(check(obj, "line %d" % i))
    return out


def digest(line):
    """The SHA-256 of a line's canonical JSON (keys sorted, compact, UTF-8), as sminos_tasks.digest."""
    return hashlib.sha256(json.dumps(line, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def jline(obj, order):
    """A verdict as a door prints it: compact, its keys in `order`, any other after them."""
    return json.dumps({**{k: obj[k] for k in order if k in obj}, **{k: v for k, v in obj.items() if k not in order}},
                      ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------ the ledger


class Door:
    """One door's ledger and lock. Its reads and writes are made inside held(), which loads the ledger; each write
    replaces the file and is durable before it returns."""

    def __init__(self, name):
        self.name = name
        self.dir = os.path.join(sminos.root(), "doors", name)
        self.path = os.path.join(self.dir, "ledger.json")
        self.state = None

    @contextlib.contextmanager
    def held(self):
        """The door's lock for one call (Refused, exit 75, when it is not had in LOCK_WAIT seconds), the ledger read
        (Refused, exit 1, when it is there and cannot be read, or is of a newer `v`), and the prune when one is
        due. The lock's own LockBusy alone is the busy door: one raised inside the call is the act's."""
        for d in (os.path.dirname(self.dir), self.dir):
            _made(d)
        os.chmod(self.dir, 0o700)
        with open(os.path.join(self.dir, ".lock"), "a") as lock:
            try:
                sminos.flock_until(lock, time.time() + LOCK_WAIT)
            except sminos.LockBusy:
                raise Refused(EXIT_BUSY, "the %s door's lock was not had in %g s: another call holds it"
                              % (self.name, LOCK_WAIT))
            try:
                self._leftovers()
                self.state = self._read()
                self._prune()
                yield self
            finally:
                self.state = None

    def _leftovers(self):
        """A temporary file a call that died left: only a call holding the lock writes one."""
        for n in os.listdir(self.dir):
            if n.startswith(".tmp-"):
                try:
                    os.unlink(os.path.join(self.dir, n))
                except FileNotFoundError:
                    pass

    def _read(self):
        """The ledger, or a new one where there is no file. A file that is there and cannot be read is never read
        as empty: that would apply every key again (K4)."""
        try:
            with open(self.path, "rb") as f:
                data = f.read()
        except FileNotFoundError:
            if os.path.lexists(self.path):   # a dangling link: there, and not read
                raise Refused(EXIT_FAIL, "the %s door's ledger, %s, cannot be read" % (self.name, self.path))
            return {"v": V, "door": self.name, "pruned": stamp(clock()), "keys": {}}
        except OSError as e:
            raise Refused(EXIT_FAIL, "the %s door's ledger cannot be read: %s" % (self.name, e))
        try:
            state = json.loads(data.decode("utf-8"))
        except ValueError:
            state = None
        if not (isinstance(state, dict) and type(state.get("v")) is int and isinstance(state.get("keys"), dict)):
            raise Refused(EXIT_FAIL, "the %s door's ledger, %s, is not a ledger" % (self.name, self.path))
        if state["v"] > V:
            raise Refused(EXIT_FAIL, "the %s door's ledger is of version %d, newer than this sminos writes (%d): "
                                     "update the sminos plugin" % (self.name, state["v"], V))
        if state.get("door") != self.name or not all(
                isinstance(e, dict) and isinstance(e.get("digest"), str) for e in state["keys"].values()):
            raise Refused(EXIT_FAIL, "the %s door's ledger, %s, is not a ledger" % (self.name, self.path))
        return state

    def _prune(self):
        """Entries older than KEPT dropped, begun ones included, at most once a day (`pruned`). A ledger that is not
        on disk yet is not written for it."""
        now = clock()
        last = epoch(self.state.get("pruned"))
        if not os.path.exists(self.path) or (last is not None and now - last < PRUNE_EVERY and last <= now):
            return
        keys = self.state["keys"]
        for k in [k for k, e in keys.items() if (epoch(e.get("at")) or now) < now - KEPT]:
            del keys[k]
        self.state["pruned"] = stamp(now)
        self._write()

    def _write(self):
        data = (json.dumps(self.state, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode("utf-8")
        fd, tmp = tempfile.mkstemp(dir=self.dir, prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
            raise
        _sync_dir(self.dir)

    def entry(self, key):
        e = self.state["keys"].get(key)
        return dict(e) if e is not None else None

    def begin(self, key, digest_, intent):
        self.state["keys"][key] = {"digest": digest_, "at": stamp(clock()), "intent": intent}
        self._write()

    def keep(self, key, verdict, digest_=None):
        """The verdict kept under the key: the key's entry, or (for an answer at the plan) a new one of `digest_`."""
        keys = self.state["keys"]
        entry = keys.get(key) or {"digest": digest_, "at": stamp(clock())}
        entry["verdict"] = verdict
        keys[key] = entry
        self._write()


def _sync_dir(d):
    dfd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def _made(d):
    """The directory, made (mode 0700) where it is not there, its missing parents first (a state root no migration
    has made yet), each then synced into its own parent, so the ledger's first write is reachable after a crash: a
    file's own sync and its directory's do not make the directory's new entry in its parent durable."""
    d = os.path.abspath(d)   # a relative SMINOS_HOME's top would otherwise have '' for its parent
    if os.path.isdir(d):
        return
    parent = os.path.dirname(d)
    if parent != d:
        _made(parent)
    try:
        os.mkdir(d, 0o700)
    except FileExistsError:
        return
    _sync_dir(parent)


# ------------------------------------------------------------ K2's table


def serve(door, lines, plan, apply, order, signed=None):
    """Each line through K2's table under the door (held), each verdict printed as it is decided. plan(line) returns
    the intent, or an answer (a dict holding `verdict`) kept with no intent, or raises Unkept; apply(line, intent,
    again) returns the verdict's fields. A verdict is {v, key, act} and those fields. Unanswered from either is the
    call's refusal (exit 1) at that line. `signed(line)`: the part of a line its digest covers, where a line carries
    what its machine adds around what its sender signed (the words door's `press`: H6's G9); None, the whole line."""
    out = sys.stdout   # the verdicts' stream: what a plan or an apply prints is sent to standard error
    for line in lines:
        sminos.forget_caches()   # each line reads afresh: a line before it may have written
        key, d = line["key"], digest(line if signed is None else signed(line))
        head = {"v": V, "key": key, "act": line["act"]}
        entry = door.entry(key)
        if entry is not None and entry["digest"] != d:
            _print(out, {**head, "verdict": "refused", "reason": "key-reused", "words": KEY_REUSED}, order)
            continue
        if entry is not None and isinstance(entry.get("verdict"), dict):
            _print(out, entry["verdict"], order)
            continue
        try:
            with contextlib.redirect_stdout(sys.stderr):
                if entry is None:
                    try:
                        got = plan(line)
                    except Unkept as e:
                        _print(out, {**head, **e.fields}, order)
                        continue
                    if "verdict" in got:
                        verdict = {**head, **got}
                        door.keep(key, verdict, d)
                        _print(out, verdict, order)
                        continue
                    intent = got
                    door.begin(key, d, intent)
                else:
                    intent = entry.get("intent")
                    if not isinstance(intent, dict):
                        raise Unanswered("the key is begun with no intent in the ledger")
                fields = apply(line, intent, entry is not None)
        except Unanswered as e:
            raise Refused(EXIT_FAIL, "%s: no answer, and the key is left as it was: %s" % (key, e))
        verdict = {**head, **fields}
        door.keep(key, verdict)
        _print(out, verdict, order)


def _print(out, verdict, order):
    out.write(jline(verdict, order) + "\n")
    out.flush()
