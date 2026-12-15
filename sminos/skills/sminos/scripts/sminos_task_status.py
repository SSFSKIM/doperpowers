"""sminos_task_status — the Task Board's per-session status, kept by `daemon run` (M5 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md: E4's Task Board bullet, E8's row).

Each session's Task Board mod (hooks/mods/tasks.tsx) used to start `sminos task status --session <id> --json`
on a timer: three process launches a session a minute. `daemon run` computes the same answer once for the
machine (sminos_tasks.status_answer, the one rule `task status` prints) and keeps it in a file the mod stats
in-process:

    $SMINOS_HOME/daemon/tasks-status/<session>.json   {"v": 1, "epoch", "session", "status": <task status's answer>,
                                                       "remoteBoard": <its `board` for a session over SSH>}
    $SMINOS_HOME/daemon/tasks-status/mark.json        {"v": 1, "epoch", "pass": <epoch ms>, "pid", "every": <s>}

A session's file is written (whole, by rename) only when its answer changes in meaning, the store's `seq`
included (the mod's first-adoption notification floor reads it), and removed once the session is no longer
live. `status` is the answer for a session local to this machine; the board's address depends on the asker's
environment (`SSH_CONNECTION`, board_registrations), which the daemon's own is not, so the file carries the
address for a session over SSH beside it, and a mod in such a session reads that one as its `board`. One such
address serves every session over SSH: the rule asks only whether `SSH_CONNECTION` is set, never which of this
machine's addresses (its tailnet's, its LAN's) the client reached, so no session's answer depends on its own
connection. A rule that came to read the connection would have to put its candidates in the file instead. The mark is the producer's: `v` the protocol it writes, `epoch` new at every image of `daemon run`
(EPOCH, minted at import, so a restart in place, which keeps the pid and its start, has a new one), `pass` the
last moment the producer was current over the Task Board's inputs. The mod trusts a session's file only while
the mark names a protocol it reads, the file's epoch is the mark's and `pass` is at most FRESH_MS old; otherwise
it runs `task status` as before, and comes back when all three hold again.

**Current, not recomputed.** A status can change with no write to the store: a board's heartbeat going stale, a
board's process ending, a deferral's day coming, a thread handed off, a session starting or ending. Each is an
input the producer holds as a fact or a deadline (E5):

- the store (`tasks/state.json`: a watched directory, and the writer's `tasks` poke): every live session's
  answer computed again;
- the boards' registrations (`tasks/surfaces/`, which MAWS rewrites every 10 s): the board read again, every
  answer computed again only when the address it gives moved;
- a registered board's process exiting (an exit watch of the waiter's, Projection.watch_pids) and the earliest
  alive heartbeat going stale (a deadline): the board read again;
- the next local midnight (a deadline): every answer again (a deferral's day);
- a thread record a task's target can read (an asker's thread, a /clear pair's): every answer again;
- a session joining or leaving the live set (only the sessions the batch's facts name are looked at): its own
  file, or every answer when a /clear pair names it (a pair's targets follow which of its sessions run).

While nothing is owed the producer is current, and the mark is stamped every MARK_EVERY without computing
anything. Anything not finished (an exception, a write that failed) makes the next run whole, held to its pace (the
loop's interval, doubling up to SWEEP_EVERY, whatever facts come meanwhile), and no mark is stamped meanwhile; a
beat of the mark that falls while work is owed is stamped by the run that does it, so the mods fall back once it is
FRESH_MS old: the same goes for a loop that stalls. A rolling whole pass every WHOLE_EVERY computes every answer
again whatever the facts said: the bound on anything a fact missed (dirty until clean, as sminos_loop's scopes).

`SMINOS_TASKS_STATUS=0` turns the producer off (its mark withdrawn at start, so every mod falls back at once);
the tick's loop (SMINOS_DAEMON_LOOP=tick) withdraws it too. Its files are no input of the projection's: the
directory is not watched.
"""

import json
import os
import sys
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos  # noqa: E402

PROTOCOL = 1
EPOCH = uuid.uuid4().hex   # this image's: a restart in place imports anew
FRESH_MS = 60000           # the mod's bound on the mark's age (tasks.tsx's MARK_FRESH_MS), said here for the reader
MARK = "mark.json"


def _seconds(name, default):
    try:
        v = float(os.environ.get(name) or default)
        return v if v > 0 else default
    except ValueError:
        return default


def status_dir(root=None):
    return os.path.join(root or sminos.root(), "daemon", "tasks-status")


def mark_path(root=None):
    return os.path.join(status_dir(root), MARK)


def session_path(sid, root=None):
    return os.path.join(status_dir(root), "%s.json" % sid)


def enabled():
    return os.environ.get("SMINOS_TASKS_STATUS", "1") != "0"


def withdraw(root=None):
    """No producer here (turned off, or the tick's loop): the mark removed, so every mod falls back at once."""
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


def _next_midnight(now):
    lt = time.localtime(now)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 1, 0, 0, -1))


class Producer:
    """daemon run's Task Board status (the module docstring), on the loop's thread: `fact`, `presence`,
    `pid_exit` and `due` say what moved; `step`, after each batch, does what is owed."""

    def __init__(self, loop):
        self.loop = loop
        self.tasks = sminos.sibling_module("sminos_tasks")
        self.mark_every = _seconds("SMINOS_TASKS_MARK_EVERY", 20.0)
        self.whole_every = _seconds("SMINOS_TASKS_WHOLE_EVERY", 300.0)
        self.written = {}         # session → the body its file holds, the epoch aside
        self.live = set()         # the live sessions the last computation saw
        self.whole = True         # every answer owed
        self.board = True         # the board owed a read (its answer moves every file only when an address moved)
        self.sids = set()         # sessions whose own file is owed
        self.look = set()         # sessions whose presence moved: whether each came or went is looked at the step
        self.tries = 0            # failed runs in a row (the retry's pace)
        self.held = 0.0           # no run before this (epoch s): a failure's retry
        self.stamp_owed = False   # a mark fell due while work was owed: stamped once that work is done
        self.address = None       # the board's address for a local session, as last computed
        self.remote = None        # and for a session over SSH
        self.threads = set()      # thread ids a task's target reads
        self.pair_sids = set()    # the sessions the store's /clear pairs name: one coming or going moves every target
        self.passed = None        # epoch ms the producer was last current (the mark's `pass`)
        self.stats = {"computed": 0, "writes": 0, "removed": 0, "failed": 0, "marks": 0, "lastMs": None,
                      "lastSessions": 0}

    # ------------------------------------------------ what moved

    def owed(self):
        return self.whole or self.board or bool(self.look) or bool(self.sids)

    def fact(self, cls, path):
        if cls == "tasks-store":
            self.whole = True
        elif cls == "surface":
            self.board = True
        elif cls == "thread":
            if os.path.basename(path)[:-len(".json")] in self.threads:
                self.whole = True

    def presence(self, sids):
        """These sessions' presence moved (the batch's): whether each came or went is looked at by the step."""
        self.look |= set(sids)

    def pid_exit(self, pid):
        self.board = True

    def due(self, what):
        if what == "mark":
            if self.owed():
                self.stamp_owed = True   # stamped by the step that does the work, once it is done
            else:
                self.stamp()
            self.loop.at(time.time() + self.mark_every, ("tasks", "mark"))
        elif what == "whole":
            self.whole = True
            self.loop.at(time.time() + self.whole_every, ("tasks", "whole"))
        elif what == "day":
            self.whole = True
        elif what == "board":
            self.board = True
        elif what == "retry":
            self.held = 0.0

    # ------------------------------------------------ the work

    def begin(self):
        """At the loop's start: every answer computed under this image's epoch, then the mark."""
        self.whole = True
        self.step()
        self.loop.at(time.time() + self.mark_every, ("tasks", "mark"))
        self.loop.at(time.time() + self.whole_every, ("tasks", "whole"))

    def step(self):
        if not self.owed() or time.time() < self.held:
            return
        began = time.monotonic()
        whole, board, sids, look = self.whole, self.board, set(self.sids), set(self.look)
        self.whole, self.board, self.sids, self.look = False, False, set(), set()
        try:
            n = self.compute(whole, board, sids, look)
        except Exception as e:  # noqa: BLE001 — owed again, whole, at its pace; no mark meanwhile
            # Whatever it had done is not trusted: the next run reads the board and computes every answer.
            self.whole, self.board = True, True
            self.tries += 1
            self.stats["failed"] += 1
            sminos.daemon_log("daemon run: the Task Board status was not computed (%d in a row): %r" % (self.tries, e))
            self.held = time.time() + min(self.loop.interval * 2 ** min(self.tries - 1, 16), self.loop.sweep_every)
            self.loop.at(self.held, ("tasks", "retry"))
            return
        self.tries, self.held = 0, 0.0
        if n is not None:
            self.stats["lastMs"] = round((time.monotonic() - began) * 1000, 2)
            self.stats["lastSessions"] = n
        if self.passed is None or self.stamp_owed:
            # Current now: the mark at once at the first pass (a start's mods need not wait for the beat), and
            # for a beat that fell while work was owed.
            self.stamp_owed = False
            self.stamp()

    def compute(self, whole, board, sids, look):
        """The owed answers computed and written; the number of sessions computed, or None for none. What it
        learns (the addresses, the live set) is kept only once every write is done: a failure makes the next run
        whole (step)."""
        T = self.tasks
        now = T.clock()
        address, remote = self.address, self.remote
        if board or whole:
            regs = T.board_registrations(now)
            address, remote = T.board_choice(regs, False), T.board_choice(regs, True)
            alive = [r for r in regs if r["alive"]]
            stale = [r["beat"] + sminos.sheet_module().HEARTBEAT_S for r in alive if r["beat"] is not None]
            if stale:
                self.loop.at(min(stale) + 0.05, ("tasks", "board"))
            self.loop.p.watch_pids({r["pid"] for r in alive})
            if (address, remote) != (self.address, self.remote):
                whole = True
        if not whole and look:
            # Only the sessions whose presence moved: which of them came and which went.
            running = set(self.loop.p.sessions.live_of(look))
            came, went = running - self.live, (look - running) & self.live
            moved = came | went
            if moved & self.pair_sids:
                whole = True   # a /clear pair's link came or went: its targets follow which sessions run
            sids |= moved
            # A flip (nothing came or went) copies nothing: E3's one session's cost.
            live = ((self.live | came) - went) if moved else self.live
        else:
            live = self.live
        if whole:
            live = set(self.loop.p.sessions.live())
        if not (whole or sids):
            self.address, self.remote, self.live = address, remote, live
            return None
        state = T._reader_state()
        threads, pair_sids = set(), set()
        for t in state["tasks"].values():
            if t.get("state") == "open":
                a = (t.get("askers") or [{}])[0]
                if a.get("thread"):
                    threads.add(a["thread"])
        for first, pair in (state.get("successors") or {}).items():
            pair_sids.add(first)
            if isinstance(pair, dict):
                if pair.get("thread"):
                    threads.add(pair["thread"])
                if pair.get("session"):
                    pair_sids.add(str(pair["session"]))
        self.loop.at(_next_midnight(now), ("tasks", "day"))
        memo, day = {}, T.today(now)
        targets = live if whole else (sids & live)
        for sid in sorted(targets):
            answer = T.status_answer(sid, state, memo, day, address)
            body = {"v": PROTOCOL, "session": sid, "status": answer, "remoteBoard": remote}
            if self.written.get(sid) != body:
                _write(session_path(sid), dict(body, epoch=EPOCH))
                self.written[sid] = body
                self.stats["writes"] += 1
        gone = (set(self.written) - live) if whole else (sids - live)
        if whole:
            try:
                names = os.listdir(status_dir())
            except OSError:
                names = []
            gone |= {n[:-len(".json")] for n in names if n.endswith(".json") and n != MARK} - live
        for sid in gone:
            try:
                os.unlink(session_path(sid))
                self.stats["removed"] += 1
            except FileNotFoundError:
                pass
            self.written.pop(sid, None)
        self.address, self.remote, self.live = address, remote, live
        self.threads, self.pair_sids = threads, pair_sids
        self.stats["computed"] += len(targets)
        return len(targets)

    def stamp(self):
        """The mark: this producer current now."""
        try:
            self.passed = int(time.time() * 1000)
            _write(mark_path(), {"v": PROTOCOL, "epoch": EPOCH, "pass": self.passed, "pid": os.getpid(),
                                 "every": self.mark_every})
            self.stats["marks"] += 1
        except OSError as e:
            sminos.daemon_log("daemon run: the Task Board's mark was not written: %s" % e)

    def figures(self):
        return dict(self.stats, owed=self.owed(), sessions=len(self.written))
