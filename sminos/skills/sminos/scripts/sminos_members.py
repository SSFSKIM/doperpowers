"""sminos_members — the projection's member layer: per-writer cursors over
every project's log, each session's row folded from them, and the member
rows, addresses, bindings and departures read from those rows (E1, E3 and
E4 of docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md, its
M2). Nothing reads it for an effect yet: `daemon run`'s tick still draws
every member from `sminos.view_of`, and `Shadow` compares the two.

**Cursors (E3).** Each writer file of a project's `log/` has a cursor: its
stat key, the bytes folded (through the last newline), a guard (the bytes
just before that point) and a provisional tail (a last line with no
newline that parses, which today's reader takes too). A file that grew
with its first bytes, guard and tail intact (and its birth time, where
the system keeps one), its appended seqs above its writers' last, is read
from the cursor on: only what was appended. Any other change — another
inode, a shrink, the same size under a moved mtime, a guard or tail that
differs, a fact that said the file was removed — is a reset: the file is
read whole and only the sessions it held before or holds now are folded
again. Writers only append; a rewrite in place that grew and kept both
guards is not seen until the file's next reset (or the next start); nor is
one that kept the stat key itself (the same size within one tick of the
clock: T4's racy key), which today's reader, keyed the same, misses too. A
file that is gone holds nothing; one that cannot be read keeps what it
held (unreadable is never absent, E2), and is read again at each drain
until it reads.

**Rows.** A session's row is `sminos._projection`'s row of it, folded from
its own events alone (`sminos.projection_step` moves one session's row and
nothing else): its lifecycle events from every file, each writer's in seq
order, merged as `sminos._merge` merges the whole log: by rank (the
highest ts of its writer up to it, over every event of the writer) and
writer, which places an event where that merge does even where a
writer's clock went back. An appended event that sorts after every event
the session holds (a later (rank, writer), a higher seq of its writer) is
folded on; any other — a late
import, a release that waited for its writer's head, an earlier ts on
another writer — folds that session again from its events. Cross-writer
append order is never assumed. The whole-log step (`projection_finish`:
`continues`, `status`) is kept per session as its inputs move. Each
project's rows are an `Info`, a dict in the log's order of first
appearance (the order today's projection has) that keeps its thread index
(`sminos.thread_sessions` reads it). Ranks are kept per file: a writer
whose events span two files, its clock gone back, is the one shape whose
order could differ.

**Threads.** `note(path, kind)` is the waiter thread's (any thread's): it
only records a path to read. Everything else runs on one owner thread,
the one that owns sminos's caches (the tick's in `daemon run`): `drain`
folds what was noted, `sync(project)` re-reads a project's files by stat
key (fresh against writes nobody announced), and the queries assemble
member rows with today's rule (`sminos.view_parts`) from these rows and
this machine's seats and sessions read on that thread. A query's answer
stays valid until the owner's next drain.

**Queries** (`Members`, for M3's duties, M4's uplink and M6's CLI):
`view(project)` (members, seat rows, retired, ended, info, generation),
`members`, `member(project, sid)`, `match_members` (sminos's rule over
these rows), `addresses(project)`, `bindings(sid)`, `here(project)` and
`departures(project)` (the plane's tombstones), `generation(project)` and
`subscribe(fn)`.
"""

import collections
import heapq
import os
import threading
import time

import sminos

GUARD = 32               # the bytes before a cursor checked at each append: a rewrite in place is a reset
HEAD = 512               # and the file's first bytes (its first event, most often whole)
SHADOW_EVERY = 10.0      # the member shadow's comparison, at most this often
SHADOW_FULL = 300.0      # and every project's, info included, this often
AGE_FIELDS = ("state_age", "active_age", "charge_age", "summary_age")


def _row_creating(e, sid):
    """Whether an event makes its session a row in _projection (every
    lifecycle kind does, but another writer's `channels`)."""
    return e["kind"] != "channels" or sminos.writer_session(e["writer"]) == sid


def _wanted(e):
    sid = e.get("session")
    return e["kind"] in sminos.LIFECYCLE and isinstance(sid, str) and bool(sid)


def _parse(data):
    """The events of whole lines `data` (bytes), as today's reader parses a
    file opened as text: universal newlines, undecodable bytes replaced."""
    out = []
    text = data.decode("utf-8", "replace")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    for line in text.split("\n"):
        if line.strip():
            e = sminos.parse_event(line)
            if e is not None:
                out.append(e)
    return out


class Cursor:
    """One writer file's cursor (the module docstring). `by_sid` holds each
    session's lifecycle events of the file as (rank, event); `rmax`, each
    writer's highest ts so far in the file, over every event of it (`say`s
    too): an event's rank (merge_rank)."""
    __slots__ = ("key", "born", "offset", "head", "guard", "tail", "by_sid", "rmax", "smax")

    def __init__(self):
        self.key, self.born, self.offset, self.head, self.guard, self.tail = None, None, 0, b"", b"", b""
        self.by_sid, self.rmax, self.smax = {}, {}, {}

    def in_order(self, events):
        """Whether `events`, appended, each come after their writer's highest
        seq in the file: else the ranks of what follows them move, and the
        file is read whole."""
        smax = dict(self.smax)
        for e in events:
            if e["seq"] <= smax.get(e["writer"], 0):
                return False
            smax[e["writer"]] = e["seq"]
        return True

    def ranked(self, events):
        """[(rank, event)] of `events` (the whole file, or what was appended in
        order after it), each writer's ranked in its seq order, as _merge
        sorts its stream."""
        out = []
        for e in sorted(events, key=lambda e: (e["writer"], e["seq"])) if not self.smax else events:
            self.smax[e["writer"]] = max(self.smax.get(e["writer"], 0), e["seq"])
            w = e["writer"]
            r = self.rmax.get(w)
            r = e["ts"] if r is None or e["ts"] > r else r
            self.rmax[w] = r
            out.append((r, e))
        return out


# An event's rank: `sminos._merge` takes the next event from the stream whose head has the least (ts, writer),
# so an event comes out only after every earlier event of its writer, whatever its own ts. Its place in the
# merged log is (its rank, its writer, its seq), its rank the highest ts of its writer up to it — over every
# event of the writer, a `say` too, though only lifecycle events are kept. A session's events merged by it come
# in the order the whole log's merge gives them, even where a writer's clock went back.


class Session:
    """One session's fold in one project: its _projection row (`raw`, its
    status a list), its Fold, and what the fast path and the finish need."""
    __slots__ = ("raw", "fold", "status_last", "last_seq", "max_key", "first_key", "files")

    def __init__(self):
        self.files = set()
        self.reset()

    def reset(self):
        self.raw, self.fold = {}, sminos.threads_module().Fold()
        self.status_last = {}     # writer → its latest status event, in first-seen order (latest_across_writers)
        self.last_seq = {}        # writer → the highest seq folded
        self.max_key = None       # the highest (rank, writer) folded
        self.first_key = None     # (rank, writer, seq) of the first event that made its row: its place in the log

    def follows(self, r, e):
        """Whether `e` (of rank `r`) sorts after every event folded (the fast path)."""
        last = self.last_seq.get(e["writer"])
        return (last is None or e["seq"] > last) and (self.max_key is None or (r, e["writer"]) >= self.max_key)

    def step(self, sid, r, e):
        sminos.projection_step(self.raw, self.fold, e)
        w = e["writer"]
        if e["kind"] == "status":
            self.status_last[w] = e
        if w not in self.last_seq or e["seq"] > self.last_seq[w]:
            self.last_seq[w] = e["seq"]
        key = (r, w)
        if self.max_key is None or key > self.max_key:
            self.max_key = key
        if _row_creating(e, sid):
            k = (r, w, e["seq"])
            if self.first_key is None or k < self.first_key:
                self.first_key = k


class Info(dict):
    """A project's rows, {session: _projection row}, with `thread_index`
    ({thread: {session: its latest start there}}, every session's), which
    sminos.thread_sessions reads instead of indexing the rows again."""

    def __init__(self, *a):
        super().__init__(*a)
        self.thread_index = {}


class ProjectLog:
    __slots__ = ("home", "cursors", "sessions", "info", "preds", "to_of", "marks", "last_real", "gen", "real",
                 "placed", "redo")

    def __init__(self, home):
        self.home = home
        self.cursors = {}         # path → Cursor
        self.sessions = {}        # session → Session
        self.info = Info()
        self.preds = {}           # session → {sessions whose `to` names it}
        self.to_of = {}           # session → its row's `to`
        self.marks = {}           # session → {thread: its latest start there}, as indexed
        self.last_real = None     # the highest first_key of a row in `info` (rows are in first_key order)
        self.real = set()         # sessions whose row in `info` is their own (not only a `continues`)
        self.placed = {}          # session → the first_key its row in `info` was placed by
        self.redo = set()         # sessions to fold again from their events before the rows are finished
        self.gen = 0


class Logs:
    """Every project's cursors and rows (the module docstring)."""

    def __init__(self, home=None):
        self.home = os.path.abspath(home or sminos.root())
        self.projects_root = os.path.join(self.home, "projects")
        self.projects = {}        # project home → ProjectLog
        self.where = collections.defaultdict(set)   # session → project homes whose rows hold its own
        self.lock = threading.Lock()
        self.noted = set()
        self.gone = set()         # paths a fact said were removed: read again whole, whatever their key says
        self.unread = set()       # files, and log directories, whose last read failed: read again at each drain
        self.listeners = []
        self.synced = False
        self.stats = {"appends": 0, "resets": 0, "refolds": 0, "steps": 0, "bytes": 0, "gone": 0}

    # ------------------------------------------------ the waiter's side

    def note(self, path, kind="changed"):
        """A writer file may have moved (any thread): read at the next drain."""
        with self.lock:
            self.noted.add(path)
            if kind == "gone":
                self.gone.add(path)

    # ------------------------------------------------ the owner's side

    def subscribe(self, fn):
        """fn(project home, sessions whose rows moved), on the owner thread."""
        self.listeners.append(fn)

    def project_of(self, path):
        """The project home a writer file belongs to, or None."""
        log_dir, name = os.path.split(path)
        home, store = os.path.split(log_dir)
        if store != "log" or os.path.dirname(home) != self.projects_root or not name.endswith(".jsonl") \
                or name.startswith("."):
            return None
        return home

    def drain(self):
        """Folds every file noted since the last drain; the first drain reads
        every project (the baseline)."""
        if not self.synced:
            self.sync_all()
        with self.lock:
            paths, self.noted = self.noted, set()
            gone, self.gone = self.gone, set()
        for home in sorted(x for x in self.unread if x in self.projects or os.path.dirname(x) == self.projects_root):
            self.unread.discard(home)
            self.sync_home(home)
        paths |= {x for x in self.unread if x not in self.projects}
        touched = collections.defaultdict(set)
        for path in sorted(paths):
            home = self.project_of(path)
            if home is not None:
                p = self._project(home)
                if path in gone and path in p.cursors:
                    p.cursors[path].key = None   # removed since its read: whatever is there now is read whole
                touched[home] |= self._advance(p, path)
        for home, sids in touched.items():
            self._apply(self.projects[home], sids)

    def sync_all(self):
        """Every project's files read by stat key (the baseline, and a pass)."""
        try:
            names = sorted(os.listdir(self.projects_root))
        except FileNotFoundError:
            names = []
        except OSError:
            # Unreadable is no empty root: the baseline stays owed, tried again at the next drain, and what
            # is known meanwhile is read as it is.
            self.unread.add(self.projects_root)
            self.synced = False
            for home in sorted(self.projects):
                self.sync_home(home)
            return
        self.unread.discard(self.projects_root)
        self.synced = True
        homes = {os.path.join(self.projects_root, n) for n in names}
        for home in sorted(homes | set(self.projects)):
            self.sync_home(home)

    def sync(self, project):
        """The project's files read by stat key now: fresh against every write
        completed before the call, announced or not."""
        if not self.synced:
            self.sync_all()
            if self.synced:
                return
        self.sync_home(os.path.abspath(project.home))   # the root could not be listed: the project named still is

    def sync_home(self, home):
        log_dir = os.path.join(home, "log")
        try:
            listed = {os.path.join(log_dir, n) for n in os.listdir(log_dir)
                      if n.endswith(".jsonl") and not n.startswith(".")}
        except FileNotFoundError:
            listed = set()
        except OSError:
            self.unread.add(home)   # a listing that failed is no evidence a file is gone: read again
            return
        self.unread.discard(home)
        p = self.projects.get(home)
        if p is None and not listed:
            return
        p = p or self._project(home)
        changed = set()
        for path in sorted(listed | set(p.cursors)):
            changed |= self._advance(p, path)
        self._apply(p, changed)

    def _project(self, home):
        p = self.projects.get(home)
        if p is None:
            p = self.projects[home] = ProjectLog(home)
        return p

    # ------------------------------------------------ cursors

    def _advance(self, p, path):
        """The file read from its cursor; the sessions whose rows it moved."""
        c = p.cursors.get(path)
        try:
            f = open(path, "rb")
        except FileNotFoundError:
            self.unread.discard(path)
            return self._drop(p, path) if c is not None else set()
        except OSError:
            self.unread.add(path)   # unreadable: what it held stands, and it is read again at each drain
            return set()
        with f:
            try:
                st = os.fstat(f.fileno())
                key = (st.st_ino, st.st_size, st.st_mtime_ns)
                if c is not None and c.key == key and getattr(st, "st_birthtime", None) == c.born:
                    self.unread.discard(path)
                    return set()
                if c is None or c.key is None or not self._extends(f, c, st):
                    got = self._reset(p, path, f, key, st)
                    self.unread.discard(path)
                    return got
                f.seek(c.offset)
                data = f.read()
            except OSError:
                self.unread.add(path)
                return set()
        self.unread.discard(path)
        self.stats["bytes"] += len(data)
        skip = 0
        if c.tail:
            # The provisional tail, folded already: still the first line, or the file is not what was read.
            nl = data.find(b"\n")
            if nl < 0 or data[:nl].rstrip(b"\r") != c.tail.rstrip(b"\r"):
                c.key = None
                return self._advance(p, path)
            skip = nl + 1
        body = data[skip:]
        whole, ended, rest = body.rpartition(b"\n")
        complete = whole + b"\n" if ended else b""
        if not ended:
            rest = body
        new = _parse(complete)
        tail_events = _parse(rest) if rest.strip() else []
        if not c.in_order(new + tail_events):
            c.key = None   # a seq below its writer's last: what follows it ranks again, so the file is read whole
            return self._advance(p, path)
        c.key = key
        c.guard = (c.guard + data[:skip + len(complete)])[-GUARD:]
        if len(c.head) < HEAD:
            c.head = (c.head + data[:skip + len(complete)])[:HEAD]
        c.offset += skip + len(complete)
        c.tail = rest if tail_events else b""
        self.stats["appends"] += 1
        return self._fold_appended(p, path, c, c.ranked(new + tail_events))

    def _extends(self, f, c, st):
        """Whether the file is the one the cursor read, grown: the same inode
        (and birth time, where the system keeps one: a removed file's inode
        can be another file's), no shorter, a moved size (a same-size change
        is a rewrite), its first bytes, the guard and the provisional tail
        still there. Writers only append (`sminos._append`); a rewrite in
        place that also grew, keeping both guards, is not seen here (its
        next reset, or the next start, reads it)."""
        if st.st_ino != c.key[0] or getattr(st, "st_birthtime", None) != c.born \
                or st.st_size < c.offset + len(c.tail) or st.st_size == c.key[1]:
            return False
        for at, want in ((0, c.head), (c.offset - len(c.guard), c.guard)):
            if want:
                self.stats["bytes"] += len(want)
                f.seek(at)
                if f.read(len(want)) != want:
                    return False
        return True

    def _reset(self, p, path, f, key, st=None):
        """The file read whole: only the sessions it held or holds refold."""
        f.seek(0)
        data = f.read()
        self.stats["resets"] += 1
        self.stats["bytes"] += len(data)
        whole, ended, rest = data.rpartition(b"\n")
        if not ended:
            whole, rest = b"", data
        events = _parse(whole + b"\n") if ended else []
        tail_events = _parse(rest) if rest.strip() else []
        c = Cursor()
        c.key, c.offset = key, len(whole) + 1 if ended else 0
        c.born = getattr(st, "st_birthtime", None) if st is not None else None
        c.head = data[:min(HEAD, c.offset)]
        c.guard = data[max(0, c.offset - GUARD):c.offset]
        c.tail = rest if tail_events else b""
        old = p.cursors.get(path)
        before = set(old.by_sid) if old is not None else set()
        p.cursors[path] = c
        for r, e in c.ranked(events + tail_events):
            if _wanted(e):
                c.by_sid.setdefault(e["session"], []).append((r, e))
        after = set(c.by_sid)
        for sid in before - after:
            s = p.sessions.get(sid)
            if s is not None:
                s.files.discard(path)
        for sid in after:
            p.sessions.setdefault(sid, Session()).files.add(path)
        affected = before | after
        p.redo |= affected
        return affected

    def _drop(self, p, path):
        c = p.cursors.pop(path, None)
        if c is None:
            return set()
        self.stats["gone"] += 1
        for sid in c.by_sid:
            s = p.sessions.get(sid)
            if s is not None:
                s.files.discard(path)
        p.redo |= set(c.by_sid)
        return set(c.by_sid)

    def _fold_appended(self, p, path, c, events):
        moved = set()
        for r, e in events:
            if not _wanted(e):
                continue
            sid = e["session"]
            c.by_sid.setdefault(sid, []).append((r, e))
            s = p.sessions.get(sid)
            if s is None:
                s = p.sessions[sid] = Session()
            s.files.add(path)
            moved.add(sid)
            if sid in p.redo:
                continue
            if s.follows(r, e):
                s.step(sid, r, e)
                self.stats["steps"] += 1
            else:
                p.redo.add(sid)
        return moved

    def _refold(self, p, sid):
        """The session's row folded again from its events in every file."""
        s = p.sessions.get(sid)
        if s is None:
            return
        self.stats["refolds"] += 1
        s.reset()
        streams = {}
        for path in sorted(s.files):
            for re_ in p.cursors[path].by_sid.get(sid, ()):
                streams.setdefault(re_[1]["writer"], []).append(re_)
        if not streams:
            del p.sessions[sid]
            return
        for stream in streams.values():
            stream.sort(key=lambda re_: re_[1]["seq"])
        for r, e in heapq.merge(*streams.values(), key=lambda re_: (re_[0], re_[1]["writer"])):
            s.step(sid, r, e)

    # ------------------------------------------------ rows

    def _apply(self, p, sids):
        """The rows of `sids` finished again, and of every session whose
        `continues` they move."""
        for sid in sorted(p.redo):
            self._refold(p, sid)
        p.redo = set()
        if not sids:
            return
        affected = set()
        for sid in sids:
            s = p.sessions.get(sid)
            raw = s.raw.get(sid) if s is not None else None
            to = raw["to"] if raw is not None and raw["to"] != sid else ""
            old = p.to_of.get(sid, "")
            if old != to:
                if old:
                    p.preds.get(old, set()).discard(sid)
                    if not p.preds.get(old):
                        p.preds.pop(old, None)
                if to:
                    p.preds.setdefault(to, set()).add(sid)
                    p.to_of[sid] = to
                else:
                    p.to_of.pop(sid, None)
                affected |= {old, to}
            elif to:
                affected.add(to)   # its place in the log may have moved, and with it who `to` continues
            affected.add(sid)
        affected.discard("")
        reorder = False
        for sid in sorted(affected):
            reorder |= self._finish(p, sid)
        if reorder:
            self._reorder(p)
        p.gen += 1
        for fn in list(self.listeners):
            fn(p.home, affected)

    def _finish(self, p, sid):
        """The session's row in `info`, as projection_finish leaves it;
        whether `info` must be put in order again."""
        s = p.sessions.get(sid)
        raw = s.raw.get(sid) if s is not None else None
        preds = [x for x in p.preds.get(sid, ()) if x != sid and x in p.sessions]
        cont = max(preds, key=lambda x: (p.sessions[x].first_key or ("",), x)) if preds else ""
        if raw is None and not cont:
            self._unindex(p, sid)
            p.info.pop(sid, None)
            p.real.discard(sid)
            p.placed.pop(sid, None)
            if not any(sid in self.projects[h].real for h in self.where.get(sid, ())):
                self.where.pop(sid, None)
            return False
        if raw is None:
            row = sminos.projection_row({}, sid)
            row["status"] = None
        else:
            row = dict(raw)
            if len(raw["episodes"]) > 1:
                row["statuses"] = raw["status"]
            row["status"] = max(s.status_last.values(), key=lambda e: e["ts"]) if s.status_last else None
        row["continues"] = cont
        reorder = False
        was_real = sid in p.real
        if raw is not None:
            key = s.first_key
            if sid in p.info:
                reorder = not was_real or p.placed.get(sid) != key
            elif p.last_real is not None and key < p.last_real:
                reorder = True
            else:
                p.last_real = key
            p.placed[sid] = key
            p.real.add(sid)
            self.where[sid].add(p.home)
        else:
            reorder = was_real   # a row of its own gone, a `continues` left: its place is the end
            p.real.discard(sid)
            p.placed.pop(sid, None)
        p.info[sid] = row
        self._index(p, sid, raw)
        return reorder

    def _reorder(self, p):
        """`info` in the log's order: the rows of their own by first
        appearance, then those only a `continues` made."""
        real = sorted(p.real, key=lambda x: (p.sessions[x].first_key, x))
        rest = [x for x in p.info if x not in p.real]
        info = Info((x, p.info[x]) for x in real + rest)
        info.thread_index = p.info.thread_index
        p.info = info
        p.last_real = p.sessions[real[-1]].first_key if real else None

    def _index(self, p, sid, raw):
        marks = {}
        for ep in (raw or {}).get("episodes") or ():
            if ep[1]:
                marks[ep[1]] = max(marks.get(ep[1], ""), ep[0])
        if marks == p.marks.get(sid):
            return
        self._unindex(p, sid)
        if marks:
            p.marks[sid] = marks
            for t, at in marks.items():
                p.info.thread_index.setdefault(t, {})[sid] = at

    def _unindex(self, p, sid):
        for t in p.marks.pop(sid, {}):
            held = p.info.thread_index.get(t)
            if held is not None:
                held.pop(sid, None)
                if not held:
                    del p.info.thread_index[t]

    # ------------------------------------------------ reading

    def info(self, home):
        """The project's rows (an Info; empty for a project with no log)."""
        p = self.projects.get(os.path.abspath(home))
        return p.info if p is not None else Info()

    def generation(self, home):
        p = self.projects.get(os.path.abspath(home))
        return p.gen if p is not None else 0

    def keys(self, home):
        """{path: stat key} of the project's files as last folded."""
        p = self.projects.get(os.path.abspath(home))
        return {path: c.key for path, c in p.cursors.items()} if p is not None else {}

    def unread_in(self, home):
        home = os.path.abspath(home)
        return tuple(sorted(x for x in self.unread if x == home or x.startswith(home + os.sep)))

    def homes_of(self, sid):
        return sorted(self.where.get(sid, ()))


# `unread`: the project's files (or its log directory) whose last read failed: what they held stands, and they
# are read again at each drain; a caller that must be fresh against every write (M6's resolver) refuses while any.
PView = collections.namedtuple("PView", "members rows retired ended info generation unread")


class Members:
    """The query interface over Logs, on the owner thread (the module
    docstring). Every query drains first; `fresh` re-reads the project's
    files by stat key too (an older copy's write that raised no hint)."""

    def __init__(self, logs=None):
        self.logs = logs or Logs()

    def view(self, project, all_seats=None, titles=False, fresh=False):
        """The project's member rows, as view_of draws them, from these rows:
        members newest join first, its seats no member stands for, its
        retired seat-less sessions and its ended threads."""
        self.logs.drain()
        if fresh:
            self.logs.sync(project)
        info = self.logs.info(project.home)
        gen = self.logs.generation(project.home)
        unread = self.logs.unread_in(project.home)
        if sminos.is_channel_id(project.id):
            return PView([], [], [], [], Info(), gen, unread)   # a channel has no member (CH1, C1), as view_of says
        all_seats = sminos.seats() if all_seats is None else all_seats
        by_session = sminos.seats_by_session(project, all_seats)
        local = sminos._local_sessions(project, all_seats)
        out, rows, retired, ended = sminos.view_parts(project, info, all_seats, by_session, local, titles)
        return PView(out, rows, retired, ended, info, gen, unread)

    def members(self, project, **kw):
        return self.view(project, **kw).members

    def member(self, project, sid, fresh=False):
        """The session's row as sminos.member_row reads it (no fork or thread
        de-duplication: one session's row), None when its membership in
        effect is no `joined` listed here."""
        self.logs.drain()
        if fresh:
            self.logs.sync(project)
        info = self.logs.info(project.home)
        r = info.get(sid)
        if not r or not r["latest"] or r["latest"]["kind"] != "joined" or sminos.unlisted_here(sid, r):
            return None
        all_seats = sminos.seats()
        local = sminos._local_sessions(project, all_seats)
        return sminos._member(sid, r, sminos.seats_by_session(project, all_seats).get(sid),
                              local.get(sid, {}).get("peer"), sid in local, False, info,
                              sminos.shadowing(project, sid, info, all_seats))

    def match_members(self, name, short, projects, alias=True, ids=True, fresh=False):
        """sminos.match_members over these rows."""
        views = {}

        def members_of(p):
            if p.id not in views:
                views[p.id] = self.view(p, fresh=fresh).members
            return views[p.id]
        return sminos.match_members(name, short, projects, alias, ids, members_of=members_of)

    def addresses(self, project, view=None):
        """{name: [(session, how)]}: every name a member of the project answers
        to, as alias_reach and id_reach read it (how: alias, id, former-id,
        former), each session's short with its id. A retired member and one
        whose thread has ended answer to none (match_members). An index of
        candidates for a resolver (M6), which decides with match_members."""
        view = view or self.view(project)
        out = collections.defaultdict(list)
        for m in view.members:
            if m.state == "retired" or sminos.has_ended(m) or not m.session:
                continue
            names = [(m.alias, "alias"), (m.session, "id"), (m.session[:8], "id")]
            names += [(x, "former-id") for i in sminos.former_ids(m) if i for x in (i, i[:8])]
            names += [(a, "former") for a, _ in m.former_aliases]
            seen = set()
            for name, how in names:
                if name and (name, how) not in seen:
                    seen.add((name, how))
                    out[name].append((m.session, how))
        return dict(out)

    def bindings(self, sid, all_seats=None):
        """What binds the session (E1): {"current": [...], "previous": [...],
        "seat": ...}. Per project whose log holds a membership of its own (a
        channel's log binds no member: CH1, C1), {"project", "state" (joined
        | retired), "reason", "to" (a hand-off's session), "moved" (a move's
        project), "since" (its membership event's ts), "thread" (row_thread),
        "threads" (every thread its episodes name), "seats" (every seat its
        episodes' joins name)}; current, its `joined`s in effect, newest
        first; previous, the rest. "seat": the seat of this machine that
        holds it now ({"seat", "alias", "group", "project"}), the one in a
        project it is a member of first (seats_by_session's rule); None for
        none."""
        self.logs.drain()
        cur, prev = [], []
        for home in self.logs.homes_of(sid):
            if sminos.is_channel_id(os.path.basename(home)):
                continue
            r = self.logs.info(home).get(sid)
            latest = (r or {}).get("latest")
            if not latest:
                continue
            b = {"project": os.path.basename(home), "state": latest["kind"],
                 "reason": str(latest.get("reason") or ""), "to": r["to"],
                 "moved": str(latest.get("project") or "") if latest.get("reason") == "moved" else "",
                 "since": str(latest.get("ts") or ""), "thread": sminos.row_thread(r),
                 "threads": tuple(dict.fromkeys(ep[1] for ep in r["episodes"] if ep[1])),
                 "seats": tuple(dict.fromkeys(str(ep[2].get("seat")) for ep in r["episodes"]
                                              if isinstance(ep[2], dict) and ep[2].get("seat")))}
            (cur if latest["kind"] == "joined" else prev).append(b)
        cur.sort(key=lambda b: (b["since"], b["project"]), reverse=True)
        prev.sort(key=lambda b: (b["since"], b["project"]), reverse=True)
        held = []
        for s in (sminos.seats() if all_seats is None else all_seats):
            if s["current"] == sid:
                q = sminos.seat_project(s)
                held.append({"seat": s["seat_id"], "alias": s["alias"], "group": s["group"],
                             "project": q.id if q is not None else ""})
        mine = {b["project"] for b in cur}
        held.sort(key=lambda x: (x["project"] not in mine, x["seat"]))
        return {"current": cur, "previous": prev, "seat": held[0] if held else None}

    def here(self, project, view=None):
        """{session: cwd} of the sessions that joined the project from this
        machine (sminos_plane.Plane.refresh's `here`)."""
        info = (view or self.view(project)).info
        out = {}
        for sid, r in info.items():
            j = (r or {}).get("joined") or {}
            machine = str(j.get("machine") or "")
            if j and (not machine or sminos.is_self(machine, sid)):
                out[sid] = str(j.get("cwd") or "")
        return out

    def departures(self, project, view=None):
        """{session: when it left (epoch s, None for no time)} of those of
        `here` that are no local member now: the leavers whose presence the
        plane withdraws (Plane.refresh's `left`; the tombstones, E1)."""
        view = view or self.view(project)
        members = {m.session for m in view.members if m.local and m.session}
        return {sid: sminos._ts_epoch((view.info[sid].get("latest") or {}).get("ts"))
                for sid in self.here(project, view) if sid not in members}

    def generation(self, project):
        return self.logs.generation(project.home)

    def subscribe(self, fn):
        self.logs.subscribe(fn)


# ---------------------------------------------------------------- equivalence


def member_key(m):
    """A member row as an equivalence compares it: every field but the ages
    (seconds since an event, which move with the clock)."""
    return tuple((k, v) for k, v in m._asdict().items() if k not in AGE_FIELDS)


def differences(theirs, mine, info=False):
    """[(what, today's, the projection's)] where a View (`theirs`, view_of's)
    and a PView (`mine`) differ: members (in order), seat rows, retired,
    ended, and with `info` every row of the projection."""
    out = []
    for what, a, b in (("members", theirs.members, mine.members), ("rows", theirs.rows, mine.rows),
                       ("ended", list(theirs.ended), list(mine.ended))):
        ka, kb = [member_key(m) for m in a], [member_key(m) for m in b]
        if ka != kb:
            out.append((what, [m.session or m.alias for m in a], [m.session or m.alias for m in b]))
            for x, y in zip(ka, kb):
                if x != y:
                    d = [(k, v, w) for (k, v), (_, w) in zip(x, y) if v != w]
                    out.append((what + ".first", d[:3], None))
                    break
    if list(theirs.retired) != list(mine.retired):
        out.append(("retired", list(theirs.retired), list(mine.retired)))
    if info and dict(theirs.info) != dict(mine.info):
        sids = sorted(s for s in set(theirs.info) | set(mine.info) if theirs.info.get(s) != mine.info.get(s))
        out.append(("info", sids[:5], len(sids)))
    return out


class Shadow:
    """The projection's member rows against the tick's own view of each
    project (sminos.view_of, through its tap), on the tick's thread. A view
    is compared only when the projection's files are those the view read
    (its signature): the same bytes on both sides, so any difference is
    one. A view holding an append that waits for its writer's head (no
    file has it yet) is not compared: the projection holds what the files
    hold. Compared at most every SHADOW_EVERY for the projects whose log
    moved since their last comparison, and every SHADOW_FULL for all of
    them, their rows (info) included."""

    def __init__(self, projection=None, members=None, every=None, log=None):
        self.p = projection
        self.m = members or Members(projection.logs if projection is not None else None)
        try:
            self.every = every or float(os.environ.get("SMINOS_MEMBER_SHADOW_EVERY") or SHADOW_EVERY)
        except ValueError:
            self.every = SHADOW_EVERY
        self.log = log or (lambda line: None)
        self.taken = {}           # project id → (project, view, sig) the tick drew last
        self.compared = {}        # project id → the sig last compared
        self.next = 0.0
        self.next_full = 0.0
        self.figures = {"compared": 0, "agreed": 0, "mismatches": 0, "skipped": 0, "last": None, "at": None, "ms": 0}
        sminos.VIEW_TAP[:] = [self.tap]

    def close(self):
        if sminos.VIEW_TAP and sminos.VIEW_TAP[0] == self.tap:
            sminos.VIEW_TAP[:] = []

    def tap(self, project, view, sig, all_seats=None, titles=False):
        self.taken[project.id] = (project, view, sig, all_seats, titles)

    def maybe_compare(self):
        if self.p is not None and (not self.p.ready.is_set() or self.p.failed):
            return None
        if time.monotonic() < self.next:
            return None
        self.next = time.monotonic() + self.every
        try:
            return self.compare(full=time.monotonic() >= self.next_full)
        except Exception as e:  # noqa: BLE001 — the shadow never fails a tick
            self.log("member shadow failed: %r" % e)
            return None

    def compare(self, full=False):
        began = time.monotonic()
        if full:
            self.next_full = time.monotonic() + SHADOW_FULL
        found = {}
        f = self.figures
        self.m.logs.drain()
        for pid, (project, view, sig, all_seats, titles) in sorted(self.taken.items(), key=lambda x: x[0]):
            if not full and self.compared.get(pid) == sig:
                continue
            if any(e.get("seq") is None for e in view.events[-8:]):
                f["skipped"] += 1
                continue
            # The projection's view drawn first, with the tick's own seat read and title mode, then its files
            # checked against the ones the tick's view read: a write since makes it a later comparison's.
            mine = self.m.view(project, all_seats=all_seats, titles=titles, fresh=True)
            if self.m.logs.keys(project.home) != {path: key for path, key in sig if key is not None}:
                f["skipped"] += 1
                continue
            self.compared[pid] = sig
            diff = differences(view, mine, info=full)
            f["compared"] += 1
            if diff:
                found[pid] = diff
            else:
                f["agreed"] += 1
        self.taken.clear()
        f["at"] = time.time()
        f["ms"] = round((time.monotonic() - began) * 1000, 1)
        if found:
            f["mismatches"] += len(found)
            pid, diff = sorted(found.items())[0]
            f["last"] = {"project": pid, "diff": repr(diff)[:600], "at": time.time()}
            self.log("member shadow: the projection and view_of differ in %d project(s), first %s: %r"
                     % (len(found), pid, diff[:2]))
        if self.p is not None:
            self.p.note_members(dict(f))
        return found
