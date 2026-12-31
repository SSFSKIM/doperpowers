"""sminos_loop — `daemon run` on the projection: facts, obligations and
deadlines in place of the tick (M3 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md: E3, E4's
first bullet, E5).

The loop runs on `daemon run`'s main thread, the one that owns sminos's
module caches. The waiter thread (sminos_projection) tells it of facts
(`post`); it wakes, forgets the cache generation, folds the member layer
(sminos_members.Logs.drain) and works on what the facts and the deadlines
due name, nothing else:

- **A project's turn** (`Turn`) is today's `tick` of one project, its view
  drawn from the projection (Members.drawn) instead of view_of. A turn is
  `full` (reconciled, then every duty) when its member rows moved beyond
  a word (sminos_members.WORDS: a published `state` or `titled` is no
  reconciliation's input, and a log that moved by such words alone asks for
  no turn at all: Logs.words_only), its
  local evidence (seats, this machine's sessions, their records, threads)
  moved, a deadline of its own fell due, or a pass looks; a turn for a log
  that moved with no row moving (a `say`) delivers and lists releases
  only; a state turn for sessions whose records alone moved (a busy/idle
  flip) is theirs alone (`state_turn`: their rows, words, renames and
  delivery, no other member's row). Reconciliation reads the rows' memberships
  and lineage index (Logs.memberships, Logs.lineage), never the whole log, so
  a quiet full turn's cost does not grow with history; an action that iterates
  `view.events` reads it whole (counted: Logs.stats["whole"]).
- **Local inputs** (`Inputs`): this machine's seats and sessions per
  project, kept from facts — a seat's write (every seat read again: rare),
  a session's presence or record (that session alone) — and given to
  sminos as `_local_sessions`' answer (sminos.LOCAL_SESSIONS); the
  engine's records as the session layer holds them (sminos.PEER_RECORDS).
  Where a directory resolves is kept across passes
  (forget_caches(keep_resolution=True)) and resolved again when its seat
  or record changes, when a session's rows move in a log (a join), and at
  the pass over inputs nobody watches (`pass_`, every SWEEP_EVERY: E6's
  T1 inputs) only once what it read moved (resolution_sig, by stat key;
  all of them every RESOLVE_WHOLE passes). A quiet pass runs no full turn
  and no subprocess.
- **Absence takes a grace.** A session that leaves the live set stays this
  machine's evidence for ABSENT_GRACE, and after it only while its
  absence is positive (Sessions.presence "absent"; "uncertain" holds it,
  looked at again on a backoff): a same-pid `/clear`, a resume or a torn
  record replaced within the grace ends in no reconciliation of its
  absence; a return cancels the grace, and a later departure takes a
  whole one of its own. Evidence dropped gives its projects a full turn,
  and an end that turn defers (a zombie still answering kill(0)) keeps the
  project owed (below); a thread record's fact also gives its open
  journal's project a full turn. Every effect that cannot be taken back
  reads the engine's records afresh at its own boundary
  (sminos.absent_now), whatever the projection said; this thread waits on
  no other process's lock past LOCK_WAIT (sminos.bound_locks), leaving
  what it would have waited for owed.
- **Durations, not tick counts.** A state word is published once it has
  held STATE_HOLD (publish_state's `hold`); a thread is marked stopped
  once its process has been gone STOP_GRACE (sweep_threads' `grace`),
  the sweep visiting the threads a fact names.
- **Delivery off the loop's thread.** Each recipient's delivery pass runs
  on a worker thread (`Deliveries`), one pass a recipient at a time, so a
  recipient whose inbox hangs holds up nothing else; what it reads of the
  log comes from the member layer's indexes (DeliveryLog), taken on this
  thread. A failed push is tried again only at its retry deadline (the
  loop's `--interval` after the attempt): a hint, however many, never
  counts an attempt (deliver_next's `paced`). Passes that push too (the
  words door's replies, the channels') and git (a mirror's sync, an
  archive) run on a side thread, the replies and channels before git; a
  channel thread's failed push is tried again at its own deadline, the
  interval after it (channel_paced), every other channel at once; git's
  fields of daemon.json (its sync result, its
  error) are handed back to this thread, its one writer, and a local turn
  writes only its own. A mirror is pushed at a local append and pulled on
  its own pace: an interval after a sync that found something, doubled
  while quiet, up to MIRROR_EVERY; a project that becomes a mirror is
  synced at once, one that stops being one is forgotten.
- **The start** gives every known project a full turn, in START_SLICE
  batches: first a log turn (delivery from the rows as the log holds
  them) of each project with members here — those read and turned ahead
  of the member layer's baseline (start_ahead), so the first delivery does
  not wait for every log to be read — then the full turns — those
  whose log addresses a session with evidence here (a cold home's
  recipients are members only once reconciled), then those with members
  here, then the rest; a fact's turn goes ahead of the backlog, and
  delivery runs between slices.
- **Nudges.** daemon/nudge touched, or a `nudge` poke: what waits on a
  dependency is passed again (each recipient left owed, its failed pushes
  still paced), and the replies', sheets' and channels' passes run; a poke naming a
  project is that project's turn. A touch no poke of this version
  accounts for is an older copy's: the waiter looks at every writer
  file's stat key (Projection's writer pass).

**Dirty until clean** (E5). Work is done in scopes: a project's turn
(`("project", id)`), a recipient's delivery (`("recipient", project,
session)`), a channel's pass, a mirror's sync, a side job. A run of a scope
reports whether it finished — clean: nothing it was to do is left undone.
Anything short of that — a deferral counted on the thread
(sminos.deferred: an append or outcome that failed, a journal or an end not
finished, a lock not had), a recipient skipped while its pass runs, a push
pending on a dependency, a failed sync or channel push, an exception, a
batch item that raised — leaves it owed (`Loop.owed`), run again at its
pace: the interval, doubling while it stays unclean, up to SWEEP_EVERY. No
caller arms that retry: the scheduling does, in one place (unclean, clean,
rerun). Only a clean run clears a scope; a scope whose project or channel
is known here no more, or whose recipient is no longer deliverable here,
is dropped. Work left for a known moment rather than undone (a spawn's
child its launcher has until its bound to name) is armed as that
moment's turn (sminos.due_at). The rule for a path that leaves work
undone with nothing in the files to say so is sminos.deferred's. Counted delivery retries keep
their own pace (deliver_next's `paced`), and a hint never counts one;
nothing runs while nothing is owed.

**The backstop** (E6). Every pass runs each owed scope, and finds again
what the files say is owed (Loop.backstop): each recipient here the
delivery index addresses past its settled prefix, each kept refusal not
reported, each owed restatement (a restate.json holding one), each release
mark, each open journal, a policy that moved; every thread is swept (stop
and end marks, a wake's grace and backoff), the replies' pass reads
the asks, and the sheets' pass finds outstanding answers. So an obligation whose fact was lost, or whose deadline nobody
armed, is late by one pass at most, never lost. Its cost grows with what
is owed: a quiet recipient's look is one stat. And whatever a path left
undone without counting it (a missed sminos.deferred), each pass gives a
1/RESOLVE_WHOLE slice of the projects with local evidence here (fixed per
project: slot_of) a whole reconciliation: every such project is reconciled
whole at least every RESOLVE_WHOLE passes (10 min at the default 60 s), at
|projects here| / RESOLVE_WHOLE full turns a pass.
At start every known project has a full turn and every thread is swept
(reconstruction after a restart in place, N1).
"""

import collections
import heapq
import itertools
import json
import os
import sys
import threading
import time
import traceback
import types
import zlib

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402
import sminos_members as members_mod  # noqa: E402


def _seconds(name, default):
    try:
        v = float(os.environ.get(name) or default)
        return v if v > 0 else default
    except ValueError:
        return default


WORKERS = 16            # delivery passes at once (one a recipient): a blocked inbox holds one of them
FULL = "full"           # a project's turn that reconciles and runs every duty
LOG = "log"             # a turn for a log that moved with no row moving: delivery and the release's listing
STATE = "state"         # a turn for a local session's record or a held word: publishing, delivery
RANK = {LOG: 0, STATE: 1, FULL: 2}


READY_WAIT = 30.0       # s of the waiter's setup and baseline after which the loop says it still waits
FAILED = "failed"       # Loop.run's answer when the projection never set up: daemon run exits for its service manager
LOCK_WAIT = 0.05        # s the loop's thread waits for a lock another process holds before it leaves that work owed
QUIESCE_WAIT = 15.0     # s the loop's end waits for running delivery passes and the side thread
START_SLICE = 0.2       # s of the start's backlog a batch takes before it lets facts and delivery in
RESOLVE_WHOLE = 10      # every this many passes every resolution is read again whatever its signature says


def _key(path):
    """A path's stat key; None when it is positively not there; "?" when
    it cannot be told."""
    try:
        st = os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError):
        return "?"
    return (st.st_ino, st.st_size, st.st_mtime_ns)


_GITFILES = {}   # a .git file → (its stat key, its text's gitdir, the commondir file's text or None for none)
REAL_HOPS = 40     # symlinks followed in one path at most (the system's own bound)


def _real(path, memo, hops=0):
    """The path a look at `path` reaches, each link along it read with
    readlink and every path it passes through asked first (sminos.withheld),
    so nothing in a folder this process may not look at is opened or
    stat'd on the way; None where one is. A folder's answer is kept in
    `memo` for the pass, so a link whose target moved is followed afresh at
    the next."""
    if not sminos.TCC:
        return path   # no folder asks: the lexical path is as good, and costs nothing
    key = ("real", path)
    if key in memo:
        return memo[key]
    parent, name = os.path.split(path)
    if not name or hops > REAL_HOPS:
        out = path if not name else None
    else:
        top = _real(parent, memo, hops)
        cand = os.path.join(top, name) if top is not None else None
        if cand is None or sminos.withheld(cand):
            out = None
        else:
            try:
                link = os.readlink(cand)
            except OSError:
                out = cand   # no link, or nothing there: looked at as it is
            else:
                out = _real(os.path.normpath(os.path.join(top, link)), memo, hops + 1)
    memo[key] = out
    return out


def _key_at(path, memo):
    """_key of what `path` reaches (_real): "?" where a folder on the way may
    not be looked at."""
    real = _real(path, memo)
    return "?" if real is None else _key(real)


def _read_at(path, memo):
    """The first 4096 characters of what `path` reaches (_real), stripped;
    None where a folder on the way may not be looked at; FileNotFoundError
    and OSError as open raises them."""
    real = _real(path, memo)
    if real is None:
        return None
    with open(real) as f:
        return f.read(4096).strip()


def _gitfile_target(gitfile, key, memo):
    """What a .git file leads to: ("worktree", common dir) for a linked
    worktree (its gitdir holds a `commondir`); ("gitdir", gitdir) for a
    checkout whose git dir lives elsewhere (`--separate-git-dir`, a
    submodule): its config is read, and nothing above it; ("?", "") where
    the gitdir or the common dir is in a folder this process may not look
    at (neither opened nor stat'd, through any link: _real); ("", "") for
    none. The files' texts are kept by the .git file's stat key; where they
    lead is resolved again at each look."""
    held = _GITFILES.get(gitfile)
    if held is None or held[0] != key:
        held = (key, "", None)
        try:
            line = _read_at(gitfile, memo)
            if line is None:
                return ("?", "")
            if line.startswith("gitdir:"):
                gitdir = os.path.normpath(os.path.join(os.path.dirname(gitfile), line[len("gitdir:"):].strip()))
                try:
                    common = _read_at(os.path.join(gitdir, "commondir"), memo)
                    if common is None:
                        return ("?", "")
                except FileNotFoundError:
                    common = None
                held = (key, gitdir, common)
        except OSError:
            return ("?", "")
        _GITFILES[gitfile] = held
    _, gitdir, common = held
    if not gitdir:
        return ("", "")
    if _real(gitdir, memo) is None:
        return ("?", "")
    if common is None:
        return ("gitdir", gitdir)
    common = os.path.normpath(os.path.join(gitdir, common))
    return ("?", "") if _real(common, memo) is None else ("worktree", common)


def _folder_key(d, memo, visiting=frozenset()):
    """What a resolution reads at one folder: its .smns and its .git (a
    repository's config; a linked worktree's common dir's, and the folders
    at and above its main checkout, each followed once: `visiting`), by
    stat key, each through _real. A folder's own mtime is not in it: the
    home's moves at every file made there."""
    if d in memo:
        return memo[d]
    git = os.path.join(d, ".git")
    gk = _key_at(git, memo)
    extra = None
    if isinstance(gk, tuple):
        real = _real(git, memo)
        if os.path.isdir(real):
            extra = _key_at(os.path.join(git, "config"), memo)
        else:
            kind, where = _gitfile_target(git, gk, memo)
            if kind == "?":
                extra = "?"
            elif kind == "gitdir":
                extra = (where, _key_at(os.path.join(where, "config"), memo))
            elif kind == "worktree":
                main = os.path.dirname(where)
                seen = visiting | {d}
                extra = (where, _key_at(os.path.join(where, "config"), memo),
                         tuple("loop" if a in seen else _folder_key(a, memo, seen) for a in sminos._ancestors(main)))
    out = (_key_at(os.path.join(d, sminos.SMNS), memo), gk, extra)
    memo[d] = out
    return out


def resolution_sig(cwd, memo=None):
    """What resolving `cwd` reads (sminos.decision), by stat key: the .smns
    and .git of each folder at and above it (its real path's too), a linked
    worktree's main checkout and its folders, the kept org directory and the
    identity (statements, enrollment). E6's T1 inputs validated by stat key:
    a pass resolves a directory again only once this moved. A directory
    this process may not read is told by none of it (its guess stays); a
    path derived from it that it may not look at (its real path, a gitdir,
    a common dir) is neither opened nor stat'd, and signs as "?"."""
    if sminos.read_refused(cwd):
        return ("refused",)
    memo = {} if memo is None else memo
    shared = memo.get(("identity",))
    if shared is None:   # the same two files for every directory a pass signs: stat'd once a memo
        shared = memo[("identity",)] = [_key(sminos.org_path()),
                                        _key(sminos.sibling_module("sminos_rl10").identity_path())]
    out = list(shared)
    real = _real(cwd, memo) if sminos.TCC else os.path.realpath(cwd)
    if real is None:
        out.append("?")
    for top in dict.fromkeys(x for x in (cwd, real) if x is not None):
        out.append(tuple(_folder_key(d, memo) for d in sminos._ancestors(top)))
    return tuple(out)


class Inputs:
    """This machine's local evidence per project (sminos._local_sessions'
    rule), kept from facts: {project id: {session: {"seat": ..., "peer":
    ...}}}. Any thread may read (`local`); the loop's thread changes it."""

    def __init__(self, loop):
        self.loop = loop
        self.lock = threading.Lock()
        self.seats = []          # the seat read every project's turn shares (all_seats)
        self.seat_part = {}      # project id → {session: seat}
        self.peer_of = {}        # session → (project id, its record): a running session's evidence
        self.peer_part = {}      # project id → {session: record}
        self.lingering = {}      # session → when it left the live set (its evidence kept for ABSENT_GRACE)
        self.forks = set()       # sessions internal forks hold (view_parts' forks)
        self.restated = {}       # project id → the sessions whose record alone moved since the loop last took them

    def local(self, project, _all_seats=None):
        with self.lock:
            out = {}
            for sid, s in (self.seat_part.get(project.id) or {}).items():
                out.setdefault(sid, {})["seat"] = s
            for sid, rec in (self.peer_part.get(project.id) or {}).items():
                out.setdefault(sid, {})["peer"] = rec
            return out

    def projects_of(self, sid):
        with self.lock:
            out = {p for p, part in self.seat_part.items() if sid in part}
            held = self.peer_of.get(sid)
            if held is not None:
                out.add(held[0])
            return out

    def read_seats(self):
        """Every seat read again (a seat's fact, a pass): the projects whose
        seat evidence moved."""
        seats = sminos.seats()
        part = {}
        for s, pid in sminos._seat_pids(seats):
            if s["current"] and pid and not sminos.guessed(sminos.seat_project(s)):
                part.setdefault(pid, {})[s["current"]] = s
        with self.lock:
            old = self.seat_part
            self.seats, self.seat_part = seats, part
        return {p for p in set(old) | set(part) if old.get(p) != part.get(p)}

    def session(self, sid, live):
        """The session's evidence as the session layer says now (`live`, its
        record while it runs); the projects whose evidence moved (the session
        came, went, moved or changed process), and in `self.restated` those where only its
        record did (a status flip: that session's word, no reconciliation)."""
        rec = live.get(sid)
        now = time.time()
        if rec is None:
            with self.lock:
                held = self.peer_of.get(sid)
            if held is None:
                return set()
            if sid not in self.lingering:
                self.lingering[sid] = now
                self.loop.at(now + self.loop.absent_grace, ("absent", sid))
            return set()
        if self.lingering.pop(sid, None) is not None:
            self.loop.keyed.pop(("absent", sid), None)   # back: a later departure takes a grace of its own
        where = None
        cwd = rec.get("cwd")
        if sminos.UUID_RE.fullmatch(sid) and isinstance(cwd, str) and cwd \
                and str(rec.get("pid")) not in sminos.internal_pids():
            if sid not in self.loop.launched:
                # Seeded at the binding, from the launch directory its project is resolved from now, so a move
                # before the next pass is told against it (Loop.relocated).
                self.loop.launched[sid] = sminos.launch_cwd(sid, fallback=cwd)
            p = sminos.record_project(rec)
            if p is not None and not sminos.guessed(p):
                where = p.id
                self.loop.admit(p, sid)
        return self._set(sid, (where, rec) if where else None)

    def _set(self, sid, value):
        with self.lock:
            old = self.peer_of.get(sid)
            if value is None:
                self.peer_of.pop(sid, None)
            else:
                self.peer_of[sid] = value
            moved = set()
            if old is not None and (value is None or old[0] != value[0]):
                part = self.peer_part.get(old[0])
                if part is not None:
                    part.pop(sid, None)
                    if not part:
                        self.peer_part.pop(old[0], None)
                moved.add(old[0])
            if value is not None:
                part = self.peer_part.setdefault(value[0], {})
                held = part.get(sid)
                if held is not value[1]:
                    part[sid] = value[1]
                    if held is None or held.get("pid") != value[1].get("pid"):
                        # Another process holds the session, whether or not the last one's grace had ended: a
                        # retirement holds for the process it saw (sminos.retirement_holds), so this may be a return.
                        moved.add(value[0])
                    else:
                        self.restated.setdefault(value[0], set()).add(sid)
            return moved

    def absent(self, sid, presence):
        """The grace of a session that left the live set has ended: its
        evidence goes when its absence is positive; uncertain, it stays and
        is looked at again later; the projects whose evidence moved."""
        if sid not in self.lingering:
            return set()
        if presence == "running":
            self.lingering.pop(sid, None)
            return set()
        left = self.lingering[sid] + self.loop.absent_grace - time.time()
        if left > 0:
            self.loop.at(time.time() + left, ("absent", sid))   # a departure after a return: its own whole grace
            return set()
        if presence != "absent":
            waited = time.time() - self.lingering[sid]
            self.loop.at(time.time() + min(max(self.loop.absent_grace, waited), self.loop.sweep_every),
                         ("absent", sid))
            return set()
        self.lingering.pop(sid, None)
        return self._set(sid, None)

    def all_sessions(self, live):
        """Every session's evidence again (a pass, and the start): the
        projects whose evidence moved."""
        moved = set()
        internal = sminos.internal_pids()
        forks = {sid for sid, r in live.items() if str(r.get("pid")) in internal}
        with self.lock:
            self.forks = forks
            known = set(self.peer_of)
        for sid in sorted(set(live) | known):
            moved |= self.session(sid, live)
        return moved


Job = collections.namedtuple("Job", "key project member log held reads owed")


class Deliveries:
    """Delivery passes on worker threads, one a recipient (the module
    docstring). `submit` on the loop's thread; each result comes back to
    it as a posted ("done", job, result, error)."""

    def __init__(self, loop, workers=WORKERS):
        self.loop = loop
        self.workers = workers
        self.running = set()      # keys with a pass on a thread
        self.queue = collections.deque()
        self.again = set()        # keys asked for again while their pass ran
        self.fail_at = {}         # (key, writer, seq) → when its last push failed (a worker reads it)
        self.threads = set()      # the workers' threads, joined at the loop's end (Loop.quiesce)
        self.closed = False       # no pass starts once the loop ends
        self.lock = threading.Lock()
        self.stats = {"passes": 0, "paced": 0, "failed": 0, "max_ms": 0.0}
        # A sender's call served by the executor (sminos_executor.Queries.deliver): its recipient's next pass runs
        # as that call's own would (`due`, unpaced, its reply line naming the sender's CLI), and is told when done.
        self.made = 0             # passes made, numbered as each takes its snapshot of the log (submit): an ask is
        #                           answered by a pass made after it, which read what the ask's sync read
        self.due_keys = set()     # keys whose next pass made is a sender's call
        self.scripts = {}         # key → the sender's scripts directory, for that pass's frames

    def busy(self, key):
        return key in self.running or any(q[0].key == key for q in self.queue)

    def submit(self, job):
        """On the loop's thread, the job made with its snapshot of the log
        just now: numbered here, and a sender's call's (due) here, so an ask
        is answered only by a pass that could see its event."""
        if self.busy(job.key):
            self.again.add(job.key)
            return
        self.made += 1
        due = job.key in self.due_keys
        self.due_keys.discard(job.key)
        self.queue.append((job, self.made, due, self.scripts.pop(job.key, None) if due else None))
        self._start()

    def _start(self):
        while self.queue and len(self.running) < self.workers and not self.closed:
            job, number, due, scripts = self.queue.popleft()
            self.running.add(job.key)
            t = threading.Thread(target=self._run, args=(job, number, due, scripts), name="delivery", daemon=True)
            self.threads.add(t)
            t.start()

    def paced(self, key, writer, w, e):
        """deliver_next's `paced`: the writer's next owed event is a push that
        failed (its attempts counted) and its retry is not due."""
        if w.get("pending") != e["seq"] or not w.get("attempts") or w.get("pushed"):
            return False
        at = self.fail_at.get((key, writer, e["seq"]))
        return at is not None and time.time() - at < self.loop.interval

    def prune(self, job):
        """The recipient's failed pushes that no longer stand dropped: an
        event settled since, or one its writer moved past (the record's
        `pending` names another)."""
        mine = [k for k in self.fail_at if k[0] == job.key]
        if not mine:
            return
        record = sminos.delivered_load(job.project, job.member.session)
        for k in mine:
            w = record.get(k[1]) if isinstance(record, dict) else None
            if not isinstance(w, dict) or w.get("pending") != k[2] or k[2] <= int(w.get("settled") or 0):
                self.fail_at.pop(k, None)

    def _run(self, job, number=0, due=False, scripts=None):
        began = time.monotonic()
        result, error, after = None, None, None
        sminos.REPLY_CLI.dir = scripts
        try:
            if due:
                # A sender's own call, as today's say makes it inline: a failed wake's schedule does not hold it,
                # and a failed push is tried again now (that call is no hint).
                result = sminos.deliver_next(job.project, job.member, due=True, log=job.log)
            else:
                result = sminos.deliver_next(job.project, job.member, log=job.log,
                                             paced=lambda w, entry, e: self.paced(job.key, w, entry, e))
            if job.held:
                outcomes = sminos.sibling_module("sminos_outcomes")
                to = job.owed
                try:
                    outcomes.report_held(job.project, job.member.session, to)
                except OSError as e:
                    sminos.daemon_log("delivery: what is held for %s in %s could not be reported: %s" % (
                        job.member.session[:8], job.project.name, e))
                after = (outcomes.held_report_owed(job.project, job.member.session, to),
                         self.loop.D._stat_key(os.path.join(job.project.home, "delivered",
                                                            sminos.reader_key(job.member.session) + ".json")))
        except Exception as e:  # noqa: BLE001 — one recipient's failure is no other's
            error = "%r\n%s" % (e, traceback.format_exc(limit=6))
        finally:
            sminos.REPLY_CLI.dir = None
        ms = (time.monotonic() - began) * 1000
        self.threads.discard(threading.current_thread())
        self.loop.post(("done", job, result, error, after, ms, number, due))

    def done(self, job, result, error, after, ms, number=0, due=False):
        """On the loop's thread: what the pass left, each obligation given its
        reason to run again (E5)."""
        self.running.discard(job.key)
        self.stats["passes"] += 1
        self.loop.queries.done(job, result, error, number, due)
        self.stats["max_ms"] = max(self.stats["max_ms"], round(ms, 1))
        loop, D = self.loop, self.loop.D
        project, sid = job.project, job.member.session
        scope = ("recipient",) + tuple(job.key)
        if error is not None:
            sminos.daemon_log("delivery to %s in %s failed: %s" % (sid[:8], project.name, error))
            loop.unclean(scope)
        else:
            now = time.time()
            retry = None
            for e, outcome in result.get("outcomes", ()):
                if isinstance(outcome, str) and outcome.startswith("failed"):
                    self.stats["failed"] += 1
                    self.fail_at[(job.key, sminos.position(e), e["seq"])] = now
                    retry = now + loop.interval
            self.prune(job)
            if result.get("paced"):
                self.stats["paced"] += result["paced"]
                due = [at + loop.interval for (k, _, _), at in list(self.fail_at.items())
                       if k == job.key and at + loop.interval > now]
                retry = min(due) if due else now + loop.interval
            if retry is not None:
                loop.at(retry, ("turn", project.id, LOG))
            if "firstDeliveryMs" not in loop.stats and (result.get("delivered") or any(
                    o == sminos.HOLDER_AWAITING for _, o in result.get("outcomes", ()))):
                # A push handed over (a gate's receipt settles later): the start's figure, from the Loop made.
                loop.stats["firstDeliveryMs"] = round((time.monotonic() - loop.created) * 1000, 1)
            if result.get("delivered") or result.get("pending"):
                loop.at(now + sminos.sibling_module("sminos_arrival").LOOK, ("arrivals",))
            if result.get("delivered"):
                loop.said("%s: delivered %d to %s" % (project.name, result["delivered"], job.member.alias))
            if job.held and after is not None and D.all_held(result, job.owed) and not after[0]:
                # The memory of a pass that found every writer held: what it read before, the delivery record
                # as it left it (deliver_owed's rule).
                D._HELD_PASSES[job.key] = job.reads[:1] + (after[1],) + job.reads[2:]
                due = job.reads[-1][1] if job.reads[-1] is not None else None
                if due is not None:
                    loop.at(due, ("turn", project.id, LOG))
            # Clean only when nothing is left owed: a failed push keeps its own paced retry (above), and what
            # waits on a dependency is asked again at the scope's pace, at a nudge, and by every pass.
            if result.get("handoff"):
                loop.unclean(("project", project.id), FULL)   # the job may have joined before continued-in
            if result.get("pending") or retry is not None:
                loop.unclean(scope)
            else:
                loop.clean(scope)
        for k in [k for k in self.fail_at if k[0] == job.key and error is None and not result.get("pending")]:
            del self.fail_at[k]
        if isinstance((job.member.record or {}).get("released"), dict):
            loop.release_owed.add(project.id)   # what its listing holds moved with this pass
        if job.key in self.again:
            self.again.discard(job.key)
            loop.dirty(project.id, LOG)
        self._start()


class Loop:
    """`daemon run`'s loop on the projection (the module docstring)."""

    def __init__(self, projection, interval=5.0, log=None, out=None, feed=None, queries=False):
        import sminos_daemon as D
        self.D = D
        self.server = feed        # sminos_feed.Server: the uplink's baseline and deltas, served from this loop (M4)
        self.feed = None          # its Producer, made at install
        self.syncs = []           # (subscriber, id, project id): the feed's syncs, answered after the batch's flush
        self.p = projection
        self.logs = projection.logs
        self.interval = float(interval)
        self.log = log or sminos.daemon_log
        self.out = out or (lambda line: print("%s %s" % (sminos.now(), line)))
        self.sweep_every = _seconds("SMINOS_SWEEP_EVERY", 60.0)
        self.absent_grace = _seconds("SMINOS_ABSENT_GRACE", self.interval)
        self.stop_grace = _seconds("SMINOS_STOP_GRACE", 2 * self.interval)
        self.state_hold = _seconds("SMINOS_STATE_HOLD", self.interval)
        # A quiet mirror's pull backs off to this: a say through a git mirror reaches another machine
        # within the liveness bound the suite holds (30 s), for a fetch that often per quiet mirror.
        self.mirror_every = _seconds("SMINOS_MIRROR_EVERY", 20.0)
        self.inputs = Inputs(self)
        self.members = members_mod.Members(self.logs, forks=lambda: self.inputs.forks)
        self.deliveries = Deliveries(self)
        self.queries = sminos.sibling_module("sminos_executor").Queries(self)   # the thin CLI's asks (M6)
        self.arrivals = sminos.sibling_module("sminos_arrival").Watch(self)   # what became of each push
        self.query_server = None  # sminos_executor.QueryServer, at install, where `queries` (an executor runs)
        self.serve_queries = queries
        self.barriers = []        # (token, coverage): the waiter's barriers, answered once the batch drained
        self.cv = threading.Condition()
        self.inbox = collections.deque()
        self.heap = []
        self.seq = itertools.count()
        self.keyed = {}           # deadline key → its time (the earliest kept; a later one for the key is dropped)
        self.turns = {}           # project id → the turn owed (FULL over STATE over LOG)
        self.scoped = {}          # project id → the sessions its owed state turn is for alone (dirty's `sids`)
        self.known = {}           # project id → its Project (registrations, resolved at a pass)
        self.channels = {}        # channel id → its Project
        self.threads_owed = set()   # thread ids the sweep visits next
        self.owed = {}            # scope → {"tries", "kind"}: dirty until a run of it reports clean (unclean)
        self.side = {"running": None, "again": set()}   # the side thread's job and what is asked of it next
        self.mirror_due = {}      # project id → when its mirror syncs next
        self.mirror_gap = {}      # project id → the gap after its last sync (doubled while quiet, up to mirror_every)
        self.mirror_moved = {}    # project id → whether its last sync found anything new (written by the side thread)
        self.mirror_seen = {}     # project id → the mirror's state its last sync found (the side thread's)
        self.channel_fail_at = {}   # (channel, thread, writer, seq) → when its push last failed (channel_paced)
        # turns: every project turn; full, state, log: a whole turn of that kind; scoped: a state turn for its
        # sessions alone (state_turn), also counted in turns.
        self.stats = {"batches": 0, "turns": 0, "full": 0, "state": 0, "log": 0, "scoped": 0, "facts": 0,
                      "nudges": 0, "writerPasses": 0}
        self.next_pass = 0.0
        self.passes = 0
        self.identity_key = None
        self.apps = {}
        self.backlog = set()      # projects whose first full turn the start still owes (begin)
        self.start_delivered = set()   # backlog projects with members here given their start's log turn
        self.start_owed = set()   # backlog projects whose log addresses a session with evidence here (begin)
        self.created = time.monotonic()
        self.began = time.monotonic()
        self.launched = {}        # live session → its launch directory at the last pass (relocated)
        self.rows_owed = set()    # sessions whose rows moved: where each is a member, taken again (rows_moved)
        self.titled = {}          # session → its transcript's title at the last titles' turn (titles)
        self.kept = {}            # session → (its bridge's kept file's stat key, the refusals it keeps): backstop
        self.restates = {}        # project id → (its restate.json's stat key, whether it owes any): restate_owed
        self.slots = {}           # project id → its pass of the rolling whole reconciliation (slot_of)
        self.looked = {}          # (project id, session) → (its log's generation, its delivery record's key) found
        #                           owing nothing at a pass (backstop)
        self.released_in = set()  # projects whose last turn had a local member with a release mark
        self.release_due = {}     # project id → the earliest expiry its release listing would end (note_releases)
        self.release_owed = set()   # projects whose release listing is asked again (release_pass)
        self.policy_seen = None   # the machine's policy as the last look found it (policy_moved)
        self.admits = {}          # project id → (its Project, the session) whose registration failed (admit)
        self.evidence_stale = False   # kept resolutions dropped: the seats and sessions' evidence owed again
        self.started = False
        self.restart = False
        self.owner_thread = None  # the thread the loop runs on, which owns the member layer (install)
        self.tasks = None         # sminos_task_status.Producer: the Task Board's per-session status (M5), at install
        self.spawned = None       # sminos_threads_status.Producer: each spawner's threads (M10), at install

    # ------------------------------------------------ the waiter's side

    def post(self, item):
        """Any thread: a fact (sminos_projection's owner hook) or a result."""
        with self.cv:
            self.inbox.append(item)
            self.cv.notify()

    # ------------------------------------------------ the loop's side

    def at(self, when, key):
        """A deadline (E5): `key` falls due at `when` (epoch s); the earliest
        of a key's deadlines stands."""
        held = self.keyed.get(key)
        if held is not None and held <= when:
            return
        self.keyed[key] = when
        heapq.heappush(self.heap, (when, next(self.seq), key))

    def dirty(self, pid, kind, sids=None):
        """The project's turn of `kind` owed. `sids` (a state turn's): only
        those sessions' records moved, and while every cause of the turn
        owed is such, it is theirs alone (turn's `only`: their rows, their
        words, their delivery); any other cause makes it whole."""
        if not pid:
            return
        rank = RANK
        if sids is not None and kind == STATE and (pid not in self.turns or pid in self.scoped):
            self.scoped.setdefault(pid, set()).update(sids)
        else:
            self.scoped.pop(pid, None)
        if rank[kind] > rank.get(self.turns.get(pid), -1):
            self.turns[pid] = kind
        self.backlog.discard(pid)   # asked for by a fact: ahead of the start's backlog
        if self.feed is not None:
            self.feed.mark_pid(pid)   # whatever moves a project's turn may move the rows the uplink publishes

    def said(self, line):
        self.out(line)

    # ------------------------------------------------ scopes: dirty until clean

    def unclean(self, scope, kind=None):
        """A run of `scope` that did not finish (a deferral, a failed append or
        outcome, a lock it would not wait for, an exception): it stays owed,
        run again at its pace — the interval, doubling while it stays
        unclean, up to SWEEP_EVERY — and by every pass (pass_). Scopes:
        ("project", pid) a turn of `kind`; ("recipient", pid, session) its
        project's log turn; ("channel", id) and ("side", job) the side
        thread's job; ("mirror", pid) its sync; ("sweep",) the thread
        sweep, run again whole; ("admit", pid) a failed admission, retried
        on the evidence as it is then (readmit)."""
        held = self.owed.get(scope)
        if held is not None and kind is not None and RANK.get(held["kind"], -1) > RANK[kind]:
            kind = held["kind"]
        tries = (held["tries"] if held is not None else 0) + 1
        self.owed[scope] = {"tries": tries, "kind": kind if kind is not None else (held or {}).get("kind")}
        self.stats["unclean"] = self.stats.get("unclean", 0) + 1
        self.at(time.time() + min(self.interval * 2 ** min(tries - 1, 16), self.sweep_every), ("retry", scope))

    def clean(self, scope, kind=None):
        """A run of `scope` that finished: no longer owed (a project's, only
        by a turn at least as whole as the one owed)."""
        held = self.owed.get(scope)
        if held is not None and (kind is None or RANK.get(kind, -1) >= RANK.get(held["kind"], -1)):
            del self.owed[scope]

    def settled(self, scope, ok, kind=None):
        if ok:
            self.clean(scope, kind)
        else:
            self.unclean(scope, kind)

    def rerun(self, scope):
        """What an owed scope runs again."""
        what, held = scope[0], self.owed.get(scope) or {}
        if what == "project":
            self.dirty(scope[1], held.get("kind") or FULL)
        elif what == "recipient":
            self.dirty(scope[1], LOG)
        elif what == "channel":
            self.ask_side("channels")
        elif what == "side":
            self.ask_side(scope[1])
        elif what == "mirror":
            p = self.known.get(scope[1])
            if p is not None and self.D.mirrored(p):
                self.ask_side(("mirror", scope[1]))
            else:
                self.owed.pop(scope, None)   # mirrored no more: nothing owed
        elif what == "sweep":
            self.threads_owed = None   # every thread
        elif what == "admit":
            # Owed through the attempt: a retry that fails again counts its tries (unclean's backoff); a success,
            # or evidence that no longer applies, clears it (admit, readmit).
            held = self.admits.get(scope[1])
            if held is None:
                self.owed.pop(scope, None)
            elif self.readmit(*held):
                self.dirty(scope[1], FULL)

    def install(self):
        """The loop's hooks into sminos and the projection."""
        sminos.LOCAL_SESSIONS[:] = [self.inputs.local]
        sminos.PEER_RECORDS[:] = [self.p.sessions.peer_records]
        sminos.PRESENCE[:] = [self.p.sessions.presence]
        sminos.RESOLUTION_SIG[:] = [resolution_sig]
        self.owner_thread = threading.get_ident()
        sminos.SESSION_HOMES[:] = [self.session_homes]
        self.p.owner = self.post
        self.p.sessions.subscribe(lambda sid: self.post(("presence", sid)))
        self.p.sessions.record_listeners.append(lambda sids: self.post(("records", tuple(sids))))
        self.logs.subscribe(self.rows_moved)
        self.logs.subscribe_log(self.log_moved)
        self.tasks = sminos.sibling_module("sminos_task_status").Producer(self)
        self.spawned = sminos.sibling_module("sminos_threads_status").Producer(self)
        self.logs.subscribe(self.spawned.rows_moved)
        if self.server is not None:
            feed_mod = sminos.sibling_module("sminos_feed")
            self.feed = feed_mod.Producer(self.p.sessions, self.logs, self.members, home=self.p.home,
                                          project_of=lambda pid: self.known.get(pid) or sminos.known_project(pid))
            self.p.taps.append(self.feed.on_fact)
            self.p.inject_hooks["feed-gap"] = self.feed.lose
            self.p.nudge_taps.append(self.feed.on_nudge)
            self.p.delivered_taps.append(self.feed.on_delivered)
            self.p.sessions.subscribe(self.feed.on_presence)
            self.logs.subscribe_log(self.feed.mark)
            for sid in self.p.sessions.live():
                self.feed.on_presence(sid)
            self.server.attach(self.feed, lambda sub, ident, pid: self.post(("feed-sync", sub, ident, pid)))
        if self.serve_queries:
            try:
                self.query_server = sminos.sibling_module("sminos_executor").QueryServer(
                    os.path.abspath(sminos.root()), self.post).start()
            except OSError as e:
                self.log("daemon run: the thin CLI's queries could not be served (%s): its calls resolve and deliver "
                         "today's way" % e)

    def session_homes(self, sid):
        """sminos.SESSION_HOMES on this loop: the member layer drained first
        (cheap: what was noted since the batch's own drain), so every write
        announced before the call is in the answer, and an unannounced one
        to a file of the session's that has a cursor too (Logs.own_homes); a
        new file nobody announced is the coverage pass's to find; on any thread but
        the loop's, which owns the member layer, no answer (every project is
        read)."""
        if threading.get_ident() != getattr(self, "owner_thread", None):
            return None
        if self.logs.synced:
            self.logs.drain()
        return self.logs.own_homes(sid)

    def uninstall(self):
        if self.query_server is not None:
            self.query_server.close()
            self.query_server = None
        sminos.LOCAL_SESSIONS[:] = []
        sminos.PEER_RECORDS[:] = []
        sminos.PRESENCE[:] = []
        sminos.RESOLUTION_SIG[:] = []
        sminos.SESSION_HOMES[:] = []
        self.p.owner = None

    def run(self, stop, between=None):
        """Until `stop` (a list, SIGTERM's) holds anything or `between()`
        (after each batch) says to restart: True for a restart in place,
        which a waiter thread that died also asks for (the loop would run
        on facts that no longer come), and one that started without its
        kernel interface once it can have one (Projection.recovered);
        FAILED, before anything is installed, when the waiter's setup failed
        (daemon run exits, for its service manager to start it again). A
        setup not done within READY_WAIT is said once and waited for: no
        other path delivers."""
        began, said = time.monotonic(), False
        while not self.p.ready.wait(min(0.5, READY_WAIT)):
            if stop:
                return False
            if not getattr(self.p, "is_alive", lambda: True)() and not self.p.ready.is_set():
                self.p.failed = self.p.failed or "the waiter thread ended before its setup was done"
                break
            if not said and time.monotonic() - began >= READY_WAIT:
                said = True
                self.log("daemon run: the waiter was not ready in %gs; still waiting for it" % READY_WAIT)
                if hasattr(self.p, "not_ready"):
                    self.p.not_ready()   # daemon status says so: coverage degraded
        if self.p.failed:
            self.log("daemon run: the waiter failed at its start (%s); exiting for the service manager to start it "
                     "again" % self.p.failed)
            return FAILED
        self.stats["readyMs"] = round((time.monotonic() - self.created) * 1000, 1)   # the projection's baseline
        sminos.bound_locks(LOCK_WAIT)   # this thread waits on no one's lock past it: what it would wait for is owed
        self.install()
        try:
            self.begin()
            while not stop:
                timeout = None
                with self.cv:
                    if not self.inbox:
                        nxt = self.heap[0][0] if self.heap else None
                        timeout = max(0.0, min(nxt - time.time(), self.interval)) if nxt is not None else \
                            self.interval
                        self.cv.wait(timeout)
                    items = list(self.inbox)
                    self.inbox.clear()
                try:
                    self.batch(items)
                except self.D.MachineClaimed:
                    raise
                except Exception as e:  # noqa: BLE001 — the loop outlives one bad batch
                    # What the batch held is found again by a pass soon: the files say what is owed (N1).
                    sminos.daemon_log("tick failed: %r" % (e,))
                    self.at(time.time() + self.interval, ("pass",))
                if between is not None and between():
                    return True
                if self.p.failed or not self.p.is_alive():
                    self.log("daemon run: the waiter stopped (%s); restarting in place" % (self.p.failed or "gone"))
                    return True
                if getattr(self.p, "recovered", False):
                    self.log("daemon run: the waiter's kernel interface can be had again; restarting in place onto it")
                    return True
            return False
        finally:
            self.quiesce()
            self.uninstall()

    def quiesce(self, wait=QUIESCE_WAIT):
        """The loop's end (a stop, or before a restart in place): no delivery
        pass or side job starts, and those running are waited for, `wait`
        seconds at most in all, so none is cut by the exec or the exit
        mid-push. One still running then is said in daemon.log."""
        self.deliveries.closed = True
        self.deliveries.queue.clear()
        self.side["again"] = set()
        self.side["closed"] = True
        deadline = time.monotonic() + wait
        side = self.side.get("thread")
        for t in list(self.deliveries.threads) + ([side] if side is not None else []):
            t.join(max(0.0, deadline - time.monotonic()))
        left = [t.name for t in list(self.deliveries.threads) + ([side] if side is not None else []) if t.is_alive()]
        if left:
            sminos.daemon_log("daemon run: %d pass(es) still running at its end (%s)" % (len(left), ", ".join(left)))

    def begin(self):
        """The start: every input read, every known project a full turn,
        every thread swept, the side passes run — what the files say is owed
        is found again (a restart in place reconstructs this way). The local
        evidence is read first (it reads no log), and the projects it names
        take their start turns before the member layer's baseline reads
        every other log (start_ahead)."""
        began = time.monotonic()
        sminos.forget_caches()
        self.inputs.read_seats()
        live = self.p.sessions.live()
        self.inputs.all_sessions(live)
        self.relocated(live)   # seeds what each live session was launched in
        done = self.start_ahead()
        self.stats["aheadMs"] = round((time.monotonic() - began) * 1000, 1)
        drained = time.monotonic()
        self.logs.drain()
        self.stats["drainMs"] = round((time.monotonic() - drained) * 1000, 1)
        self.refresh_known()
        self.stats["inputsMs"] = round((time.monotonic() - began) * 1000, 1)
        for pid in self.known:
            if pid not in done:   # one whose full turn ran ahead keeps only what moved since (its own writes)
                self.dirty(pid, FULL)
        self.backlog = set(self.known) - done   # each its first full turn, in slices (batch), members here first
        # A cold home's recipients are no members until reconciled, so its log turn delivers nothing: the projects
        # whose log addresses a session of this machine take their full turns before the rest.
        self.start_owed = {pid for pid, p in self.known.items() if pid not in done
                           and set(self.logs.delivery(p.home).recipients()) & set(self.inputs.local(p))}
        self.began = began
        self.threads_owed = None   # every thread
        self.policy_moved()        # seeded: the start's full turns publish what it says
        self.ask_side("replies", "channels", "sheets", "duties")
        for pid, p in self.known.items():
            if self.D.mirrored(p):
                self.ask_side(("mirror", pid))   # attached on first sight, and what the remote holds integrated
        self.next_pass = time.time() + self.sweep_every
        self.at(self.next_pass, ("pass",))
        self.arrivals.kick()
        self.started = True
        if self.tasks is not None:
            self.tasks.begin()
        if self.spawned is not None:
            self.spawned.begin()
        self.batch([])
        self.stats["firstMs"] = round((time.monotonic() - began) * 1000, 1)

    def start_ahead(self):
        """The start's first slice, before the member layer's baseline: the
        projects with local evidence here (seats, live records: read without
        any log) read alone (Logs.read_ahead), each given its start's log
        turn (delivery from the rows as its log holds them) once read, in
        ahead_order, and those
        whose log addresses a session with evidence here (a cold home's
        recipients are members only once reconciled) their full turns, for
        START_SLICE at most; the rest are the backlog's, ahead of every other
        project. So the first delivery does not wait for every project's log
        to be read. Only a project with local evidence here can deliver here
        (a delivery goes to a member with evidence in that project:
        deliver_members), so no project left for the baseline holds anything
        for a local session that this slice could have delivered. Nothing in
        it asks the member layer of another project: a turn reads its own
        project's rows, and facts, the feed and the thin CLI's queries wait
        in the inbox for the batches after the baseline. The projects whose
        full turn ran clean."""
        with self.inputs.lock:
            here = set(self.inputs.peer_part) | set(self.inputs.seat_part)
        projects = []
        for pid in sorted(here):
            if sminos.is_channel_id(pid):
                continue
            p = self.known.get(pid) or self.registered(pid)
            if p is not None:
                projects.append(p)
        read = {}
        # Each read, then given its log turn at once, those likely to owe a local recipient first and the
        # smaller logs before the larger (ahead_order): the first delivery waits for its own project's read, not
        # for every log with local evidence (at 300 live sessions, a hundred of them, long histories among them,
        # were five seconds of reading: the events spec's M8).
        for p in sorted(projects, key=self.ahead_order):
            if self.logs.read_ahead(p):
                read[p.id] = p   # one that would not read whole is left to the baseline, which reads it again
                self.start_delivered.add(p.id)
                self.turn(p, LOG)
        self.stats["ahead"] = len(read)
        began, done = time.monotonic(), set()
        for pid, p in read.items():
            if time.monotonic() - began > START_SLICE:
                break   # the rest are start_owed's, first in the backlog
            if set(self.logs.delivery(p.home).recipients()) & set(self.inputs.local(p)):
                # The turn its read ahead queued (rows_moved, log_moved) is this one: taken now, so a quiet
                # project takes no second full turn after the drain; what this turn queues stays owed.
                self.turns.pop(pid, None)
                self.scoped.pop(pid, None)
                ok = self.turn(p, FULL)
                self.settled(("project", pid), ok, FULL)
                if ok:
                    done.add(pid)
        return done

    def ahead_order(self, p):
        """start_ahead's order: (0 when a writer file of the project's log
        changed after the delivery record of a session with local evidence
        there, or one has none: it may owe that session a delivery; else 1,
        the log's bytes). By stat alone; a project whose files cannot be
        stated goes first (an order, never a skip)."""
        try:
            with os.scandir(os.path.join(p.home, "log")) as it:
                files = [e.stat() for e in it if e.name.endswith(".jsonl") and not e.name.startswith(".")]
        except OSError:
            return (0, 0)
        newest = max((st.st_mtime_ns for st in files), default=0)
        size = sum(st.st_size for st in files)
        for sid in self.inputs.local(p):
            try:
                if os.stat(os.path.join(p.home, "delivered", sminos.reader_key(sid) + ".json")).st_mtime_ns < newest:
                    return (0, size)
            except (OSError, SystemExit):
                return (0, size)   # none, or a session id no record can be named by (a malformed seat): read first
        return (1, size)

    def registered(self, pid):
        """The project `pid` as refresh_known would know it: its registration
        (or a seat's naming it) resolved from its checkout as it is now."""
        p = sminos.known_project(pid)
        if p is None:
            p = next((q for q in (sminos.seat_project(s) for s in self.inputs.seats) if q is not None and q.id == pid),
                     None)
        return self.resolved(p) if p is not None else None

    def resolved(self, p):
        """A known project resolved as its .smns says now (tick_all's rule)."""
        got = sminos.resolve_project(p.root) if p.root and not sminos.read_refused(p.root) \
            and os.path.isdir(p.root) else None
        return got if got is not None and got.id == p.id else p

    def started_whole(self):
        """Every project's first full turn taken: the start's figure."""
        self.stats["startMs"] = round((time.monotonic() - self.began) * 1000, 1)
        self.p.note_loop(self.figures())
        self.log("daemon run on the projection: started over %d projects, %d channels in %.0f ms (the first "
                 "slice, members here first, in %.0f ms)" % (len(self.known), len(self.channels),
                                                               self.stats["startMs"], self.stats.get("firstMs", 0)))

    def admit(self, p, sid="", retry=False):
        """A project seen under a live session's record registered here
        (project_path writes its project.json: map_sessions' rule) and known
        at once, so the full turn its evidence asks for finds it: one first
        seen, and one known with another binding (a followed project's
        rootless registration, its first local checkout here), whose root
        project_path's kept-root rule decides. One the known registration
        already satisfies asks nothing, and nothing of it stays owed; one
        whose registration failed is tried again by its retry alone (rerun,
        `retry`), at its pace. Whether the known projects changed."""
        held = self.known.get(p.id)
        if held is not None and (held.root == p.root or not p.root):
            self.retire_admission(p.id)
            return False
        if not retry and ("admit", p.id) in self.owed:
            self.admits[p.id] = (p, sid)   # the evidence as now: what its retry reads again
            return False
        try:
            sminos.project_path(p, "log")
        except (OSError, sminos.LockBusy) as e:
            sminos.daemon_log("daemon run: registering the project of %s failed: %s" % (sid[:8], e or "its lock is busy"))
            self.admits[p.id] = (p, sid)
            self.unclean(("admit", p.id))   # asked again at its pace (rerun)
            return False
        self.admits.pop(p.id, None)
        self.owed.pop(("admit", p.id), None)
        if held is None or not held.root:
            before = dict(self.known)
            self.known[p.id] = p
            self.mirrors_moved(before)
            return True
        return False

    def readmit(self, p, sid):
        """A failed admission's retry: never the project it saved, but the
        session's evidence and its checkout read as they are now — the
        session still live, its launch directory resolving afresh to this
        project. One that no longer applies (the session gone, its directory
        another project's or none) is retired. Whether the known projects
        changed (admit). The checkout's kept resolution is dropped first,
        with what derives from it (drop_resolutions), and every session's
        and seat's evidence taken again over the fresh one (evidence_again):
        another session in the same checkout keeps no project it no longer
        resolves to, whatever this retry decides."""
        live = self.p.sessions.live()
        rec = live.get(sid) if sid else None
        changed = False
        if rec is None:
            self.retire_admission(p.id)
        else:
            cwd = sminos.launch_cwd(sid, fallback=str(rec.get("cwd") or ""), fresh=True)
            self.drop_resolutions([os.path.abspath(d) for d in (cwd, p.root) if d])
            now = sminos.record_project(rec, fresh=True)
            if now is None or now.id != p.id or sminos.guessed(now):
                self.retire_admission(p.id)
            else:
                changed = self.admit(now, sid, retry=True)
        for pid in self.evidence_again(live):
            self.dirty(pid, FULL)
        return changed

    def retire_admission(self, pid):
        """An admission that no longer applies: nothing of it owed."""
        self.admits.pop(pid, None)
        self.owed.pop(("admit", pid), None)

    def refresh_known(self):
        """The registrations read, each project resolved as its .smns says now
        (tick_all's rule): the projects new or moved since."""
        known, channels = sminos.known_kinds(self.inputs.seats)
        fresh = {p.id: self.resolved(p) for p in known}
        moved = {pid for pid, p in fresh.items() if self.known.get(pid) != p}
        before, self.known = self.known, fresh
        self.channels = {c.id: c for c in channels}
        self.forget_scopes()
        if self.started:
            self.mirrors_moved(before)
        sminos.sibling_module("sminos_release").prune(set(fresh))
        return moved

    # ------------------------------------------------ a batch

    def batch(self, items):
        self.stats["batches"] += 1
        sminos.forget_caches(keep_resolution=True)
        live = None
        presence = set()
        nudged = False
        for item in items:
            kind = item[0]
            if kind == "claimed":
                raise item[1]
            try:
                if kind == "done":
                    self.deliveries.done(*item[1:])
                elif kind == "side-done":
                    self.side_done(*item[1:])
                elif kind == "arrivals":
                    self.arrived(item[1], item[2])
                elif kind == "presence":
                    presence.add(item[1])
                elif kind == "records":
                    presence.update(s for s in item[1] if s)
                elif kind == "nudge":
                    nudged = True
                    self.stats["nudges"] += 1
                    if item[2]:
                        self.dirty(item[2], FULL)
                elif kind == "fact":
                    self.stats["facts"] += 1
                    self.fact(item[1])
                elif kind == "feed-sync":
                    self.syncs.append(item[1:])
                elif kind == "query":
                    self.queries.ask(item[1], item[2])
                elif kind == "barrier":
                    self.barriers.append(item[1:])
                elif kind == "pid-exit":
                    if self.tasks is not None:
                        self.tasks.pid_exit(item[1])
            except self.D.MachineClaimed:
                raise
            except Exception as e:  # noqa: BLE001 — one item's failure is not the batch's
                self.item_failed(item, e)
        if presence and self.tasks is not None:
            self.tasks.presence(presence)
        if presence and self.spawned is not None:
            self.spawned.presence(presence)
        if presence:
            # The facts' sessions alone: their records, and whether an internal fork holds each (view_parts'
            # forks), with no walk of every live session (a flip is one session's).
            live = self.p.sessions.live_of(presence)
            internal = sminos.internal_pids()
            with self.inputs.lock:
                forks = set(self.inputs.forks) - presence
                forks |= {sid for sid, r in live.items() if str(r.get("pid")) in internal}
                self.inputs.forks = forks
            threads = sminos.threads_module()
            for sid in sorted(presence):
                for pid in self.inputs.session(sid, live):
                    self.dirty(pid, FULL)
                t = threads.thread_of(sid)
                if t is not None and self.threads_owed is not None:
                    self.threads_owed.add(t["thread"])
            for pid, sids in self.inputs.restated.items():
                self.dirty(pid, STATE, sids=sids)   # a record alone moved: those sessions' state turn
            self.inputs.restated = {}
        self.logs.drain()
        self.take_rows()
        if self.barriers:
            # The thin CLI's resolutions, every fact before each ask drained above: before any turn, so no backlog
            # holds a say up (sminos_executor.Queries).
            barriers, self.barriers = self.barriers, []
            for token, coverage in barriers:
                self.queries.barrier(token, coverage)
        now = time.time()
        while self.heap and self.heap[0][0] <= now:
            when, _, key = heapq.heappop(self.heap)
            if self.keyed.get(key) != when:
                continue
            del self.keyed[key]
            self.due(key)
        if nudged:
            self.nudged()
        began = time.monotonic()
        with self.inputs.lock:
            here = set(self.inputs.peer_part) | set(self.inputs.seat_part)
        first = {q for q in self.backlog & here if q not in self.start_delivered}

        def order(q):
            # What facts ask for; then the start's deliveries (a log turn of each project with members here);
            # then the backlog's full turns: those whose log addresses a session here, those with members
            # here, the rest.
            return (0 if q not in self.backlog else 1 if q in first else 2 if q in self.start_owed
                    else 3 if q in here else 4, q)
        for pid in sorted(self.turns, key=order):
            if pid in self.backlog and time.monotonic() - began > START_SLICE:
                # The start's backlog in slices: what facts ask for, and delivery, go between them.
                self.at(time.time(), ("turns",))
                break
            if pid in first:
                # Delivered from the rows as the log holds them, before its reconciliation: a member's delivery
                # needs no write of this machine's, and a full turn at the start can take a tenth of a second.
                self.start_delivered.add(pid)
                p = self.known.get(pid)
                if p is not None:
                    self.turn(p, LOG)
                continue
            kind = self.turns.pop(pid)
            only = self.scoped.pop(pid, None)
            self.backlog.discard(pid)
            p = self.known.get(pid)
            if p is None:
                self.forget_scopes()   # known no more: nothing of it is owed here
                if pid in self.channels:
                    self.ask_side("channels")
                continue
            if only is not None:
                if not self.state_turn(p, only):
                    self.unclean(("project", pid), STATE)   # run again whole
                continue
            self.settled(("project", pid), self.turn(p, kind), kind)
        if self.evidence_stale:
            # A turn's binding_now dropped a resolution: what was taken over it, taken again (its turns next).
            for pid in self.evidence_again():
                self.dirty(pid, FULL)
            if self.turns:
                self.at(time.time(), ("turns",))
        if self.release_owed:
            self.release_pass()
        if self.threads_owed is None or self.threads_owed:
            self.sweep()
        if self.rows_owed:
            self.at(time.time(), ("rows",))
        if self.started and not self.backlog and "startMs" not in self.stats:
            self.started_whole()
        self.start_side()
        if self.tasks is not None:
            self.tasks.step()
        if self.spawned is not None:
            self.spawned.step()   # after the turns, in slices: what it leaves runs behind the next batch's facts
        if self.feed is not None:
            self.feed_flush(presence)
        self.D.mark_tick()
        self.p.note_loop(self.figures())
        # The whole log is read only by an action's path, and kept for nothing past this batch.
        sminos.forget_logs()

    def feed_flush(self, presence=()):
        """The uplink's rows (sminos_feed): each session whose evidence moved
        marks its projects, each sync asked is read from its project's files
        now (Logs.sync), and the marked projects' rows are computed and
        emitted; each sync answered behind them."""
        for sid in presence:
            self.feed.mark_session(sid)
        syncs, self.syncs = self.syncs, []
        partial = set()
        for _, _, pid in syncs:
            # Read strictly now, a project the loop knows included: what a sync answers is the registration as it
            # is, and a torn one is no answer at all.
            p, read = sminos.sibling_module("sminos_feed").registered_strictly(pid)
            if not read:
                partial.add(pid)   # its registration could not be read: no answer says it is none
            if p is not None:
                if not self.logs.sync(p):
                    partial.add(pid)
                self.feed.mark_pid(p.id)
        self.feed.flush()
        for sub, ident, pid in syncs:
            # Only a whole read and its rows answer: an unread file is no evidence a member is absent (E5), so the
            # sync stays unanswered and the uplink asks again after its SYNC_WAIT, waiting meanwhile.
            if pid not in partial and pid not in self.feed.failed:
                self.feed.synced(sub, ident)
        if syncs and (self.turns or self.rows_owed):
            self.at(time.time(), ("turns",))   # what the syncs' reads moved: the next batch's

    def item_failed(self, item, e):
        """One inbox item that raised: said, and what it held kept owed — a
        worker's or the side thread's slot released (its completion is never
        lost with the batch), its scope dirty."""
        sminos.daemon_log("daemon run: %s failed: %r\n%s" % (item[0], e, traceback.format_exc(limit=6)))
        if item[0] == "done":
            job = item[1]
            self.deliveries.running.discard(job.key)
            self.unclean(("recipient",) + tuple(job.key))
            self.deliveries._start()
        elif item[0] == "side-done":
            self.side["running"] = None
            for job in item[1]:
                self.unclean(self.side_scope(job))
        elif item[0] == "fact":
            self.at(time.time() + self.interval, ("pass",))   # what the fact named, looked at by a pass soon

    def fact(self, f):
        cls, path = f.cls, f.path
        if self.tasks is not None:
            self.tasks.fact(cls, path)
        if self.spawned is not None:
            self.spawned.fact(cls, path)
        if cls == "log":
            home = self.logs.project_of(path)
            if home is not None:
                pid = os.path.basename(home)
                # Its log turn is log_moved's, once the drain read what moved: a move by its sessions' own words
                # alone (a published `state`, this loop's own most often) asks for none.
                self.logs.note(path)
                if pid in self.channels:
                    self.ask_side("channels")
                p = self.known.get(pid)
                if p is not None and self.D.mirrored(p):
                    # A local append pushed at once: the side thread runs one sync and keeps one asked
                    # behind it, so a burst is one or two syncs (an integration's own writes ask one more,
                    # which finds nothing).
                    self.ask_side(("mirror", pid))
        elif cls == "seat":
            self.queries.moved()
            for pid in self.inputs.read_seats():
                self.dirty(pid, FULL)
            sid = os.path.basename(path)[:-len(".json")]
            if self.threads_owed is not None:
                self.threads_owed.add(sid)
        elif cls == "thread":
            tid = os.path.basename(path)[:-len(".json")]
            if self.threads_owed is not None:
                self.threads_owed.add(tid)
            t = sminos.threads_module().get(tid) or {}
            sid = t.get("current")
            if isinstance(sid, str) and sid:
                for home in self.logs.homes_of(sid):
                    self.dirty(os.path.basename(home), FULL)
            pending = (t.get("pending") or {}).get("project")
            if isinstance(pending, str) and pending:
                self.dirty(pending, FULL)   # a journal's project, its successor perhaps in no row yet
        elif cls == "session-record":
            sid = os.path.basename(path)[:-len(".json")]
            for home in self.logs.homes_of(sid):
                self.dirty(os.path.basename(home), FULL)
        elif cls == "project":
            self.queries.moved()
            pid = os.path.basename(os.path.dirname(path))
            self.stale_resolutions()   # a registration changed: no kept resolution stands in for its checkout
            for moved in self.evidence_again() | self.refresh_known() | {pid}:
                self.dirty(moved, FULL)
        elif cls == "words":
            self.ask_side("replies")
        elif cls == "policy":
            self.policy_moved()
        elif cls == "bridge-kept":
            self.bridge_kept(os.path.basename(path)[:-len(".json")])
        elif cls == "uplink":
            # The hub answered: a confirmation naming this machine the archive's is run on (sminos_archive.due).
            p = self.known.get(os.path.basename(os.path.dirname(path)))
            if p is not None and p.hub is not None and p.remote:
                self.ask_side(("archive", p.id))

    def arrived(self, pids, left):
        """What the watcher's look found (sminos_arrival.Watch): the
        projects whose lost or held-back messages are to be delivered now,
        and whether a ledger is still open, looked at again."""
        for pid in pids:
            if pid in self.channels:
                self.ask_side("channels")
            else:
                self.dirty(pid, LOG)
        if left:
            self.at(time.time() + sminos.sibling_module("sminos_arrival").LOOK, ("arrivals",))

    def bridge_kept(self, sid):
        """A bridge child rewrote what it keeps for `sid` (it does at every
        delivery it marks): a log turn of each hub project the session is a
        member of that has a kept refusal not yet reported, whose delivery
        reports it (sminos_outcomes.report_refused; one whose delivery is
        running is left owed, its scope unclean). A refusal reported already
        asks for nothing."""
        refused = self.kept_refused(sminos.sibling_module("sminos_bridge"), sid)
        if not refused:
            return
        outcomes = sminos.sibling_module("sminos_outcomes")
        for home in self.logs.homes_of(sid):
            p = self.known.get(os.path.basename(home))
            if p is not None and p.hub is not None:
                reported = outcomes.refusals_reported(p, sid)[1]
                if any((r["key"]["writer"], r["key"]["seq"]) not in reported for r in refused):
                    self.dirty(p.id, LOG)

    def nudged(self):
        """A nudge: what waits on a dependency passed again, and the side
        passes (the module docstring)."""
        for scope in sorted(self.owed):
            if scope[0] == "recipient":
                self.dirty(scope[1], LOG)
        self.ask_side("replies", "channels", "sheet-nudge")
        self.D.move_starts()   # here, not on the side thread: a session that stands still waits for it, and git may be on that
        self.policy_moved()
        try:
            self.watch.look(self.D.nudged_at())
        except AttributeError:
            pass

    def policy_moved(self):
        """The machine's policy (sminos_policy: its file, and the settings'
        mode its ceiling may follow) read again — at a nudge (`daemon
        policy` nudges with no project; the endpoint's policy is written
        with none) and every pass: when it moved, every shared project's
        state turn, so a stopped member's published word (its wake's
        guidance) follows it. Two stats while nothing moved."""
        try:
            sig = json.dumps(sminos.sibling_module("sminos_policy").machine_policy(), sort_keys=True)
        except Exception as e:  # noqa: BLE001 — read again at the next pass
            sminos.daemon_log("daemon run: the policy could not be read: %r" % (e,))
            return
        held, self.policy_seen = self.policy_seen, sig
        if held is None or held == sig:
            return
        for pid, p in self.known.items():
            if self.D.shared(p):
                self.dirty(pid, STATE)

    def due(self, key):
        what = key[0]
        if what == "turn":
            self.dirty(key[1], key[2], sids=set(key[3]) if len(key) > 3 else None)
        elif what == "absent":
            for pid in self.inputs.absent(key[1], self.p.sessions.presence(key[1])):
                self.dirty(pid, FULL)   # an end it defers keeps the project owed (unclean)
        elif what == "threads":
            if self.threads_owed is not None:
                self.threads_owed.update(key[1])
        elif what == "mirror":
            self.mirror_due.pop(key[1], None)
            p = self.known.get(key[1])
            if p is not None and self.D.mirrored(p):
                self.ask_side(("mirror", key[1]))
        elif what == "pass":
            self.pass_()
        elif what == "duties":
            self.ask_side("duties")
        elif what == "arrivals":
            self.arrivals.kick()
        elif what == "channels":
            self.ask_side("channels")
        elif what == "retry":
            if key[1] in self.owed:
                self.rerun(key[1])
        elif what == "tasks":
            if self.tasks is not None:
                self.tasks.due(key[1])
        elif what == "spawned":
            if self.spawned is not None:
                self.spawned.due(key[1])
        elif what in ("rows", "turns"):
            pass   # the batch takes them (take_rows, the turns' slices)
        elif what == "code":
            pass

    def pass_(self):
        """Every SWEEP_EVERY: inputs nobody watches looked at again (E6's
        T1: a .smns, a remote, a relocation, a title), each by its stat key
        (resolutions, revalidate; titles, sminos.transcript_titles) — a
        project whose resolution or identity moved, or that holds an owed
        restatement (restate.json), takes a full turn, one
        with members here a titles' turn alone; every pending obligation
        passed again, every thread swept (its ending pass on its own
        spacing), the side passes. No subprocess runs here: git and the
        duties keep their own deadlines."""
        self.queries.moved()   # the thin CLI's name index: its registrations drawn again
        self.passes += 1
        self.revalidate()
        live = self.p.sessions.live()
        moved = self.relocated(live)
        moved |= (self.inputs.read_seats() if self.evidence_stale else set()) | self.inputs.all_sessions(live) \
            | self.refresh_known()
        self.evidence_stale = False
        ident = _key(sminos.sibling_module("sminos_rl10").identity_path())
        if self.identity_key is not None and ident != self.identity_key:
            moved |= {pid for pid, p in self.known.items() if p.hub is not None}   # a rename: rejoins (rejoin_former)
        self.identity_key = ident
        # A declaration can change with no pid to watch (archive, or an app
        # returning after a crash). Compare only on a new whole file.
        apps = sminos.release_module().apps(fresh=True)
        if apps is not self.apps:
            for sid in apps.keys() | self.apps.keys():
                if apps.get(sid) != self.apps.get(sid):
                    moved.update(rows[sid]["project"] for rows in (apps, self.apps) if sid in rows)
            self.apps = apps
        for pid in moved:
            self.dirty(pid, FULL)
        self.titles()
        self.policy_moved()
        self.backstop()
        if self.feed is not None:
            self.feed.mark_emitted()   # the uplink's rows of every project that has any, computed again
        for pid, p in self.known.items():
            if p.hub is not None and p.remote:
                self.ask_side(("archive", pid))   # its due (sminos_archive.due) reads uplink.json alone
        self.threads_owed = None
        self.ask_side("replies", "channels", "sheets")
        self.arrivals.kick()   # a sender's own push (no daemon answered it) opens a ledger too
        self.next_pass = time.time() + self.sweep_every
        self.at(self.next_pass, ("pass",))

    def backstop(self):
        """E6's backstop for every obligation: whatever a fact or a deadline
        should have run and did not (a lost fact, a deadline a bug never
        armed) runs at the next pass. Each owed scope runs again; and what
        the files say is owed is found again — each recipient here its
        project's delivery index addresses past its settled prefix, each
        kept refusal not reported, each owed restatement (restate.json),
        each release mark, each open journal — every thread is swept (the
        pass's, with its stop and end marks and its wakes' graces and
        backoffs), and the replies' pass reads the asks. Its cost grows with
        what is owed, not with what is here: a recipient's look is one stat
        of its delivery record while neither it nor its log moved."""
        began = time.monotonic()
        for scope in list(self.owed):
            self.rerun(scope)
        with self.inputs.lock:
            here = {}
            for part in (self.inputs.peer_part, self.inputs.seat_part):
                for pid, sids in part.items():
                    here.setdefault(pid, set()).update(sids)
        outcomes = sminos.sibling_module("sminos_outcomes")
        slot = self.passes % RESOLVE_WHOLE
        for pid, sids in here.items():
            p = self.known.get(pid)
            if p is None:
                continue
            if self.slot_of(pid) == slot:
                # The rolling whole reconciliation: a project with local evidence here is reconciled whole at
                # least every RESOLVE_WHOLE passes, whatever a deferral forgot to count.
                self.dirty(pid, FULL)
                self.stats["rolled"] = self.stats.get("rolled", 0) + 1
            if p.hub is not None and self.restate_owed(p):
                self.dirty(pid, FULL)   # an owed restatement: its poke is lossy, the file it left is not
            lgen = self.logs.log_generation(p.home)
            # A retired source can acquire debt from a late import. The
            # active session's own offsets don't include that source yet.
            previous = self.logs.lineage(p.home)[0]
            for current in list(sids):
                while current in previous and previous[current] not in sids:
                    current = previous[current]
                    sids.add(current)
            for sid in sids:
                path = os.path.join(p.home, "delivered", sminos.reader_key(sid) + ".json")
                look = (lgen, _key(path))
                if self.looked.get((pid, sid)) == look:
                    continue
                if self.logs.addressed_past(p.home, sid, sminos.delivered_load(p, sid)):
                    self.dirty(pid, LOG)
                else:
                    self.looked[(pid, sid)] = look   # not owed while neither moves
        for pid, p in self.known.items():
            if pid not in here and p.hub is not None and self.restate_owed(p):
                self.dirty(pid, FULL)
        bridge = sminos.sibling_module("sminos_bridge")
        try:
            names = os.listdir(bridge.bridge_dir())
        except OSError:
            names = []
        for name in names:
            sid, ext = os.path.splitext(name)
            if ext != ".json" or name.startswith("."):
                continue
            refused = self.kept_refused(bridge, sid)
            for home in self.logs.homes_of(sid) if refused else ():
                p = self.known.get(os.path.basename(home))
                if p is not None and p.hub is not None:
                    reported = outcomes.refusals_reported(p, sid)[1]
                    if any((r["key"]["writer"], r["key"]["seq"]) not in reported for r in refused):
                        self.dirty(p.id, LOG)
        now = time.time()
        for pid, due in self.release_due.items():
            if due <= now:
                self.dirty(pid, LOG)   # an expiry due and not ended: its listing ends it, or stays owed
        for t in sminos.threads_module().all_threads():
            pending = (t.get("pending") or {}).get("project")
            if isinstance(pending, str) and pending:
                self.dirty(pending, FULL)
        self.stats["backstopMs"] = round((time.monotonic() - began) * 1000, 2)

    def slot_of(self, pid):
        """The pass (modulo RESOLVE_WHOLE) of the project's rolling whole
        reconciliation: fixed per project (its id's hash), so a project is
        reached every RESOLVE_WHOLE passes however the set here moves."""
        slot = self.slots.get(pid)
        if slot is None:
            slot = self.slots[pid] = zlib.crc32(pid.encode()) % RESOLVE_WHOLE
        return slot

    def restate_owed(self, p):
        """Whether the project's restate.json holds an owed restatement: read
        again only when its stat key moved; one emptied ({}: its last entry
        admitted or dropped) owes none, one that cannot be read is owed (its
        full turn reads it as it reads it)."""
        key = _key(os.path.join(p.home, self.D.RESTATE_FILE))
        if not isinstance(key, tuple):
            self.restates.pop(p.id, None)
            return key == "?"
        held = self.restates.get(p.id)
        if held is not None and held[0] == key:
            return held[1]
        try:
            owed = bool(sminos.json_at(os.path.join(p.home, self.D.RESTATE_FILE)))
        except (OSError, ValueError):
            owed = True
        self.restates[p.id] = (key, owed)
        return owed

    def kept_refused(self, bridge, sid):
        """The refusals a bridge keeps for `sid`, read again only when its kept
        file's stat key moved."""
        key = _key(bridge.kept_path(sid))
        held = self.kept.get(sid)
        if held is not None and held[0] == key:
            return held[1]
        refused = bridge.load_kept(sid).get("refused") or [] if isinstance(key, tuple) else []
        self.kept[sid] = (key, refused)
        return refused

    def revalidate(self):
        """The resolutions kept across passes (sminos.forget_caches'
        keep_resolution) checked against what they read (resolution_sig):
        one that moved is read again; every RESOLVE_WHOLE passes all are,
        for an input no signature names."""
        if self.passes % RESOLVE_WHOLE == 0:
            sminos.forget_caches()   # `launched` stays: a move is told against the directory last seen
            self.evidence_stale = True
            return True
        return self.stale_resolutions()

    def stale_resolutions(self):
        """revalidate's look by signature alone (a registration's fact asks it
        too: a .smns edited with it is read again before the turn it asks
        for): whether any kept resolution was dropped."""
        memo = {}
        stale = [cwd for cwd in list(sminos._PROJECTS)
                 if sminos._PROJECT_SIGS.get(cwd) != resolution_sig(cwd, memo)]
        self.stats["resolvedAgain"] = self.stats.get("resolvedAgain", 0) + len(stale)
        self.drop_resolutions(stale)
        return bool(stale)

    def drop_resolutions(self, cwds):
        """Kept resolutions dropped, with what derives from a directory's
        project (a seat's, a record's), and the evidence taken over them
        owed again (evidence_again): whoever drops one, the seat partitions
        never keep the project it named."""
        if not cwds:
            return
        for cwd in cwds:
            sminos._PROJECTS.pop(cwd, None)
            sminos._PROJECT_SIGS.pop(cwd, None)
        sminos._SEAT_PROJECTS.clear()
        sminos._RECORD_PROJECTS.clear()
        sminos._SEAT_PIDS.clear()
        self.evidence_stale = True

    def _spawned_relocated(self):
        """A session the engine moved: every spawner's threads status owed (whose rows it is in, which project
        it speaks in, can be another now). A resolution read again is the rolling pass's (sminos_threads_status):
        a checkout's .git moves at every git command, and owing everything each time cost more than the pass."""
        spawned = getattr(self, "spawned", None)
        if spawned is not None:
            spawned.relocated()

    def evidence_again(self, live=None):
        """Once resolutions were dropped (drop_resolutions, revalidate's whole
        forgetting): every seat and live session's evidence taken again; the
        projects whose evidence moved."""
        if not self.evidence_stale:
            return set()
        self.evidence_stale = False
        if live is None:
            live = self.p.sessions.live()
        return self.inputs.read_seats() | self.inputs.all_sessions(live)

    def relocated(self, live):
        """A live session the engine moved (its launch directory, from its
        transcript, which sminos.launch_cwd reads only past what it read):
        what derives its project from it forgotten (its record's and its
        seat's), and its evidence taken again, which gives the project it
        left and the one it joined a full turn (T1). The start seeds what
        each was launched in (begin), so a move after it is told."""
        moved = set()
        seats = False
        for sid, rec in live.items():
            cwd = str(rec.get("cwd") or "")
            now = sminos.launch_cwd(sid, fallback=cwd)
            held = self.launched.get(sid)
            self.launched[sid] = now
            if held is None or held == now:
                continue
            for cache in (sminos._RECORD_PROJECTS, sminos._SEAT_PROJECTS):
                for key in [k for k in list(cache) if k[0] == sid]:
                    cache.pop(key, None)
            sminos._SEAT_PIDS.clear()
            before = {pid for pid, _ in [self.inputs.peer_of.get(sid) or (None, None)] if pid}
            moved |= before | self.inputs.session(sid, live)
            seats = True
        for sid in [s for s in self.launched if s not in live]:
            del self.launched[sid]
        if seats:
            moved |= self.inputs.read_seats()
            self._spawned_relocated()
        return moved

    def take_rows(self):
        """Where each session whose rows moved is a member, taken again: its
        seat's project and its record's (rows_moved)."""
        if not self.rows_owed:
            return
        sids, self.rows_owed = self.rows_owed, set()
        with self.inputs.lock:
            held = {sid: pid for pid, part in self.inputs.seat_part.items() for sid in part}
        for seat in self.inputs.seats:
            sid = seat.get("current")
            if sid in sids:
                p = sminos.seat_project(seat)
                if (p.id if p is not None and not sminos.guessed(p) else None) != held.get(sid):
                    for pid in self.inputs.read_seats():   # a seat's session moved: the seats read again
                        self.dirty(pid, FULL)
                    break
        live = self.p.sessions.live()
        for sid in sorted(sids):
            if sid in live:
                for pid in self.inputs.session(sid, live):
                    self.dirty(pid, FULL)

    def log_moved(self, home):
        """Any file of a project's log moved, however the member layer came to
        read it (a fact, a failed read recovered, the baseline's listing):
        its log turn, so what the move owes is delivered without a fact of
        its own."""
        pid = os.path.basename(home)
        if self.logs.words_only(home):
            # Its sessions' own words alone (WORDS): their rows took them, and nothing a delivery, a settlement
            # or a release listing reads moved — a scoped state turn's own publication echoes no project turn.
            self.stats["words"] = self.stats.get("words", 0) + 1
            return
        self.dirty(pid, LOG)
        if pid in self.channels:
            self.ask_side("channels")

    def rows_moved(self, home, sids):
        """The member layer's rows of `sids` moved in a project's log: its
        full turn, and where each of them is a member taken again (a join
        moves a session's project: sminos._session_project reads the logs)."""
        self.dirty(os.path.basename(home), FULL)
        if not self.started:
            return
        for cache in (sminos._RECORD_PROJECTS, sminos._SEAT_PROJECTS):
            for key in [k for k in list(cache) if k[0] in sids]:
                cache.pop(key, None)
        sminos._SEAT_PIDS.clear()
        self.rows_owed.update(sids)

    def titles(self):
        """The titles' turn of each shared project with members here
        (sminos_daemon.publish_titles, on the member layer's rows), only
        where a member's title moved since the last: a transcript's title is
        read again only once its stat key moved (sminos.transcript_titles),
        so a quiet project draws nothing. A title appended is a log fact,
        which takes the project's turn."""
        with self.inputs.lock:
            parts = {}
            for part in (self.inputs.peer_part, self.inputs.seat_part):
                for pid, sids in part.items():
                    parts.setdefault(pid, set()).update(sids)
        seen = {}
        for pid in sorted(parts):
            p = self.known.get(pid)
            if p is None or self.turns.get(pid) == FULL or not self.D.shared(p):
                continue
            titles = {sid: sminos.transcript_title(sid) for sid in parts[pid]}
            seen.update(titles)
            if all(self.titled.get(sid) == t for sid, t in titles.items()):
                continue   # no member's title moved since the last titles' turn
            sminos.deferred_reset()
            try:
                if self.D.publish_titles(p, self.members.drawn(p, self.inputs.seats)):
                    self.logs.sync(p)   # read back: a turn drawn before the drain would publish it again
                failed = sminos.deferred()   # an append that failed is counted, not raised (lifecycle's required=False)
            except self.D.MachineClaimed:
                raise
            except Exception as e:  # noqa: BLE001 — one project's failure is not the pass's
                sminos.daemon_log("titles of %s failed: %r" % (p.name, e))
                failed = True
            if failed:
                for sid in parts[pid]:
                    seen.pop(sid, None)   # looked at again next pass
        self.titled = seen

    # ------------------------------------------------ a project's turn

    def turn(self, p, kind):
        """The project's turn of `kind`; whether it finished (clean): an
        exception, a deferral counted on this thread (sminos.deferred: an
        append or outcome that failed, a journal or an end not finished, a
        lock not had), a recipient left to another run, or a release end not
        made leaves it unclean, and the caller keeps it owed."""
        self.stats["turns"] += 1
        if kind != FULL:
            self.stats[kind] += 1   # a full one is counted once it runs (below)
        D = self.D
        began = time.time()
        sminos.deferred_reset()
        clean = True
        before = ""
        out = {"reconciled": 0, "published": 0, "delivered": 0, "to": []}
        try:
            record = D.daemon_record(p)
            before = record.get("error", "")
            held = json.loads(json.dumps(record))
            all_seats = self.inputs.seats
            view = self.members.drawn(p, all_seats)
            if kind == FULL:
                self.stats["full"] += 1
                try:
                    # The registration as this binding says (project_path's rule, which the tick applied each
                    # tick): a binding that changed (a hub left the .smns) is registered whatever else moved;
                    # only one read from the checkout as it is now (binding_now), never a kept snapshot.
                    bound = self.binding_now(p)
                    if bound is not None:
                        p = bound   # the rest of the turn on it too
                        sminos.project_path(p, "log")
                except (OSError, sminos.LockBusy) as e:
                    sminos.deferred("the registration of %s: %s" % (p.name, e or "its lock is busy"))
                appended = sminos._reconcile(p, view.events, sminos._local_sessions(p, all_seats),
                                             sminos.seats_by_session(p, all_seats), all_seats,
                                             memberships=self.logs.memberships(p.home))
                out["reconciled"] = len(appended)
                if appended:
                    self.logs.sync(p)   # what it wrote, and what anyone wrote meanwhile, in the view
                    view = self.members.drawn(p, self.inputs.seats, reconciled=len(appended))
                if p.hub is not None:
                    rejoined = D.rejoin_former(p, view)
                    if rejoined:
                        out["published"] = rejoined
                        self.logs.sync(p)
                        view = self.members.drawn(p, self.inputs.seats)
                    D.notice_former_writers(p, view, record)
            else:
                # LOG can be coalesced into STATE. A late import or stale sender moves no membership row, so
                # no full reconciliation is otherwise due for this write.
                for sid in set(view.events.lineage()[0].values()):
                    row = view.info.get(sid) or {}
                    sminos.forward_late(p, view.events, sid, row.get("joined"), row.get("latest") or {})
            if kind in (FULL, STATE) and D.shared(p):
                out["published"] += D.publish_state(p, view, record, hold=self.state_hold)
                if kind == FULL:
                    out["published"] += D.publish_titles(p, view)
            if kind == FULL and p.hub is not None:
                out["published"] += D.restate_withheld(p, view)
            if kind in (FULL, STATE):
                out["published"] += D.publish_renames(p, view)
            if out["published"]:
                # What it published read back now, not at the drain its log fact asks for: a later turn's view
                # drawn before that would find a title or a rename unpublished and publish it again (RL10).
                self.logs.sync(p)
            clean &= self.deliver(p, view)
            clean &= sminos.sibling_module("sminos_release").project_pass(p, view) is not False
            self.note_releases(p, view)
            since = record.get("since") if isinstance(record.get("since"), dict) else {}
            if since and not D.shared(p):
                # A project that publishes no more holds no candidate: none to arm a deadline for.
                record.pop("since", None)
                record.pop("candidates", None)
            elif since and kind in (FULL, STATE):
                # The candidates publish_state kept, each at its hold's end; one that fell due while this turn
                # ran is taken at once (one due before it began was publish_state's to publish: if it could not,
                # the turn is unclean and owed).
                due = min(D._ts_float(x) for x in since.values()) + self.state_hold
                if due > began:
                    self.at(max(due, time.time()), ("turn", p.id, STATE, tuple(sorted(since))))
            # Only what a local turn refreshed: a sync's result and error are the side thread's (side_done).
            record["result"] = {**(record.get("result") if isinstance(record.get("result"), dict) else {}), **out}
            if str(record.get("error") or "").startswith("tick failed"):
                record["error"] = ""
            D.keep_record(p, record, held)
        except D.MachineClaimed:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — one project's failure is not the daemon's
            failed = "tick failed: %r" % (e,)
            if failed != before:
                sminos.daemon_log("tick %s failed: %r\n%s" % (p.name, e, traceback.format_exc(limit=8)))
                print("%s: tick failed: %s" % (p.name, e), file=sys.stderr)
            if not isinstance(e, sminos.LockBusy):
                # Said in daemon.json; never after a lock the loop's bound gave up (project.json's, perhaps: its
                # write would register again only to say so).
                try:
                    kept = D.daemon_record(p)
                    D.keep_record(p, {**kept, "error": failed}, kept)
                except (OSError, sminos.LockBusy):
                    pass
            return False
        due = sminos.due_at(None)
        if due is not None:
            self.at(max(due, time.time()), ("turn", p.id, FULL))   # left for a known moment (a seat's wait)
        said = {"integrated": False, "pushed": False, "archived": False, **record["result"], "error": ""}
        if D.worth_saying(said, before) and (out["reconciled"] or out["published"]):
            self.said(D.tick_line(p, said))
        return clean and not sminos.deferred()

    def state_turn(self, p, only):
        """A state turn for `only`, the sessions whose records alone moved (a
        busy/idle flip): their rows drawn (Members.rows_of), their words
        published or kept as candidates (publish_state's `only`, the rest of
        the record's candidates left as they are) with their hold's
        deadline, their renames, and their own delivery (a flip may free what
        was held for them); no other member's row, and no project-wide
        settlement or release pass (a member with a release mark asks the
        release listing, which draws the whole). Whether it finished."""
        self.stats["turns"] += 1
        self.stats["scoped"] += 1
        D = self.D
        began = time.time()
        sminos.deferred_reset()
        try:
            record = D.daemon_record(p)
            held = json.loads(json.dumps(record))
            view = self.members.rows_of(p, self.inputs.seats, only)
            if not view.members:
                return True
            if D.shared(p):
                D.publish_state(p, view, record, hold=self.state_hold, only=only)
            D.publish_renames(p, view)
            clean = self.deliver_members(p, view, view.members)
            if any(isinstance((m.record or {}).get("released"), dict) for m in view.members):
                self.release_owed.add(p.id)
            since = record.get("since") if isinstance(record.get("since"), dict) else {}
            mine = {sid: at for sid, at in since.items() if sid in only}
            if mine:
                due = min(D._ts_float(x) for x in mine.values()) + self.state_hold
                if due > began:
                    self.at(max(due, time.time()), ("turn", p.id, STATE, tuple(sorted(mine))))
            D.keep_record(p, record, held)
        except D.MachineClaimed:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — one project's failure is not the daemon's
            sminos.daemon_log("state turn of %s failed: %r\n%s" % (p.name, e, traceback.format_exc(limit=8)))
            return False
        return clean and not sminos.deferred()

    def binding_now(self, p):
        """The binding a full turn may register for `p`: its checkout's
        resolution as it is now — the kept one while its signature
        (resolution_sig) still holds, else read again — when it is still
        this project; `p` itself for a rootless registration or a root this
        process may not read (project_path keeps what it holds then). None
        when the checkout no longer resolves to this project (another
        project's now, or none): nothing is registered from it and nothing is
        owed, the registration standing as refresh_known keeps it. A moved
        binding is taken into the known projects."""
        root = p.root
        if not root or sminos.withheld(root) or not os.path.isdir(root):
            return p
        root = os.path.abspath(root)
        if root in sminos._PROJECTS and sminos._PROJECT_SIGS.get(root) != resolution_sig(root):
            self.drop_resolutions([root])   # the evidence over it taken again after this batch's turns
        now = sminos.resolve_project(root)
        if now is None or now.id != p.id or sminos.guessed(now):
            return None
        if now != p:
            sminos._HOMES.discard(p.id)   # registered this batch from another binding (an admission's): looked at again
            if self.known.get(p.id) == p:
                self.known[p.id] = now
        return now

    def deliver(self, p, view):
        """deliver_owed's turn, each recipient's pass given to a worker
        (Deliveries); the rest of it, on this thread, which waits on no
        recipient's lock: a recipient whose pass runs is left owed (its
        scope unclean), asked again at its pace. Whether every recipient's
        work here was done or handed to its worker."""
        D = self.D
        outcomes = sminos.sibling_module("sminos_outcomes")

        def busy(sid):
            key = (p.id, sid)
            if self.deliveries.busy(key):
                self.unclean(("recipient",) + key)
                return True
            return False
        clean = True
        try:
            outcomes.settle_ended_owed(p, view, skip=busy)
        except OSError as e:
            sminos.daemon_log("delivery: what is owed to ended threads of %s could not be settled: %s" % (p.name, e))
            clean = False
        try:
            outcomes.report_closed(p, view, skip=busy)
        except OSError as e:
            sminos.daemon_log("delivery: what is owed to closed sessions of %s could not be reported: %s"
                              % (p.name, e))
            clean = False
        try:
            # Before this turn submits any pass: a refusal settled already is reported whatever the next push
            # waits on (a worker submitted here would make its recipient busy, and the report skipped each time).
            outcomes.report_refused(p, view, skip=busy)
        except OSError as e:
            sminos.daemon_log("delivery: what the sessions of %s dropped could not be reported: %s" % (p.name, e))
            clean = False
        present = set()
        clean &= self.deliver_members(p, view, view.members, present)
        for key in [k for k in D._HELD_PASSES if k[0] == p.id and k not in present]:
            del D._HELD_PASSES[key]
        self.queries.turned(p.id)
        for scope in [s for s in self.owed if s[0] == "recipient" and s[1] == p.id]:
            # Deliverable here no more (its member left, moved or is no longer addressed): no recipient's run is
            # owed; what its leaving owes (ended or closed debts, above) keeps the project's own scope dirty.
            if scope[1:] not in present and not self.deliveries.busy(scope[1:]):
                del self.owed[scope]
        return clean

    def deliver_members(self, p, view, members, present=None):
        """Each of `members` the log addresses here given its delivery pass on
        a worker (one whose pass runs is asked again at its done; one whose
        whole backlog was held and whose reads stand is passed by). `present`
        gets each recipient key looked at. Whether all were handed over."""
        D = self.D
        to = sminos.delivery_addressees(p, view.events)
        present = set() if present is None else present
        for m in members:
            if not (m.local and m.session) or m.session not in to:
                continue
            key = (p.id, m.session)
            present.add(key)
            if self.deliveries.busy(key):
                self.deliveries.again.add(key)   # new work while its pass runs: run again at its done
                continue
            held = sminos.hold_for(m.session)
            memory = D._HELD_PASSES.get(key)
            reads = D.held_reads(p, view, m.session) if held else None
            if memory is not None and reads is not None and D._same_reads(memory, reads) and not D._fell_due(reads) \
                    and key not in self.deliveries.due_keys:   # a sender's call runs its pass, held or not
                continue
            D._HELD_PASSES.pop(key, None)
            owed = sminos._owed(to[m.session], m.session, sminos.delivered_load(p, m.session))
            if not owed:
                self.clean(("recipient",) + key)
                continue
            self.deliveries.submit(Job(key, p, m, view.events.for_delivery(m.session), held, reads, owed))
        return True

    def note_releases(self, p, view):
        """After a turn's release listing (sminos_release.project_pass): whether
        a local member of the project holds a release mark (its listing is
        asked again after a delivery or a reply: release_pass), and the
        earliest expiry the listing would end (a lane B mark's: a lane A one
        is held and never ended) as the project's deadline, armed only while
        it is ahead: one past it that the listing could not end leaves the
        turn unclean, run again at its pace. Every turn takes it again, so
        the start's full turns reconstruct it."""
        rel = sminos.sibling_module("sminos_release")
        records = sminos.records_module()
        soonest, found = None, False
        for m in view.members:
            raw = (m.record or {}).get("released") if m.local and m.session else None
            if not isinstance(raw, dict):
                continue
            found = True
            # Only one the listing would end: lane B, its process not running (project_pass's rule).
            mark = records.released(m.record)
            at = sminos._ts_epoch(mark.get("at")) if mark is not None \
                and sminos.peer_for_session(m.session) is None else None
            if at is not None:
                soonest = at if soonest is None else min(soonest, at)
        if not found:
            self.released_in.discard(p.id)
            self.release_due.pop(p.id, None)
            return
        self.released_in.add(p.id)
        if soonest is None:
            self.release_due.pop(p.id, None)
            return
        due = soonest + rel.end_after() + 0.01
        self.release_due[p.id] = due
        if due > time.time():
            self.at(due, ("turn", p.id, LOG))

    def release_pass(self):
        """The release listing of each project asked again (a delivery done
        for a released session, the replies' pass): what it holds moved."""
        owed, self.release_owed = self.release_owed, set()
        rel = sminos.sibling_module("sminos_release")
        for pid in sorted(owed):
            p = self.known.get(pid)
            if p is None:
                continue
            try:
                view = self.members.drawn(p, self.inputs.seats)
                rel.project_pass(p, view)
                self.note_releases(p, view)
            except self.D.MachineClaimed:
                raise
            except Exception as e:  # noqa: BLE001 — one project's failure is not the loop's
                sminos.daemon_log("release listing of %s failed: %r" % (p.name, e))

    # ------------------------------------------------ the threads

    def sweep(self):
        """The thread sweep over the threads owed (all of them at a pass):
        one that left a stop, a closing or an end undone (a lock it would
        not wait for, a wake lock held: sminos.deferred) keeps the sweep owed,
        its scope ("sweep",) run again whole at its pace until a whole sweep
        is clean."""
        only = self.threads_owed
        self.threads_owed = set()
        live = self.p.sessions.live()
        presence = self.p.sessions.presence
        visit = set()
        sminos.deferred_reset()
        try:
            soonest = self.D.sweep_threads(running=live, only=only, grace=self.stop_grace,
                                           absent=lambda sid: presence(sid) == "absent", ending_ok=only is None,
                                           visit=visit)
        except self.D.MachineClaimed:
            raise
        except Exception:
            self.unclean(("sweep",))
            raise
        if sminos.deferred():
            self.unclean(("sweep",))
        elif only is None:
            self.clean(("sweep",))   # only a clean whole sweep clears it: a part says nothing of the threads it left
        if soonest is not None:
            # The candidates, and the starting wakes, whose grace ends then (each is visited again; the rest stand
            # as they are).
            held = self._candidates() | visit
            self.at(soonest + 0.01, ("threads", tuple(sorted(held))))

    def _candidates(self):
        try:
            d = sminos.json_at(self.D.daemon_path(self.D.THREAD_SWEEP))
        except (OSError, ValueError):
            return set()
        c = d.get("candidates") if isinstance(d, dict) else None
        return set(c) if isinstance(c, dict) else set()

    # ------------------------------------------------ the side thread

    def ask_side(self, *what):
        self.side["again"].update(what)

    def side_scope(self, job):
        return ("mirror", job[1]) if isinstance(job, tuple) and job[0] == "mirror" else ("side", job)

    def start_side(self):
        if self.side["running"] is not None or not self.side["again"] or self.side.get("closed"):
            return
        # The replies' and channels' passes first, git (a fetch can take its timeout) after them.
        jobs = sorted(self.side["again"], key=lambda j: (isinstance(j, tuple), str(j)))
        self.side["again"] = set()
        self.side["running"] = jobs
        channels = list(self.channels.values())
        all_seats = self.inputs.seats
        projects = dict(self.known)
        t = self.side["thread"] = threading.Thread(target=self._side, args=(jobs, channels, all_seats, projects),
                                                   name="side", daemon=True)
        t.start()

    def _side(self, jobs, channels, all_seats, projects):
        """The passes that push or wait on the network, off the loop's
        thread: the words door's replies, the channels', a mirror's sync,
        an archive's run, and the slow duties. Posts each job's outcome
        (clean or not), the channels left owed, git's fields of daemon.json,
        and when the channels' pass began."""
        D = self.D
        errors, fields, ok, unclean, heads = [], [], {}, set(), {}
        for job in jobs:
            good = True
            try:
                if job == "replies":
                    D.reply_pass(D.nudged_at())
                elif job in ("sheets", "sheet-nudge"):
                    D.sheet_pass(nudged=job == "sheet-nudge")
                elif job == "channels":
                    D.channel_pass(channels, all_seats, unclean=unclean, paced=self.channel_paced, failed=heads)
                elif job == "duties":
                    D.derive_duty()
                    D.bridge_duty()
                    D.override_duty()
                    D.spawn_duty()
                    D.move_duty()
                    sminos.rotate_daemon_log()
                elif isinstance(job, tuple) and job[0] in ("mirror", "archive"):
                    p = projects.get(job[1])
                    if p is not None and (job[0] != "mirror" or D.mirrored(p)):
                        got = self._git(job[0], p)
                        good = not got.get("error")
                        fields.append((p, got))
            except D.MachineClaimed as e:
                self.post(("claimed", e))   # the loop's to raise, on its thread: daemon run refuses to run
                return
            except Exception as e:  # noqa: BLE001
                errors.append("%s failed: %r" % (job, e))
                good = False
            ok[job] = good
        self.post(("side-done", jobs, errors, fields, ok, unclean, heads))

    def _git(self, what, p):
        """A mirror's sync or an archive's run, on the side thread: the fields
        of the project's daemon.json it refreshed (its sync result, its
        error, the archive's run record), which the loop's thread merges
        into the record as it is then (side_done): daemon.json has one
        writer, and each job writes only what it refreshed."""
        D = self.D
        record = json.loads(json.dumps(D.daemon_record(p)))   # read only: what the archive's due reads
        errors, result = [], {}
        if what == "mirror":
            log = D.log_dir(p)
            looked = None
            result = {"integrated": False, "pushed": False}
            try:
                result["integrated"] = bool(D.sync_in(p))
                if result["integrated"]:
                    looked = D._LOOKED.get(log)   # what its fetch found, before sync_out takes it
                    result["pushed"] = bool(D.sync_out(p))
            except D.SyncFailed as e:
                errors.append(str(e))
            # A failed sync is owed (its scope unclean); its pull's own pace backs off as a quiet one does.
            self.mirror_moved[p.id] = looked is not None and looked != self.mirror_seen.get(p.id)
            self.mirror_seen[p.id] = looked
        else:
            archived, error = sminos.sibling_module("sminos_archive").duty(p, record)
            result = {"archived": bool(archived)}
            if error:
                errors.append("archive: %s" % error)
        error = "; ".join(errors)
        if error and error != record.get("error"):
            sminos.daemon_log("sync %s: %s" % (p.name, error))
        out = {"result": result, "error": error}
        if what == "archive" and "archive" in record:
            out["archive"] = record["archive"]
        return out

    def channel_paced(self, cid):
        """sminos_channels.deliver's `paced` for a channel (the side thread
        asks it): a thread's head whose push failed is not tried again
        before the interval after that attempt, however many passes run
        (a hint never counts an attempt); every other channel and thread
        runs at once."""
        def paced(tid, writer, w, e):
            if w.get("pending") != e["seq"] or not w.get("attempts") or w.get("pushed"):
                return False
            at = self.channel_fail_at.get((cid, tid, writer, e["seq"]))
            return at is not None and time.time() - at < self.interval
        return paced

    def channel_heads(self, heads):
        """After a channels' pass: each failed head (channel, thread, writer,
        seq) is tried again at its own deadline, the interval after its
        attempt (E5's pace, not the scope's backoff); a head the pass found
        not due yet keeps the deadline its failure armed."""
        now = time.time()
        for key in [k for k, at in self.channel_fail_at.items() if now - at >= self.interval]:
            del self.channel_fail_at[key]   # past its pace: a later failure is stamped again
        for cid, got in heads.items():
            for tid, writer, seq in got:
                if writer is not None:
                    self.channel_fail_at[(cid, tid, writer, seq)] = now
                    self.at(now + self.interval, ("channels",))
                else:
                    due = [at + self.interval for (c, t, _, _), at in self.channel_fail_at.items()
                           if c == cid and t == tid]
                    self.at(min(due) if due else now + self.interval, ("channels",))

    def side_done(self, jobs, errors, fields=(), ok=None, unclean=(), heads=None):
        self.side["running"] = None
        if heads is not None and "channels" in jobs:
            self.channel_heads(heads)
        for p, got in fields:
            record = self.D.daemon_record(p)
            held = json.loads(json.dumps(record))
            record["result"] = {**(record.get("result") if isinstance(record.get("result"), dict) else {}),
                                **got.get("result", {})}
            if "archive" in got:
                record["archive"] = got["archive"]
            if got.get("error") or not str(record.get("error") or "").startswith("tick failed"):
                record["error"] = got.get("error", "")   # a turn's failure stands until a turn clears it
            try:
                self.D.keep_record(p, record, held)
            except OSError as e:
                sminos.daemon_log("daemon run: the record of %s could not be kept: %s" % (p.name, e))
        if "replies" in jobs:
            self.release_owed |= self.released_in   # a reply settled or published moves what is held
        for e in errors:
            sminos.daemon_log("daemon run: %s" % e)
        for job in jobs:
            self.settled(self.side_scope(job), (ok or {}).get(job, True))
        if "channels" in jobs:
            for cid in self.channels:
                self.settled(("channel", cid), cid not in unclean)
        if "duties" in jobs:
            # Their own pace: a derivation is due DERIVE_EVERY after the
            # latest start (sminos_daemon.derive_duty), the sweeps hourly.
            every = self.D.derive_every()
            self.at(time.time() + (min(self.sweep_every, every) if every > 0 else self.sweep_every), ("duties",))
        for job in jobs:
            if isinstance(job, tuple) and job[0] == "mirror":
                pid = job[1]
                p = self.known.get(pid)
                if p is None or not self.D.mirrored(p):
                    self.forget_mirror(pid)
                    continue
                # A pull's own pace: an interval after a sync that found
                # something (a conversation through the mirror goes on at
                # about the tick's pace), doubled while each finds nothing,
                # up to mirror_every (a quiet mirror costs a fetch that long).
                gap = self.interval if self.mirror_moved.pop(pid, False) \
                    else min(self.mirror_every, 2 * self.mirror_gap.get(pid, self.interval / 2))
                self.mirror_gap[pid] = max(gap, min(self.interval, self.mirror_every))
                self.mirror_due[pid] = time.time() + self.mirror_gap[pid]
                self.at(self.mirror_due[pid], ("mirror", pid))

    def forget_scopes(self):
        """The owed scopes of projects and channels known here no more
        dropped (and what the backstop remembered of them): nothing of them
        is run again."""
        for scope in list(self.owed):
            if scope[0] in ("project", "recipient") and scope[1] not in self.known \
                    or scope[0] == "channel" and scope[1] not in self.channels:
                del self.owed[scope]
        for key in [k for k in self.looked if k[0] not in self.known]:
            del self.looked[key]

    def forget_mirror(self, pid):
        """A project mirrored no more (or known no more): its pull's pace and
        what is owed of its sync dropped."""
        self.mirror_due.pop(pid, None)
        self.mirror_gap.pop(pid, None)
        self.mirror_moved.pop(pid, None)
        self.mirror_seen.pop(pid, None)
        self.owed.pop(("mirror", pid), None)

    def mirrors_moved(self, before):
        """After the known projects changed (`before`, as they were): a project
        newly mirrored, or whose remote moved, is synced at once; one
        mirrored no more is forgotten."""
        for pid, p in self.known.items():
            was = before.get(pid)
            if self.D.mirrored(p) and (was is None or not self.D.mirrored(was) or was.remote != p.remote):
                self.ask_side(("mirror", pid))
        for pid in list(self.mirror_due):
            p = self.known.get(pid)
            if p is None or not self.D.mirrored(p):
                self.forget_mirror(pid)

    # ------------------------------------------------ status

    def figures(self):
        return {**self.stats, "deliveries": dict(self.deliveries.stats),
                "pending": sum(1 for s in self.owed if s[0] == "recipient"), "owed": len(self.owed),
                "running": len(self.deliveries.running), "lingering": len(self.inputs.lingering),
                "whole": self.logs.stats.get("whole", 0), "deadlines": len(self.keyed),
                **({"thin": self.queries.figures()} if self.queries.stats else {}),
                **({"tasks": {k: v for k, v in self.tasks.figures().items() if k != "marks"}}
                   if self.tasks is not None else {}),
                **({"spawned": self.spawned.figures()} if self.spawned is not None else {})}
