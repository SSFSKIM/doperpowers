#!/usr/bin/env python3
"""sminos_move_worker — the process that carries a move at one end (D1 to D3
and D9 of docs/doperpowers/specs/2026-12-26-session-move-design.md).

One runs a side and move at a time, under the journal's lock, and it is always
started by that machine's `sminos daemon run` (`duty`): the first start, a
start after a crash and one that was put off are the same path. It reaches
what the parts of the move do through one adapter (sminos_move_parts), so this
file holds the order of the steps and nothing of how they are done.

**The source** (`Source`). A worker that meets a journal nobody began goes
forward to the commit; one that meets a journal somebody began and did not
decide undoes it; one that meets a decision carries it to its end. Whatever
goes wrong before the commit is a decision to undo, with the sentence the
person is told. The commit is one write, and right before it, inside it, two
things hold: B's proof is younger than `proof_age`, and nobody called the move
off.

- `finish` and `undo` are lists of steps. Each can be repeated, also where it
  ran in part or, on the way back, never; one that succeeded is noted
  (`did`), one that failed is tried again at a growing pace, and after
  `worker_life` the worker leaves the rest to a later one.
- A move is `undone` once the session runs here again and the asker was told,
  whether or not B has heard: a B that never hears `committed` never opens.
- A move is `done` once the session is open at B and the asker was told. What
  the hub says of it can come later and stays owed.
- The way back from `stopping` looks for the process first: alive, it is
  thawed and let go, and must then still be there; gone, the session is
  started again, gated, as at B. What waited for it is given once its agents
  are up.

**The lease.** The session's hold is renewed by a thread (`Lease`). It is lost
when a renewal began later than the hold's life after the last one, by either
clock (a sleeping machine stops one of them): the loops may have gone on, so
the session is held anew and brought to rest again (`Source.holds_on`), at
most `HOLDS` times, then the move is undone. A machine short of memory stands
still for longer than a hold lasts now and then. The stop itself compares the
last rows once more (rest.stop), so a worker paused between the two cannot
stop a session at work.
A session that moved again before the stop, or that the stop let run on, is
waited for again (`Source.stop`): that alone is no reason to undo.

**The destination** (`Destination`) reads what is there and does the next
thing: placed and started once A's `place` lies there, proven and `ready`,
opened on A's `committed`, taken back on its `undone`. A failure is written
for A to read, and A decides. Without a word for `ready_wait` it stops the
process. Where nothing is left to do but wait, no worker stays: one comes
now and then to ask A, over the way back or in its own copy of the log, and
at once when a word lies there. When the word comes after that, the
session is started and proven again before it opens. After `committed` nothing
is undone here: a start that fails is tried until it works.

**Bringing a session up** (`bring_up`), at B and at A after an undone move,
has one order: main's transcript and the job record as they were at the stop,
the options in effect and a wakeup that was pending written back into that
record's folder (the stop deletes the wakeup), the gate's plan written, the
agents' files aged so that the engine starts none by itself, the engine started with the session's id and no other option, and the gate's own
word that it holds; anything else is stopped again.

**What is noted, and what is true.** The journal says what was done, not that
it still stands: a process that was up when a step was noted may have ended
since, and one may be there that no worker started. So nothing goes past a
noted step on the note alone, and the two questions are asked in one place
each. `here` says which process has the session now and whether this move
started it (its `launched`, noted by every start): what the move did not start
it never ends, and names it as what it waits for. `is_open` says whether the
session is at work here behind the gate this move opened; a step that needs it
carries it (`steps`), and is done again where it is so no more. What B is to
hold the session to (its last row, the options in effect) lies there with
`place`, and is asked of whatever is about to be opened (`judged`), the process
A accepted or one that had to be started since.

Times are in TIMES, in seconds; `SMINOS_MOVE_TIMES` (JSON) replaces some
(tests).
"""
import contextlib
import fcntl
import importlib.util
import json
import math
import os
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import sminos_move_journal as J  # noqa: E402
import sminos_move_link as L  # noqa: E402
from sminos_move_process import Refused, same  # noqa: E402

TIMES = {
    "poll": 1.0,             # between looks at a session coming to rest, at B's answer, at B for a word
    "renew": 5.0,            # the lease renewed
    "ttl": 180.0,            # counted from the start of a successful renewal: on a loaded machine successive
                             # bridge answers took 6–16 s apiece, and one or two more than 20. Leave room for several missed ones.
    "pass_s": 20.0,          # a copy pass shorter than this was the last one ahead
    "quiet_s": 60.0,         # a call older than this is a long one
    "patience": 300.0,       # how long a moment without one is waited for
    "rest_grace": 120.0,     # past the limit on a running call, what coming to rest may still take
    "write_wait": 20.0,      # every loop held, and a last row not on disk: then let go, and held again
    "blind_wait": 60.0,      # nothing left to wait for but loops that nobody can tell the state of: then given up, since the session stands still for it
    "settle": 3.0,           # a thawed process that is still there after this stays
    "offer_wait": 1800.0,    # B's time to place, start and prove
    "link_wait": 180.0,      # how long the link may be gone while B is asked
    "ahead_wait": 3600.0,    # and while the session is copied and works on: a machine short of memory was seen to be gone for minutes
    "proof_age": 30.0,       # the oldest proof a commit rests on
    "proof_every": 5.0,      # B's proof looked at again while it waits
    "start_wait": 300.0,     # from the engine's start to the gate's word: a busy machine loads a person's plugins for over a minute
    "stall_left": 90.0,      # before the engine ends a held agent for standing still, what the last questions and the stop take
    "launch_wait": 30.0,     # a start cut short with its worker: its process may come up this long after it began at least
    "launch_limit": 360.0,   # and this long at most, while the launcher that worker left behind still runs
    "ready_wait": 600.0,     # B gated without a word
    "ask": 60.0,             # then A is asked, at a pace that doubles up to `ask_max`
    "ask_max": 3600.0,
    "revive_wait": 600.0,    # the agents going on
    "live_wait": 60.0,       # one look of A's at B becoming live
    "again": 2.0,            # a failed step tried again, doubling up to `again_max`
    "again_max": 60.0,
    "worker_life": 900.0,    # a worker's time with steps that fail, before it leaves them to a later one
    "later": 300.0,          # when that one comes
    "slow": 86400.0,         # the slowest pace at which a machine that is away is told that a move is off
    "hub_wait": 3600.0,      # the hub's silence worth a word
    "carry": 60.0,           # what the carriers (sminos_move_carriers) take at both ends together, the way between not counted
    "far": 200.0,            # one far verb, a new connection to a slow machine (sminos_move_link.CONNECT) included
    "silence": 5.0,          # B's, before it is said to who looks on
    "cargo": 86400.0,        # what an undone move had copied to here stays for the next try, which goes on from it
    "keep": 7 * 86400.0,     # an undone move's journal once B has heard; and a move at B never offered to be proven
}
TIMES.update(json.loads(os.environ.get("SMINOS_MOVE_TIMES") or "{}"))
UNSEEN = "what it does cannot be told yet, since its plugins were loaded again in the middle of a step: try again in some minutes"
PASS_BYTES = 64 << 20
PASSES = 6
HOLDS = 3                    # times the session is brought to rest before its unwritten rows, or a hold not renewed, call the move off
STOPS = 3                    # times the stop is begun before its refusal calls the move off
STUCK_AT = 5                 # the failed rounds of a way back after which its asker is told
LOCK_FD = 3                  # the journal's lock as `duty` hands it over

# ------------------------------------------------------------ the parts

SOURCE_CALLS = (
    "check.again", "check.model", "link.open", "cargo.copy", "home.hold", "rest.hold", "rest.state", "rest.options", "engine.launch",
    "engine.hold_wake", "rest.stop", "cargo.fence", "home.export", "carriers.carry", "link.carry", "cargo.final", "link.send", "link.place",
    "link.committed", "home.transfer", "home.transferred", "cargo.settle", "rest.thaw", "rest.release", "home.release",
    "cargo.unfence", "home.retake", "tell", "link.undone")
BRING_UP_CALLS = ("cargo.fresh", "engine.prepare", "gate.write", "gate.age", "engine.start", "gate.open", "gate.settle")
DESTINATION_CALLS = ("cargo.place", "cargo.verify", "home.install", "home.arrived", "cargo.settle", "engine.end",
                     "gate.clear", "home.uninstall", "cargo.take_back")
J.declare(*("a.call.%s" % c for c in SOURCE_CALLS + BRING_UP_CALLS),
          *("b.call.%s" % c for c in DESTINATION_CALLS + BRING_UP_CALLS))
J.declare_writes(J.SOURCE, "asking", "launching", "launched", "opening", "did-back", "did-opened", "did-revived", "did-tell", "did-peer", "did-sure", "did-word",
                 "did-transfer", "did-live", "did-hub", "park")
J.declare_writes(J.DESTINATION, "placing", "did-placed", "launching", "launched", "opening", "did-opened", "did-revived", "parked", "failure", "park")


def load_parts():
    """The adapter: sminos_move_parts, or the module `SMINOS_MOVE_PARTS` names (tests)."""
    where = os.environ.get("SMINOS_MOVE_PARTS")
    if not where:
        import sminos_move_parts
        return sminos_move_parts
    spec = importlib.util.spec_from_file_location("move_parts_stand_in", where)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def words_of(e):
    """An exception as the person reads it: a refusal's own sentence, else what broke."""
    text = " ".join(str(e).split())
    if isinstance(e, (Refused, L.NoRoute, L.NoFar, L.Broken)) or type(e).__name__ in ("Refused", "LinkLost"):
        return text
    return "%s: %s" % (type(e).__name__, text) if text else type(e).__name__


def is_late(e):
    """Whether a part's refusal is that the session has not answered in time (sminos_move_rest.Late), which another question may mend."""
    return type(e).__name__ == "Late"


@contextlib.contextmanager
def timed(name):
    """A step that took a while, in the worker's log: where a session's standing still went."""
    began = time.monotonic()
    try:
        yield
    finally:
        took = time.monotonic() - began
        if took >= 0.3:
            print("%s %s took %.1f s" % (time.strftime("%H:%M:%S"), name, took), flush=True)


class Lease(threading.Thread):
    def __init__(self, renew):
        super().__init__(name="lease", daemon=True)
        self.renew, self.over = renew, threading.Event()
        self.last = self._now()   # when the last renewal that worked was begun
        self.lost = ""

    @staticmethod
    def _now():
        return time.time(), time.monotonic()

    def _late(self):
        return any(n - was > TIMES["ttl"] for n, was in zip(self._now(), self.last))

    def run(self):
        while not self.over.wait(TIMES["renew"]):
            if self._late():
                self.lost = self.lost or "the hold on the session was not renewed in time"
                return
            began = self._now()
            try:
                self.renew()
            except (Exception, SystemExit) as e:  # noqa: BLE001 — tried again until its life is over
                self.why = words_of(e)
                continue
            if not self._late():
                self.last = began

    def end(self):
        """No renewal after this: one in flight would hold again what is about to be let go."""
        self.over.set()
        if self.is_alive():
            # A renewal waits 20 s for the bridge (25 s socket timeout). Do not spend the
            # whole lease joining it: a held agent may have only stall_left before it is ended.
            self.join(min(30.0, TIMES["ttl"]))

    def check(self):
        if self._late():
            self.lost = self.lost or "the hold on the session was not renewed in time"
        if self.lost:
            raise Refused(self.lost + (" (%s)" % self.why if getattr(self, "why", "") else ""))


class Aside:
    """Something done beside the work, since the session stands still for either: `end` waits for it and raises what it
    raised. `lasts`: it is done again where it was over longer ago than that, however long it took: a slow machine's
    answer is not to be asked for once more because it was slow."""

    def __init__(self, fn):
        self.fn, self.at, self.failed = fn, None, None
        self.thread = threading.Thread(target=self._do, name="aside", daemon=True)
        self.thread.start()

    def _do(self):
        try:
            self.fn()
        except (Exception, SystemExit) as e:  # noqa: BLE001 — raised where it is waited for
            self.failed = e
        self.at = time.monotonic()

    def end(self, lasts=None):
        self.thread.join()
        if self.failed is None and lasts is not None and time.monotonic() - self.at > lasts:
            self._do()
        if self.failed is not None:
            raise self.failed


# ------------------------------------------------------------ what both ends do


class Worker:
    why = "no reason known"   # the last step's that failed

    def __init__(self, journal, parts=None):
        self.j, self.P = journal, parts or load_parts()
        self.seen = J.words(journal.op)   # the words what is done now rests on (J.Journal.park)

    rec = property(lambda self: self.j.rec)
    op = property(lambda self: self.j.op)
    s = property(lambda self: self.j.rec["session"])

    def call(self, name, *a, **k):
        """A part's function by its name, a fault point behind it."""
        part, _, fn = name.partition(".")
        with timed(name):
            got = getattr(getattr(self.P, part), fn)(*a, **k) if fn else getattr(self.P, part)(*a, **k)
        J.fault("%s.call.%s" % (self.j.tag, name))
        return got

    def steps(self, steps, life=None, pace="ask_max"):
        """Run the steps not done yet, in order, until each is: (name, function, what is owed no more, whether the ones
        behind it need it, and, for one that may be undone from outside, what says that it still stands). One whose
        function gives False, or fails, is tried again. Whether all are done; when not, the journal is parked for a
        later worker, at `pace` at the slowest."""
        began, pause = time.monotonic(), TIMES["again"]
        rounds = 0
        while True:
            left, anew, self.seen = 0, False, J.words(self.op)
            for name, fn, settles, needed, *stands in steps:
                noted = name in self.rec["did"]
                try:
                    if noted and not anew and (not stands or stands[0]()):
                        continue
                    ok = fn()
                    anew = anew or noted   # what the ones behind it found was of the process before
                except (Exception, SystemExit) as e:  # noqa: BLE001 — each step's failure is its own
                    self.j.reload()
                    self.why = words_of(e)
                    self.j.problem("%s: %s" % (name, self.why))
                    traceback.print_exc()
                    ok = False
                if ok is False:
                    left += 1
                    if needed:
                        break
                else:
                    self.j.did(name, settles)
            if not left:
                return True
            rounds += 1
            self.failing(rounds)
            if time.monotonic() - began > (TIMES["worker_life"] if life is None else life):
                since = time.time() - max(self.rec["at"].values())
                self.j.park(max(TIMES["later"], min(TIMES[pace], since / 4)), self.seen)
                return False
            time.sleep(pause)
            pause = min(pause * 2, TIMES["again_max"])

    def failing(self, rounds):
        pass

    # -------------------------------------------- what is true now

    def here(self):
        """The session's process on this machine now, None for none, and whether this move started it: the one its last
        start left, the one a start came to whose worker did not live to note it (waited for while it may still come),
        or the one the engine's supervisor put in its place, by the supervisor's own mark of the launch (`run`), which
        a later resume of the same job does not have. Only a background job is ever this move's."""
        began, mine, now = self.rec.get("launching"), self.rec.get("launched"), self.P.engine.running(self.s)
        while now is None and began:
            since = time.time() - began["at"]
            over = since > TIMES["launch_wait"] and not self.P.engine.starting(self.s)
            now = self.P.engine.running(self.s)   # after the launcher: what it started is there by the time that is gone
            if now is not None or over:
                break
            if since > TIMES["launch_limit"]:
                raise Refused("a start of the session that was cut short is still under way")
            time.sleep(min(TIMES["poll"], 0.5))
        if now is None:
            if began:
                self.j.save("launched", launched=None, launching=None)
            return None, False
        if same(now, mine):
            if now.get("run") and not mine.get("run"):
                self.j.save("launched", launched=now)
            return now, True
        if now["short"] and (now["at"] >= began["at"] - 1 if began else mine and mine.get("run") and now.get("run") == mine["run"]):
            self.j.save("launched", launched=now, launching=None)
            return now, True
        return now, False

    def end(self):
        """The process this move started ended; any other is left alone, whatever has the session from now on too."""
        for _ in range(STOPS):   # the supervisor may put another in its place meanwhile
            now, ours = self.here()
            if not ours:
                return
            self.call("engine.end", self.s, now)
            if self.P.engine.running(self.s) is None:
                return self.j.save("launched", launched=None, launching=None)
        if self.here()[1]:
            raise Refused("the session's process here does not end")

    def nobody(self):
        """Refused while a process has the session here. Asked right before what would pull the ground from under one."""
        now = self.here()[0]
        if now is not None:
            raise Refused(stranger(now))

    def went_on(self):
        """Whether the session may have gone on behind this move's gate: the gate's own state, not the intent to open it.
        From then on what lies here is the conversation."""
        return bool(self.rec.get("opening") and (self.P.gate.revival(self.s, self.op) or {}).get("open"))

    def is_open(self):
        """Whether the session is at work here, in whatever process, behind the gate this move opened."""
        return bool(self.rec.get("opening") and self.P.engine.running(self.s)
                    and (self.P.gate.proof(self.s, self.op) or {}).get("open"))

    # -------------------------------------------- up, and at work

    def bring_up(self, plan, launch, options=None):
        """The session up here and gated, and the gate's word for it. One an earlier worker of this move brought up
        is taken as it is."""
        s, op, opening = self.s, self.op, self.went_on()
        now, ours = self.here()
        if now is not None:
            proof = self.answer(opening) if ours or opening else {}
            if ours and proof.get("holds") or proof.get("open"):
                return proof
            if not ours:
                raise Refused(stranger(now))
            self.end()
        self.nobody()
        if not opening:
            self.call("cargo.fresh", s, op)
            self.before_start(plan, options)
        self.call("engine.prepare", s, None if opening else options, None if opening else launch.get("wakeup"))
        self.call("gate.write", s, op, plan)
        self.call("gate.age", s)
        self.j.save("launching", launching={"at": time.time()}, launched=None)
        try:
            got = self.call("engine.start", s, launch["cwd"], launch["settings"])
        except Refused:
            with contextlib.suppress(Refused):
                if self.P.engine.running(s) is None:   # the start is over, and came to nothing
                    self.j.save("launched", launched=None, launching=None)
            raise
        itself = got.get("session") == s
        self.j.save("launched", launched=self.P.engine.running(s) if itself else None, launching=None)
        if not itself:
            raise Refused("the engine started another session (%s) in place of this one"
                          % str(got.get("session") or got.get("short") or "?")[:8])
        proof = self.answer(opening)
        if proof.get("holds") or proof.get("open"):
            print("%s it %s" % (time.strftime("%H:%M:%S"), "holds" if proof.get("holds") else "goes on"), flush=True)
            return proof
        self.end()
        raise Refused(proof.get("why") or "the session came up and was not held back until the move is decided")

    def answer(self, opening):
        """The word of the process that runs now, that it is held or (`opening`) at work, or what it says instead. One that
        is coming up is given its time, and one that says nothing as long again: silence is no answer."""
        began = time.time()
        while True:
            proof = self.P.gate.proof(self.s, self.op) or {}
            if not opening:
                proof.pop("open", None)
            if proof.get("holds") or proof.get("open"):
                return proof
            now = self.P.engine.running(self.s)
            if now is None:
                return proof
            if time.time() - (began if proof.get("silent") else now["at"]) > TIMES["start_wait"]:
                return proof
            time.sleep(min(TIMES["poll"], 0.5))

    def before_start(self, plan, options):
        """What must hold before the engine is started on what lies here, not yet opened."""

    def let_go(self):
        self.j.save("opening", opening=True)
        self.call("gate.open", self.s, self.op)

    def revival(self, far):
        """What became of the agents, once that is `tree` (each is started under its parent, so that a message finds
        it) or `done` (each shows that it goes on, or is named missing): the word of the process that runs now. No time
        turns silence into that word, and a process that ended gives none."""
        until = time.monotonic() + TIMES["revive_wait"]
        while True:
            got = self.P.gate.revival(self.s, self.op) or {}
            if not got.get("running"):
                raise Refused("its process ended before its agents went on")
            if got.get(far) or got.get("done"):
                return got
            if time.monotonic() > until:
                raise Refused("its agents are not all started again yet" if far == "tree" else
                              "it does not show yet that each of its agents goes on")
            time.sleep(TIMES["poll"])

    def all_revived(self):
        """The word that every agent goes on, or is named missing, and the gate told that it was heard: until then a new
        process of the session brings the agents back once more, and from then on it is any other."""
        got = self.revival("done")
        self.call("gate.settle", self.s, self.op)
        return got

    def settled(self, remote):
        """What the move put or left here written down for a later one. Its failure costs that one a refusal, and holds
        nothing up."""
        try:
            self.call("cargo.settle", self.op, remote)
        except (Exception, SystemExit) as e:  # noqa: BLE001 — it writes no journal, and what this step found is still to be noted
            self.j.problem("the record for a move back: %s" % words_of(e))


def refused(refusals):
    if refusals:
        raise Refused(" ".join(str(r.get("text") if isinstance(r, dict) else r) for r in refusals))


def stranger(now):
    return "a process that this move did not start has the session open (pid %s, %s): that one has to end first" % (
        now["pid"], "a background job" if now.get("short") else "in a terminal")


def judged(proof, session, last, options):
    """What is wrong with the word of a process that is held, against what the session was when it stopped; "" when nothing
    is. A asks it of B's proof before it commits, B of what it is about to open."""
    if proof.get("session") != session:
        return "another session"
    if not proof.get("holds"):
        return "it is not held back"
    if proof.get("last") != last:
        return "its conversation ends elsewhere"
    return other_options(proof, options)


def other_options(proof, options):
    for k, want in options.items():
        got = (proof.get("options") or {}).get(k)
        if got != want:
            return "%s is %s and was %s when it stopped" % (k.replace("_", " "), got, want)
    return ""


# ------------------------------------------------------------ A


class Source(Worker):
    wake = lease = waits = held_since = stall = None
    lapses = 0
    carried_at, gone = 0.0, 0   # when the copy was last said to be how far, and what this try of it has sent

    def run(self):
        j = self.j
        if j.final:
            return self.settle()
        if j.rec["undo"]:
            return self.undo()
        if j.state == "committed":
            return self.finish()
        if j.rec["begun"]:
            j.undo("the process that carried the move ended while the session was %s" % DOING[j.state], "recovery")
            return self.undo()
        j.begin()
        try:
            self.forward()
        except (Exception, SystemExit) as e:  # noqa: BLE001 — whatever it was, the disk says whether it was in time
            traceback.print_exc()
            if self.lease is not None:
                self.lease.end()
            j.reload()
            if j.state != "committed":
                off = J.word(self.op, "cancel") is not None
                j.undo("it was called off" if off else words_of(e), "cancel" if off else "failure")
                return self.undo()
        return self.finish()

    # -------------------------------------------- the way there

    @property
    def link(self):
        link = L.Link(self.rec["peer"]["ssh"])
        link.machine = self.rec["peer"]["machine"]
        return link

    def far(self, verb, obj=None, timeout=None):
        with self.asked():
            return self.link.call(verb, {"op": self.op, **(obj or {})}, timeout or TIMES["far"], 1)

    @contextlib.contextmanager
    def asked(self):
        """Something B is asked; moves/<op>/asked.json says since when, once that is `silence` ago and until B has answered,
        for who looks on (sminos_move.waits)."""
        at, p, lock, over = time.time(), J.files(self.op, "asked.json"), threading.Lock(), []

        def say():
            with lock, contextlib.suppress(OSError, Refused):
                if not over:
                    J.put(p, {"since": at}, durable=False)
        timer = threading.Timer(TIMES["silence"], say)
        timer.daemon = True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()
            with lock:
                over.append(True)
            with contextlib.suppress(OSError):
                os.unlink(p)

    def over(self, name, fn, *a, wait="link_wait", grows=True, **k):
        """Something that goes over the link, made again while the link is lost, for `wait` at most: each such step
        can be, and the session may be standing still for it. moves/<op>/lost.json says since when it is lost, for who looks on. A copy that was at it for longer than that before the
        link went, or sent much, got somewhere, and what it sent stands: the time begins anew, but not for what begins from nothing each time (`grows`). `name` is its fault point."""
        lost, p, pause = None, J.files(self.op, "lost.json"), TIMES["poll"]
        while True:
            began, self.gone = time.monotonic(), 0
            try:
                with timed(name):
                    got = fn(*a, **k)
                if lost is not None:
                    with contextlib.suppress(OSError):
                        os.unlink(p)
                break
            except Exception as e:  # noqa: BLE001 — a lost link by either name; anything else goes on up
                if not isinstance(e, L.NoRoute) and type(e).__name__ != "LinkLost":
                    raise
                now = time.monotonic()
                far = grows and (now - began > TIMES[wait] or self.gone > PASS_BYTES)
                lost = began if lost is None or far else lost
                if now - lost > TIMES[wait] and not far:
                    raise
                with contextlib.suppress(OSError):
                    J.put(p, {"since": time.time() - (0 if far else now - lost)}, durable=False)
                print("%s %s is made again: %s" % (time.strftime("%H:%M:%S"), name, words_of(e)), flush=True)
            self.cancelled()
            time.sleep(pause)
            pause = min(pause * 2, TIMES["again_max"] / 3) if wait == "ahead_wait" else pause
        J.fault("a.call.%s" % name)
        return got

    def called_off(self):
        return J.word(self.op, "cancel") is not None

    def cancelled(self):
        if self.called_off():
            raise Refused("it was called off")

    def again(self):
        with self.asked():
            refused(self.call("check.again", self.s, self.op, self.link, self.P))

    def has_model(self, options):
        """The model it is started with there is one that B has a way to, by an answer to that very question."""
        with self.asked():
            refused(self.call("check.model", self.op, self.link, options.get("model")))

    def forward(self):
        j, s, op = self.j, self.s, self.op
        self.cancelled()
        self.again()
        j.save("asking", owed={**j.rec["owed"], "peer": True})
        self.over("link.open", self.far, "open", {"v": J.MOVE_V, "session": s, "thread": j.rec["thread"], "alias": j.rec["alias"],
                          "project": j.rec["project"], "peer": {**j.rec["self"], "ssh": j.rec["peer"].get("back") or ""}})
        j.to("copying")
        self.ahead()
        j.to("resting")
        asked = Aside(self.again)   # beside the coming to rest: a busy B takes its time to answer, and the session stands still
        self.rest()
        launch = self.stop(asked)
        self.lease.end()
        self.stopped()
        options = self.options()
        self.has_model(options)
        j.to("stopped", options=options)
        moved = self.call("cargo.fence", s, op)
        self.nobody()
        kept = Aside(self.carry)
        tasks = (self.call("home.export", s, op, transcripts=moved) or {}).get("open_tasks") or []
        # The home is one archive, begun afresh every try. Neither elapsed time nor the parallel
        # cargo's progress says that anything of it would be there on the next try.
        sent = Aside(lambda: self.over("link.send", self.link.send, op, "home", J.files(op, "home"), tries=1, grows=False))
        final = self.over("cargo.final", self.P.cargo.final, s, op, self.link, self.called_off, self.written_there(), self.carried) or {}
        sent.end()
        kept.end()
        for text in self.stayed:
            j.problem(text)
        selected = set(final.get("selected", ()))
        j.to("offered", dropped=final.get("dropped") or [], brought=[p for p in j.rec.get("announced", ()) if p in selected])
        self.over("link.place", self.far, "place", {"plan": self.plan(), "launch": launch, "options": options,
                                                    "last": self.stopped().get("last"), "tasks": tasks,
                                                    "account": self.P.account(j.rec)})
        self.proof = self.await_proof()
        j.to("committed", check=self.fresh, proof=self.proof["proof"],
             owed={**j.rec["owed"], "peer": True, "asker": True, "hub": True})

    def carry(self):
        """What other programs here keep for the session, beside the cargo: there before `place`, which has it started."""
        self.stayed = self.call("carriers.carry", self.s, self.op, self.give, TIMES["carry"], lambda: self.called_off() or bool(self.rec["undo"]))

    def give(self, name, data, seconds):
        return self.over("link.carry", self.link.carry, self.op, name, data, seconds, grows=False)

    def carried(self, got):
        """moves/<op>/carried.json: how far the pass that runs is, for who looks on (sminos_move.waits)."""
        now, self.gone = time.monotonic(), got["sent"]
        if now - self.carried_at > TIMES["silence"]:
            self.carried_at = now
            with contextlib.suppress(OSError):
                J.put(J.files(self.op, "carried.json"), {**got, "at": time.time()}, durable=False)

    def ahead(self):
        """The copy made while the session works: passes until one was short, then a moment with no long call."""
        def one():
            self.cancelled()
            got = self.over("cargo.copy", self.P.cargo.copy, self.s, self.op, self.link, self.called_off,
                            self.rec.get("folders"), self.carried, wait="ahead_wait") or {}
            return got.get("seconds") or 0, got.get("bytes") or 0
        for _ in range(PASSES):
            seconds, sent = one()
            if seconds < TIMES["pass_s"] or sent < PASS_BYTES:
                break
        until, last = time.monotonic() + TIMES["patience"], time.monotonic()
        while (longest := self.P.rest.longest(self.s)) >= TIMES["quiet_s"]:
            if time.monotonic() > until:
                if longest == math.inf:   # nothing is held yet, so it costs the session nothing
                    raise Refused(UNSEEN)
                break
            self.cancelled()
            time.sleep(TIMES["poll"])
        if time.monotonic() - last > TIMES["quiet_s"]:
            one()

    def rest(self):
        j, limit = self.j, self.rec["limit"]
        self.call("home.hold", self.s, self.op, to={"machine": j.rec["peer"]["machine"], "ref": j.rec["peer"]["ref"]})
        self.until = time.time() + limit + TIMES["rest_grace"]
        self.hold()
        self.come_to_rest()
        J.fault("a.call.rest.state")

    def hold(self):
        """The session's hold, and the lease that renews it: begun, or begun anew where it may be over."""
        s, op, there, limit = self.s, self.op, self.rec["peer"]["machine"], self.rec["limit"]
        if self.lease is not None:
            self.lease.end()
        for n in range(HOLDS):
            lease = Lease(lambda: self.mind_stall(self.P.rest.hold(s, op, there, limit, TIMES["ttl"])))
            try:
                self.mind_stall(self.call("rest.hold", s, op, there, limit, TIMES["ttl"]))
                break
            except Refused as e:   # it may be held all the same: the same words again hold it once
                if not is_late(e) or n == HOLDS - 1:
                    raise
                print("%s it is asked again to hold: %s" % (time.strftime("%H:%M:%S"), words_of(e)), flush=True)
        self.lease = lease
        lease.start()

    def mind_stall(self, got):
        """When the engine ends an agent of the session for standing still, from any answer: the first there was counts for as
        long as the same hold lasts, since an agent that was ended for it is in no later answer."""
        since, at = (got or {}).get("since"), (got or {}).get("stall_at")
        if since != self.held_since and got:
            self.held_since, self.stall = since, None
        self.stall = min((a for a in (self.stall, at) if a), default=None)

    def holds_on(self):
        """Whether the session has been held all the while; held anew where that is not sure."""
        try:
            self.lease.check()
            return True
        except Refused as e:
            self.lapses += 1
            if self.lapses == HOLDS:
                raise
            print("%s it is held again: %s" % (time.strftime("%H:%M:%S"), words_of(e)), flush=True)
        self.hold()
        return False

    def come_to_rest(self):
        """Until every loop is at rest, and at most until the time is over that `rest` gave it."""
        tries, still, blind = 1, None, None
        while True:
            self.cancelled()
            if time.time() > self.until:
                raise Refused("the session did not come to rest in %d minutes" % ((self.rec["limit"] + TIMES["rest_grace"]) // 60))
            if self.at_rest():
                return
            # The engine keeps a last row to itself at times, until something later is written: nothing but a step of the
            # session's brings it out, and a session held for it would stand still for as long as it is. And it ends an
            # agent that has stood still for its time, which is lost then: a step starts that time anew.
            blind = (blind or time.monotonic()) if self.unseen else None
            if blind and time.monotonic() - blind > TIMES["blind_wait"]:
                raise Refused(UNSEEN)
            still = (still or time.monotonic()) if self.unwritten else None
            if self.stalling or still and time.monotonic() - still > TIMES["write_wait"]:
                if tries == HOLDS:
                    raise Refused("an agent of it had stood still for as long as the engine lets one" if self.stalling else
                                  "the last rows of its conversation did not reach the disk")
                self.lease.end()
                try:
                    self.call("rest.release", self.s, self.op)
                except Refused as e:   # it does what it is asked in the order it was asked: it lets go before it is held again
                    if not is_late(e):
                        raise
                self.stall = None
                time.sleep(TIMES["again"])
                self.hold()
                tries, still = tries + 1, None
            time.sleep(TIMES["poll"])

    def at_rest(self):
        """The session as it stands at rest, or None while it does not, or no longer may."""
        if not self.holds_on():
            self.unwritten = self.unseen = self.stalling = False
            return None
        try:
            got = self.P.rest.state(self.s, self.op) or {}
        except Refused as e:
            if not is_late(e):
                raise
            # A busy machine's silence says nothing of the session: asked again, for as long as it is held and may come to rest.
            print("%s it is asked again how it stands: %s" % (time.strftime("%H:%M:%S"), words_of(e)), flush=True)
            got = {}
        waits = got.get("waits_for") or ()
        self.unwritten, self.unseen = (bool(waits) and all(w.get("state") == state for w in waits) for state in ("writing", "unknown"))
        self.mind_stall(got)
        self.stalling = bool(self.stall) and time.time() > self.stall / 1000 - TIMES["stall_left"]
        if got:
            self.say_waits(got, waits)
        if got.get("cannot"):
            raise Refused(got["cannot"])
        if not got.get("at_rest") or self.stalling:
            return None
        standing, peer = got.get("commands") or [], self.rec["peer"]
        if standing and not peer.get("back"):
            raise Refused("%d background command%s would go on running here, and %s cannot reach this machine by ssh to "
                          "follow %s" % (len(standing), "" if len(standing) == 1 else "s", peer["machine"],
                                         "it" if len(standing) == 1 else "them"))
        return got

    def say_waits(self, got, waits):
        """moves/<op>/waits.json, for who asked (sminos_move.waits): the calls that still run, which the session, held,
        stands still for, and when they are ended; and each loop that is waited for with none, by its `state`."""
        names = {x["id"]: x.get("description") for x in got.get("loops") or ()}
        now = {"limit_at": got.get("limit_at"), "for": [
            {"loop": w["id"], "description": names.get(w["id"]), **{k: c.get(k) for k in ("tool", "what", "since")}}
            for w in waits for c in w.get("calls") or () if c.get("begun")] + [
            {"loop": w["id"], "description": names.get(w["id"]), "state": w.get("state")}
            for w in waits if not any(c.get("begun") for c in w.get("calls") or ())]}
        if now != self.waits:
            self.waits = now
            J.put(J.files(self.op, "waits.json"), now, durable=False)

    def stop(self, asked):
        """The session stopped as it stands at rest: its launch. A hold that was let go in the seconds that
        the questions before it take has the loops at work again. So one that moved again is waited for again, within the same time,
        and what was asked is asked again where it grew old; the stop itself, which lets the session run on where it
        refuses, is begun `STOPS` times."""
        j, s, op, tries = self.j, self.s, self.op, 0
        while True:
            asked.end(TIMES["proof_age"])
            self.cancelled()
            flags = self.P.engine.flags(s)
            launch, options = self.call("engine.launch", s), self.call("rest.options", s)
            self.has_model(options)   # where a refusal costs nothing yet
            if self.wake is None:
                self.wake = self.call("engine.hold_wake", j.rec["thread"], s)
            got = self.at_rest()
            if got is None:
                print("%s it %s before the stop: waited for" % (
                    time.strftime("%H:%M:%S"), "has an agent that stood still for long" if self.stalling else "moved again"), flush=True)
                self.come_to_rest()
                continue
            J.put(J.files(op, "rest.json"), got)
            now = {"process": self.P.engine.running(s), "launch": launch, "options": options, "flags": flags}
            if j.state == "resting":
                j.to("stopping", **now)
            else:
                j.save("stopping", at={**j.rec["at"], "stopping": time.time()}, **now)
            if not self.holds_on():
                self.come_to_rest()
                continue
            tries += 1
            try:
                self.call("rest.stop", s, op)
                return launch
            except Refused as e:
                if tries == STOPS or not self.P.engine.running(s):
                    raise
                print("%s the stop is begun again: %s" % (time.strftime("%H:%M:%S"), words_of(e)), flush=True)
            self.hold()   # the seal that ran out may have taken the hold with it
            self.come_to_rest()

    def stopped(self):
        """What the stop found and left: how each loop stood, the commands still running, main's last row. The part
        keeps it from before its first signal, so a worker that died in between has it too, and is asked until it reads: what
        was seen before the stop lacks what came with it. Only a process that ended by itself, with no stop begun, stands
        as it was last seen at rest."""
        p = J.files(self.op, "stopped.json")
        got = J.get(p)
        if got is None:
            try:
                got = self.P.rest.stop(self.s, self.op)
            except Refused:
                if self.P.rest.noted(self.s, self.op):
                    raise
                got = {"rest": J.get(J.files(self.op, "rest.json"))}
            J.put(p, got)
        return got

    def options(self):
        """What it stopped with: its own word right before the stop, and what the engine's record of the job says of a
        switch since, which somebody at its terminal makes without a turn."""
        now, was = self.P.engine.flags(self.s), self.rec["flags"]
        return {**self.rec["options"], **{k: v for k, v in now.items() if v and v != was.get(k)}}

    def written_there(self):
        """The output files at B that a command B has been running since the session was there last still writes."""
        there = self.rec["peer"]["machine"]
        return [c["stands_for"]["output"] for c in self.stopped()["rest"].get("commands") or ()
                if isinstance(c, dict) and (c.get("stands_for") or {}).get("machine") == there and c["stands_for"].get("output")]

    def plan(self, undone=""):
        """What goes on behind the gate (gate.write): how every loop stood at the stop, and the facts of the notice.
        The machine it is written on adds how the other one is reached."""
        rec = self.rec
        return {"rest": self.stopped()["rest"],
                "from": rec["self"]["machine"], "to": rec["peer"]["machine"], "undone": undone,
                "at": time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(rec["at"].get("stopping") or time.time())),
                "differs": [] if undone else [*(rec.get("differs") or []), *stayed(rec)],
                "main": ["Why it was given up: %s." % undone.rstrip(".")] if undone else []}

    def await_proof(self):
        """B's word that the session is up there and held, and that it is the one that stopped here. One that was so long on
        its way that the commit could not rest on it is asked for again, for as long as a lost link is waited for."""
        began = heard = time.monotonic()
        slow = None
        while True:
            self.cancelled()
            asked = time.time(), time.monotonic()
            try:
                got = self.far("status", timeout=min(TIMES["far"], TIMES["link_wait"]))
                heard = time.monotonic()
            except L.NoRoute as e:
                if time.monotonic() - heard > TIMES["link_wait"]:
                    raise Refused("%s was lost before it had the session: %s" % (self.rec["peer"]["machine"], e))
                time.sleep(TIMES["poll"])
                continue
            if got.get("failure"):
                raise Refused("%s could not bring it up: %s" % (self.rec["peer"]["machine"], got["failure"]))
            if got.get("state") not in ("receiving", "ready"):
                raise Refused("%s gave the move up (%s)" % (self.rec["peer"]["machine"], got.get("state")))
            proof = got.get("proof")
            if got["state"] == "ready" and proof and not got.get("parked"):
                slow = slow or heard
                old = got["age"] + max(time.time() - asked[0], time.monotonic() - asked[1]) > TIMES["proof_age"] * 2 / 3
                if old and time.monotonic() - slow > TIMES["link_wait"]:
                    raise Refused("%s's word that it holds the session was old each time it came" % self.rec["peer"]["machine"])
                if old:
                    time.sleep(TIMES["poll"])
                    continue
                wrong = self.judge(proof)
                if wrong:
                    raise Refused("what came up on %s is not the session as it stopped here: %s"
                                  % (self.rec["peer"]["machine"], wrong))
                return {"proof": proof, "seen": asked, "age": got["age"]}
            if time.monotonic() - began > TIMES["offer_wait"]:
                raise Refused("%s did not bring it up in %d minutes"
                              % (self.rec["peer"]["machine"], TIMES["offer_wait"] // 60))
            time.sleep(TIMES["poll"])

    def judge(self, proof):
        """What is wrong with B's proof, against what A stopped at; "" when nothing is."""
        cargo = proof.get("cargo") or {}
        return judged(proof, self.s, self.stopped().get("last"), self.rec["options"]) or (
            "" if cargo.get("equal") else "its files differ: %s" % ", ".join(cargo.get("differs") or ["not compared"]))

    def fresh(self):
        self.cancelled()
        wall, mono = self.proof["seen"]
        if self.proof["age"] + max(time.time() - wall, time.monotonic() - mono) > TIMES["proof_age"]:
            raise Refused("%s's word that it holds the session had grown old" % self.rec["peer"]["machine"])

    # -------------------------------------------- after the commit

    def finish(self):
        """B is the home: tell it, tell the hub, wait for the session to be open there, tell the asker. First the commit's
        directory entry is synced: a worker that found it on the disk does not know whether a power cut would leave it
        there, and nobody may act on one that can still go."""
        all_done = self.steps([("sure", lambda: J.sync_dir(J.folder()), (), True),
                               ("transfer", self.transfer, (), False),
                               ("word", self.word, ("peer",), True),
                               ("live", self.live, (), True),
                               ("tell", self.tell_done, ("asker",), True)])
        if all_done:
            self.let_wake_go()
            self.j.to("done")
            self.settle()

    def transfer(self):
        self.call("home.transfer", self.s, self.op)

    def word(self):
        self.far("committed")
        J.fault("a.call.link.committed")

    def live(self):
        until = time.monotonic() + TIMES["live_wait"]
        while time.monotonic() < until:
            got = self.far("status")
            if not got.get("heard"):   # the word was lost there with its disk's last moment
                self.word()
            if got.get("state") == "live":
                self.j.rec.update({k: got.get(k) or {} for k in ("revival", "kept", "changed")})
                self.settled({"name": self.rec["peer"]["machine"], "host": self.rec["peer"]["ssh"]})
                return True
            time.sleep(TIMES["poll"])
        raise Refused((got.get("problems") or ["%s is still bringing it up" % self.rec["peer"]["machine"]])[-1])

    def tell_done(self):
        rec = self.rec
        missing = missing_of(rec.get("revival"))
        text = "%s goes on on %s." % (rec["alias"], rec["peer"]["machine"])
        if missing:
            text += " Not every agent of it went on: %s." % missing
        if rec.get("kept"):
            text += " Changed at both ends since the last move: %s." % "; ".join(rec["kept"][:5]) + (
                " %d more: `sminos moves --json` there." % (len(rec["kept"]) - 5) if len(rec["kept"]) > 5 else "")
        if rec.get("changed"):
            text += " " + changed_text(rec["changed"])
        changes = stayed(rec)
        if changes:
            text += " " + " ".join(changes)
        return self.told("attention" if missing or rec.get("changed") or changes else "done", text)

    def told(self, kind, text):
        """The asker told; a telling nobody can take is given up after a day, on the record."""
        if self.call("tell", self.rec, kind, text) is False:
            if time.time() - max(self.rec["at"].values()) < 86400:
                return False
            self.j.problem("the asker could not be told: %s" % text)
        return True

    def settle(self):
        """What a move whose state is final still owes: B's hearing of an undone one, the hub's word on one done."""
        owed = self.rec["owed"]
        if owed.get("peer"):
            self.steps([("peer", self.peer, ("peer",), True)], TIMES["again_max"], "slow")
        elif owed.get("hub"):
            self.steps([("hub", self.hub, ("hub",), True)], TIMES["again_max"])

    def peer(self):
        """B told that the move is off, however long that takes: a B that is held and waits has no other end, and asks for
        the decision this journal keeps (sminos_move_far.ask)."""
        self.far("undone")
        J.fault("a.call.link.undone")

    def hub(self):
        got = self.call("home.transferred", self.s, self.op) or {}
        state, since = got.get("state"), time.time() - self.rec["at"]["committed"]
        if state == "taken":
            return True
        late = state == "refused" or since > TIMES["hub_wait"]
        if late and not self.rec.get("told_hub"):
            text = "%s works on %s, but other machines still show it here: the hub %s." % (
                self.rec["alias"], self.rec["peer"]["machine"],
                "refused the change (%s)" % got.get("why") if state == "refused" else "has not answered for %s" % (
                    "an hour" if since < 7200 else "%d hours" % (since // 3600)))
            if self.told("hub", text) is not False:
                self.j.rec["told_hub"] = True
        if state == "refused":
            self.far("let-up")
            self.P.home.transfer(self.s, self.op)
        return False

    # -------------------------------------------- the way back

    def undo(self):
        if self.steps([("back", self.back, (), True, self.goes_on), ("revived", self.revived, (), True), ("tell", self.tell_undone, ("asker",), True)]):
            self.let_wake_go()
            self.j.to("undone")
            self.settle()

    def failing(self, rounds):
        """The person hears of it once when the session has been down for STUCK_AT rounds."""
        rec, done = self.rec, self.rec["did"]
        if rounds != STUCK_AT or rec.get("told_stuck") or self.j.final or "back" in done or "live" in done:
            return
        there, why = rec["peer"]["machine"], self.why
        text = "Moving %s to %s was given up (%s), and it could not be started here again yet: %s." % (
            rec["alias"], there, rec["undo"]["why"].rstrip("."), why.rstrip(".")) if rec["undo"] else \
            "%s has moved to %s and does not work there yet: %s." % (rec["alias"], there, why.rstrip("."))
        if self.told("stuck", text + " This is tried until it works."):
            rec["told_stuck"] = True

    def back(self):
        """The session at work here again, however far the move had come."""
        at, s, op = self.rec["at"], self.s, self.op
        if "stopping" in at and ("stopped" in at or "opened" in self.rec["did"] or not self.still_here()):
            self.start_again()
        elif "resting" in at and "stopping" not in at and self.P.engine.running(s):
            self.unhold()
        if "resting" in at:
            self.call("home.release", s, op)

    def goes_on(self):
        """Whether what `back` brought to work again still is, until its agents have shown that they go on."""
        did = self.rec["did"]
        return "opened" not in did or "revived" in did or self.is_open()

    def unhold(self):
        """The hold on the session's process ended, by its own word; where it gives none, by the hold's own end: nothing
        renews it any more, so it is over once its last life is."""
        until = time.monotonic() + TIMES["ttl"]
        while True:
            try:
                return self.call("rest.release", self.s, self.op)
            except Refused as e:
                if time.monotonic() > until or not self.P.engine.running(self.s):
                    return self.j.problem("the session gave no answer when it was let go of (%s): its hold ran out" % e)
            time.sleep(TIMES["poll"])

    def still_here(self):
        """Whether the process the stop was meant for goes on: thawed and let go, and there still a moment later (a
        stop that had already reached the engine takes it then)."""
        if self.call("rest.thaw", self.s, self.op) == "gone":
            return False
        self.unhold()
        time.sleep(TIMES["settle"])
        return same(self.P.engine.running(self.s), self.rec["process"])

    def start_again(self):
        s, op, j = self.s, self.op, self.j
        if self.wake is None:
            self.wake = self.call("engine.hold_wake", j.rec["thread"], s)
        self.call("cargo.unfence", s, op)
        self.call("home.retake", s, op)
        if not self.is_open():
            options = self.options()
            proof = self.bring_up(self.plan(undone=j.rec["undo"]["why"]), j.rec["launch"], options)
            wrong = "" if proof.get("open") else other_options(proof, options)
            if wrong:
                self.end()
                raise Refused("what came up here is not the session as it stopped: %s" % wrong)
            self.let_go()
        j.did("opened")
        self.revival("tree")

    def revived(self):
        if "opened" in self.rec["did"]:
            missing = missing_of(self.all_revived())
            if missing:
                self.j.problem("agents that did not go on: %s" % missing)

    def tell_undone(self):
        rec = self.rec
        text = "%s was not moved to %s: %s. %s" % (
            rec["alias"], rec["peer"]["machine"], rec["undo"]["why"].rstrip("."),
            "It goes on here." if "resting" in rec["at"] else "Nothing was changed.")
        text += " " + rec["problems"][-1][0].upper() + rec["problems"][-1][1:] + "." if "opened" in rec["did"] and \
            rec["problems"] and rec["problems"][-1].startswith("agents that") else ""
        return self.told("undone", text)

    def let_wake_go(self):
        if self.wake is not None:
            with contextlib.suppress(Exception):
                self.wake.release()
            self.wake = None


def stayed(rec, complete=False):
    """What changed from the check to the sealed cargo. The full account names even the expected omissions."""
    known = set() if complete else set(rec.get("announced", ()))
    return ["Stayed on %s: %s (%s)." % (rec["self"]["machine"], path, why)
            for path, why in rec.get("dropped", ()) if path not in known] + [
        "Came after all: %s." % path for path in rec.get("brought", ())]


def changed_text(changed):
    return "Changed there after it came and before the session went on: %s%s." % (
        ", ".join(changed[:5]), " and %d more" % (len(changed) - 5) if len(changed) > 5 else "")


def missing_of(revival):
    """The loops that show no sign of going on, as a person reads them; "" for none."""
    main = ["its main agent (it did not take in the word to go on)"] if (revival or {}).get("main") == "failed" else []
    return ", ".join(main + ["%s (%s)" % (a.get("description") or a["id"], a.get("why") or "no sign of it")
                             for a in (revival or {}).get("agents") or () if a.get("state") == "missing"])


# What a move's state is called where a sentence needs it.
DOING = {"checking": "being checked", "copying": "being copied", "resting": "coming to rest", "stopping": "being stopped",
         "stopped": "stopped", "offered": "being started at the other machine"}


# ------------------------------------------------------------ B


class Destination(Worker):
    verified = False   # what came was compared with what A sent, by this worker, and nothing has run on it since

    def run(self):
        while not self.j.final:
            self.seen = J.words(self.op)
            word = J.decision(self.op)
            if word:
                self.j.hear(word)
                return self.open() if word == "committed" else self.drop()
            if self.rec.get("failure") or self.rec.get("parked") or J.word(self.op, "place") is None:
                if not self.ask():
                    return self.leave()
            elif self.j.state == "receiving":
                self.receive()
            else:
                self.guard()

    def up(self):
        place = J.word(self.op, "place")
        plan = {**place["plan"], "reach": None, "changed": None}
        peer, host = self.rec["peer"]["machine"], self.rec["peer"].get("ssh")
        if place.get("tasks"):
            plan["main"] = [*plan.get("main", ()), open_tasks(place["tasks"], {peer: host})]
        if host:
            plan["reach"] = L.Link(host).argv("")[:-1]
            changed = plan["reach"] + ["%s changed %s" % (L.FAR, self.op)]
            plan["changed"] = {c["task"]: changed for c in (plan["rest"].get("commands") or ()) if c.get("task")}
            plan["files"] = "What stayed on %s is read with `ssh %s` (`scp`, `rsync` likewise), while that machine is awake." % (
                peer, host)
        else:
            plan["files"] = "What stayed on %s cannot be read from here: this machine has no way to it by ssh, so its clones are no git remotes here either." % peer
        if place.get("account"):
            plan["list"] = J.files(self.op, "account.md")
            with open(plan["list"], "w", encoding="utf-8") as f:
                f.write(place["account"])
        proof = self.bring_up(plan, place["launch"], place["options"])
        if proof.get("holds"):   # what it runs with, by its own word, and not only what it was started with
            for text in self.P.check.may_run(proof.get("options")):
                self.end()
                raise Refused(text)
        return proof

    def before_start(self, plan, options):
        """This machine's own limit on the mode, as it is now; and where an engine has been here since what came was
        compared with what A sent, that comparison once more. Before the commit A undoes on a difference. After it
        there is nothing to undo to: the session goes on, and it and the asker are told."""
        for text in self.P.check.may_run(options):
            raise Refused(text)
        if self.verified:
            self.verified = False
            return
        cargo = self.call("cargo.verify", self.op, True)
        self.j.rec["cargo"] = {**self.rec["cargo"], **{k: cargo[k] for k in ("equal", "differs")}}
        if not cargo["equal"]:
            plan["main"] = [*plan.get("main", ()), "Look at these files before you rest on them. " + changed_text(cargo["differs"])]

    def receive(self):
        """What came put in place, the session started and proven: `ready`, or a failure for A to read. The home first:
        its mark holds back whatever is started on what the cargo then puts down, until the move is decided."""
        with self.failure():
            if "placed" not in self.rec["did"]:
                self.nobody()
                self.j.save("placing", placing=True)
                self.call("home.install", self.s, self.op)
                self.nobody()
                self.call("cargo.place", self.op)
                cargo = self.call("cargo.verify", self.op)   # before the job record is edited or anything runs on it
                if not cargo["equal"]:
                    raise Refused("its files differ from what was sent: %s" % ", ".join(cargo["differs"]))
                self.j.did("placed", cargo=cargo)
                self.verified = True
            self.prove(self.up())
            self.j.to("ready")

    def guard(self):
        """Gated and proven: the proof kept young until A decides, or READY_WAIT is over and the process is ended."""
        with self.failure():
            until = time.time() + TIMES["ready_wait"] - (time.time() - self.rec["at"]["ready"])
            due = 0.0
            while time.time() < until:
                if time.monotonic() >= due:
                    self.prove(self.up())
                    due = time.monotonic() + TIMES["proof_every"]
                time.sleep(min(TIMES["poll"], 0.25))
                if J.decision(self.op):
                    return
            self.end()
            self.j.save("parked", parked=True)

    @contextlib.contextmanager
    def failure(self):
        """What fails before the decision is written for A, which undoes on it; a process of this move's does not stay."""
        try:
            yield
        except (Exception, SystemExit) as e:  # noqa: BLE001
            traceback.print_exc()
            self.j.reload()
            with contextlib.suppress(Exception):
                self.end()
            self.j.save("failure", failure=words_of(e))

    def prove(self, proof):
        """The proof as the far verb `status` reads it."""
        J.put(J.files(self.op, "proof.json"), {**proof, "cargo": self.rec["cargo"], "at": time.time()}, durable=False)

    def ask(self):
        """A's decision fetched: over the way back, else from this machine's own copy of the project's log."""
        rec, got = self.rec, ""
        if rec["peer"].get("ssh"):
            try:
                got = L.Link(rec["peer"]["ssh"]).call("ask", {"op": self.op}, 60, 1).get("decision") or ""
            except (L.NoRoute, L.NoFar, L.Broken, Refused) as e:
                self.j.problem("asking %s: %s" % (rec["peer"]["machine"], words_of(e)))
        if got not in J.DECIDED and self.j.state == "ready":
            try:
                got = "committed" if self.P.home.moved_seen(self.s, self.op)["seen"] else got
            except Refused as e:
                self.j.problem("looking for the move in the project's log: %s" % words_of(e))
        if got not in J.DECIDED and self.j.state == "receiving" and time.time() - rec["created"] > TIMES["keep"]:
            got = "undone"   # A commits on nothing but a proof, and none was given
        if got in J.DECIDED:
            J.say_word(self.op, got, {"by": "asked"})
            return True
        return False

    def leave(self):
        """No word yet: a later worker asks again, or one starts as soon as a word lies here."""
        asked = min(TIMES["ask_max"], 2 * (self.rec.get("asked") or TIMES["ask"] / 2))
        self.j.rec["asked"] = asked
        self.j.park(asked, self.seen)

    def open(self):
        """The commit was heard: from here on this is the session's home, and nothing is taken back."""
        if self.steps([("opened", self.let_open, (), True, self.is_open), ("revived", self.revived, (), True)]):
            self.j.to("live")

    def let_open(self):
        """Opened only as what A accepted, by whichever process is up now: the one A had the proof of may have ended since."""
        proof, place = self.up(), J.word(self.op, "place")
        if not proof.get("open"):
            wrong = judged(proof, self.s, place["last"], place["options"])
            if wrong:
                self.end()
                raise Refused("what came up here is not the session as it stopped: %s" % wrong)
            was = self.rec["launched"]
            self.call("home.arrived", self.s, self.op, mail=False)
            now, ours = self.here()
            if not ours or not same(now, was):
                raise Refused("its process changed as it was about to be opened")
        self.let_go()

    def revived(self):
        """The tree first, then the mail (D9)."""
        self.revival("tree")
        behind = (self.call("home.arrived", self.s, self.op) or {}).get("behind")
        if behind:
            self.j.problem("what is written to it in %s waits until this machine has all that the other one had of it"
                           % ", ".join(behind))
        self.j.rec["revival"] = self.all_revived()
        host = self.rec["peer"].get("ssh")
        self.settled({"name": self.rec["peer"]["machine"], "host": host} if host else None)

    def drop(self):
        """A undid the move: nothing of it stays here. What a process could be started on goes first, the home's mark and
        the gate last. Somebody else's process that has the session open holds the conversation: it stays held back,
        and what came stays with it, until it has ended."""
        self.j.undo("A undid the move", "source")
        until = time.monotonic() + TIMES["worker_life"]
        pause = TIMES["again"]
        while True:
            self.seen = J.words(self.op)
            try:
                self.end()
                if self.rec.get("placing"):
                    self.nobody()
                kept = self.call("cargo.take_back", self.op)
                if kept:
                    self.j.problem(kept)
                if self.rec.get("placing"):   # one that came up meanwhile is held by what goes next
                    self.nobody()
                self.call("home.uninstall", self.s, self.op)
                self.call("gate.clear", self.s, self.op)
                break
            except (Exception, SystemExit) as e:  # noqa: BLE001
                traceback.print_exc()
                self.j.reload()
                self.j.problem("taking it back: %s" % words_of(e))
                if time.monotonic() > until:
                    return self.j.park(TIMES["later"], self.seen)
                time.sleep(pause)
                pause = min(pause * 2, TIMES["again_max"])
        self.j.to("dropped")


def open_tasks(tasks, reach):
    """What main is told of the tasks it gave the person, which stay on the board of the machine they were assigned on."""
    def one(t):
        return "%s \u201c%s\u201d (on %s: `ssh %s sminos task show %s`)" % (
            t["id"], " ".join(str(t.get("title") or "").split())[:80], t["on"], reach.get(t["on"]) or t["on"], t["id"])
    return "Your open tasks for the person stayed on their board, and what is done about them reaches you here: %s%s." % (
        "; ".join(map(one, tasks[:20])), " and %d more" % (len(tasks) - 20) if len(tasks) > 20 else "")


# ------------------------------------------------------------ the process and who starts it


def run(op, fd):
    """Carry the move as far as it goes now, with its lock `fd`."""
    journal = J.Journal.take(op, fd)
    if journal is None:
        return
    try:
        (Source if journal.side == J.SOURCE else Destination)(journal).run()
    finally:
        journal.close()
    rec = J.read(op)
    if rec is not None and J.due(rec):
        J.nudge()   # a word that came while this one had the lock found nobody to start for it


def handed(op):
    """The lock `duty` handed over, or None."""
    try:
        have, want = os.fstat(LOCK_FD), os.stat(J.path(op, "lock"))
        if (have.st_dev, have.st_ino) == (want.st_dev, want.st_ino):
            fd = fcntl.fcntl(LOCK_FD, fcntl.F_DUPFD_CLOEXEC, 10)   # no child of the worker keeps the move locked
            os.close(LOCK_FD)
            return fd
    except OSError:
        pass
    return None


def start(op, fd):
    """A worker of its own, which outlives this process, with the lock `fd` in its hands."""
    argv = [sys.executable, os.path.realpath(__file__), op]
    with contextlib.ExitStack() as held:   # a copy of the lock left open here would keep every later worker out

        def above(fd):
            up = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 10)
            held.callback(os.close, up)
            return up
        src = above(fd)
        log = os.open(J.files(op, "worker.log"), os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_CLOEXEC, 0o600)
        held.callback(os.close, log)
        log10 = above(log)
        return os.posix_spawn(argv[0], argv, dict(os.environ), setsid=True, file_actions=[
            (os.POSIX_SPAWN_DUP2, src, LOCK_FD), (os.POSIX_SPAWN_OPEN, 0, os.devnull, os.O_RDONLY, 0),
            (os.POSIX_SPAWN_DUP2, log10, 1), (os.POSIX_SPAWN_DUP2, log10, 2)])


_STARTED = set()   # the workers this process started, until they were waited for
_OVER = {}         # journal's path -> its record, of each move this process has seen to be over and to owe nothing: that is never rewritten
_SAID = set()      # what was said of a journal that does not read, once each


def duty(say=None):
    """`daemon run`'s look at the moves, at every nudge: each that has something to do now and no worker gets one. The
    pids started. Of the moves that are over it costs the listing alone."""
    started = []
    for pid in list(_STARTED):   # its own children: nothing else holds a handle on them
        with contextlib.suppress(ChildProcessError):
            if os.waitpid(pid, os.WNOHANG)[0] == 0:
                continue
        _STARTED.discard(pid)
    now = time.time()
    for op in J.ops():
        if J.path(op) in _OVER:
            continue
        try:
            rec = J.read(op)
        except Refused as e:   # nobody carries it on: that is to be seen
            if say and str(e) not in _SAID:
                _SAID.add(str(e))
                say("move %s: %s" % (op, e))
            continue
        if rec is None:
            continue
        if J.final(rec) and not J.owes(rec):
            _OVER[J.path(op)] = rec
        if not J.due(rec, now):
            continue
        fd = J.lock(op)
        if fd is None:
            continue
        try:
            fresh = J.read(op)
            if fresh is not None and J.due(fresh, now):
                started.append(start(op, fd))
        except (OSError, Refused) as e:
            if say:
                say("move %s: no worker could be started: %s" % (op, e))
        finally:
            os.close(fd)
    _STARTED.update(started)
    return started


def tidy(say=None):
    """`daemon run`'s slow pass over the moves: what an undone one had copied to here goes after a day, its journal after
    a week, and what sminos still holds back for a move that is no more is let go."""
    for path, rec in list(_OVER.items()):
        op = rec["op"]
        if path != J.path(op) or rec["state"] not in J.UNDONE.values():
            continue
        since = time.time() - max(rec["at"].values())
        if rec["state"] == J.UNDONE[J.DESTINATION] and since > TIMES["cargo"] and os.path.isdir(os.path.join(path[:-len(".json")], "cargo")):
            try:
                load_parts().cargo.clean(op)
            except (Exception, SystemExit) as e:  # noqa: BLE001 — looked at again at the next pass
                if say:
                    say("move %s: what it had copied could not be removed: %s" % (op, words_of(e)))
                continue
        if since > TIMES["keep"]:
            fd = J.lock(op)
            if fd is not None:
                J.forget(op)
                os.close(fd)
                _OVER.pop(path, None)
    strays(say)


def strays(say=None):
    """What sminos still holds back for a move that is no more (`moved/<session>.json`, sminos_marker) let go."""
    d = os.path.join(J.home(), "moved")
    try:
        names = [n for n in os.listdir(d) if n.endswith(".json")]
    except OSError:
        return
    for name in names:
        try:
            mark = J.get(os.path.join(d, name)) or {}
            state, op = mark.get("state"), str(mark.get("op") or "")
            if state not in ("moving", "gated") or not J.OP_RE.fullmatch(op):
                continue
            rec = J.read(op)
            if rec is not None and rec["state"] not in J.UNDONE.values():
                continue
            here = rec["side"] == J.SOURCE if rec is not None else state == "moving"
            home = load_parts().home
            (home.release if here else home.uninstall)(name[:-5], op)
        except (Exception, SystemExit) as e:  # noqa: BLE001 — looked at again at the next pass
            if say:
                say("move: what is held back for %s could not be let go: %s" % (name[:8], words_of(e)))


def main(argv):
    op = argv[0] if argv else ""
    if not J.OP_RE.fullmatch(op):
        sys.exit("usage: sminos_move_worker.py <op>")
    fd = handed(op)
    if fd is None:   # D2: a session started from a shell ssh opened has no login keychain
        sys.exit("a move is carried by the process that `sminos daemon run` starts for it, with the move's lock")
    print("%s pid %d: move %s" % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), os.getpid(), op), flush=True)
    run(op, fd)


if __name__ == "__main__":
    main(sys.argv[1:])
