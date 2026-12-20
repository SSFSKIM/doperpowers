"""sminos_threads_status — the threads each session of this machine spawned, kept by `daemon run` (M10 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md: E8's row "per-spawner threads status file").

The threads mod (hooks/mods/threads.tsx) reads `sminos list --spawned --json` (sminos_spawned) on a timer: a
fresh process's view of the spawner's project costs 0.3-0.45 s of CPU a call. `daemon run` computes the same
answer, warm, once something it reads moved, and keeps it where the mod can stat it:

    $SMINOS_HOME/daemon/threads-status/<spawner>.json  {"v": 1, "epoch", "spawner", "status": <the command's answer>}
    $SMINOS_HOME/daemon/threads-status/mark.json       {"v": 1, "epoch", "pass": <epoch ms>, "pid", "every": <s>}

`status` is `{"v", "session", "threads"}`: what `list --spawned --json` prints for that spawner, its `took` aside,
built by the command's own function (sminos_spawned.rows under sminos.no_reconcile), so the two cannot drift. A
spawner's file is written (whole, by rename) only when its answer moved, and exists only while the spawner is a
live session of this machine with at least one row. The mark is the Task Board's (sminos_task_status) in every
respect: `epoch` new at every image of `daemon run` (minted at import, so a restart in place has a new one), `pass`
the last moment the producer was current. The mod trusts a spawner's file while the mark names a protocol it reads,
the file's epoch is the mark's, its `spawner` is the mod's session and `pass` is at most FRESH_MS old; otherwise it
runs the command, as before. There is no lever: a missing, stale or foreign producer is the mod's fallback.

**What a row reads, and what moves it** (each a fact the loop has, E3; only the spawners a fact names are computed):
- the spawn store, `spawns/` (a watched directory, its records written whole by rename): the spawner the record names;
- an append to a writer file of the spawner's or of a thread's (`<machine>.<session>.jsonl`, an audience stream
  `~<digest>` too: the exchange reads them), and the member layer's rows of either moving (Logs.subscribe);
- a session record or a published membership whose origin names a spawner (its by-origin rows), and a thread
  record of a thread a row shows;
- the presence of the spawner (its end removes its file) or of a thread (a local row's state);
- a seat, a project's registration or the org's directory, and a live session the engine relocated: every spawner;
- which transcript a local row's session has (its path) and, for a line that is its title or none, what its title
  was read at, which no fact names: looked at by the beat (transcript_path, from the transcript index), a spawner
  owed once one appeared, another copy was chosen or the one the title came from was written.
A local row is moved by those facts, and a fact the waiter missed is found by the coverage pass (E6), as everywhere
in the loop. What no local fact covers — a thread on another machine, whose row can move with nothing written here,
and a row from its request alone, which no view holds yet — is the beat's: every mark interval the rows of each spawner
showing one are computed again (the design session's ruling of 2026-12-20, which narrowed the beat from every
spawner), and the mark is stamped by the run that finishes them, or at once when there is none. Behind them all,
the rolling pass (rolling): the beats take the spawners computed longest ago, ROLL_BATCHES batches a cycle (the
spawners of one run share its views), so that every one is computed again within ROLL_EVERY (300 s;
SMINOS_THREADS_ROLL_EVERY) whatever moved, the bound on any input of rows() the list above
misses (the design session's ruling of 2026-12-20). A run that fails
makes the next one whole, held to its pace (the loop's interval, doubling up to SWEEP_EVERY), and stamps nothing
meanwhile.

**Warm and fresh** (E7: fresh against every write completed before the run). On the loop's thread the caches the
rows cross are each read against their file: the spawn records and the exchange's tails by stat key (sminos_spawned),
registrations and seats by stat key, a project's log through the member layer after a read of its files by stat key
(sminos.VIEW_SERVED, set around this producer's rows() alone: view_of's rule over those rows, so a moved file costs
what moved, not the whole log; a View drawn is kept for the run's later slices while no fact, presence or row
moved and the project's generation holds, its files still read by stat key at each), presence through the
projection's session layer. Where the caller's project resolved
to is the loop's kept resolution, revalidated at its pass (E6's T1 inputs), as everywhere in `daemon run`; a
resolution read again (a .smns renamed, a remote moved) reaches the files by the rolling pass. A run's seat reads are dropped from sminos._SEAT_PIDS
at its end (seats() is a new list at each draw), so no draw is kept past it.

**Never delaying delivery.** The work runs in each batch after the turns, in slices of about SLICE of the loop's
thread (checked between spawners: one spawner's rows are computed whole, doperpowers #926); what a slice leaves is
the next batch's, behind whatever facts came meanwhile, and the owed spawners are taken in the order they were owed,
so one whose rows keep moving holds no other back. Nothing here blocks. A spawner is a file name here: only a whole
session id is one.

`daemon run` on the tick's loop (SMINOS_DAEMON_LOOP=tick) keeps no threads status: its mark withdrawn (withdraw),
so every mod falls back at once. Its files are no input of the projection's: the directory is not watched.
"""

import json
import math
import os
import re
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402

PROTOCOL = 1
EPOCH = uuid.uuid4().hex   # this image's: a restart in place imports anew
FRESH_MS = 60000           # the mod's bound on the mark's age, said here for the reader
MARK = "mark.json"
ROLL_BATCHES = 3           # the rolling pass's cycle taken in this many batches: spawners of one run share its views
SLICE = 0.02               # seconds of the loop's thread a step takes at most; the rest is the next batch's
# A writer file of a session's own: `<machine>.<session>.jsonl`, or an audience stream `<...>~<digest>.jsonl`.
WRITER_FILE = re.compile(r"(?:.*\.)?([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})(?:~[^/]*)?\.jsonl")
WHOLE = ("seat", "project", "org", "config-dir")   # facts any row may read: every spawner


def _seconds(name, default):
    try:
        v = float(os.environ.get(name) or default)
        return v if v > 0 else default
    except ValueError:
        return default


def status_dir(root=None):
    return os.path.join(root or sminos.root(), "daemon", "threads-status")


def mark_path(root=None):
    return os.path.join(status_dir(root), MARK)


def spawner_path(sid, root=None):
    return os.path.join(status_dir(root), "%s.json" % sid)


def withdraw(root=None):
    """No producer here (the tick's loop): the mark removed, so every mod falls back at once."""
    try:
        os.unlink(mark_path(root))
    except OSError:
        pass


def _write(path, body):
    d = os.path.dirname(path)
    try:
        os.mkdir(d, 0o700)   # the leaf alone: a home removed under a running daemon is not made again
    except FileExistsError:
        pass
    tmp = "%s.%d.tmp" % (path, os.getpid())
    with open(tmp, "w") as f:
        json.dump(body, f, separators=(",", ":"))
    os.replace(tmp, path)


def _size_mtime(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


def _unlink(path):
    try:
        os.unlink(path)
        return True
    except FileNotFoundError:
        return False


def _session_of(path):
    """The session whose own writer file `path` is, or None."""
    m = WRITER_FILE.fullmatch(os.path.basename(path))
    return m.group(1) if m else None


def _timed(fn):
    """A producer's method whose CPU on the loop's thread counts in its `cpuMs` (facts, the beat, runs, the mark)."""
    def timed(self, *a, **k):
        cpu = time.thread_time()
        try:
            return fn(self, *a, **k)
        finally:
            self.stats["cpuMs"] = round(self.stats["cpuMs"] + (time.thread_time() - cpu) * 1000, 3)
    timed.__name__, timed.__doc__ = fn.__name__, fn.__doc__
    return timed


def _spawner_of_origin(origin):
    s = origin.get("spawnerSession") if isinstance(origin, dict) else None
    return s if isinstance(s, str) and sminos.UUID_RE.fullmatch(s) else None


class Producer:
    """daemon run's threads status (the module docstring), on the loop's thread: `fact`, `presence`,
    `rows_moved` and `due` say what moved; `step`, after each batch's turns, computes what is owed."""

    def __init__(self, loop):
        self.loop = loop
        self.spawned = sminos.sibling_module("sminos_spawned")
        self.members = sminos.sibling_module("sminos_members")
        self.mark_every = _seconds("SMINOS_THREADS_MARK_EVERY", 20.0)
        self.roll_every = _seconds("SMINOS_THREADS_ROLL_EVERY", 300.0)
        self.computed_at = {}  # spawner → when its rows were last computed (time.monotonic), for the rolling pass
        self.rolled = 0.0      # the rolling pass's share owed and not yet taken: a fraction of a spawner a beat
        self.written = {}      # spawner → the status its file holds
        self.reads = {}        # spawner → the sessions its last rows read (itself, its threads, their spawns' ids)
        self.by_session = {}   # session → the spawners whose rows read it
        self.by_thread = {}    # thread id → the spawners whose rows show it
        self.requests = {}     # a started spawn request's path → (its spawner, the session it started)
        self.origins = {}      # session → the spawner its record or its published membership names
        self.owed = {}         # spawners whose rows are owed, in the order they were owed (a FIFO: one owed
        #                        again while it waits keeps its place; one computed and owed again goes last)
        self.known = None      # spawners(), kept until a request, an origin or a file comes or goes
        self.uncovered = set()  # spawners with a row no local fact covers: the beat's
        self.transcripts = {}  # spawner → {a local row's session: (its transcript, what of it the row read)}: the beat's
        self.unread = set()    # spawn request files that could not be read: the run fails until they read
        self.whole = True      # every spawner owed (the beat, a failure, a fact any row reads)
        self.tries = 0         # failed runs in a row (the retry's pace)
        self.held = 0.0        # no run before this (epoch s): a failure's retry
        self.stamp_owed = False   # the beat fell: the mark stamped by the run that finishes its work
        self.passed = None     # epoch ms the producer was last current (the mark's `pass`)
        self.drawn = {}        # a local member's session → what its row's title read (titled), from the views one
        #                        computation was served
        self.views = {}        # (project id, titles) → (its member layer generation, the View served, titled): kept across
        #                        one run's slices while no fact, presence or row moved (served)
        self.stats = {"computed": 0, "writes": 0, "removed": 0, "failed": 0, "marks": 0, "lastMs": None,
                      "slices": 0, "cpuMs": 0.0, "by": {}}   # by: what owed a computation, counted   # cpuMs: the loop thread's CPU in this producer's runs, in all

    # ------------------------------------------------ what moved

    def spawners(self):
        """Every session that may have rows: one a started request names, one an origin names, one with a file."""
        if self.known is None:
            self.known = {s for s, _ in self.requests.values()} | set(self.origins.values()) | set(self.written)
        return self.known

    def _named(self, sid):
        """The spawners whose rows a change of `sid` can move: those whose last rows read it, the spawner its
        origin names (whether or not its last rows showed it: a member that left and came back), itself."""
        out = set(self.by_session.get(sid, ()))
        if sid in self.origins:
            out.add(self.origins[sid])
        if sid in self.spawners():
            out.add(sid)
        return out

    def _owe(self, spawners, why):
        if spawners:
            for s in spawners:
                self.owed.setdefault(s)
            self.stats["by"][why] = self.stats["by"].get(why, 0) + len(spawners)

    def owed_now(self):
        return self.whole or bool(self.owed)

    @_timed
    def fact(self, cls, path):
        self.views.clear()
        try:
            self._fact(cls, path)
        except Exception as e:  # noqa: BLE001 — never the loop's: what it named is the next run's, whole
            self.whole = True
            sminos.daemon_log("daemon run: the threads status could not read a fact (%s): %r" % (path, e))

    def _fact(self, cls, path):
        if cls == "spawn":
            self.request(path)
        elif cls == "log":
            sid = _session_of(path)
            if sid is not None:
                self._owe(self._named(sid), "log")
        elif cls == "session-record":
            sid = os.path.basename(path)[:-len(".json")]
            self.origin(sid, self.record_origin(sid))
            self._owe(self._named(sid), "session-record")
        elif cls == "thread":
            tid = os.path.basename(path)[:-len(".json")]
            self._owe(self.by_thread.get(tid, set()), "thread")
            rec = sminos.threads_module().get(tid) or {}
            for sid in list(rec.get("sessions") or []) + [rec.get("current")]:
                if isinstance(sid, str):
                    self._owe(self.by_session.get(sid, set()), "thread")
        elif cls in WHOLE:
            self.whole = True

    @_timed
    def presence(self, sids):
        self.views.clear()
        for sid in sids:
            self._owe(self._named(sid), "presence")

    @_timed
    def rows_moved(self, home, sids):
        """The member layer's rows of `sids` moved in a project's log (Logs.subscribe, inside its drain): a
        published membership whose origin names a spawner, and the spawners whose rows read them."""
        self.views.clear()
        try:
            self._rows_moved(home, sids)
        except Exception as e:  # noqa: BLE001 — never the drain's: the next run is whole
            self.whole = True
            sminos.daemon_log("daemon run: the threads status could not read moved rows: %r" % (e,))

    def _rows_moved(self, home, sids):
        info = self.loop.logs.info(home)
        for sid in sids:
            r = info.get(sid) or {}
            owned = r.get("owned") if isinstance(r.get("owned"), dict) else {}
            spawner = _spawner_of_origin(owned.get("origin"))
            if spawner is not None and self.origins.get(sid) != spawner and self.record_origin(sid) is None:
                self.origin(sid, spawner)
            self._owe(self._named(sid), "rows")

    @_timed
    def relocated(self):
        """The loop saw the engine move a live session: every spawner's rows owed (the caller's project, or a
        thread's, may be another now)."""
        self.views.clear()
        self._owe(set(self.spawners()), "relocated")

    def request(self, path):
        """A spawn request written, settled or pruned: the spawner it names (and named) owed. One that is there
        and cannot be read is no absence: what it named stands, and runs fail until it reads (step)."""
        rec = None
        try:
            rec = sminos.json_at(path)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            self.unread.add(path)
            self.whole = True
            return
        self.unread.discard(path)
        before = self.requests.pop(path, None)
        self.known = None
        if before is not None:
            self.owed.setdefault(before[0])
        # The spawner names a file of ours (spawner_path): a whole session id, or the request names none.
        if not isinstance(rec, dict) or not isinstance(rec.get("session"), str) \
                or not sminos.UUID_RE.fullmatch(rec["session"]):
            return
        o = rec.get("outcome")
        if isinstance(o, dict) and o.get("outcome") == "started" and isinstance(o.get("session"), str):
            self.requests[path] = (rec["session"], o["session"])
            self.owed.setdefault(rec["session"])

    def record_origin(self, sid):
        rec = sminos.session_record(sid)
        if rec is None:
            return None
        return _spawner_of_origin(sminos.records_module().spawn_origin(rec)[0])

    def origin(self, sid, spawner):
        before = self.origins.pop(sid, None)
        self.known = None
        if before is not None:
            self.owed.setdefault(before)
        if spawner is not None:
            self.origins[sid] = spawner
            self.owed.setdefault(spawner)

    @_timed
    def due(self, what):
        if what == "mark":
            # The beat: the rows of each spawner that shows one no local fact covers (a thread on another machine,
            # a row from its request alone) again, and of each whose local rows' transcripts moved (what a row
            # reads of one — which copy it is, its path, a title its in-charge line falls back to — no fact of
            # the loop's names: a copy that appeared, a newer one in another directory, the chosen one written);
            # the mark stamped by the run that finishes them.
            self._owe(set(self.uncovered), "beat")
            self._owe(self.rolling(), "roll")
            for spawner, held in self.transcripts.items():
                for sid, (path, key) in held.items():
                    now = sminos.transcript_path(sid)
                    if now != path or (key not in ("-", "") and (key == "?" or _size_mtime(now) != key)):
                        self._owe({spawner}, "transcript")
                        break
            self.stamp_owed = True
            self.loop.at(time.time() + self.mark_every, ("spawned", "mark"))
        elif what == "retry":
            self.held = 0.0

    def rolling(self):
        """The rolling pass's share of this beat: the spawners computed longest ago, as many as bring every one
        round within ROLL_EVERY across the beats, a batch at a time (and any that would not be by the next), so an input of rows() no fact
        names — the producer does not own that function's inputs, and cannot list them all — is stale at most
        that long (the design session's ruling of 2026-12-20, E5's rolling backstop as the Task Board's). Only a
        spawner with a file or a live session is any pass's: another one's answer is no file, which its end's
        presence already gave it (a request outlives its spawner by days)."""
        spawners = self.spawners()
        for s in [s for s in self.computed_at if s not in spawners]:
            del self.computed_at[s]
        live = self.loop.p.sessions.live_of(set(spawners))
        spawners = [s for s in spawners if s in live or s in self.written]
        if not spawners:
            return set()
        now = time.monotonic()
        oldest = sorted(spawners, key=lambda s: self.computed_at.get(s, 0.0))
        self.rolled = min(self.rolled + len(oldest) * self.mark_every / self.roll_every, float(len(oldest)))
        # Taken a batch at a time, not a spawner a beat: one run draws a project's view once for all the spawners
        # it computes (served), and that draw is most of a computation's cost (#926).
        batch = max(1, math.ceil(len(oldest) / ROLL_BATCHES))
        share = math.floor(self.rolled / batch) * batch
        self.rolled -= share
        # And any the next beat would find past ROLL_EVERY, a beat of headroom for a late one (due() schedules the
        # next from now): the share's rounding, or a spawner computed by a fact off the beat, never stretches it.
        late = self.roll_every - 2 * self.mark_every
        return set(oldest[:share]) | {s for s in oldest if now - self.computed_at.get(s, 0.0) >= late}

    # ------------------------------------------------ the work

    def begin(self):
        """At the loop's start: the spawn store, the records' and the logs' origins read, every spawner's rows
        computed under this image's epoch, then the mark."""
        try:
            self.read_store()
            try:
                names = os.listdir(sminos.records_module().records_dir())
            except OSError:
                names = []
            for name in names:
                if name.endswith(".json") and sminos.UUID_RE.fullmatch(name[:-len(".json")]):
                    spawner = self.record_origin(name[:-len(".json")])
                    if spawner is not None:
                        self.origins[name[:-len(".json")]] = spawner
                        self.known = None
            for home in list(self.loop.logs.projects):
                self._rows_moved(home, list(self.loop.logs.info(home)))
        except Exception as e:  # noqa: BLE001 — never the loop's start: the beat reads the store again
            sminos.daemon_log("daemon run: the threads status's origins were not read: %r" % (e,))
        self.whole = True
        self.step()
        self.loop.at(time.time() + self.mark_every, ("spawned", "mark"))

    def read_store(self):
        d = os.path.join(sminos.root(), self.spawned.STORE)
        try:
            names = os.listdir(d)
        except FileNotFoundError:
            names = []   # no store yet; one that cannot be listed fails the run (step's retry)
        listed = {os.path.join(d, n) for n in names if n.endswith(".json") and not n.startswith(".")}
        for path in set(self.requests) - listed:
            self.request(path)
        for path in listed:
            self.request(path)

    @_timed
    def step(self):
        if not self.owed_now():
            if self.stamp_owed:
                self.stamp_owed = False
                self.stamp()
            return
        if time.time() < self.held:
            return
        began = time.monotonic()
        self.stats["slices"] += 1
        seat_reads = set(sminos._SEAT_PIDS)   # the loop's own, kept by keep_resolution
        try:
            if self.whole:
                self.whole = False
                self.views.clear()   # every row derived afresh
                self.read_store()
                try:
                    strays = [n[:-len(".json")] for n in os.listdir(status_dir()) if n.endswith(".json")]
                except OSError:
                    strays = []
                for s in sorted(self.spawners()) + [s for s in strays if sminos.UUID_RE.fullmatch(s)]:
                    self.owed.setdefault(s)
            for path in list(self.unread):
                self.request(path)
            if self.unread:
                raise OSError("spawn request(s) not read: %s" % ", ".join(sorted(self.unread)[:3]))
            sminos.VIEW_SERVED[:] = [self.served]
            with sminos.no_reconcile():
                for s in list(self.owed):
                    self.compute(s)
                    self.owed.pop(s, None)
                    if self.owed and time.monotonic() - began > SLICE:
                        self.loop.at(time.time(), ("spawned", "more"))   # the next batch's, behind its facts
                        break
        except Exception as e:  # noqa: BLE001 — owed again, whole, at its pace; no mark meanwhile
            self.whole = True
            self.tries += 1
            self.stats["failed"] += 1
            sminos.daemon_log("daemon run: the threads status was not computed (%d in a row): %r" % (self.tries, e))
            self.held = time.time() + min(self.loop.interval * 2 ** min(self.tries - 1, 16), self.loop.sweep_every)
            self.loop.at(self.held, ("spawned", "retry"))
            return
        finally:
            sminos.VIEW_SERVED[:] = []
            for k in set(sminos._SEAT_PIDS) - seat_reads:
                del sminos._SEAT_PIDS[k]   # this run's seat reads (seats() is a new list each draw): none kept past it
        self.tries, self.held = 0, 0.0
        self.stats["lastMs"] = round((time.monotonic() - began) * 1000, 2)
        if not self.owed:
            self.views.clear()   # kept within a run alone
        if not self.owed and (self.passed is None or self.stamp_owed):
            # Current now: the mark at once at the first run (a start's mods need not wait for the beat), and for
            # the beat, once its work is done.
            self.stamp_owed = False
            self.stamp()

    def compute(self, s):
        """One spawner's rows, its file written when they moved, removed when it has none or is no live session."""
        if not sminos.UUID_RE.fullmatch(s):
            return   # no file of ours is named by anything else (request, _rows_moved and the strays check it)
        live = self.loop.p.sessions.live_of({s}).get(s)
        self.drawn = {}
        rows = self.spawned.rows(s, cwd=str(live.get("cwd") or "")) if live is not None else []
        self.stats["computed"] += 1
        self.computed_at[s] = time.monotonic()
        reads = {s} | {r["session"] for r in rows if r.get("session")}
        reads |= {t for spawner, t in self.requests.values() if spawner == s}
        # The sessions a row was built from besides its own (_member reads its alias and in-charge line along
        # its continuations and its thread's other sessions): their rows moving moves it.
        shown = {r["session"] for r in rows if r.get("session")}
        for _, view, _ in list(self.views.values()):
            for m in list(view.members) + list(view.ended):
                if m.session in shown:
                    reads |= {x for x in tuple(m.former) + tuple(m.thread_sessions) if x}
        if any(not r.get("local") or r.get("state") is None for r in rows):
            self.uncovered.add(s)   # a remote row, one from its request alone
        else:
            self.uncovered.discard(s)
        held = {r["session"]: self.transcript_read(r) for r in rows if r.get("local") and r.get("session")}
        if held:
            self.transcripts[s] = held
        else:
            self.transcripts.pop(s, None)
        self.index(s, reads, {r["thread"] for r in rows if r.get("thread")})
        if not rows:
            if self.written.pop(s, None) is not None:
                self.known = None
            if _unlink(spawner_path(s)):
                self.stats["removed"] += 1
            return
        status = {"v": self.spawned.PROTOCOL, "session": s, "threads": rows}
        if self.written.get(s) != status:
            _write(spawner_path(s), {"v": PROTOCOL, "epoch": EPOCH, "spawner": s, "status": status})
            if s not in self.written:
                self.known = None
            self.written[s] = status
            self.stats["writes"] += 1

    def transcript_read(self, row):
        """(path, what of it the row read) for a local row, the beat's to compare: "-" its path alone (its charge is
        no title), "" nothing (no transcript, nor a title from one), "?" moved since (computed again at the beat),
        else the (size, mtime) its title was read at, as the view that served the row read it (titled)."""
        path = row.get("transcript") or ""
        if row["session"] not in self.drawn:
            return path, (_size_mtime(path) if path else "")   # no view of ours drew it: the file as it is now
        read = self.drawn[row["session"]]
        if read == "-":
            return path, "-"
        if read is not None:
            return read[0], (read[1], read[2])   # the copy the title came from, which the row's path may since differ
        return path, ("?" if path else "")       # no title read with it: one there now came after the view

    def index(self, s, reads, threads):
        for sid in self.reads.pop(s, ()):
            held = self.by_session.get(sid)
            if held is not None:
                held.discard(s)
                if not held:
                    del self.by_session[sid]
        for tid in [t for t, ss in self.by_thread.items() if s in ss]:
            self.by_thread[tid].discard(s)
            if not self.by_thread[tid]:
                del self.by_thread[tid]
        if len(reads) > 1 or threads:
            self.reads[s] = reads
            for sid in reads:
                self.by_session.setdefault(sid, set()).add(s)
            for tid in threads:
                self.by_thread.setdefault(tid, set()).add(s)

    def served(self, project, titles):
        """sminos.VIEW_SERVED while this producer's rows run: the View view_of would draw under no_reconcile,
        from the member layer's rows once the project's files were read by stat key (Logs.sync: fresh against
        every write completed before it). None — view_of reads the files itself — off the loop's thread, for a
        channel, or while a file of the project could not be read (the layer keeps what it held; view_of's
        own read is the command's)."""
        if threading.get_ident() != self.loop.owner_thread or sminos.is_channel_id(project.id):
            return None
        logs = self.loop.logs
        if not logs.sync(project):
            return None
        gen = logs.generation(project.home)
        held = self.views.get((project.id, titles))
        if held is not None and held[0] == gen:
            self.drawn.update(held[2])
            return held[1]   # nothing moved since this run's last slice drew it: its files read again above
        info = logs.info(project.home)
        all_seats = sminos.seats()
        # The loop keeps a peer that left the live set as evidence through its grace (Inputs.lingering), for
        # reconciliation; a display reads the processes that run, as a fresh process's peer_records does.
        lingering = getattr(getattr(self.loop, "inputs", None), "lingering", {})
        local = {}
        for sid, ev in sminos._local_sessions(project, all_seats).items():
            ev = {k: v for k, v in ev.items() if not (k == "peer" and sid in lingering)}
            if ev:
                local[sid] = ev
        out, rows, retired, ended = sminos.view_parts(project, info, all_seats,
                                                      sminos.seats_by_session(project, all_seats), local, titles)
        view = sminos.View(out, rows, retired, self.members.ProjectedLog(logs, project), info, 0, ended)
        titled = self.titled(view, titles)
        self.views[(project.id, titles)] = (gen, view, titled)
        self.drawn.update(titled)
        return view

    @staticmethod
    def titled(view, titles):
        """{a local member's session: what its in-charge line read of its transcript as the view was drawn}: "-"
        when its line is not its title (nothing a transcript holds moves it); else the (path, size, mtime) its title
        was read at (sminos._TITLES, the key transcript_titles validates its entry by), or None when none was read
        with the transcript it has (it had none). A line that is its title, or none (a title may come), is what
        the beat looks at."""
        out = {}
        for m in list(view.members) + list(view.ended):
            if not (m.session and m.local):
                continue
            if not titles or m.charge_source not in ("title", ""):
                out[m.session] = "-"
                continue
            read = sminos._TITLES.get(m.session)
            out[m.session] = read[0] if read and read[0][0] == sminos.transcript_path(m.session) else None
        return out

    def stamp(self):
        """The mark: this producer current now."""
        try:
            self.passed = int(time.time() * 1000)
            _write(mark_path(), {"v": PROTOCOL, "epoch": EPOCH, "pass": self.passed, "pid": os.getpid(),
                                 "every": self.mark_every})
            self.stats["marks"] += 1
        except OSError as e:
            sminos.daemon_log("daemon run: the threads status's mark was not written: %s" % e)

    def figures(self):
        return dict(self.stats, owed=self.owed_now(), spawners=len(self.written))
