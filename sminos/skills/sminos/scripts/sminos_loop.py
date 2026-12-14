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
  reconciliation's input, so a busy/idle flip's own word comes back as a
  log turn alone), its
  local evidence (seats, this machine's sessions, their records, threads)
  moved, a deadline of its own fell due, or a pass looks; a turn for a log
  that moved with no row moving (a `say`) delivers and lists releases
  only. Reconciliation reads the rows' memberships
  (Logs.memberships), never the whole log; an action that iterates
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
  absence. Evidence dropped gives its projects a full turn then and one
  more STOP_GRACE later, once a drop (a reaping is no fact: an end the
  first deferred is tried at the second, then only by the pass); a thread
  record's fact also gives its open journal's project a full turn. Every
  effect that cannot be taken back reads the engine's records afresh at
  its own boundary (sminos.absent_now), whatever the projection said.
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
  archive) run on a side thread, the channels' at most once an interval
  (their pushes count attempts too), git's fields of daemon.json handed
  back to this thread, its one writer. A mirror is pushed at a local append and
  pulled on its own pace: an interval after a sync that found something,
  doubled while quiet, up to MIRROR_EVERY.
- **The start** gives every known project a full turn, in START_SLICE
  batches: first a log turn (delivery from the rows as the log holds
  them) of each project with members here, then the full turns — those
  whose log addresses a session with evidence here (a cold home's
  recipients are members only once reconciled), then those with members
  here, then the rest; a fact's turn goes ahead of the backlog, and
  delivery runs between slices.
- **Nudges.** daemon/nudge touched, or a `nudge` poke: what waits on a
  dependency is passed again (each recipient left owed, its failed pushes
  still paced), and the replies' and channels' passes run; a poke naming a
  project is that project's turn. A touch no poke of this version
  accounts for is an older copy's: the waiter looks at every writer
  file's stat key (Projection's writer pass).

Every obligation keeps a reason to run again (E5): a failed push its retry
deadline, a held one its memory's inputs (held_reads) or its wake's due
time, a state candidate its hold, a stop candidate its grace, an absence its
grace, the rest the pass. At start every known project has a full turn and
every thread is swept: what the files say is owed is found again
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


READY_WAIT = 30.0       # s the loop waits for the waiter's setup and baseline before it falls back to the tick
FALLBACK = "fallback"   # Loop.run's answer when it never started: daemon run runs the tick's loop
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


_GITFILES = {}   # a .git file → (its stat key, what it leads to: _gitfile_target's answer)


def _gitfile_target(gitfile, key):
    """What a .git file leads to, read again only when its stat key moved:
    ("worktree", common dir) for a linked worktree (its gitdir holds a
    `commondir`); ("gitdir", gitdir) for a checkout whose git dir lives
    elsewhere (`--separate-git-dir`, a submodule): its config is read, and
    nothing above it; ("?", "") where the gitdir or the common dir is one
    this process may not look at (sminos.withheld: neither opened nor
    stat'd); ("", "") for none."""
    held = _GITFILES.get(gitfile)
    if held is not None and held[0] == key:
        return held[1]
    out = ("", "")
    try:
        with open(gitfile) as f:
            line = f.read(4096).strip()
        if line.startswith("gitdir:"):
            gitdir = os.path.normpath(os.path.join(os.path.dirname(gitfile), line[len("gitdir:"):].strip()))
            if sminos.withheld(gitdir):
                out = ("?", "")
            else:
                try:
                    with open(os.path.join(gitdir, "commondir")) as f:
                        common = os.path.normpath(os.path.join(gitdir, f.read(4096).strip()))
                    out = ("?", "") if sminos.withheld(common) else ("worktree", common)
                except FileNotFoundError:
                    out = ("gitdir", gitdir)
                except OSError:
                    out = ("?", "")
    except OSError:
        pass
    _GITFILES[gitfile] = (key, out)
    return out


def _folder_key(d, memo, visiting=frozenset()):
    """What a resolution reads at one folder: its .smns and its .git (a
    repository's config; a linked worktree's common dir's, and the folders
    at and above its main checkout, each followed once: `visiting`), by
    stat key. A folder's own mtime is not in it: the home's moves at every
    file made there."""
    if memo is not None and d in memo:
        return memo[d]
    git = os.path.join(d, ".git")
    gk = _key(git)
    extra = None
    if isinstance(gk, tuple):
        if os.path.isdir(git):
            extra = _key(os.path.join(git, "config"))
        else:
            kind, where = _gitfile_target(git, gk)
            if kind == "?":
                extra = "?"
            elif kind == "gitdir":
                extra = (where, _key(os.path.join(where, "config")))
            elif kind == "worktree":
                main = os.path.dirname(where)
                seen = visiting | {d}
                extra = (where, _key(os.path.join(where, "config")),
                         tuple("loop" if a in seen else _folder_key(a, memo, seen) for a in sminos._ancestors(main)))
    out = (_key(os.path.join(d, sminos.SMNS)), gk, extra)
    if memo is not None:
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
    out = [_key(sminos.org_path()), _key(sminos.sibling_module("sminos_rl10").identity_path())]
    real = os.path.realpath(cwd)
    for top in dict.fromkeys((cwd, real)):
        if top != cwd and sminos.withheld(top):
            out.append("?")
            continue
        out.append(tuple(_folder_key(d, memo) for d in sminos._ancestors(top)))
    return tuple(out)


def loop_wanted():
    """Whether `daemon run` runs on the projection (this module), or today's
    tick (SMINOS_DAEMON_LOOP=tick: the rollback, and the bench's A/B, until
    M7 of the events spec retires it)."""
    return os.environ.get("SMINOS_DAEMON_LOOP", "") != "tick"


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
        self.restated = set()    # projects where a session's record alone moved since the loop last took them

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
        came, went or moved), and in `self.restated` those where only its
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
        self.lingering.pop(sid, None)
        where = None
        cwd = rec.get("cwd")
        if sminos.UUID_RE.fullmatch(sid) and isinstance(cwd, str) and cwd \
                and str(rec.get("pid")) not in sminos.internal_pids():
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
                    if held is None:
                        moved.add(value[0])
                    else:
                        self.restated.add(value[0])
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

    def busy(self, key):
        return key in self.running or any(j.key == key for j in self.queue)

    def submit(self, job):
        if self.busy(job.key):
            self.again.add(job.key)
            return
        self.queue.append(job)
        self._start()

    def _start(self):
        while self.queue and len(self.running) < self.workers and not self.closed:
            job = self.queue.popleft()
            self.running.add(job.key)
            t = threading.Thread(target=self._run, args=(job,), name="delivery", daemon=True)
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

    def _run(self, job):
        began = time.monotonic()
        result, error, after = None, None, None
        try:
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
        ms = (time.monotonic() - began) * 1000
        self.threads.discard(threading.current_thread())
        self.loop.post(("done", job, result, error, after, ms))

    def done(self, job, result, error, after, ms):
        """On the loop's thread: what the pass left, each obligation given its
        reason to run again (E5)."""
        self.running.discard(job.key)
        self.stats["passes"] += 1
        self.stats["max_ms"] = max(self.stats["max_ms"], round(ms, 1))
        loop, D = self.loop, self.loop.D
        project, sid = job.project, job.member.session
        if error is not None:
            sminos.daemon_log("delivery to %s in %s failed: %s" % (sid[:8], project.name, error))
            loop.at(time.time() + loop.interval, ("turn", project.id, LOG))
        else:
            now = time.time()
            retry = None
            for e, outcome in result.get("outcomes", ()):
                if isinstance(outcome, str) and outcome.startswith("failed"):
                    self.stats["failed"] += 1
                    self.fail_at[(job.key, e["writer"], e["seq"])] = now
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
            if result.get("delivered"):
                loop.said("%s: delivered %d to %s" % (project.name, result["delivered"], job.member.alias))
            if job.held and after is not None and D.all_held(result, job.owed) and not after[0]:
                # The memory of a pass that found every writer held: what it read before, the delivery record
                # as it left it (deliver_owed's rule).
                D._HELD_PASSES[job.key] = job.reads[:1] + (after[1],) + job.reads[2:]
                due = job.reads[-1][1] if job.reads[-1] is not None else None
                if due is not None:
                    loop.at(due, ("turn", project.id, LOG))
            if result.get("pending") and not result.get("paced") and retry is None:
                loop.pending.add(job.key)   # what waits on a dependency: a nudge, a fact or the pass asks again
            else:
                loop.pending.discard(job.key)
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

    def __init__(self, projection, interval=5.0, log=None, out=None):
        import sminos_daemon as D
        self.D = D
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
        self.cv = threading.Condition()
        self.inbox = collections.deque()
        self.heap = []
        self.seq = itertools.count()
        self.keyed = {}           # deadline key → its time (the earliest kept; a later one for the key is dropped)
        self.turns = {}           # project id → the turn owed (FULL over STATE over LOG)
        self.known = {}           # project id → its Project (registrations, resolved at a pass)
        self.channels = {}        # channel id → its Project
        self.threads_owed = set()   # thread ids the sweep visits next
        self.pending = set()      # (project id, session) left owed on a dependency
        self.side = {"running": None, "again": set()}   # the side thread's job and what is asked of it next
        self.mirror_due = {}      # project id → when its mirror syncs next
        self.mirror_gap = {}      # project id → the gap after its last sync (doubled while quiet, up to mirror_every)
        self.mirror_moved = {}    # project id → whether its last sync found anything new (written by the side thread)
        self.mirror_seen = {}     # project id → the mirror's state its last sync found (the side thread's)
        self.stats = {"batches": 0, "turns": 0, "full": 0, "facts": 0, "nudges": 0, "writerPasses": 0}
        self.next_pass = 0.0
        self.passes = 0
        self.identity_key = None
        self.backlog = set()      # projects whose first full turn the start still owes (begin)
        self.start_delivered = set()   # backlog projects with members here given their start's log turn
        self.start_owed = set()   # backlog projects whose log addresses a session with evidence here (begin)
        self.created = time.monotonic()
        self.began = time.monotonic()
        self.launched = {}        # live session → its launch directory at the last pass (relocated)
        self.rows_owed = set()    # sessions whose rows moved: where each is a member, taken again (rows_moved)
        self.titled = {}          # session → its transcript's title at the last titles' turn (titles)
        self.refusals = {}        # session → its bridge's kept refusals as last seen (bridge_kept)
        self.released_in = set()  # projects whose last turn had a local member with a release mark
        self.release_owed = set()   # projects whose release listing is asked again (release_pass)
        self.started = False
        self.restart = False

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

    def dirty(self, pid, kind):
        rank = {LOG: 0, STATE: 1, FULL: 2}
        if pid and rank[kind] > rank.get(self.turns.get(pid), -1):
            self.turns[pid] = kind
        self.backlog.discard(pid)   # asked for by a fact: ahead of the start's backlog

    def said(self, line):
        self.out(line)

    def install(self):
        """The loop's hooks into sminos and the projection."""
        sminos.LOCAL_SESSIONS[:] = [self.inputs.local]
        sminos.PEER_RECORDS[:] = [self.p.sessions.peer_records]
        sminos.RESOLUTION_SIG[:] = [resolution_sig]
        self.p.owner = self.post
        self.p.sessions.subscribe(lambda sid: self.post(("presence", sid)))
        self.p.sessions.record_listeners.append(lambda sids: self.post(("records", tuple(sids))))
        self.logs.subscribe(self.rows_moved)
        self.logs.subscribe_log(self.log_moved)

    def uninstall(self):
        sminos.LOCAL_SESSIONS[:] = []
        sminos.PEER_RECORDS[:] = []
        sminos.RESOLUTION_SIG[:] = []
        self.p.owner = None

    def run(self, stop, between=None):
        """Until `stop` (a list, SIGTERM's) holds anything or `between()`
        (after each batch) says to restart: True for a restart in place,
        which a waiter thread that died also asks for (the loop would run
        on facts that no longer come); FALLBACK, before anything is
        installed, when the waiter failed or did not become ready within
        READY_WAIT (daemon run then runs the tick's loop)."""
        if not self.p.ready.wait(READY_WAIT) or self.p.failed:
            self.log("daemon run: the waiter %s; running the tick's loop instead" % (
                "failed (%s)" % self.p.failed if self.p.failed else "was not ready in %gs" % READY_WAIT))
            return FALLBACK
        self.stats["readyMs"] = round((time.monotonic() - self.created) * 1000, 1)   # the projection's baseline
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
        is found again (a restart in place reconstructs this way)."""
        began = time.monotonic()
        sminos.forget_caches()
        self.logs.drain()
        self.stats["drainMs"] = round((time.monotonic() - began) * 1000, 1)
        self.inputs.read_seats()
        live = self.p.sessions.live()
        self.inputs.all_sessions(live)
        self.relocated(live)   # seeds what each live session was launched in
        self.refresh_known()
        self.stats["inputsMs"] = round((time.monotonic() - began) * 1000, 1)
        for pid in self.known:
            self.dirty(pid, FULL)
        self.backlog = set(self.known)   # each its first full turn, in slices (batch), members here first
        # A cold home's recipients are no members until reconciled, so its log turn delivers nothing: the projects
        # whose log addresses a session of this machine take their full turns before the rest.
        self.start_owed = {pid for pid, p in self.known.items()
                           if set(self.logs.delivery(p.home).recipients()) & set(self.inputs.local(p))}
        self.began = began
        self.threads_owed = None   # every thread
        self.ask_side("replies", "channels", "duties")
        for pid, p in self.known.items():
            if self.D.mirrored(p):
                self.ask_side(("mirror", pid))   # attached on first sight, and what the remote holds integrated
        self.next_pass = time.time() + self.sweep_every
        self.at(self.next_pass, ("pass",))
        self.started = True
        self.batch([])
        self.stats["firstMs"] = round((time.monotonic() - began) * 1000, 1)

    def started_whole(self):
        """Every project's first full turn taken: the start's figure."""
        self.stats["startMs"] = round((time.monotonic() - self.began) * 1000, 1)
        self.p.note_loop(self.figures())
        self.log("daemon run on the projection: started over %d projects, %d channels in %.0f ms (the first "
                 "slice, members here first, in %.0f ms)" % (len(self.known), len(self.channels),
                                                               self.stats["startMs"], self.stats.get("firstMs", 0)))

    def admit(self, p, sid=""):
        """A project first seen under a live session's record registered here
        (project_path writes its project.json: map_sessions' rule) and known
        at once, so the full turn its evidence asks for finds it."""
        if p.id in self.known:
            return
        try:
            sminos.project_path(p, "log")
        except OSError as e:
            sminos.daemon_log("daemon run: registering the project of %s failed: %s" % (sid[:8], e))
            return
        self.known[p.id] = p

    def refresh_known(self):
        """The registrations read, each project resolved as its .smns says now
        (tick_all's rule): the projects new or moved since."""
        known, channels = sminos.known_kinds(self.inputs.seats)
        fresh = {}
        for p in known:
            got = sminos.resolve_project(p.root) if p.root and not sminos.read_refused(p.root) \
                and os.path.isdir(p.root) else None
            fresh[p.id] = got if got is not None and got.id == p.id else p
        moved = {pid for pid, p in fresh.items() if self.known.get(pid) != p}
        self.known = fresh
        self.channels = {c.id: c for c in channels}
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
            if kind == "done":
                self.deliveries.done(*item[1:])
            elif kind == "side-done":
                self.side_done(*item[1:])
            elif kind == "claimed":
                raise item[1]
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
        if presence:
            live = self.p.sessions.live()
            internal = sminos.internal_pids()
            with self.inputs.lock:
                self.inputs.forks = {sid for sid, r in live.items() if str(r.get("pid")) in internal}
            threads = sminos.threads_module()
            for sid in sorted(presence):
                for pid in self.inputs.session(sid, live):
                    self.dirty(pid, FULL)
                t = threads.thread_of(sid)
                if t is not None and self.threads_owed is not None:
                    self.threads_owed.add(t["thread"])
            for pid in self.inputs.restated:
                self.dirty(pid, STATE)
            self.inputs.restated = set()
        self.logs.drain()
        self.take_rows()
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
            self.backlog.discard(pid)
            p = self.known.get(pid)
            if p is None:
                if pid in self.channels:
                    self.ask_side("channels")
                continue
            self.turn(p, kind)
        if self.release_owed:
            self.release_pass()
        if self.threads_owed is None or self.threads_owed:
            self.sweep()
        if self.rows_owed:
            self.at(time.time(), ("rows",))
        if self.started and not self.backlog and "startMs" not in self.stats:
            self.started_whole()
        self.start_side()
        self.D.mark_tick()
        self.p.note_loop(self.figures())
        # The whole log is read only by an action's path, and kept for nothing past this batch.
        sminos._LOG_FILES.clear()
        sminos._MERGED.clear()
        sminos._PROJECTED.clear()
        sminos._MEMOS.clear()

    def fact(self, f):
        cls, path = f.cls, f.path
        if cls == "log":
            home = self.logs.project_of(path)
            if home is not None:
                pid = os.path.basename(home)
                self.dirty(pid, LOG)
                if pid in self.channels:
                    self.ask_side("channels")
                p = self.known.get(pid)
                if p is not None and self.D.mirrored(p):
                    # A local append pushed at once: the side thread runs one sync and keeps one asked
                    # behind it, so a burst is one or two syncs (an integration's own writes ask one more,
                    # which finds nothing).
                    self.ask_side(("mirror", pid))
        elif cls == "seat":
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
            pid = os.path.basename(os.path.dirname(path))
            for moved in self.refresh_known() | {pid}:
                self.dirty(moved, FULL)
        elif cls == "words":
            self.ask_side("replies")
        elif cls == "bridge-kept":
            self.bridge_kept(os.path.basename(path)[:-len(".json")])
        elif cls == "uplink":
            # The hub answered: a confirmation naming this machine the archive's is run on (sminos_archive.due).
            p = self.known.get(os.path.basename(os.path.dirname(path)))
            if p is not None and p.hub is not None and p.remote:
                self.ask_side(("archive", p.id))

    def bridge_kept(self, sid):
        """A bridge child rewrote what it keeps for `sid`: when the refusals it
        keeps moved (sminos_bridge.load_kept's `refused`), a log turn of each
        hub project the session is a member of, whose delivery reports them
        (sminos_outcomes.report_refused; one whose delivery is running is
        reported after it, Deliveries.done). The kept file moves with every
        delivery the child marks: only a moved refusal costs a turn."""
        refused = sminos.sibling_module("sminos_bridge").load_kept(sid).get("refused") or []
        sig = (len(refused), json.dumps(refused[-1], sort_keys=True) if refused else "")
        if self.refusals.get(sid) == sig:
            return
        self.refusals[sid] = sig
        if not refused:
            return
        for home in self.logs.homes_of(sid):
            p = self.known.get(os.path.basename(home))
            if p is not None and p.hub is not None:
                self.dirty(p.id, LOG)

    def nudged(self):
        """A nudge: what waits on a dependency passed again, and the side
        passes (the module docstring)."""
        for pid, sid in sorted(self.pending):
            self.dirty(pid, LOG)
        self.ask_side("replies", "channels")
        try:
            self.watch.look(self.D.nudged_at())
        except AttributeError:
            pass

    def due(self, key):
        what = key[0]
        if what == "turn":
            self.dirty(key[1], key[2])
        elif what == "absent":
            for pid in self.inputs.absent(key[1], self.p.sessions.presence(key[1])):
                self.dirty(pid, FULL)
                # One more full turn after STOP_GRACE, once per drop of the evidence (no fact follows a reaping):
                # an end its reconciliation deferred (a zombie still answering kill(0), an append that failed)
                # is tried again then, and after that only by the pass.
                self.at(time.time() + self.stop_grace, ("turn", pid, FULL))
        elif what == "threads":
            if self.threads_owed is not None:
                self.threads_owed.update(key[1])
        elif what == "mirror":
            self.mirror_due.pop(key[1], None)
            self.ask_side(("mirror", key[1]))
        elif what == "pass":
            self.pass_()
        elif what == "duties":
            self.ask_side("duties")
        elif what == "channels":
            self.ask_side("channels")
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
        self.passes += 1
        resolved = self.revalidate()
        live = self.p.sessions.live()
        moved = self.relocated(live)
        moved |= (self.inputs.read_seats() if resolved else set()) | self.inputs.all_sessions(live) \
            | self.refresh_known()
        ident = _key(sminos.sibling_module("sminos_rl10").identity_path())
        if self.identity_key is not None and ident != self.identity_key:
            moved |= {pid for pid, p in self.known.items() if p.hub is not None}   # a rename: rejoins (rejoin_former)
        self.identity_key = ident
        for pid, p in self.known.items():
            # An owed restatement's backstop: its poke is lossy, the file it left is not.
            if p.hub is not None and isinstance(_key(os.path.join(p.home, self.D.RESTATE_FILE)), tuple):
                moved.add(pid)
        for pid in moved:
            self.dirty(pid, FULL)
        self.titles()
        for pid, sid in sorted(self.pending):
            self.dirty(pid, LOG)
        for pid, p in self.known.items():
            if p.hub is not None and p.remote:
                self.ask_side(("archive", pid))   # its due (sminos_archive.due) reads uplink.json alone
        self.threads_owed = None
        self.ask_side("replies", "channels")
        self.next_pass = time.time() + self.sweep_every
        self.at(self.next_pass, ("pass",))

    def revalidate(self):
        """The resolutions kept across passes (sminos.forget_caches'
        keep_resolution) checked against what they read (resolution_sig):
        one that moved is read again; every RESOLVE_WHOLE passes all are,
        for an input no signature names."""
        if self.passes % RESOLVE_WHOLE == 0:
            sminos.forget_caches()   # `launched` stays: a move is told against the directory last seen
            return True
        memo = {}
        stale = [cwd for cwd in list(sminos._PROJECTS)
                 if sminos._PROJECT_SIGS.get(cwd) != resolution_sig(cwd, memo)]
        self.stats["resolvedAgain"] = self.stats.get("resolvedAgain", 0) + len(stale)
        for cwd in stale:
            sminos._PROJECTS.pop(cwd, None)
            sminos._PROJECT_SIGS.pop(cwd, None)
        if stale:
            # What derives from a directory's project, taken again over the kept resolutions.
            sminos._SEAT_PROJECTS.clear()
            sminos._RECORD_PROJECTS.clear()
            sminos._SEAT_PIDS.clear()
        return bool(stale)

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
            try:
                self.D.publish_titles(p, self.members.drawn(p, self.inputs.seats))
            except self.D.MachineClaimed:
                raise
            except Exception as e:  # noqa: BLE001 — one project's failure is not the pass's
                sminos.daemon_log("titles of %s failed: %r" % (p.name, e))
                for sid in parts[pid]:
                    seen.pop(sid, None)   # looked at again next pass
        self.titled = seen

    # ------------------------------------------------ a project's turn

    def turn(self, p, kind):
        self.stats["turns"] += 1
        D = self.D
        record = D.daemon_record(p)
        before = record.get("error", "")
        held = json.loads(json.dumps(record))
        out = {"integrated": False, "reconciled": 0, "published": 0, "delivered": 0, "pushed": False,
               "archived": False, "to": [], "error": ""}
        try:
            all_seats = self.inputs.seats
            view = self.members.drawn(p, all_seats)
            if kind == FULL:
                self.stats["full"] += 1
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
            if kind in (FULL, STATE) and D.shared(p):
                out["published"] += D.publish_state(p, view, record, hold=self.state_hold)
                if kind == FULL:
                    out["published"] += D.publish_titles(p, view)
            if kind == FULL and p.hub is not None:
                out["published"] += D.restate_withheld(p, view)
            if kind in (FULL, STATE):
                out["published"] += D.publish_renames(p, view)
            self.deliver(p, view)
            sminos.sibling_module("sminos_release").project_pass(p, view)
            self.note_releases(p, view)
        except D.MachineClaimed:
            raise
        except (Exception, SystemExit) as e:  # noqa: BLE001 — one project's failure is not the daemon's
            failed = "tick failed: %r" % (e,)
            if failed != before:
                sminos.daemon_log("tick %s failed: %r\n%s" % (p.name, e, traceback.format_exc(limit=8)))
                print("%s: tick failed: %s" % (p.name, e), file=sys.stderr)
            kept = D.daemon_record(p)
            try:
                D.keep_record(p, {**kept, "error": failed}, kept)
            except OSError:
                pass
            self.at(time.time() + self.interval, ("turn", p.id, kind))   # the next try
            return
        since = record.get("since") if isinstance(record.get("since"), dict) else {}
        if since and not D.shared(p):
            # A project that publishes no more holds no candidate: none to arm a deadline for.
            record.pop("since", None)
            record.pop("candidates", None)
        elif since and kind in (FULL, STATE):
            # Only candidates whose hold is still ahead (publish_state just read them); an obsolete one is cleared.
            now = time.time()
            ahead = {sid: x for sid, x in since.items() if (D._ts_float(x) or 0) + self.state_hold > now}
            if ahead != since:
                if ahead:
                    record["since"] = ahead
                else:
                    record.pop("since", None)
            if ahead:
                self.at(min(D._ts_float(x) for x in ahead.values()) + self.state_hold, ("turn", p.id, STATE))
        out["error"] = ""
        record.update({"result": out, "error": ""})
        D.keep_record(p, record, held)
        if D.worth_saying(out, before) and (out["reconciled"] or out["published"]):
            self.said(D.tick_line(p, out))

    def deliver(self, p, view):
        """deliver_owed's turn, each recipient's pass given to a worker
        (Deliveries); the rest of it, on this thread."""
        D = self.D
        outcomes = sminos.sibling_module("sminos_outcomes")

        def busy(sid):
            # Its delivery runs on a worker, which holds its lock: asked again after its done (Deliveries.done).
            key = (p.id, sid)
            if self.deliveries.busy(key):
                self.deliveries.again.add(key)
                return True
            return False
        try:
            outcomes.settle_ended_owed(p, view, skip=busy)
        except OSError as e:
            sminos.daemon_log("delivery: what is owed to ended threads of %s could not be settled: %s" % (p.name, e))
        try:
            outcomes.report_closed(p, view, skip=busy)
        except OSError as e:
            sminos.daemon_log("delivery: what is owed to closed sessions of %s could not be reported: %s"
                              % (p.name, e))
        to = sminos.addressees(view.events)
        present = set()
        for m in view.members:
            if not (m.local and m.session) or m.session not in to:
                continue
            key = (p.id, m.session)
            present.add(key)
            if self.deliveries.busy(key):
                self.deliveries.again.add(key)
                continue
            held = sminos.hold_for(m.session)
            memory = D._HELD_PASSES.get(key)
            reads = D.held_reads(p, view, m.session) if held else None
            if memory is not None and reads is not None and D._same_reads(memory, reads) and not D._fell_due(reads):
                continue
            D._HELD_PASSES.pop(key, None)
            owed = sminos._owed(to[m.session], m.session, sminos.delivered_load(p, m.session))
            if not owed:
                self.pending.discard(key)
                continue
            self.deliveries.submit(Job(key, p, m, view.events.for_delivery(m.session), held, reads, owed))
        for key in [k for k in D._HELD_PASSES if k[0] == p.id and k not in present]:
            del D._HELD_PASSES[key]
        try:
            outcomes.report_refused(p, view, skip=busy)
        except OSError as e:
            sminos.daemon_log("delivery: what the sessions of %s dropped could not be reported: %s" % (p.name, e))

    def note_releases(self, p, view):
        """After a turn's release listing (sminos_release.project_pass): whether
        a local member of the project holds a release mark, and the earliest
        mark's expiry (end_after past it, when the listing ends it) as the
        project's deadline. Every turn takes it again, so the start's full
        turns reconstruct it."""
        rel = sminos.sibling_module("sminos_release")
        soonest, found = None, False
        for m in view.members:
            raw = (m.record or {}).get("released") if m.local and m.session else None
            if not isinstance(raw, dict):
                continue
            found = True
            at = sminos._ts_epoch(raw.get("at"))
            if at is not None:
                soonest = at if soonest is None else min(soonest, at)
        if not found:
            self.released_in.discard(p.id)
            return
        self.released_in.add(p.id)
        if soonest is not None:
            due = soonest + rel.end_after() + 0.01
            # One past due is the pass's to retry (an end refused while its delivery lock was busy).
            self.at(due if due > time.time() else time.time() + self.sweep_every, ("turn", p.id, LOG))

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
        only = self.threads_owed
        self.threads_owed = set()
        live = self.p.sessions.live()
        presence = self.p.sessions.presence
        visit = set()
        soonest = self.D.sweep_threads(running=live, only=only, grace=self.stop_grace,
                                       absent=lambda sid: presence(sid) == "absent", ending_ok=only is None,
                                       visit=visit)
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

    def start_side(self):
        if self.side["running"] is not None or not self.side["again"] or self.side.get("closed"):
            return
        if "channels" in self.side["again"]:
            # The channels' pass counts its pushes' attempts (sminos_channels.deliver): at most one an interval,
            # a later ask taken at its deadline, so a flood of hints spends no recipient's budget.
            due = self.side.get("channels_at", 0.0) + self.interval
            if time.time() < due:
                self.side["again"].discard("channels")
                self.at(due, ("channels",))
                if not self.side["again"]:
                    return
        jobs, self.side["again"] = sorted(self.side["again"], key=str), set()
        if "channels" in jobs:
            self.side["channels_at"] = time.time()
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
        an archive's run, and the slow duties."""
        D = self.D
        errors, fields = [], []
        for job in jobs:
            try:
                if job == "replies":
                    D.reply_pass(D.nudged_at())
                elif job == "channels":
                    D.channel_pass(channels, all_seats)
                elif job == "duties":
                    D.derive_duty()
                    D.bridge_duty()
                    D.override_duty()
                    sminos.rotate_daemon_log()
                elif isinstance(job, tuple) and job[0] in ("mirror", "archive"):
                    p = projects.get(job[1])
                    if p is not None:
                        fields.append((p, self._git(job[0], p)))
            except D.MachineClaimed as e:
                self.post(("claimed", e))   # the loop's to raise, on its thread: daemon run refuses to run
                return
            except Exception as e:  # noqa: BLE001
                errors.append("%s failed: %r" % (job, e))
        self.post(("side-done", jobs, errors, fields))

    def _git(self, what, p):
        """A mirror's sync or an archive's run, on the side thread: the fields
        of the project's daemon.json it leaves (its error, the archive's run
        record), which the loop's thread merges into the record as it is
        then (side_done): daemon.json has one writer."""
        D = self.D
        record = json.loads(json.dumps(D.daemon_record(p)))   # read only: what the archive's due reads
        errors = []
        if what == "mirror":
            log = D.log_dir(p)
            looked = None
            try:
                if D.sync_in(p):
                    looked = D._LOOKED.get(log)   # what its fetch found, before sync_out takes it
                    D.sync_out(p)
            except D.SyncFailed as e:
                errors.append(str(e))
            # A failed sync backs off as a quiet one does: a remote that is down is not polled at the tick's pace.
            self.mirror_moved[p.id] = looked is not None and looked != self.mirror_seen.get(p.id)
            self.mirror_seen[p.id] = looked
        else:
            _, error = sminos.sibling_module("sminos_archive").duty(p, record)
            if error:
                errors.append("archive: %s" % error)
        error = "; ".join(errors)
        if error and error != record.get("error"):
            sminos.daemon_log("sync %s: %s" % (p.name, error))
        out = {"error": error}
        if what == "archive" and "archive" in record:
            out["archive"] = record["archive"]
        return out

    def side_done(self, jobs, errors, fields=()):
        self.side["running"] = None
        for p, got in fields:
            record = self.D.daemon_record(p)
            held = json.loads(json.dumps(record))
            record.update(got)
            try:
                self.D.keep_record(p, record, held)
            except OSError as e:
                sminos.daemon_log("daemon run: the record of %s could not be kept: %s" % (p.name, e))
        if "replies" in jobs:
            self.release_owed |= self.released_in   # a reply settled or published moves what is held
        for e in errors:
            sminos.daemon_log("daemon run: %s" % e)
        if "duties" in jobs:
            # Their own pace: a derivation is due DERIVE_EVERY after the
            # latest start (sminos_daemon.derive_duty), the sweeps hourly.
            every = self.D.derive_every()
            self.at(time.time() + (min(self.sweep_every, every) if every > 0 else self.sweep_every), ("duties",))
        for job in jobs:
            if isinstance(job, tuple) and job[0] == "mirror":
                # A pull's own pace: an interval after a sync that found
                # something (a conversation through the mirror goes on at
                # about the tick's pace), doubled while each finds nothing,
                # up to mirror_every (a quiet mirror costs a fetch that long).
                pid = job[1]
                gap = self.interval if self.mirror_moved.pop(pid, False) \
                    else min(self.mirror_every, 2 * self.mirror_gap.get(pid, self.interval / 2))
                self.mirror_gap[pid] = max(gap, min(self.interval, self.mirror_every))
                self.mirror_due[pid] = time.time() + self.mirror_gap[pid]
                self.at(self.mirror_due[job[1]], ("mirror", job[1]))

    # ------------------------------------------------ status

    def figures(self):
        return {**self.stats, "deliveries": dict(self.deliveries.stats), "pending": len(self.pending),
                "running": len(self.deliveries.running), "lingering": len(self.inputs.lingering),
                "whole": self.logs.stats.get("whole", 0), "deadlines": len(self.keyed)}
