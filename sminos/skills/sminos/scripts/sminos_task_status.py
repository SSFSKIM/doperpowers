"""sminos_task_status — the Task Board's per-session status, kept by `daemon run` (M5 of
docs/doperpowers/specs/2026-12-13-sminos-on-events-design.md: E4's Task Board bullet, E8's row).

Each session's Task Board mod (hooks/mods/tasks.tsx) used to start `sminos task status --session <id> --json`
on a timer: three process launches a session a minute. `daemon run` computes the same answer once for the
machine (sminos_tasks.status_answer, the one rule `task status` prints) and keeps it in a file the mod stats
in-process:

    $SMINOS_HOME/daemon/tasks-status/<session>.json   {"v": 1, "epoch", "session", "status": <task status's answer>}
    $SMINOS_HOME/daemon/tasks-status/mark.json        {"v": 1, "epoch", "pass": <epoch ms>, "pid", "every": <s>}

A session's file is written (whole, by rename) only when its answer changes in meaning, the store's `seq`
included (the mod's first-adoption notification floor reads it), and removed once the session is no longer
live. The mark is the producer's: `v` the protocol it writes, `epoch` new at every image of `daemon run`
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
- a session joining or leaving the live set: its own file, or every answer when the store holds /clear pairs
  (whose targets follow which sessions run).

While nothing is owed the producer is current, and the mark is stamped every MARK_EVERY without computing
anything. Anything not finished (an exception, a write that failed) stays owed and runs again at its pace (the
loop's interval, doubling up to SWEEP_EVERY), and no mark is stamped meanwhile, so the mods fall back once it is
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
    os.makedirs(d, mode=0o700, exist_ok=True)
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
        self.written = {}         # session → the answer its file holds
        self.live = set()         # the live sessions the last computation saw
        self.whole = True         # every answer owed
        self.board = True         # the board owed a read (its answer moves every file only when the address moved)
        self.sids = set()         # sessions whose own file is owed
        self.look = False         # the live set may have moved: compared at the step
        self.tries = 0            # failed runs in a row (the retry's pace)
        self.address = None       # the board's answer as last computed
        self.threads = set()      # thread ids a task's target reads
        self.pairs = False        # the store holds /clear pairs
        self.passed = None        # epoch ms the producer was last current (the mark's `pass`)
        self.stats = {"computed": 0, "writes": 0, "removed": 0, "failed": 0, "marks": 0, "lastMs": None,
                      "lastSessions": 0}

    # ------------------------------------------------ what moved

    def owed(self):
        return self.whole or self.board or self.look or bool(self.sids)

    def fact(self, cls, path):
        if cls == "tasks-store":
            self.whole = True
        elif cls == "surface":
            self.board = True
        elif cls == "thread":
            if os.path.basename(path)[:-len(".json")] in self.threads:
                self.whole = True

    def presence(self):
        """A session's presence moved (the batch's): whether the live set did is looked at by the step."""
        self.look = True

    def pid_exit(self, pid):
        self.board = True

    def due(self, what):
        if what == "mark":
            if not self.owed():
                self.stamp()
            self.loop.at(time.time() + self.mark_every, ("tasks", "mark"))
        elif what == "whole":
            self.whole = True
            self.loop.at(time.time() + self.whole_every, ("tasks", "whole"))
        elif what == "day":
            self.whole = True
        elif what == "board":
            self.board = True
        # "retry": whatever is owed runs at the step

    # ------------------------------------------------ the work

    def begin(self):
        """At the loop's start: every answer computed under this image's epoch, then the mark."""
        self.whole = True
        self.step()
        self.loop.at(time.time() + self.mark_every, ("tasks", "mark"))
        self.loop.at(time.time() + self.whole_every, ("tasks", "whole"))

    def step(self):
        if not self.owed():
            return
        began = time.monotonic()
        whole, board, sids = self.whole, self.board, set(self.sids)
        self.whole, self.board, self.sids, self.look = False, False, set(), False
        try:
            n = self.compute(whole, board, sids)
        except Exception as e:  # noqa: BLE001 — owed again, at its pace; no mark meanwhile
            self.whole, self.board, self.sids = self.whole or whole, self.board or board, self.sids | sids
            self.look = True
            self.tries += 1
            self.stats["failed"] += 1
            sminos.daemon_log("daemon run: the Task Board status was not computed (%d in a row): %r" % (self.tries, e))
            self.loop.at(time.time() + min(self.loop.interval * 2 ** min(self.tries - 1, 16), self.loop.sweep_every),
                         ("tasks", "retry"))
            return
        self.tries = 0
        if n is not None:
            self.stats["lastMs"] = round((time.monotonic() - began) * 1000, 2)
            self.stats["lastSessions"] = n
        if self.passed is None:
            self.stamp()   # the first time current: the mark at once, so a start's mods need not wait for the beat

    def compute(self, whole, board, sids):
        """The owed answers computed and written; the number of sessions computed, or None for none."""
        T = self.tasks
        now = T.clock()
        regs = T.board_registrations(now)
        chosen = next((r for r in regs if r["chosen"]), None)
        address = {"url": chosen["url"]} if chosen else None
        alive = [r for r in regs if r["alive"]]
        stale = [r["beat"] + sminos.sheet_module().HEARTBEAT_S for r in alive if r["beat"] is not None]
        if stale:
            self.loop.at(min(stale) + 0.05, ("tasks", "board"))
        self.loop.p.watch_pids({r["pid"] for r in alive})
        if address != self.address:
            whole = True
        self.address = address
        live = set(self.loop.p.sessions.live())
        moved = live ^ self.live   # a session that came or went: its own file, or every answer under /clear pairs
        if moved:
            if self.pairs:
                whole = True       # a pair's target follows which sessions run
            sids |= moved
        self.live = live
        if not (whole or sids):
            return None
        state = T._reader_state()
        self.pairs = bool(state.get("successors"))
        threads = set()
        for t in state["tasks"].values():
            if t.get("state") == "open":
                a = (t.get("askers") or [{}])[0]
                if a.get("thread"):
                    threads.add(a["thread"])
        for pair in (state.get("successors") or {}).values():
            if isinstance(pair, dict) and pair.get("thread"):
                threads.add(pair["thread"])
        self.threads = threads
        self.loop.at(_next_midnight(now), ("tasks", "day"))
        memo, day = {}, T.today(now)
        targets = live if whole else (sids & live)
        for sid in sorted(targets):
            answer = T.status_answer(sid, state, memo, day, address)
            if self.written.get(sid) != answer:
                _write(session_path(sid), {"v": PROTOCOL, "epoch": EPOCH, "session": sid, "status": answer})
                self.written[sid] = answer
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
