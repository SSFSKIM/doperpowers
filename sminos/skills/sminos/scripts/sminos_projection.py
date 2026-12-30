"""sminos_projection — `daemon run`'s projection of the machine, kept from
facts (E1–E3 and E6 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md).

`daemon run`'s loop (sminos_loop) acts on what it keeps. Its layers:

- **Coverage** (E2, E6): what is watched, and the facts it turns hints
  into. The scoped watch set is `$SMINOS_HOME`'s directories whose entries
  matter (the root's seats, projects/ and each project's directory, log/
  and host/, threads/, session-records/, config-dirs/, the words store,
  bridge/'s kept files) and
  each config dir's `sessions/`; on macOS also a file watch on each engine
  record (the engine rewrites them in place) and on recently active writer
  files (HOT_FILES, for older copies, whose appends a directory's
  descriptor never reports). A fact is ("changed" | "gone", class, path,
  source): a file whose stat key moved, or that is gone, found by an OS
  hint, a poke (sminos_poke), the baseline, a repair or the coverage pass.
  Rules: a watch is armed before its directory is listed; a directory whose
  watch reports itself gone is armed again by path and listed; overflows
  coalesce into one repair (a rescan of everything tracked), at most one a
  REPAIR_MIN with a trailing one; every SWEEP_EVERY the coverage pass
  re-checks namespace (each watched directory still the inode its watch
  holds, else armed again: a dead watch; new config roots) and known
  contents (every tracked file's stat key), and a key seen within RACY_S of
  its mtime is looked at again RACY_S later (T4). A file no hint announced
  and the pass found is counted as recovered. The pass lists a directory
  again only when its own key moved since a listing it can trust
  (`Coverage.unmoved` states when), and every directory at least every
  LIST_WHOLE passes; it never skips a known file's stat, the only thing
  that finds an older copy's append to a cold writer on macOS.
- **Sessions** (E1's session layer, E2's process exits): each engine record
  read when its fact comes, each process incarnation (pid and recorded
  start) watched for its exit, and from them the presence facts: `live()`
  is the record of each session whose process runs, what a reader of
  every record answers (the tests' `engine_records.Records.scan`;
  presence_view is the comparison).
  An exit is never taken alone: the incarnation is read again (pid alive,
  the same process) and one still there is `unconfirmed`, read again on a
  backoff. A torn record keeps its last good reading for TORN_TRIES
  re-reads. `presence(sid)` says "absent" only on positive evidence; it is
  a presence fact, never authority for an irreversible effect, which reads
  afresh at its own boundary (E2).
- **Members** (M2, `sminos_members`): a writer file's fact is noted to
  the member layer (`Logs.note`), which the loop's thread folds and
  queries; this thread reads no log.
- **Projection**: the one waiter thread that runs both, the poke listener,
  the status file `daemon/waiter.json` (`daemon status` reads it), and the
  test and bench hooks (SMINOS_WAITER_INJECT, SMINOS_WAITER_TRACE). Its
  `taps` see every fact first (sminos_feed's touches for the uplink); the
  uplink with no provider runs one of its own (listener `uplink`, no
  status file).

The waiter thread shares the process with the loop, which owns sminos's
module caches (`forget_caches`): nothing here calls a sminos function that
keeps one, only pure ones (pid_alive, same_process with fresh=True,
speaks_for, engine_spare) and `_read_registry`, whose only cache is
file_bytes's dict, safe to share.
"""

import collections
import errno
import json
import os
import select
import stat as stat_mod
import sys
import tempfile
import threading
import time
import uuid
import zlib

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402
import sminos_members as members_mod  # noqa: E402
import sminos_poke as poke  # noqa: E402
import sminos_waiter as waiter_mod  # noqa: E402

STATUS_V = 1


def _env_seconds(name, default):
    try:
        v = float(os.environ.get(name, ""))
        return v if v > 0 else default
    except ValueError:
        return default


SWEEP_EVERY = 60.0      # the coverage pass (E6, provisional); SMINOS_SWEEP_EVERY overrides it
RACY_S = 1.0            # a stat key this close to its mtime is looked at again this much later (T4)
LIST_WHOLE = 10         # the pass lists every directory, whatever its key, at least every this many passes
REPAIR_SETTLE = 0.05    # an overflow's repair starts this long after it, so a burst is one
REPAIR_MIN = 1.0        # repairs start at most this often; a later overflow gets a trailing one
HOT_FILES = 256         # macOS: writer files with a watch of their own, the most recently active
HOT_FOR = 600.0         # a writer changed this recently is hot at the baseline
RECORD_WATCHES = 1024   # macOS: engine records watched at most; more is degraded coverage
FD_RESERVE = 128        # descriptors left to the rest of the process
TORN_TRIES = 6          # a torn record keeps its last reading this many re-reads
TORN_FIRST = 0.05       # its first re-read, doubling
PID_FIRST = 0.25        # an exit not confirmed is read again after this, doubling to SWEEP_EVERY
PENDING_SAYS = 1.0      # an unprocessed fact this old is written to the status file
BLIND_EVERY = 5.0       # the coverage pass's period while the waiter has no kernel interface (Blind): the tick's
INJECT_NO_WAITER = "inject-no-waiter"   # SMINOS_WAITER_INJECT=1: while daemon/<this> exists, no kernel waiter is had
REWRITTEN = ("engine-record",)   # classes written in place: every hint is a re-read, whatever the key

# Directory kinds: each entry of a directory of that kind is a file of a
# class, a directory of a kind, or nothing tracked.
_HOME_DIRS = {"projects": "projects", "threads": "threads", "session-records": "records",
              "config-dirs": "config-dirs", "doors": "doors", "daemon": "daemon", "bridge": "bridge",
              "tasks": "tasks", "spawns": "spawns"}
NUDGE_MATCH = 0.05      # a touch of daemon/nudge with no poke of this version within this long is an older copy's
NUDGE_PASS_MIN = 0.5    # its writer pass (known contents of the writer files) at most this often, a trailing one


def _rule(kind, name, is_dir):
    # A .tmp file is a write in flight; a directory may be a project named so (a checkout `x.tmp`).
    if name.startswith(".") or name.endswith(".tmp") and not is_dir:
        return None
    if kind == "home":
        if is_dir:
            sub = _HOME_DIRS.get(name)
            return ("dir", sub) if sub else None
        return ("file", "seat") if name.endswith(".json") and not name.endswith(".reply.json") else None
    if kind == "projects":
        return ("dir", "project") if is_dir else None
    if kind == "project":
        if is_dir:
            return ("dir", name) if name in ("log", "host", "fates") else None
        if name == "project.json":
            return ("file", "project")
        if name == "outcomes.jsonl":
            return ("file", "outcomes")   # what delivery made of events from outside, owed to the hub (the uplink's)
        return ("file", "uplink") if name == "uplink.json" else None   # the hub's answers: the archive's confirmation
    if kind in ("log", "host"):
        return ("file", kind) if not is_dir and name.endswith(".jsonl") else None
    if kind == "fates":   # what became of messages here, owed to their senders' machines (the uplink's)
        return ("file", "outcomes") if not is_dir and name.endswith(".json") else None
    if kind == "threads":
        if is_dir:
            return ("dir", "threads") if name == "ended" else None
        return ("file", "thread") if name.endswith(".json") else None
    if kind == "records":
        return ("file", "session-record") if not is_dir and name.endswith(".json") else None
    if kind == "config-dirs":
        return ("file", "config-dir") if not is_dir and name.endswith(".json") else None
    if kind == "doors":
        return ("dir", "doors-words") if is_dir and name == "words" else None
    if kind == "doors-words":
        return ("dir", "words") if is_dir and name == "replies" else None
    if kind == "words":
        return None if is_dir else ("file", "words")
    if kind == "sessions":
        return ("file", "engine-record") if not is_dir and name.endswith(".json") else None
    if kind == "bridge":
        # A bridge child's kept file (sminos_bridge.kept_path, written whole by rename, every version alike): a
        # refusal it keeps is the daemon's to report (sminos_outcomes.report_refused).
        if not is_dir and name.endswith(".sock"):
            return ("file", "bridge-sock")   # a bridge child's endpoint came or went (the uplink's presence)
        return ("file", "bridge-kept") if not is_dir and name.endswith(".json") else None
    if kind == "tasks":
        # The Task Board's store and the boards' registrations (MAWS rewrites its own every 10 s, by rename):
        # daemon run's per-session status follows them (M5, E4); nothing else under tasks/ is anyone's input.
        if is_dir:
            return ("dir", "surfaces") if name == "surfaces" else None
        return ("file", "tasks-store") if name == "state.json" else None
    if kind == "spawns":
        # The spawn store's requests (sminos_agent_threads, each written whole by rename; its locks and waits are
        # other names): daemon run's threads status follows them (M10).
        return ("file", "spawn") if not is_dir and name.endswith(".json") else None
    if kind == "surfaces":
        return ("file", "surface") if not is_dir and name.endswith(".json") else None
    if kind == "daemon":
        if is_dir:
            return None
        # The machine's policy and the org's directory (both written whole by rename), which the uplink publishes
        # from; the rest is the daemon's own.
        return {"nudge": ("file", "nudge"), "policy.json": ("file", "policy"), "org.json": ("file", "org")}.get(name)
    return None


def _key(st):
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _dir_key(st):
    """A directory's key: any entry made, removed or renamed in or out moves
    its mtime (and its ctime, nlink or size with it); a change of its mode or
    owner, which can make it unreadable, moves its ctime."""
    return (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_nlink, st.st_size)


def _absent(path):
    """Whether `path` is positively not there: lstat says so. A permission
    or I/O error is no evidence of absence (os.path.lexists says False to
    both)."""
    try:
        os.lstat(path)
        return False
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False


Fact = collections.namedtuple("Fact", "kind cls path source at")


class Dir:
    __slots__ = ("kind", "ident", "names", "armed", "listed", "subdirs")

    def __init__(self, kind):
        self.kind, self.ident, self.names, self.armed = kind, None, {}, False
        self.listed = None    # its key at a listing the pass may trust (Coverage.unmoved), else None
        self.subdirs = ()     # the names of its tracked directories at that listing


class Coverage:
    """The scoped watch set and the facts it gives (the module docstring)."""

    def __init__(self, waiter, home, deliver, fd_budget=None, on_state=None):
        self.w = waiter
        self.on_state = on_state or (lambda: None)   # told as a repair starts: the thread is busy until it ends
        self.home = os.path.abspath(home)
        self.deliver = deliver
        self.dirs = {}          # path → Dir
        self.files = {}         # path → [class, key]
        self.wanted = {}        # root path → kind: armed whenever it is there
        self.waiting = {}       # absent root → (watched ancestor, next directory to appear)
        self.hot = collections.OrderedDict()   # macOS: watched writer files, least recent first
        self.fd_budget = fd_budget
        self.problems = {}      # reason → text: coverage is degraded while any stands
        self.unreadable = set()   # directories whose last look failed (not for absence)
        self.pass_n = 0           # the pass running, or the last: a fact a pass found says which
        self.repair_gen = 0
        self.repair_since = None    # wall time of the first overflow a repair owes
        self.repairing = None       # {"since", "why"} while a repair runs
        self.last_repair = 0.0      # monotonic start of the last repair
        self.hold_repair = 0.0      # seconds a repair holds at its end (the test hook)
        self.stats = {"facts": 0, "recovered": 0, "overflows": 0, "repairs": 0, "deadWatches": 0, "passes": 0}
        self.last_recovered = None
        self.last_pass = None       # {"at", "ms"}
        self.last_writer_pass = None
        self.wanted[self.home] = "home"
        self.list_whole = LIST_WHOLE   # None: no rolling slice (the tests)

    # ------------------------------------------------ arming

    def _watchable(self):
        if self.fd_budget is None or not self.w.files_need_watch:
            return True
        return self.w.watches() < self.fd_budget   # O(1): asked before every watch (a writer pass asks thousands)

    def _watch(self, path, file=False):
        """Whether a watch on `path` stands now; a failure is degraded coverage."""
        if self.w.watching(path):
            return True
        if not self._watchable():
            self.problems["descriptors"] = "descriptor budget (%d) reached: some directories are covered by the " \
                                           "coverage pass alone" % self.fd_budget
            return False
        try:
            (self.w.watch_file if file else self.w.watch_dir)(path)
            return True
        except FileNotFoundError:
            return False
        except OSError as e:
            reason = {28: "watches", 24: "descriptors", 23: "descriptors", 13: "unreadable"}.get(e.errno, "watch")
            self.problems[reason] = "%s: %s" % (path, e.strerror or e)
            return False

    def arm(self, path, kind, source="baseline"):
        """`path` watched, then listed: a write after the watch is a hint,
        one before it is in the listing."""
        d = self.dirs.get(path)
        if d is None:
            d = self.dirs[path] = Dir(kind)
        d.armed = self._watch(path)
        try:
            st = os.stat(path)
        except FileNotFoundError:
            self._drop_dir(path, source)
            return
        except OSError as e:
            self._unreadable(path, e)
            return
        if not d.armed:   # created between the watch and stat
            d.armed = self._watch(path)
        self._forget_parent(path)
        d.ident = (st.st_dev, st.st_ino)
        self.scan(path, source, st)

    def _forget_parent(self, root):
        parent, _ = self.waiting.pop(root, (None, None))
        if parent is not None and parent not in self.dirs and not any(p == parent for p, _ in self.waiting.values()):
            self.w.unwatch(parent)

    def _await_root(self, root, source):
        """The first session can create sessions/ after daemon start. Watch
        only until its root arrives, without creating any directories in a
        registered profile or listing anything else in its ancestors. Check
        the next component *after* arming: even mkdir -p followed immediately
        by the first record must either be seen here or give a hint."""
        self._forget_parent(root)
        # A profile link may predate its target. Follow the target's creation, sharing a single
        # parent watch for aliases (inotify gives one per inode); keep the registered name for reads.
        target = child = os.path.realpath(root)
        while (parent := os.path.dirname(child)) != child:
            if os.path.isdir(parent):
                if self._watch(parent):
                    self.waiting[root] = (parent, child)
                    if os.path.isdir(root if child == target else child):
                        self.arm(root, self.wanted[root], source)
                    return
                if os.path.isdir(parent):   # no watch available; coverage pass as usual
                    return
            child = parent

    def _parent_hint(self, path, name, source, gone=False):
        for root, (parent, child) in list(self.waiting.items()):
            if parent != path or (name is not None and os.path.basename(child) != name):
                continue
            # kqueue names no entry. Leave the watch in place on unrelated writes.
            if gone or os.path.isdir(child):
                self.arm(root, self.wanted[root], source)

    def _unreadable(self, path, e):
        """A directory that is there and cannot be read now: what it held
        stands (an incomplete read is no evidence of a removal), coverage is
        degraded, and the pass reads it again."""
        self.problems["unreadable"] = "%s: %s" % (path, getattr(e, "strerror", None) or e)
        self.unreadable.add(path)

    def gaps(self, kind):
        """Whether a directory of `kind` (or one above it) could not be read at
        its last look: what it holds is not known whole."""
        return any(self.dirs.get(p) is not None and self.dirs[p].kind == kind for p in list(self.unreadable))

    def set_engine(self, sessions_dirs):
        """The engine's `sessions/` directories to cover, as the registry says now."""
        want = set(sessions_dirs)
        for path in [p for p, k in self.wanted.items() if k == "sessions" and p not in want]:
            del self.wanted[path]
            self._forget_parent(path)
            self._drop_dir(path, "sweep")
        for path in sorted(want):
            if path not in self.wanted:
                self.wanted[path] = "sessions"
                self.arm(path, "sessions")

    # ------------------------------------------------ listing

    def _entries(self, path):
        """{name: (inode, is a directory)}, or the OSError the listing met."""
        out = {}
        try:
            with os.scandir(path) as it:
                for e in it:
                    try:
                        out[e.name] = (e.inode(), e.is_dir(follow_symlinks=False))
                    except FileNotFoundError:
                        continue
        except OSError as e:
            return e
        return out

    def scan(self, path, source, st=None):
        """The directory listed against what it held: a name new or of
        another inode is looked at, a name gone is gone. `st`, its stat
        taken before this listing (taken here when not given): the key the
        listing is trusted under, when it is (`unmoved`)."""
        d = self.dirs.get(path)
        if d is None:
            return
        d.listed = None
        if st is None:
            try:
                st = os.stat(path)
            except OSError:
                pass   # the listing says what is there; no key to trust it under
        began = time.time()
        entries = self._entries(path)
        if isinstance(entries, OSError):
            if isinstance(entries, FileNotFoundError):
                self._drop_dir(path, source)
            else:
                self._unreadable(path, entries)
            return
        self.unreadable.discard(path)
        old = d.names
        d.names = {n: ino for n, (ino, _) in entries.items()}
        passing = source in ("sweep", "repair")
        subdirs, whole = [], True
        for name, (ino, is_dir) in entries.items():
            rule = _rule(d.kind, name, is_dir)
            if rule is None:
                continue
            p = os.path.join(path, name)
            # A pass re-checks every directory here, every file it tracks in its own
            # loop (rescan), and every file it does not track yet: one whose first
            # look failed is looked at again.
            if old.get(name) != ino or (passing and (is_dir or p not in self.files)):
                self._entry(path, name, is_dir, source)
            if rule[0] == "dir":
                if p in self.dirs:
                    subdirs.append(name)
                else:
                    whole = False
            elif p not in self.files:
                whole = False   # its first look failed: listed again until it is tracked
        for name in set(old) - set(entries):
            self._removed(os.path.join(path, name), source)
        d.subdirs = tuple(subdirs)
        if whole and st is not None and d.ident == (st.st_dev, st.st_ino) and began - st.st_mtime >= RACY_S:
            d.listed = _dir_key(st)

    def slice_due(self, path):
        """Whether the pass running lists `path` whatever its key: each
        directory has a fixed slot of LIST_WHOLE, so every one is listed
        whole at least every LIST_WHOLE passes (a filesystem whose directory
        times are not to be trusted costs at most that long)."""
        return bool(self.list_whole) and zlib.crc32(os.fsencode(path)) % self.list_whole == self.pass_n % self.list_whole

    def unmoved(self, d, path, st):
        """Whether a pass may skip listing `path` (stat'd as `st` now): its
        key is the one of its last listing and that listing is trusted —
        every entry with a rule was tracked by it, and it began at least
        RACY_S past the directory's mtime, so any later change of its
        entries stamps another mtime (T4, as for files; a timestamp coarser
        than RACY_S is not one this rule is for). Not when its slice is due.
        What it holds is looked at all the same: each tracked directory
        checked, each known file stat'd (rescan)."""
        return d.listed is not None and d.listed == _dir_key(st) and not self.slice_due(path)

    def _entry(self, parent, name, is_dir, source):
        d = self.dirs.get(parent)
        if d is None:
            return
        rule = _rule(d.kind, name, is_dir)
        if rule is None:
            return
        path = os.path.join(parent, name)
        if rule[0] == "dir":
            sub = self.dirs.get(path)
            if sub is None or not self.w.watching(path) or source in ("sweep", "repair"):
                self._check_dir(path, rule[1], source)
        else:
            self.observe(path, rule[1], source)

    def _check_dir(self, path, kind, source):
        sub = self.dirs.get(path)
        if sub is None:
            self.arm(path, kind, source)
            return
        try:
            st = os.stat(path)
        except FileNotFoundError:
            self._drop_dir(path, source)
            return
        except OSError as e:
            self._unreadable(path, e)
            return
        if sub.ident != (st.st_dev, st.st_ino):
            if sub.ident is not None and sub.armed:
                self.stats["deadWatches"] += 1
            self._replace(path, kind, source)
            return
        armed_now = False
        if not self.w.watching(path):
            sub.armed = armed_now = self._watch(path)
        if armed_now or source not in ("sweep", "repair") or not self.unmoved(sub, path, st):
            self.scan(path, source, st)   # a watch armed now: listed after it, as `arm` does
            return
        for name in sub.subdirs:
            p = os.path.join(path, name)
            child = self.dirs.get(p)
            if child is not None:
                self._check_dir(p, child.kind, source)

    def _replace(self, path, kind, source):
        """`path` is another directory now: every watch under the old one
        dropped (a watch holds an inode, not a path), the new one armed and
        listed (each file compared by its key, its watch had again), and a
        file the old one held that is not there now gone."""
        prefix = path + os.sep
        held = [p for p in self.files if p.startswith(prefix)]
        for p in [p for p in self.dirs if p.startswith(prefix)]:
            self.w.unwatch(p)
            del self.dirs[p]
        for p in held:
            self.w.unwatch(p)
        self.w.unwatch(path)
        d = self.dirs.get(path)
        if d is None:
            d = self.dirs[path] = Dir(kind)
        d.names, d.armed, d.listed, d.subdirs = {}, False, None, ()
        self.arm(path, kind, source)
        for p in held:
            if p in self.files and _absent(p):
                self._gone(p, source)

    def _removed(self, path, source):
        if path in self.dirs:
            self._drop_dir(path, source)
        elif path in self.files:
            self._gone(path, source)

    def _drop_dir(self, path, source):
        prefix = path + os.sep
        for p in [p for p in self.files if p.startswith(prefix)]:
            self._gone(p, source)
        for p in [p for p in self.dirs if p == path or p.startswith(prefix)]:
            self.w.unwatch(p)
            if p in self.wanted:
                self.dirs[p] = Dir(self.wanted[p])
                self._await_root(p, source)
            else:
                del self.dirs[p]

    # ------------------------------------------------ files

    def observe(self, path, cls, source):
        """A file's stat key read now; a fact when it moved (or the class is
        rewritten in place and a hint named it)."""
        try:
            st = os.stat(path)
        except FileNotFoundError:
            if path in self.files:
                self._gone(path, source)
            return
        except OSError:
            return
        key = _key(st)
        held = self.files.get(path)
        moved = held is None or held[1] != key
        if held is None:
            self.files[path] = [cls, key]
        else:
            held[1] = key
        if self.w.files_need_watch:
            self._file_watch(path, cls, st, source, moved and held is not None)
        if (source in ("baseline", "sweep", "repair") or cls in REWRITTEN) and time.time() - st.st_mtime < RACY_S:
            # This close to its write, a rewrite of the same size in the same mtime would
            # keep the key (T4): read with no hint behind it, or of a file rewritten in
            # place, whose next hint may be the one lost, it is read again.
            self.w.call_at(time.monotonic() + RACY_S, ("racy", path))
        if moved or (cls in REWRITTEN and source in ("os", "poke", "racy")):
            if moved and source in ("sweep", "repair", "nudge"):
                self.stats["recovered"] += 1
                self.last_recovered = {"path": path, "class": cls, "at": time.time(), "by": source,
                                       "age": max(0.0, time.time() - st.st_mtime)}
            self.stats["facts"] += 1
            self.deliver(Fact("changed", cls, path, source, time.time()))

    def _file_watch(self, path, cls, st, source, moved):
        if cls == "engine-record":
            if not self.w.watching(path):
                n = sum(1 for p, (c, _) in self.files.items() if c == "engine-record" and self.w.watching(p))
                if n >= RECORD_WATCHES:
                    self.problems["records"] = "more than %d engine records: those past it are covered by the " \
                                               "coverage pass alone" % RECORD_WATCHES
                else:
                    self._watch(path, file=True)
        elif cls == "nudge":
            self._watch(path, file=True)   # touched in place (utime): its directory says nothing of it
        elif cls in ("log", "host"):
            if source == "baseline" and time.time() - st.st_mtime > HOT_FOR:
                return
            if source in ("sweep", "repair") and path not in self.hot and not moved:
                return   # a pass's look at a quiet writer: it stays cold
            self.hot.pop(path, None)
            self.hot[path] = True
            while len(self.hot) > HOT_FILES:
                old, _ = self.hot.popitem(last=False)
                self.w.unwatch(old)
            self._watch(path, file=True)

    def _gone(self, path, source):
        held = self.files.pop(path, None)
        self.hot.pop(path, None)
        self.w.unwatch(path)
        if held is not None:
            self.stats["facts"] += 1
            self.deliver(Fact("gone", held[0], path, source, time.time()))

    # ------------------------------------------------ hints

    def dir_hint(self, path, name, source="os"):
        if self.waiting:
            self._parent_hint(path, name, source)
        d = self.dirs.get(path)
        if d is None:
            return
        if name is None:
            self.scan(path, source)
            return
        full = os.path.join(path, name)
        try:
            st = os.lstat(full)
        except FileNotFoundError:
            d.names.pop(name, None)
            self._removed(full, source)
            return
        except OSError:
            return
        d.names[name] = st.st_ino
        self._entry(path, name, stat_mod.S_ISDIR(st.st_mode), source)

    def file_hint(self, path, source="os"):
        held = self.files.get(path)
        if held is not None:
            self.observe(path, held[0], source)
            return
        parent, name = os.path.split(path)
        if parent in self.dirs:
            self.dir_hint(parent, name, source)

    def gone_hint(self, path):
        self._parent_hint(path, None, "os", gone=True)
        if path in self.dirs:
            kind = self.dirs[path].kind
            self.dirs[path].armed = False
            try:
                is_dir = stat_mod.S_ISDIR(os.stat(path).st_mode)
            except (FileNotFoundError, NotADirectoryError):
                self._drop_dir(path, "os")
                return
            except OSError as e:
                self._unreadable(path, e)
                return
            if is_dir:
                self._replace(path, kind, "os")   # replaced: the new one watched by path
            else:
                self._drop_dir(path, "os")
        elif path in self.files:
            self.hot.pop(path, None)
            self.observe(path, self.files[path][0], "os")

    def poke(self, body):
        path = body.get("path")
        if isinstance(path, str):
            self.file_hint(path, "poke")

    # ------------------------------------------------ recovery

    def overflow(self, why="overflow"):
        """Hints were lost: one repair, coalesced (the module docstring)."""
        self.stats["overflows"] += 1
        self.repair_gen += 1
        if self.repair_since is None:
            self.repair_since = {"since": time.time(), "why": why}
        if self.w.due(("repair",)) is None:
            self.w.call_at(max(time.monotonic() + REPAIR_SETTLE, self.last_repair + REPAIR_MIN), ("repair",))

    def repair(self):
        owed = self.repair_since or {"since": time.time(), "why": "overflow"}
        gen = self.repair_gen
        self.repairing = owed
        self.last_repair = time.monotonic()
        self.stats["repairs"] += 1
        self.on_state()
        try:
            self.rescan("repair")
            if self.hold_repair:
                time.sleep(self.hold_repair)
                self.hold_repair = 0.0
        finally:
            self.repairing = None
        if self.repair_gen == gen:
            self.repair_since = None
            self.problems.pop("overflow", None)
        elif self.w.due(("repair",)) is None:
            self.w.call_at(self.last_repair + REPAIR_MIN, ("repair",))   # the trailing one

    def rescan(self, source):
        """Everything tracked looked at again: each root, each directory
        (its identity and its listing), each file's key."""
        began = time.monotonic()
        self.problems = {}   # each one found again, or gone
        self.unreadable = set()
        self.pass_n = self.stats["passes"] + 1 if source == "sweep" else self.stats["passes"]
        for path, kind in list(self.wanted.items()):
            d = self.dirs.get(path)
            if d is None or d.ident is None:
                # arm tells a root not there (nothing) from one it cannot read (unreadable, a gap).
                self.dirs.pop(path, None)
                self.arm(path, kind, source)
            else:
                self._check_dir(path, kind, source)
        for path, held in list(self.files.items()):
            if path in self.files:
                self.observe(path, held[0], source)
        if source == "sweep":
            self.stats["passes"] += 1
        self.last_pass = {"at": time.time(), "ms": round((time.monotonic() - began) * 1000, 1), "by": source}

    def writer_pass(self, source="nudge"):
        """Known contents of the writer files alone (E6's second check, for
        them): each log and host file's stat key looked at, so an older
        copy's append that announced itself only by a touch of daemon/nudge
        is a fact. A file new since is its directory's hint already."""
        began = time.monotonic()
        n = 0
        for path, held in list(self.files.items()):
            if held[0] in ("log", "host") and path in self.files:
                self.observe(path, held[0], source)
                n += 1
        self.stats["writerPasses"] = self.stats.get("writerPasses", 0) + 1
        self.last_writer_pass = {"at": time.time(), "ms": round((time.monotonic() - began) * 1000, 1), "files": n}

    def unarmed(self):
        return sorted(p for p, d in self.dirs.items() if not d.armed and d.ident is not None)

    def coverage(self, extra=None):
        """("full" | "degraded", [why]); `extra`, the session layer's problems."""
        why = ["%s: %s" % (k, v) for k, v in sorted({**self.problems, **(extra or {})}.items())]
        if self.repair_since is not None or self.repairing is not None:
            r = self.repairing or self.repair_since
            why.insert(0, "repair in progress (%s)" % r["why"] if self.repairing else "repair owed (%s)" % r["why"])
        missing = [p for p in self.unarmed() if p not in self.wanted or self.dirs[p].ident is not None]
        if missing and not any(k in self.problems for k in ("descriptors", "watches", "unreadable", "watch")):
            why.append("%d director%s not watched" % (len(missing), "y" if len(missing) == 1 else "ies"))
        return ("degraded" if why else "full"), why


# ---------------------------------------------------------------- sessions


class Inc:
    """One process incarnation: a pid and the start its record names."""
    __slots__ = ("pid", "start", "state", "tries")

    def __init__(self, pid, start):
        self.pid, self.start, self.state, self.tries = pid, start, "running", 0


class Rec:
    """One engine record file: its last good reading, and whether it reads now."""
    __slots__ = ("rec", "torn", "unread", "sid", "key")

    def __init__(self):
        self.rec, self.torn, self.unread, self.sid, self.key = None, 0, False, None, None


def _pid_of(rec):
    pid = rec.get("pid")
    if type(pid) is int and pid > 0:
        return pid
    if isinstance(pid, str) and pid.isdigit() and int(pid) > 0:
        return int(pid)
    return None


def _key_of(rec):
    pid = _pid_of(rec) if rec is not None else None
    return (pid, rec.get("procStart")) if pid is not None else None


LIVE = ("running", "unconfirmed")


class Sessions:
    """The session layer's query interface (the module docstring): live(),
    presence(sid), holders(sid), generation, subscribe(fn). Kept by the
    waiter thread; every query takes the lock and returns copies.

    A fact costs O(that session) (E3): records are indexed by the session
    and the incarnation they name, and a fact recomputes the sessions its
    record named before and names now, nothing else."""

    def __init__(self, waiter, home, fd_budget=None):
        self.w = waiter
        self.home = home
        self.fd_budget = fd_budget
        self.lock = threading.Lock()
        self.records = {}     # path → Rec
        self.by_sid = {}      # session → {paths whose last good reading names it}
        self.incs = {}        # (pid, start) → Inc
        self.by_pid = {}      # pid → {(pid, start) of its incarnations}
        self.inc_paths = {}   # (pid, start) → {paths whose reading names it}
        self.owners = {}      # sessions dir → owners (None: the default's, every session)
        self.order = []       # sessions dirs in the registry's order
        self.generation = 0
        self._live = {}
        self.listeners = []
        self.record_listeners = []   # fn(sessions) when a record naming them changed, its presence or not
        self.rgen = 0                # moves with every record read or gone (peer_records' list)
        self._peers = (None, None)
        self.unwatched = set()   # pids of live incarnations with no exit watch: the pass checks them
        self.problems = {}
        self.gaps = lambda: False   # whether a sessions directory could not be read at its last look (Projection)
        self.stats = {"exits": 0, "unconfirmed": 0, "torn": 0, "missedExits": 0}
        self.pending = {}     # token → wall time its fact arrived, while it waits for a re-read

    # ------------------------------------------------ the registry

    def registry(self):
        """The engine's config dirs as registered now ({sessions dir: owners},
        in order), read whole; None when the registry cannot be read whole,
        for the last good one to stand: a registration that cannot be read
        is no evidence its sessions' records are gone."""
        where = os.path.join(self.home, sminos.CONFIG_DIRS)
        try:
            recorded, dirs = sminos._read_registry(where, whole=True)
            whole = True
        except OSError as e:
            # What reads is taken, the default always among it; what was held before
            # stands beside it until the registry reads whole again, for the sessions
            # whose registration did not read (one that read says where it is now).
            self.problems["registry"] = "the config dir registry could not be read whole: %s" % e
            recorded, dirs = sminos._read_registry(where)
            whole = False
        if whole:
            self.problems.pop("registry", None)
        out = collections.OrderedDict()
        for d, owners in dirs:
            out.setdefault(os.path.join(d, "sessions"), owners)
        if not whole:
            with self.lock:
                held = [(d, self.owners.get(d)) for d in self.order]
            for d, owners in held:
                if owners is None:
                    continue   # the default's, read always
                unresolved = frozenset(owners - set(recorded))
                if not unresolved:
                    continue
                if d not in out:
                    out[d] = unresolved
                elif out[d] is not None:
                    out[d] = frozenset(out[d] | unresolved)
        return out

    def set_registry(self, reg):
        """The sessions dirs to cover, as `reg` says."""
        with self.lock:
            changed = dict(reg) != self.owners or list(reg) != self.order
            self.owners, self.order = dict(reg), list(reg)
            if changed:
                self.rgen += 1   # peer_records' list speaks by the owners and their order: taken again
            sids = set(self.by_sid) | set(self._live)
        if changed:
            self._recompute(sids)
        return list(reg)

    # ------------------------------------------------ facts

    def on_fact(self, fact):
        if fact.kind == "gone":
            self._set(fact.path, None)
        else:
            self.read(fact.path)

    def _set(self, path, entry):
        """The record at `path` is `entry` now (None: gone): the indexes moved,
        and the sessions it named before and names now recomputed."""
        with self.lock:
            old = self.records.get(path)
            old_sid, old_key = (old.sid, old.key) if old is not None else (None, None)
            if entry is None:
                self.records.pop(path, None)
                self.pending.pop(("reread", path), None)
                new_sid = new_key = None
            else:
                self.records[path] = entry
                new_sid, new_key = entry.sid, entry.key
            if old_sid != new_sid:
                if old_sid is not None:
                    self.by_sid.get(old_sid, set()).discard(path)
                    if not self.by_sid.get(old_sid):
                        self.by_sid.pop(old_sid, None)
                if new_sid is not None:
                    self.by_sid.setdefault(new_sid, set()).add(path)
            if old_key != new_key:
                if old_key is not None:
                    self.inc_paths.get(old_key, set()).discard(path)
                if new_key is not None:
                    self.inc_paths.setdefault(new_key, set()).add(path)
            gone = [k for k in (old_key,) if k is not None and not self.inc_paths.get(k)]
            for k in gone:
                self.inc_paths.pop(k, None)
                self.incs.pop(k, None)
                keys = self.by_pid.get(k[0])
                if keys is not None:
                    keys.discard(k)
                    if not keys:
                        del self.by_pid[k[0]]
        if entry is None:
            self.w.cancel(("reread", path))
        sids = {s for s in (old_sid, new_sid) if s is not None}
        if entry is not None and entry.rec is not None and new_key is not None:
            sids |= self._incarnation(new_key)
        for k in gone:
            self._sync_pid(k[0])
        with self.lock:
            self.rgen += 1
        self._recompute(sids)
        for fn in list(self.record_listeners):
            fn(sids)

    def read(self, path):
        try:
            with open(path, "rb") as f:
                rec = json.loads(f.read())
            if not isinstance(rec, dict):
                raise ValueError("not an object")
        except FileNotFoundError:
            self._set(path, None)
            return
        except (OSError, ValueError):
            with self.lock:
                held = self.records.get(path)
                e = Rec()
                if held is not None:
                    e.rec, e.torn, e.sid, e.key = held.rec, held.torn, held.sid, held.key
                e.torn += 1
                self.stats["torn"] += 1
                if e.torn <= TORN_TRIES:
                    # Read again soon; meanwhile its last good reading stands (none: it names no one).
                    self.pending.setdefault(("reread", path), time.time())
                    self.w.call_at(time.monotonic() + TORN_FIRST * (2 ** (e.torn - 1)), ("reread", path))
                    e.unread = e.rec is None
                else:
                    # As today's reader: an unreadable record names no one, and is uncertain
                    # (presence), never an absence; each pass reads it again.
                    e.rec, e.unread, e.sid, e.key = None, True, None, None
                    self.pending.pop(("reread", path), None)
            self._set(path, e)
            return
        e = Rec()
        e.rec, e.sid, e.key = rec, rec.get("sessionId") if isinstance(rec.get("sessionId"), str) else None, \
            _key_of(rec)
        with self.lock:
            self.pending.pop(("reread", path), None)
        self.w.cancel(("reread", path))
        self._set(path, e)

    def _watch_pid(self, pid):
        """True: watched; False: the pid is gone; None: no watch could be had
        (the descriptor budget, or an error), the pass checks it instead."""
        if self.w.watching_pid(pid):
            return True
        if self.fd_budget is not None and not self.w.files_need_watch:
            c = self.w.counts()   # Linux: a pidfd is a descriptor
            if c["pids"] >= self.fd_budget:
                self.problems["pids"] = "descriptor budget (%d) reached: some exits are found by the pass alone" \
                    % self.fd_budget
                return None
        try:
            return self.w.watch_pid(pid)
        except OSError as e:
            self.problems["pids"] = "process %d not watched: %s" % (pid, e.strerror or e)
            return None

    def _incarnation(self, key):
        """The incarnation a record names, its identity established: when it
        is new, and again when it had ended or was another process (a pid
        reused, its record rewritten: with no start recorded, the key is the
        same)."""
        pid, start = key
        with self.lock:
            inc = self.incs.get(key)
            if inc is not None and inc.state in LIVE:
                return set()
            if inc is None:
                inc = self.incs[key] = Inc(pid, start)
                self.by_pid.setdefault(pid, set()).add(key)
            before = inc.state
        # The watch before the reading: an exit after it is a hint, one before it is in the reading.
        watched = self._watch_pid(pid)
        state = waiter_mod.process_state(pid)
        alive = watched is not False and state not in ("gone", "zombie") and sminos.pid_alive(pid) \
            and sminos.same_process({"pid": pid, "procStart": start}, fresh=True)
        with self.lock:
            inc.state = "running" if alive else ("exited" if watched is False or state in ("gone", "zombie")
                                                 else "stale")
            # Every session a record of this incarnation names moves with it, not only the one read.
            sids = {self.records[p].sid for p in self.inc_paths.get(key, ()) if p in self.records} \
                if inc.state != before else set()
        self._sync_pid(pid)
        return {s for s in sids if s is not None}

    def _sync_pid(self, pid):
        """The pid watched while an incarnation on it may run, and not after."""
        with self.lock:
            live = any(self.incs[k].state in LIVE for k in self.by_pid.get(pid, ()))
        if live:
            if not self.w.watching_pid(pid):
                if self._watch_pid(pid) is None:
                    self.unwatched.add(pid)
                    return
            self.unwatched.discard(pid)
        else:
            self.unwatched.discard(pid)
            if self.w.watching_pid(pid):
                self.w.unwatch_pid(pid)
        if not self.unwatched:
            self.problems.pop("pids", None)

    def pid_exit(self, pid, source="os"):
        """A watched pid exited (or its re-check fell due, or the pass checks
        it): each incarnation on it read again before anything is concluded
        (E2). The exit hint is the kernel's for the process the incarnation
        was verified to be: the pid gone, a zombie, or another process now
        ends it. One still running as it was is `unconfirmed` and read again."""
        with self.lock:
            incs = [self.incs[k] for k in self.by_pid.get(pid, ()) if self.incs[k].state in LIVE]
        if source == "os":
            self.stats["exits"] += 1
        changed = set()
        for inc in incs:
            state = waiter_mod.process_state(pid)
            still = state not in ("gone", "zombie") and sminos.pid_alive(pid) \
                and sminos.same_process({"pid": pid, "procStart": inc.start}, fresh=True)
            with self.lock:
                if still and source == "sweep" and inc.state == "running":
                    continue   # the pass's check: running, as it was
                if still:
                    if inc.state != "unconfirmed":
                        self.stats["unconfirmed"] += 1
                        changed.add((inc.pid, inc.start))
                    inc.state, inc.tries = "unconfirmed", inc.tries + 1
                    self.pending.setdefault(("pidcheck", pid), time.time())
                    self.w.call_at(time.monotonic() + min(SWEEP_EVERY, PID_FIRST * (2 ** (inc.tries - 1))),
                                   ("pidcheck", pid))
                else:
                    if source == "sweep":
                        self.stats["missedExits"] += 1
                    inc.state = "exited"
                    changed.add((inc.pid, inc.start))
        with self.lock:
            if not any(self.incs[k].state == "unconfirmed" for k in self.by_pid.get(pid, ())):
                self.pending.pop(("pidcheck", pid), None)
            sids = {self.records[p].sid for k in changed for p in self.inc_paths.get(k, ()) if p in self.records}
        if changed:
            self._sync_pid(pid)
            self._recompute({s for s in sids if s is not None})

    def revalidate(self):
        """The coverage pass's check: every incarnation thought running (an
        exit no hint said), a watch had again where none could be, and every
        record that would not read, read again whatever its key."""
        with self.lock:
            pids = sorted({i.pid for i in self.incs.values() if i.state in LIVE})
            unread = sorted(p for p, r in self.records.items() if r.unread)
        for pid in pids:
            self.pid_exit(pid, source="sweep")
        for pid in sorted(self.unwatched):
            self._sync_pid(pid)
        for path in unread:
            self.read(path)

    # ------------------------------------------------ presence

    def _winner(self, sid):
        """The record live() gives `sid`, as today's reader picks it: each dir
        in the registry's order, its records in name order, the newest
        updatedAt of those whose process runs, a spare's left out."""
        best = None
        rank = {d: i for i, d in enumerate(self.order)}
        for path in sorted(self.by_sid.get(sid, ()), key=lambda p: (rank.get(os.path.dirname(p), len(rank)), p)):
            d = os.path.dirname(path)
            if d not in rank:
                continue
            r = self.records.get(path)
            rec = r.rec if r is not None else None
            if rec is None or not sminos.speaks_for(self.owners.get(d), rec) or sminos.engine_spare(rec):
                continue
            inc = self.incs.get(r.key) if r.key is not None else None
            if inc is None or inc.state not in LIVE:
                continue
            if best is None or (rec.get("updatedAt") or 0) > (best.get("updatedAt") or 0):
                best = rec
        return best

    def _recompute(self, sids):
        with self.lock:
            changed = []
            for sid in sorted(sids):
                rec = self._winner(sid)
                if rec != self._live.get(sid):
                    changed.append(sid)
                    if rec is None:
                        self._live.pop(sid, None)
                    else:
                        self._live[sid] = rec
            if changed:
                self.generation += 1
            listeners = list(self.listeners)
        for sid in changed:
            for fn in listeners:
                fn(sid)

    def live(self):
        """{session: record}: the record of every session whose process runs, a
        spare's left out, the newest (updatedAt) of a session with two (as
        a reader of every record answers)."""
        with self.lock:
            return dict(self._live)

    def live_of(self, sids):
        """live()'s answer for `sids` alone: {session: record} of those whose
        process runs (a fact's sessions, with no copy of the whole map)."""
        with self.lock:
            return {sid: self._live[sid] for sid in sids if sid in self._live}

    def holders(self, sid):
        """[(pid, recorded start, state)] of every incarnation whose record names `sid`."""
        with self.lock:
            out = set()
            for p in self.by_sid.get(sid, ()):
                r = self.records.get(p)
                inc = self.incs.get(r.key) if r is not None and r.key is not None else None
                if inc is not None:
                    out.add((inc.pid, inc.start, inc.state))
            return sorted(out)

    def presence(self, sid):
        """Three answers M3's effect boundary keeps apart (E2): "running";
        "absent", only on positive evidence (its record removed, or every
        process that held it exited); "uncertain" while a record that may
        name it cannot be read (torn, or unreadable past its re-reads,
        which live() then leaves out as today's reader does), an exit is
        not yet confirmed, or a sessions directory or the registry could
        not be read whole at its last look.
        Unreadable is never absent."""
        with self.lock:
            if sid in self._live:
                return "running"
            if self.problems.get("registry") or self.gaps() or any(r.unread for r in self.records.values()):
                return "uncertain"
            for p in self.by_sid.get(sid, ()):
                r = self.records.get(p)
                if r is None:
                    continue
                if r.torn:
                    return "uncertain"
                inc = self.incs.get(r.key) if r.key is not None else None
                if inc is not None and inc.state == "unconfirmed":
                    return "uncertain"
            return "absent"

    def peer_records(self):
        """(records, unread names) as sminos.peer_records reads them from the
        files: every record that reads, in the registry's order and each
        directory's name order, that speaks for its directory's sessions and
        is no spare; a torn one by its last good reading while its re-reads
        last (TORN_TRIES); the names of those that do not read. `daemon run`
        gives it to sminos (sminos.PEER_RECORDS) in place of a read of every
        file at each pass. Kept while no record moved (`rgen`)."""
        with self.lock:
            if self._peers[0] == self.rgen:
                return self._peers[1]
            rank = {d: i for i, d in enumerate(self.order)}
            recs, unread = [], []
            for path in sorted(self.records, key=lambda p: (rank.get(os.path.dirname(p), len(rank)),
                                                            os.path.basename(p))):
                d = os.path.dirname(path)
                if d not in rank:
                    continue
                r = self.records[path]
                if r.unread or r.rec is None:
                    unread.append(os.path.basename(path))
                    continue
                if sminos.speaks_for(self.owners.get(d), r.rec) and not sminos.engine_spare(r.rec):
                    recs.append(r.rec)
            self._peers = (self.rgen, (recs, unread))
            return self._peers[1]

    def subscribe(self, fn):
        """fn(session) on the waiter thread when its presence fact changed."""
        with self.lock:
            self.listeners.append(fn)

    def counts(self):
        with self.lock:
            states = collections.Counter(i.state for i in self.incs.values())
            return {"live": len(self._live), "records": len(self.records), "incarnations": dict(states)}


# ---------------------------------------------------------------- the thread


def status_path(home=None):
    return os.path.join(home or sminos.root(), "daemon", "waiter.json")


def _write_json(path, data):
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class Blind(waiter_mod._Base):
    """The waiter thread's stand-in for a kernel waiter that could not be
    had (its kqueue, epoll or inotify instance refused: a descriptor or
    instance limit): deadlines, the wake and readers (the poke socket) by
    poll(2), and every watch refused as an OSError, which coverage takes as
    a gap. The projection then runs on its coverage pass alone, every
    BLIND_EVERY, and asks for a kernel waiter again after each pass
    (Projection.recovered)."""
    kind = waiter_mod.KIND
    files_need_watch = False

    def __init__(self, why):
        super().__init__()
        self.why = why
        self._readers = {}   # fd → token

    def _refused(self, path):
        raise OSError(errno.ENOSYS, "no kernel waiter (%s)" % self.why, path)

    def watch_dir(self, path):
        self._refused(path)

    def watch_file(self, path):
        self._refused(path)

    def watch_own_file(self, path):
        self._refused(path)

    def watching(self, path):
        return False

    def unwatch(self, path):
        pass

    def watch_pid(self, pid):
        self._refused("pid %s" % pid)

    def unwatch_pid(self, pid):
        pass

    def watching_pid(self, pid):
        return False

    def pids(self):
        return set()

    def add_reader(self, fd, token):
        self._readers[fd] = token

    def remove_reader(self, fd):
        self._readers.pop(fd, None)

    def counts(self):
        return {"dirs": 0, "files": 0, "pids": 0}

    def watches(self):
        return 0

    def limits(self):
        return {}

    def wait(self, timeout=None):
        poller = select.poll()
        poller.register(self._wake_r, select.POLLIN)
        for fd in self._readers:
            poller.register(fd, select.POLLIN)
        t = self._timeout(timeout)
        out = []
        for fd, _ in poller.poll(None if t is None else t * 1000):
            if fd == self._wake_r:
                out += self._drain_wake()
            elif fd in self._readers:
                out.append(("read", self._readers[fd], None))
        return out + self._fired()

    def close(self):
        self._close_wake()


class Projection(threading.Thread):
    """`daemon run`'s waiter thread (the module docstring). `start()`, then
    `stop()`. Never raises into its caller: a failure is in the status
    file and daemon.log (`failed`). A kernel waiter that cannot be had at
    the setup is no failure: the thread runs on Blind, its coverage
    degraded (`blind` says why), until `recovered` says one can be had."""

    def __init__(self, home=None, sweep_every=None, inject=None, trace=None, fd_budget=None, log=None,
                 listener="run", status=True):
        super().__init__(name="waiter", daemon=True)
        self.listener_name = listener   # the poke socket's name: `run` for daemon run's, `uplink` for its own (feed)
        self.writes_status = status     # daemon/waiter.json is daemon run's: a projection of the uplink's writes none
        self.taps = []                  # fn(fact), on this thread, for every fact (sminos_feed's touches)
        self.nudge_taps = []            # fn(project id or None), on this thread, for each nudge poke (sminos_feed)
        self.delivered_taps = []        # fn(project id), on this thread, for each poke of a delivery record (sminos_feed)
        self.inject_hooks = {}          # the inject hook's other cases, by name: fn(seconds) (sminos_feed's feed-gap)
        self.home = os.path.abspath(home or sminos.root())
        self.sweep_every = sweep_every or _env_seconds("SMINOS_SWEEP_EVERY", SWEEP_EVERY)
        self.inject = os.environ.get("SMINOS_WAITER_INJECT") == "1" if inject is None else inject
        self.trace_path = os.environ.get("SMINOS_WAITER_TRACE") if trace is None else trace
        self.fd_budget = fd_budget
        self.log = log or (lambda line: None)
        self.epoch = uuid.uuid4().hex
        self.started_at = time.time()
        self.ready = threading.Event()
        self.stopping = False
        self.failed = None
        self.blind = None          # why the kernel waiter could not be had: running on Blind (or no inotify instance)
        self.recovered = False     # while blind: a kernel waiter can be had now (the loop restarts in place onto it)
        self.w = None
        self.listener = None
        self.coverage = None
        self.sessions = None
        self.pokes = {"received": 0, "dropped": 0, "listening": False, "why": ""}
        self.drop_pokes_until = 0.0
        self.loop = {}             # sminos_loop.Loop's figures, set from its thread (written with the next report)
        self.logs = members_mod.Logs(self.home)   # the member layer: this thread notes, the loop's folds
        self.owner = None          # fn(item), any thread's call: `daemon run`'s loop told of a fact (sminos_loop)
        self.nudge_poked = False   # a nudge poke of this version came since the last touch was judged
        self._said = None
        self._trace = None
        self.lock = threading.Lock()
        self.status_lock = threading.Lock()   # the status file's write, from this thread or the loop's (not_ready)
        # Other processes whose exit is a fact for the loop (a Task Board surface's, M5): the loop asks for the
        # set (watch_pids, any thread), this thread watches them; each exit is told as ("pid-exit", pid).
        self.pids_wanted = set()
        self.pids_watched = set()
        self.pids_told = set()     # wanted pids whose exit was told: not armed again while still wanted
        self.barriers = []         # tokens asked of `barrier`, told once every hint the kernel holds is read

    # ------------------------------------------------ setup

    def _kernel_waiter(self):
        """A kernel waiter, or the OSError that refused it."""
        if self.inject and os.path.exists(os.path.join(self.home, "daemon", INJECT_NO_WAITER)):
            raise OSError(errno.EMFILE, "injected: no kernel waiter")
        return waiter_mod.Waiter()

    def _setup(self):
        try:
            self.w = self._kernel_waiter()
            if getattr(self.w, "init_error", None):   # Linux: no inotify instance, so every watch is refused
                self.blind = "no inotify instance: %s" % os.strerror(self.w.init_error)
        except OSError as e:
            self.blind = repr(e)
            self.w = Blind(self.blind)
        if self.blind:
            self.sweep_every = min(self.sweep_every, BLIND_EVERY)
            self.log("waiter: no kernel waiter (%s): coverage degraded, its pass every %gs, until one can be had"
                     % (self.blind, self.sweep_every))
        self.sessions = Sessions(self.w, self.home, fd_budget=self.fd_budget)
        self.coverage = Coverage(self.w, self.home, self._fact, fd_budget=self.fd_budget,
                                 on_state=lambda: self._status(force=True))
        self.sessions.gaps = lambda: self.coverage.gaps("sessions")
        try:
            self.listener = poke.Listener(self.listener_name, root=self.home)
            self.w.add_reader(self.listener.fileno(), "poke")
            self.pokes["listening"] = True
        except OSError as e:
            self.pokes["why"] = str(e)
        if self.trace_path:
            self._trace = open(self.trace_path, "a", buffering=1)
        self.coverage.arm(self.home, "home")
        self.coverage.set_engine(self.sessions.set_registry(self.sessions.registry()))
        self.w.call_at(time.monotonic() + self.sweep_every, ("sweep",))
        self.ready.set()   # before the status it writes: a not_ready of the loop's after it writes nothing
        self._status(force=True)

    def run(self):
        try:
            self._setup()
            while not self.stopping:
                for h in self.w.wait(None):
                    if self.stopping:
                        break
                    try:
                        self._route(h)
                    except Exception as e:  # noqa: BLE001 — one hint's failure is not the waiter's
                        self.log("waiter: %r on %r" % (e, h[:2]))
                if self.pids_wanted - self.pids_told != self.pids_watched:
                    self._pids()
                if self.barriers:
                    self._barrier()
                self._status()
        except Exception as e:  # noqa: BLE001
            self.failed = repr(e)
            try:
                self.log("waiter stopped: %r" % e)
                self._status(force=True)
            except Exception:  # noqa: BLE001 — whatever the report meets, the loop must hear of the failure
                pass
            finally:
                self.ready.set()
        finally:
            if self.listener is not None:
                self.listener.close()
            if self._trace is not None:
                self._trace.close()
            if self.w is not None:
                self.w.close()

    def stop(self, timeout=5.0):
        self.stopping = True
        if self.w is not None:
            self.w.wake()
        if self.is_alive():
            self.join(timeout)

    def barrier(self, token):
        """Any thread: `("barrier", token, coverage)` told to the owner once
        every hint the kernel held at this call is read and routed — every
        watched write and every poke made before it is a fact before the
        barrier, since the kernel queues a hint within the write's own call
        (the thin CLI's freshness, sminos_executor). `coverage` is "full"
        or "degraded" at that moment: a degraded one may have lost hints."""
        with self.lock:
            self.barriers.append(token)
        if self.w is not None:
            self.w.wake()

    def _barrier(self):
        with self.lock:
            tokens, self.barriers = self.barriers, []
        for _ in range(64):   # a writer faster than this reads is no reason to answer never
            hints = self.w.wait(0)
            if not hints:
                break
            for h in hints:
                try:
                    self._route(h)
                except Exception as e:  # noqa: BLE001 — one hint's failure is not the waiter's
                    self.log("waiter: %r on %r" % (e, h[:2]))
        state, _why = self.coverage_now()
        for token in tokens:
            self._tell(("barrier", token, state))

    def watch_pids(self, pids):
        """Any thread: the processes (not sessions) whose exit the loop is to be told of, as a whole set."""
        with self.lock:
            self.pids_wanted = set(pids)
        if self.w is not None:
            self.w.wake()

    def _pids(self):
        """This thread: the wanted exit watches armed, the unwanted let go; one already gone told at once."""
        with self.lock:
            wanted = set(self.pids_wanted)
        self.pids_told &= wanted
        for pid in wanted - self.pids_watched - self.pids_told:
            try:
                armed = self.w.watch_pid(pid)
            except OSError:
                armed = None   # none to be had: the loop's own pass finds the exit
            if armed:
                self.pids_watched.add(pid)
            elif armed is False:
                self.pids_told.add(pid)
                self._tell(("pid-exit", pid))
        for pid in self.pids_watched - wanted:
            self.pids_watched.discard(pid)
            if not (self.sessions is not None and self.sessions.by_pid.get(pid)):
                self.w.unwatch_pid(pid)

    # ------------------------------------------------ routing

    def _route(self, h):
        kind, a, b = h
        cov = self.coverage
        if kind == "dir":
            cov.dir_hint(a, b)
        elif kind == "file":
            cov.file_hint(a)
        elif kind == "gone":
            cov.gone_hint(a)
        elif kind == "pid":
            if a in self.pids_watched:
                self.pids_watched.discard(a)
                self.pids_told.add(a)
                self._tell(("pid-exit", a))
            self.sessions.pid_exit(a)
        elif kind == "overflow":
            cov.overflow()
        elif kind == "read" and a == "poke":
            for body in self.listener.receive():
                self._poke(body)
        elif kind == "timer":
            self._timer(a)

    def _timer(self, token):
        if token == ("sweep",):
            try:
                self.sweep()
                self.coverage.problems.pop("pass", None)
            except Exception as e:  # noqa: BLE001 — the next pass is due whatever this one met
                self.coverage.problems["pass"] = "the last coverage pass failed: %r" % e
                raise
            finally:
                self.w.call_at(time.monotonic() + self.sweep_every, ("sweep",))
        elif token == ("repair",):
            self.coverage.repair()
        elif token[0] == "racy":
            if token[1] in self.coverage.files:
                self.coverage.observe(token[1], self.coverage.files[token[1]][0], "racy")
        elif token[0] == "reread":
            self.sessions.read(token[1])
        elif token[0] == "pidcheck":
            self.sessions.pid_exit(token[1], source="check")
        elif token == ("nudge",):
            self._nudge_judged()
        elif token == ("nudge-pass",):
            self._writer_pass()
        elif token == ("status",):
            pass   # _status runs after every batch

    def sweep(self):
        """The coverage pass (E6); while blind, a kernel waiter asked for
        again after it."""
        self.coverage.set_engine(self.sessions.set_registry(self.sessions.registry()))
        self.coverage.rescan("sweep")
        self.sessions.revalidate()
        if self.blind and not self.recovered:
            self._try_kernel()
        self._status(force=True)

    def _try_kernel(self):
        try:
            w = self._kernel_waiter()
        except OSError:
            return
        ok = not getattr(w, "init_error", None)
        w.close()
        if ok:
            self.recovered = True
            self.log("waiter: a kernel waiter can be had again (it was refused: %s)" % self.blind)

    def _poke(self, body):
        if body.get("kind") == "inject":
            if self.inject:
                self._inject(body)
            return
        if time.monotonic() < self.drop_pokes_until:
            self.pokes["dropped"] += 1
            return
        self.pokes["received"] += 1
        if body.get("kind") == "nudge":
            self.nudge_poked = True
            project = body.get("project")
            project = project if isinstance(project, str) else None
            self._tell(("nudge", "poke", project))
            for tap in self.nudge_taps:
                try:
                    tap(project)
                except Exception as e:  # noqa: BLE001 — a tap's failure is not the waiter's
                    self.log("waiter: a nudge tap failed: %r" % (e,))
        if body.get("kind") == "delivered" and isinstance(body.get("project"), str):
            # A delivery record is no input of the projection's: told to the feed alone, its file never watched.
            for tap in self.delivered_taps:
                try:
                    tap(body["project"])
                except Exception as e:  # noqa: BLE001 — a tap's failure is not the waiter's
                    self.log("waiter: a delivery tap failed: %r" % (e,))
            return
        self.coverage.poke(body)

    def _tell(self, item):
        if self.owner is not None:
            self.owner(item)

    def _nudged(self):
        """daemon/nudge touched: a writer pass unless a poke of this version
        accounts for the touch (judged NUDGE_MATCH later, the poke following
        its touch), at most every NUDGE_PASS_MIN with a trailing one."""
        self._tell(("nudge", "touch", None))
        if self.w.due(("nudge",)) is None:
            self.w.call_at(time.monotonic() + NUDGE_MATCH, ("nudge",))

    def _nudge_judged(self):
        if self.nudge_poked:
            self.nudge_poked = False
            return
        last = (self.coverage.last_writer_pass or {}).get("mono", 0.0)
        if time.monotonic() - last < NUDGE_PASS_MIN:
            if self.w.due(("nudge-pass",)) is None:
                self.w.call_at(last + NUDGE_PASS_MIN, ("nudge-pass",))
            return
        self._writer_pass()

    def _writer_pass(self):
        self.coverage.writer_pass()
        self.coverage.last_writer_pass["mono"] = time.monotonic()

    def _inject(self, body):
        """The test and bench hook (SMINOS_WAITER_INJECT=1 in the daemon's
        environment): what cannot be made to happen on demand."""
        what = body.get("what")
        seconds = float(body.get("seconds") or 0)
        if what == "overflow":
            self.coverage.overflow("injected overflow")
        elif what == "drop-pokes":
            self.drop_pokes_until = time.monotonic() + seconds
        elif what == "deaf":
            self.w.inject_deaf(seconds)
        elif what == "hold-repair":
            self.coverage.hold_repair = seconds
        elif what == "sweep":
            self.sweep()
        elif what in self.inject_hooks:
            self.inject_hooks[what](seconds)

    def _fact(self, fact):
        if fact.cls == "log":
            self.logs.note(fact.path, fact.kind)
        elif fact.cls == "engine-record":
            self.sessions.on_fact(fact)
        elif fact.cls == "config-dir":
            self.coverage.set_engine(self.sessions.set_registry(self.sessions.registry()))
        # The taps after the fact is noted: a consumer a tap wakes (the uplink's own projection, sminos_feed.Local)
        # drains what the fact noted before it acts on the tap's touch.
        for tap in self.taps:
            try:
                tap(fact)
            except Exception as e:  # noqa: BLE001 — a tap's failure is not the waiter's
                self.log("waiter: a tap failed on %r: %r" % (fact.path, e))
        if fact.cls == "nudge":
            if fact.kind == "changed" and fact.source not in ("baseline",):
                self._nudged()
        elif fact.cls != "engine-record":
            self._tell(("fact", fact))   # the engine's records reach the loop by the session layer's listeners
        if self._trace is not None:
            row = {"at": fact.at, "kind": fact.kind, "class": fact.cls, "path": fact.path, "source": fact.source}
            if fact.source in ("sweep", "repair"):
                row["pass"] = self.coverage.pass_n
            self._trace.write(json.dumps(row) + "\n")

    # ------------------------------------------------ status

    def coverage_now(self):
        """("full" | "degraded", [why]): the coverage's own, and first why the kernel waiter is missing, or the
        setup not done."""
        if not self.ready.is_set():
            # `coverage` is assigned before the setup's scan, so only `ready` says the baseline is done.
            return "degraded", self._not_ready_why()
        cov, why = self.coverage.coverage(self.sessions.problems)
        if self.blind:
            cov, why = "degraded", ["the waiter failed: %s; its coverage pass runs every %gs" % (
                self.blind, self.sweep_every)] + list(why)
        return cov, why

    def _not_ready_why(self):
        why = ["the waiter is not ready (its setup runs)"]
        if self.blind:
            why.append("the waiter failed: %s" % self.blind)
        return why

    def _not_ready_report(self):
        """The status file's body while the setup runs, built from any thread: none of the tables the waiter
        thread is filling (the coverage's directories, the kernel waiter's descriptors, the sessions) is read."""
        with self.lock:
            loop = dict(self.loop)
        return {"v": STATUS_V, "pid": os.getpid(), "epoch": self.epoch, "started": self.started_at,
                "updated": time.time(), "waiter": waiter_mod.KIND, "coverage": "degraded",
                "why": self._not_ready_why(), "oldestPending": None, "watches": {}, "limits": {"nofile": _nofile()},
                "pass": None, "sweepEvery": self.sweep_every, "pokes": {}, "facts": {}, "lastRecovered": None,
                "sessions": {}, "loop": loop}

    def report(self):
        """The status file's body (`daemon status` prints it)."""
        cov, why = self.coverage_now()
        if self.failed:
            cov, why = "degraded", ["the waiter stopped: %s" % self.failed]
        pending = dict(self.sessions.pending) if self.sessions else {}
        oldest = min(pending.values()) if pending else None
        if self.coverage and self.coverage.repair_since:
            oldest = min(x for x in (oldest, self.coverage.repair_since["since"]) if x is not None)
        limits = {"nofile": _nofile()}
        if self.w is not None:
            limits.update(self.w.limits())
        with self.lock:
            loop = dict(self.loop)
        return {"v": STATUS_V, "pid": os.getpid(), "epoch": self.epoch, "started": self.started_at,
                "updated": time.time(), "waiter": waiter_mod.KIND, "coverage": cov, "why": why,
                "oldestPending": oldest if oldest is not None and time.time() - oldest >= PENDING_SAYS else None,
                "watches": self.w.counts() if self.w else {}, "limits": limits,
                "pass": self.coverage.last_pass if self.coverage else None, "sweepEvery": self.sweep_every,
                "pokes": dict(self.pokes), "facts": dict(self.coverage.stats) if self.coverage else {},
                "lastRecovered": self.coverage.last_recovered if self.coverage else None,
                "sessions": {**self.sessions.counts(), **self.sessions.stats} if self.sessions else {},
                "loop": loop}

    def _meaning(self):
        cov, why = self.coverage_now()
        pending = list(self.sessions.pending.values()) if self.sessions else []
        if self.coverage and self.coverage.repair_since:
            pending.append(self.coverage.repair_since["since"])
        oldest = min(pending) if pending else None
        if oldest is not None and time.time() - oldest < PENDING_SAYS:
            self.w.call_at(time.monotonic() + PENDING_SAYS, ("status",))   # said once it is that old
            oldest = None
        with self.lock:
            loop = _loop_meaning(self.loop)
        return (cov, tuple(why), oldest, self.failed, loop)

    def _status(self, force=False):
        """The status file written when what it says changed in meaning (or
        `force`: start, each pass, a stop); the meaning is cheap to read
        after every batch, the body is built only to be written."""
        if not self.writes_status:
            return
        meaning = self._meaning()
        if not force and meaning == self._said:
            return
        self._said = meaning
        self._write_status()

    def _write_status(self, unless_ready=False):
        with self.status_lock:
            if unless_ready and self.ready.is_set():
                return
            body = self._not_ready_report() if unless_ready else self.report()
            try:
                _write_json(status_path(self.home), body)
            except OSError as e:
                self.log("waiter: daemon/waiter.json could not be written: %s" % e)

    def not_ready(self):
        """The loop's thread, when the setup has run READY_WAIT: the status file says the waiter is not ready
        (degraded), unless it became ready meanwhile."""
        if self.writes_status:
            self._write_status(unless_ready=True)

    def note_loop(self, figures):
        """From the loop's thread (sminos_loop): its figures, and the file again when their meaning moved."""
        with self.lock:
            new = _loop_meaning(figures) != _loop_meaning(self.loop)
            self.loop = figures
        if new and self.w is not None:
            self.w.wake()   # the waiter reads the meaning again after the batch the wake ends (never its heap from here)


def _loop_meaning(figures):
    """What of the loop's figures rewrites the status file: started, and what is
    left owed (the counters move with every batch and are written with it)."""
    return (figures.get("startMs") is not None, figures.get("pending"), figures.get("lingering"),
            (figures.get("deliveries") or {}).get("failed"))


def _nofile():
    try:
        import resource
        return resource.getrlimit(resource.RLIMIT_NOFILE)[0]
    except (ImportError, OSError, ValueError):
        return None


def send_inject(what, seconds=None, root=None):
    """The test and bench hook's datagram to a `daemon run` started with
    SMINOS_WAITER_INJECT=1 (Projection._inject)."""
    poke.send("inject", root=root, what=what, seconds=seconds)


# ---------------------------------------------------------------- equivalence


def presence_view(live):
    """{session: (pid, the record's presence fields)}: what a presence comparison with a reader of every
    record (the tests' `engine_records.Records.scan`) holds equal."""
    import sminos_plane as plane
    return {sid: (rec.get("pid"), plane.record_body(rec)) for sid, rec in live.items()}
