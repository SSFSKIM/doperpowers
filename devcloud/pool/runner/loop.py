"""The runner's loop. Threads: one holds `wait` open, one reports, one measures, one keeps house, a few send logs again, and
two per attempt (its life, its log). Whatever it holds in memory it can read again from the store, so it may be killed at any
moment and ends itself by exiting."""

import contextlib
import errno
import fcntl
import http.client
import json
import math
import os
import pathlib
import queue
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
import traceback

from .. import wire
from . import gpu, growth, hold, launch, line, login, machine, outputs, procs, record, supervise
from .leave import SMALL, Leaving
from .workspace import (Refused, Repos, Stopped, Workspaces, below, bring, held_open, job_environment, login_environment,
                        pool_toml, preparation)

COME_UP_S = 10         # how long a supervisor may take to begin before another is started
FORGOTTEN = f"what is left of a job is kept for {wire.KEEP_ENDED_S // 86400} days after its end"
# After so many seconds a job's peak so far tells what it needs: by background or not, the time, how many times the peak is then kept for
# it, and what is added. On 27 December jobs used 15 % of the memory, all of it was kept for them, and others waited with a third of the
# processors idle.
SETTLED = {True: (180, 1.5, .5), False: (480, 2, 2)}
REFETCHED_S = 1200        # and how long at least before build trees go for it: it may have come from another continent
# What leaves a cloud costs there, a GB about as much as an hour of 8 processors: on 28 December the outputs sent away were a third of the bill.
LONG_OUTPUT_S = 12 * 3600       # So all but small ones stay here, for so long at least while build trees can go instead (19 in 20 inputs are younger)
WANTS_S = 120                   # so old may the coordinator's last word be on which are wanted
LEAST_OUTPUT_S = 3 * 3600       # and for so long in any case; making one again costs less than sending it away
OLD_OUTPUT_S = 6 * 3600   # when an output is seldom asked for any more: of 1700 that jobs asked for, 9 in 10 were under 5 hours old
FETCHED_S = 3600       # how long an output of another machine stays here unused
INPUT_S = 120          # how long another worker may be out of reach before an input counts as not to be had
SEQ_ROOM = 1 << 20
STOOD_S, HARDLY_S = 600, 300    # a job that has stood still so long begins again elsewhere, if it had run for no longer than that before
STILL = 75             # with this status the machine's own rule asks that what runs stands still too, until it says otherwise
STANDS = "stands still"
CARD_SETTLED = 120, 2, 1        # (seconds, times its peak, GB beside that)
CARD_FREE_S = 180      # how long a job that is ready waits here for a card that filled up since it was sent
NO_CARD_ROOM = "no graphics memory"
CARD_SPARE_GB = 1.0    # with less than this free on a card, a job that has more of it than was kept for it makes room
LEAST_DISK_GB = 2.0    # with less than this nothing is started
BALLAST = 64 << 20     # let go when the disk is full, so that ends can be written and the room be made that a job took
REPLAYS = 2            # logs of ended jobs that are sent at once; those of jobs that run come beside them
NOT_THE_PROGRAMS = {45, 48, 63, 64, 74, 79, 92, 94, 95}     # faults of the hardware, or told to those another's fault took down


def say(text):
    print(text, file=sys.stderr, flush=True)


class Attempt:
    """One grant taken here, or refused. What is true of it is in its directory; this is what the threads share."""

    def __init__(self, at):
        self.at, self.key = at, at.name
        self.job, self.attempt = map(int, at.name.split("-"))
        self.grant = record.read(at / "grant.json")
        self.state, self.doing, self.why, self.job_fault = "preparing", "", "", False
        self.stopped = threading.Event()        # it is refused: whoever prepares it leaves off
        self.placed = False                     # past the final check: its limits count
        self.workspace = self.origin = self.end = None
        self.outputs, self.not_kept, self.kept_at = [], {}, threading.Lock()
        self.outputs_gb = {}                        # of those there are
        card = record.read(at / "gpu.json") or {}
        self.gpu_use, self.gpu_gb, self.gpu_peak = 0.0, 0.0, card.get("peak_gb") or 0.0
        # Of the time it runs: how much of a card's its programs used, and how long none of them was on the card.
        self.gpu_s, self.gpu_off_s, self.gpu_seen = card.get("used_s") or 0.0, card.get("off_s") or 0.0, None
        self.acked, self.acked_at = False, 0.0       # by the present generation of the coordinator, and when
        self.sent = record.read(at / "sent.json")    # {"generation", "paths"}: outputs that this coordinator has a copy of
        self.sending = threading.Lock()              # one of the threads that send outputs away
        self.moved = None                            # since when the coordinator sends nobody here for what it has now
        self.to_go = 0                               # bytes of that, still here for those who were sent here before
        self.version, self.told = 1, 0
        self.shipper = None
        self.stood, self.stands = 0.0, None           # seconds that it stood still, and since when it does now
        self.line_s = None                          # how long it stood in the machine's own line
        self.disk, self.grown = record.read(at / "disk.json"), 0.0      # {"start", "fresh", "want"}: GB of its workspace, and what it will probably take more
        self.settled, self.settling = (record.read(at / "settled.json") or {}).get("kept_gb"), threading.Lock()
        self.gpu_short = card.get("short", False)       # whether the card ever had less left than it could still take of its claim
        self.card_settled = (record.read(at / "settled-card.json") or {}).get("kept_gb")
        refused = record.read(at / "refused.json")
        if refused:
            self.state, self.why, self.job_fault = "refused", refused["why"], refused["job_fault"]
            self.stopped.set()

    @property
    def begun(self):
        return (self.at / "began").exists()

    @property
    def active(self):
        return self.state in ("preparing", "running")

    @property
    def asked(self):
        return self.grant["submission"]

    @property
    def reserve_gb(self):
        """The memory kept for it, which its limit may be above. A job that has run for a while keeps from others only what it took
        until then and a part more (SETTLED). It may still outgrow that while the machine has memory free; where it has none, that is a
        second run, so a job somebody waits for gets more time and more room. That is settled once, since the rest is promised to
        others from then on. A job whose whole limit is kept (it may not run twice, or its limit cannot be
        moved here) keeps it."""
        kept, limit = self.grant.get("reserve_gb"), self.asked["needs"]["gb"]
        if kept is None or kept >= limit:
            return limit
        after, times, more = SETTLED[bool(self.asked.get("background"))]
        if self.settled is None and self.state == "running":
            began, peak = (record.read(self.at / "began") or {}).get("at"), self.use.get("peak_gb")
            if began and peak is not None and time.time() - began > after:
                with self.settling:
                    if self.settled is None:
                        settled = math.ceil(min(kept, times * peak + more) * 100) / 100
                        wire.write_durably(self.at / "settled.json", {"kept_gb": settled})
                        self.settled = settled
        return kept if self.settled is None else min(kept, self.settled)

    @property
    def reserve_gpu_gb(self):
        """The part of a card's memory kept for it. It may take more while the card has it (squeeze_card)."""
        kept, most = self.grant.get("reserve_gpu_gb"), self.asked["needs"].get("gpu_gb") or 0
        return min(x for x in (kept, self.card_settled, most) if x is not None)

    def keep_card(self):
        """What is known of its use of the card, for its supervisor and for a runner after this one."""
        record.replace(self.at / "gpu.json", {"peak_gb": round(self.gpu_peak, 2), "used_s": round(self.gpu_s, 1), "off_s": round(self.gpu_off_s, 1),
                                              "short": self.gpu_short})

    def settle_card(self):
        """Once it has run for a while, no more than its peak until then suggests; settled once, since the rest is promised to others from
        then on. One whose whole claim is kept keeps it."""
        after, times, more = CARD_SETTLED
        if self.card_settled is None and self.reserve_gpu_gb < (self.asked["needs"].get("gpu_gb") or 0):
            began = (record.read(self.at / "began") or {}).get("at")
            if began and time.time() - began > after:
                settled = round(times * self.gpu_peak + more, 2)
                wire.write_durably(self.at / "settled-card.json", {"kept_gb": settled})
                self.card_settled = settled

    @property
    def coming(self):
        """GB of the disk that it will probably still take."""
        return max(0.0, self.disk["want"] - self.grown) if self.active and self.disk else 0.0

    @property
    def use(self):
        """As the supervisor last measured it."""
        return record.read(self.at / "use.json") or {"cores": 0.0, "gb": 0.0}

    def entry(self, full):
        said = {"job": self.job, "attempt": self.attempt, "state": self.state, "doing": self.doing, "began": None, "use": None,
                "why": self.why, "job_fault": self.job_fault, "end": self.end, "outputs": self.outputs, "not_kept": dict(self.not_kept),
                "outputs_gb": {p: gb for p, gb in list(self.outputs_gb.items()) if p in self.outputs},
                "log_bytes": 0, "workspace": self.origin}
        if self.line_s is not None:
            said["line_s"] = self.line_s
        if self.state in ("running", "ended"):
            said["began"] = (record.read(self.at / "began") or {}).get("at")
            try:
                said["log_bytes"] = self.end["log_bytes"] if self.end else (self.at / "log").stat().st_size
            except OSError:
                pass
        if self.state == "running":
            use = self.use
            said["use"] = {"kept_gb": self.reserve_gb, "kept_gpu_gb": round(self.reserve_gpu_gb, 2), "cores": use["cores"], "gb": use["gb"], "gpu": round(self.gpu_use, 2), "gpu_gb": round(self.gpu_gb, 2),
                           **({"short": use["short"]} if use.get("short") is not None else {})}
        if full:
            said["grant"] = self.grant
        return said


class Runner:
    def __init__(self, config_path):
        self.config = json.loads(pathlib.Path(config_path).read_bytes())
        self.base = pathlib.Path(config_path).resolve().parent
        self.store, self.attempts_at, self.retired_at = self.base / "store", self.base / "store/attempts", self.base / "store/retired"
        self.fetched_at = self.store / "fetched"        # outputs of other machines, for the next job that starts from them
        for at in (self.attempts_at, self.retired_at, self.fetched_at):
            at.mkdir(parents=True, exist_ok=True)
        self.alone = self.take_store()
        self.lock = threading.RLock()       # the attempts' states, the workspaces' holders, the generation
        self.news = threading.Event()       # something to report
        self.room_lock, self.awake_lock, self.memory_lock, self.awake_on = threading.Lock(), threading.Lock(), threading.Lock(), None
        self.replays, self.due = set(), queue.SimpleQueue()       # attempts whose logs wait to be sent again, or are being sent
        self.strangers, self.strangers_told = {}, True            # outputs asked for of attempts that are forgotten here
        self.server, self.holder, self.sleepy = None, None, ""
        self.id = self.once(self.store / "id", lambda: secrets.token_hex(8))
        self.incarnation = f"{machine.boot_id()}/{self.id}"
        self.generation = int(self.once(self.store / "generation", lambda: "0"))
        self.seq = self.seq_end = int(self.once(self.store / "seq", lambda: "0"))
        self.seen, self.full = -1, True
        self.systemd = self.config.get("systemd") is not False and launch.has_systemd()
        self.growth = growth.Growth(self.store / "growth.json")
        self.repos, self.spaces = Repos(self.base / "repos"), Workspaces(self.base / "ws")
        self.wanting(record.read(self.store / "wants.json") or {"reserved": [], "keep": []})     # as last heard
        self.wants_at = -math.inf
        self.facts = {**machine.facts(self.base, self.config.get("reserve_gb")), "serve": None, "leaves": True,
                      "reserves": self.systemd and launch.limits_memory(), "gpu_reserves": True, "gpu_room": wire.CARD_ROOM, "cloud": machine.cloud()}
        self.part = self.config.get("share") or {}        # of a machine that is somebody else's for the rest: {"cores", "gb", "gpu_gb", "jobs", "limit_s"}
        self.facts["cores"] = min(self.facts["cores"], self.part.get("cores", math.inf))
        self.facts["gb"] = min(self.facts["gb"], self.part.get("gb", math.inf) + self.facts["reserve_gb"])
        if self.config.get("line"):         # the machine's own line says when a job here begins (line.py): the pool sends all that may run here
            self.facts["line"] = True
        if self.part:
            self.facts["share"] = {"jobs": self.part.get("jobs"), "limit_s": self.part.get("limit_s")}
        if self.systemd and login.real(self.base):
            launch.hold_to(self.part.get("cores"))
        self.load, self.crowd = machine.Load(), machine.Crowd() if procs.LINUX else None
        self.login_ca, self.still = None, (self.store / "still").exists()
        if self.still and not self.config.get("rule"):
            self.stand_still(False)
        self.cards, self.cards_why, self.owners = [], "", {}
        self.now = {"open": True, "why": "", "busy_cores": 0.0, "people": 0}
        self.attempts, self.fetching = {}, {}
        self.leaving = Leaving(self)

    # --- the store ---------------------------------------------------------------

    def take_store(self):
        """The lock that makes this the only runner of its store."""
        f = open(self.store / "lock", "a+")
        for _ in range(600):
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                f.truncate(0)
                f.write(str(os.getpid()))
                f.flush()
                held_open[:] = [f.fileno()]
                return f
            except BlockingIOError:
                time.sleep(0.1)
        raise SystemExit(f"another runner works from {self.base}")

    @staticmethod
    def once(path, make):
        if not path.exists():
            wire.write_durably(path, make())
        return path.read_text()

    def next_seq(self):
        """Rising through restarts without a write per report: room is taken ahead, and a restart begins past it."""
        if self.seq >= self.seq_end:
            self.seq_end = self.seq + SEQ_ROOM
            wire.write_durably(self.store / "seq", str(self.seq_end))
        self.seq += 1
        return self.seq

    def load_attempts(self):
        for at in self.attempts_at.iterdir():
            if not (at / "grant.json").exists() and not (at / "refused.json").exists():
                shutil.rmtree(at, ignore_errors=True)       # died before the record: nothing was taken
                continue
            a = self.attempts[at.name] = Attempt(at)
            outputs.clear_scratch(at)
            acked = record.read(at / "acked")
            if isinstance(acked, dict) and acked["generation"] == self.generation:
                a.acked, a.acked_at = True, acked["at"]
            kept = record.read(at / "kept.json")
            plan = record.read(at / "launch.json") or {}
            a.origin, a.line_s = plan.get("origin"), plan.get("line_s")
            if kept:
                a.end, a.outputs, a.not_kept, a.state = record.read(at / "end.json"), kept["outputs"], kept["not_kept"], "ended"
                a.outputs_gb = kept.get("gb") or {}
                self.clear_runtime(a)
                self.ship(a)
            elif a.state == "refused":
                self.give_back(a)
                self.clear_runtime(a)
            else:
                w = self.spaces.all.get(plan.get("workspace"))
                if w:         # begun there, or about to be by a supervisor on its way
                    a.workspace, w.holder = w, a.key
                if a.begun:
                    a.state, a.placed = "running", True
        for a in list(self.attempts.values()):
            if a.active:
                self.thread(self.live, a)

    # --- grants --------------------------------------------------------------------

    def stale(self, grant, generation=None):
        if grant["incarnation"] != self.incarnation:
            return "the machine restarted before the command was started"
        if grant["generation"] < (generation or self.generation):
            return "granted by an earlier generation of the coordinator"
        return None

    def learn(self, generation):
        """Whether to listen to an answer of this generation."""
        with self.lock:
            if generation < self.generation:
                say(f"an answer of generation {generation} is ignored, {self.generation} is known")
                return False
            if generation > self.generation:
                wire.write_durably(self.store / "generation", str(generation))
                for a in self.attempts.values():
                    a.acked = False          # by the coordinator there is now
                    if a.state == "preparing" and self.stale(a.grant, generation):
                        self.refuse(a, self.stale(a.grant, generation))
                self.leaving.anew()
                self.generation, self.seen, self.full = generation, -1, True       # last: what failed above is done again
                self.news.set()
            return True

    def heard(self, answer):
        """What `wait` answered: the whole of what the coordinator wants of this machine."""
        if not self.learn(answer["generation"]):
            return
        with self.lock:       # first: a grant that may take any workspace is not to take one that is spoken for
            wants = {"reserved": sorted(answer.get("reserved", [])), "keep": answer.get("keep", [])}
            if wants != self.wants:
                record.replace(self.store / "wants.json", wants)
                self.wanting(wants)
            self.wants_at = time.monotonic()
        self.leaving.hear(answer.get("leave"))
        self.admit(answer.get("login_ca"))
        for grant in answer.get("grants", []):
            self.take(grant)
        for job, attempt in answer.get("stop", []):
            self.stop(job, attempt)
        with self.lock:
            late = [a for a in (self.attempts.get(key) for key in self.keeping)
                    if a and a.state == "ended" and self.wanted(a)]
            strangers = {key: sorted(paths) for key, paths in self.keeping.items() if key not in self.attempts}
            if strangers != self.strangers:
                self.strangers, self.strangers_told = strangers, not strangers
                self.news.set()
        for a in late:
            self.thread(self.keep_late, a)

    def admit(self, ca):
        if not ca or ca == self.login_ca:
            return
        self.login_ca = ca
        try:
            way = login.admit(ca, f"{self.config['name']}/{self.id}", self.base)
        except (OSError, ValueError, KeyError) as error:         # nothing that a job depends on
            way = None
            say(f"the hosts' logins are not let in: {error}")
        with self.lock:
            self.facts["login"] = way
        self.news.set()

    def wanting(self, wants):
        self.wants, self.spaces.reserved, self.keeping = wants, set(wants["reserved"]), {}
        for k in wants["keep"]:
            self.keeping.setdefault(f"{k['job']}-{k['attempt']}", set()).add(k["path"])

    def take(self, grant):
        key = f"{int(grant['job'])}-{int(grant['attempt'])}"
        with self.lock:
            if key in self.attempts:
                return
            at = self.attempts_at / key
            at.mkdir(exist_ok=True)
            wire.write_durably(at / "grant.json", grant)
            wire.sync_dir(self.attempts_at)
            a = self.attempts[key] = Attempt(at)
            self.changed(a)
        self.thread(self.live, a)

    def stop(self, job, attempt):
        key = f"{int(job)}-{int(attempt)}"
        with self.lock:
            a = self.attempts.get(key)
            if not a:
                at = self.attempts_at / key
                at.mkdir(exist_ok=True)
                record.refuse(at, "stopped before the machine had taken it", False, time.time())
                wire.sync_dir(self.attempts_at)
                a = self.attempts[key] = Attempt(at)
                self.changed(a)
            elif a.active and not self.refuse(a, "stopped before the command was started"):
                record.stop(a.at, "cancelled")

    def refuse(self, a, why, job_fault=False):
        """False when the command has been started, which is then taken up."""
        if not record.refuse(a.at, why, job_fault, time.time()):
            return False
        with self.lock:
            self.give_back(a)
            refused = record.read(a.at / "refused.json")
            a.state, a.doing, a.why, a.job_fault = "refused", "", refused["why"], refused["job_fault"]
            a.stopped.set()
            self.changed(a)
        return True

    def changed(self, a, doing=None):
        with self.lock:
            if doing is not None:
                a.doing = doing
            a.version += 1
            self.news.set()

    # --- the life of an attempt --------------------------------------------------------

    def live(self, a):
        try:
            if not a.begun:
                try:
                    self.prepare(a)
                    self.launch(a)
                except Stopped:
                    pass
                except Refused as error:
                    self.surely(self.refuse, a, error.why, error.job_fault)
                except Exception as error:      # a job that cannot be prepared must not stay without an answer
                    say(f"{a.key}: {traceback.format_exc()}")
                    text = outputs.why_failed(error) if isinstance(error, (OSError, subprocess.CalledProcessError)) else repr(error)
                    machines = (errno.ENOSPC, errno.EDQUOT, errno.EIO, errno.EMFILE, errno.ENOMEM, errno.EAGAIN)
                    self.surely(self.refuse, a, f"{a.doing or 'preparing'}: {text}", getattr(error, "errno", None) not in machines)
                if not a.begun:
                    self.clear_runtime(a)
                    return
            self.surely(self.watch, a)
        finally:
            if not line.Place(a.at).leave():
                say(f"{a.key}: its place in the machine's own line is still held")
            with self.lock:
                if a.workspace:
                    a.workspace.holder = None
                a.placed = False
                idle = not any(x.active for x in self.attempts.values())
            if idle:
                self.awake(False)
        if self.wanted(a):          # named while the last outputs were being kept
            self.keep_late(a)

    @staticmethod
    def surely(work, a, *given):
        """Does it, however long the disk is full: there is no going on without it."""
        while True:
            try:
                return work(a, *given)
            except OSError as error:
                say(f"{a.key}: {error}")
                time.sleep(2)

    def prepare(self, a):
        if self.stale(a.grant):
            raise Refused(self.stale(a.grant))
        if going := self.leaving.refusal():
            raise Refused(going)
        if not record.withdraw(a.at):       # a supervisor that a runner before this one had started was still on its way
            return
        with self.lock:
            if a.workspace:
                a.workspace.holder = a.workspace = None
        self.awake(True)
        grant, asked = a.grant, a.asked
        if asked.get("in") is not None and any(d.get("path") is not None for d in [*(grant.get("inputs") or []), *(asked.get("after") or [])]):
            raise Refused("it goes on in an earlier job's workspace, which stays as that job left it: no other job's output can be "
                          "copied there", job_fault=True)
        self.changed(a, "fetching the source")
        repo = None
        if asked.get("in") is None:
            repo = self.repos.ensure(asked["project"], asked["commit"], lambda have: self.source(a, have), a.stopped)
        self.stand_in_line(a)
        w = self.workspace(a)
        outputs.clear_scratch(w.at)
        if w.torn(machine.boot_id()):
            if not repo:
                raise Refused(f"the machine went down before the files of job {asked['in']} were on its disk", job_fault=True)
            w.empty()
            w.save(job=None, attempt=None)
        if (w.state["job"], w.state["attempt"]) == (a.job, a.attempt):
            a.origin = w.state["origin"]
        else:
            a.origin = {"id": w.id, "fresh": w.state["job"] is None, "from": w.state["job"]}
        mine = {"job": a.job, "attempt": a.attempt, "worktree": asked["worktree"], "used": time.time(), "origin": a.origin,
                "unsynced": machine.boot_id()}
        if repo:
            self.changed(a, "checking out the source")
            w.save(**mine, commit=None, left=None)
            state = repo, asked["commit"], asked.get("base") or asked["commit"], a.stopped
            try:
                bring(w, *state)
            except (OSError, subprocess.CalledProcessError) as error:
                say(f"{w.id} is made anew: {outputs.why_failed(error)}")
                a.origin = {**a.origin, "fresh": True, "from": None}
                w.empty()
                w.save(origin=a.origin)
                bring(w, *state)
            w.save(commit=asked["commit"])
        for given in grant.get("inputs") or []:
            if given.get("path") is not None:
                self.input(a, given)
        self.changed(a, "")
        plan = self.plan(a)
        plan["bound_gb"] = self.check(a)
        with self.lock:
            if a.stopped.is_set():
                raise Stopped()
            if not repo and w.state["job"] != a.job:          # only now: a refusal leaves it as its job left it, for the next try
                w.save(**mine, left={k: w.state.get(k) for k in ("job", "attempt", "worktree", "used", "origin")})
        wire.write_durably(a.at / "launch.json", plan)

    def give_back(self, a):
        """A continuation whose command never starts: the workspace is again what the job before left, for its next try."""
        for w in list(self.spaces.all.values()):
            if (w.state["job"], w.state["attempt"]) == (a.job, a.attempt) and w.state.get("left"):
                w.save(**w.state["left"], left=None)

    def runtime(self, a):
        """The attempt's own directory for sockets and temporary files, its path short enough for a socket's. A name in /tmp is
        anybody's, so it is known again by its inode; the name is written down before, so that none is left behind."""
        while not self.owned_runtime(a):
            path = f"/tmp/dcp-{a.key}"
            if os.path.lexists(path):       # another pool's, or put there
                path += f"-{secrets.token_hex(3)}"
            wire.write_durably(a.at / "runtime.json", {"path": path, "file": None})
            with contextlib.suppress(FileExistsError):
                os.mkdir(path, 0o700)
                there = os.lstat(path)
                wire.write_durably(a.at / "runtime.json", {"path": path, "file": [there.st_dev, there.st_ino]})
        return self.owned_runtime(a)

    @staticmethod
    def owned_runtime(a):
        said = record.read(a.at / "runtime.json")
        try:
            there = os.lstat(said["path"]) if said else None
            if there and stat.S_ISDIR(there.st_mode) and there.st_uid == os.getuid() and (
                    said["file"] == [there.st_dev, there.st_ino] or not said["file"] and not os.listdir(said["path"])):
                return said["path"]
        except FileNotFoundError:
            pass
        return None

    def clear_runtime(self, a):
        path = self.owned_runtime(a)
        if path:
            outputs.delete(pathlib.Path(path))
        (a.at / "runtime.json").unlink(missing_ok=True)

    def source(self, a, have):
        """A pack of what is missing. The coordinator may be away for as long as it likes."""
        pause = 0.5
        while not a.stopped.is_set():
            try:
                return wire.request(self.config["coordinator"], self.config["token"], "POST", "/v1/runner/source",
                                    {"project": a.asked["project"], "commit": a.asked["commit"], "have": have}, timeout=120)[2]
            except wire.Unreachable:
                pass
            except wire.WireError as error:
                if error.status < 500:
                    raise Refused(f"the coordinator has no source for it: {error}", job_fault=True) from None
            a.stopped.wait(pause)
            pause = min(5, pause * 2)
        raise Stopped()

    def workspace(self, a):
        for made_room in (False, True):
            with self.lock:
                if a.stopped.is_set():
                    raise Stopped()
                short = machine.disk_free(self.base) < self.disk_wanted()
                w = self.spaces.choose(a.grant, a.key, time.time(), short)
                if not w and (made_room or not short):
                    w = self.spaces.make(a.grant, a.key, time.time())
                a.workspace = w
            if w:
                self.disk_for(a, w)
                return w
            self.make_room()

    def disk_for(self, a, w):
        """Counts what the job will probably take of the disk, and refuses it where that isn't there: a disk that others fill up ends them all."""
        if (w.state["job"], w.state["attempt"]) != (a.job, a.attempt) or not a.disk:
            fresh = w.state["job"] is None
            start = 0.0 if fresh else growth.taken(w.at)
            # Nothing else starts beside a timed job, and what it takes is not looked at while it runs.
            unknown = start is None or a.asked["needs"].get("alone")
            disk = {"start": start, "fresh": fresh, "want": 0.0 if unknown else round(self.growth.expect(a.asked, fresh), 2)}
            wire.write_durably(a.at / "disk.json", disk)
            a.disk = disk
        if self.tight():
            self.make_room()
        if self.tight() and any(x.active and x is not a and x.disk for x in list(self.attempts.values())):
            raise Refused(f"the disk would run full: {machine.disk_free(self.base):.0f} GB are free, and the jobs here will probably take {self.coming():.0f} more")

    def input(self, a, given):
        path = below(given["path"])
        if path in (None, "."):
            raise Refused(f"the input {given['path']!r} is not a path below the checkout", job_fault=True)
        name, tree = f"{given['path']} of job {given['job']}", a.workspace.tree
        self.changed(a, f"copying {given['path']}")
        here = self.attempts.get(f"{given['job']}-{given['attempt']}")
        if here and (here.at / "out" / path).exists():
            outputs.copy(here.at / "out" / path, tree, path, a.stopped)
            return
        if machine.disk_free(self.base) < self.disk_wanted():       # no room for a second copy
            return self.fetch(a, given, name, tree, path)
        with self.from_elsewhere(a, f"{given['job']}-{given['attempt']}-{wire.digest(path)[:16]}") as kept:
            if not os.path.lexists(kept / path):
                self.fetch(a, given, name, kept, path)
            outputs.copy(kept / path, tree, path, a.stopped)

    @contextlib.contextmanager
    def from_elsewhere(self, a, key):
        """Where an output of another machine is kept here, `key` naming it, for one job at a time: whoever else wants the same
        waits and then has it. A directory below the key's, so that what is still on its way (`outputs.scratch`) is below it too,
        where `drop_fetched` leaves it alone."""
        with self.lock:
            turn = self.fetching.setdefault(key, [threading.Lock(), 0])
            turn[1] += 1
        try:
            while not turn[0].acquire(timeout=1):
                if a.stopped.is_set():
                    raise Stopped()
            try:
                kept = self.fetched_at / key / "out"
                kept.mkdir(parents=True, exist_ok=True)
                os.utime(kept.parent)
                yield kept
            finally:
                turn[0].release()
        finally:
            with self.lock:
                turn[1] -= 1
                if not turn[1]:
                    del self.fetching[key]

    def drop_fetched(self, unused_s, short=False):
        """What nobody asked for in that time goes, `short`: until there is room. It is still where it came from."""
        for at in sorted(self.fetched_at.iterdir(), key=lambda at: at.lstat().st_mtime):
            if short and self.roomy():
                return
            with self.lock:
                if at.name in self.fetching or time.time() - at.lstat().st_mtime < unused_s:
                    continue
                gone = self.retired_at / f"fetched-{secrets.token_hex(4)}"
                os.rename(at, gone)
            outputs.delete(gone)

    def fetch(self, a, given, name, root, path):
        begun = time.monotonic()
        while True:
            try:
                came = outputs.fetch(given["url"], given["ticket"], root, path, a.stopped)
                each, there = a.origin.get("copied_from") or {}, given.get("machine") or ""        # none: the coordinator
                a.origin = {**a.origin, "copied_gb": round(a.origin.get("copied_gb", 0) + came / 1e9, 3),
                            "copied_from": {**each, there: round(each.get(there, 0) + came / 1e9, 3)}}
                return
            except Refused as error:
                raise Refused(f"the input {name} cannot be had: {error.why}", error.job_fault) from None
            except (OSError, http.client.HTTPException) as error:
                full = getattr(error, "errno", None) == errno.ENOSPC
                if full or time.monotonic() - begun > INPUT_S:
                    raise Refused(f"the input {name} cannot be had: {error}", job_fault=not full) from None
                if a.stopped.wait(2):
                    raise Stopped() from None

    def stand_in_line(self, a):
        """Until the machine's own line lets the job begin. The checkout comes after it, so what waits takes no disk."""
        if not self.config.get("line"):
            return
        if long := wire.too_long(self.part, a.asked) or not a.asked.get("limit_s") and "its line goes by the time each job may take: give it a --limit":
            raise Refused(long, job_fault=True)
        place = line.Place(a.at)
        if not place.kept:
            place.take(self.config["line"], a.asked)
        while not place.called or not place.kept:
            if a.stopped.is_set():
                raise Stopped()
            if not place.kept:
                raise Refused(f"the machine's own line did not take it: {place.said()}")
            said = f"waits in the line of {self.config.get('name')}: {place.said() or 'it has just come'}"
            if said != a.doing:
                self.changed(a, said)
            a.stopped.wait(.5)
        a.line_s = place.stood
        self.changed(a, "")

    def plan(self, a):
        """What the supervisor is to do, all of it: it asks nobody."""
        asked, tree = a.asked, a.workspace.tree
        said = pool_toml(tree, a.grant.get("pool_toml"))
        cwd = below(asked.get("cwd"))
        if cwd is None:
            raise Refused(f"the directory {asked['cwd']!r} is not below the checkout", job_fault=True)
        mark = f"DEVCLOUD_ATTEMPT={self.id}/{a.key}/"
        prepare, prepared = None, a.workspace.at / ".prepared"
        if said["prepare"]:
            digest = preparation(tree, said["prepare"], said["prepare_on"])
            if not prepared.exists() or prepared.read_text() != digest:
                prepare = {"command": said["prepare"], "argv": [*said["wrap"], "bash", "-c", said["prepare"]], "mark": str(prepared),
                           "digest": digest}
        needs = asked["needs"]
        return {"argv": [*said["wrap"], "bash", "-c", asked["command"]], "prepare": prepare, "cwd": str(tree / cwd), "root": str(tree),
                "env": job_environment(a.grant, mark, self.runtime(a), said["env"]), "mark": mark, "cores": needs["cores"], "gb": needs["gb"],
                "limit_s": asked.get("limit_s"), "nice": 19 if asked.get("background") else 0, "gpu": a.grant.get("gpu") is not None, "again": bool(a.grant.get("again")),
                "unit": self.systemd, "boot": machine.boot_id(), "awake": self.awake_path(),
                "workspace": a.workspace.id, "origin": a.origin, "outputs": said["outputs"], **({} if a.line_s is None else {"line_s": a.line_s})}

    def check(self, a):
        """The last word on whether it starts here now. Answers with the memory it may have at first, where that is less than its limit."""
        until = time.monotonic() + CARD_FREE_S
        while True:
            closed = self.closed()
            if closed:
                raise Refused(closed)
            if a.grant.get("gpu") is not None:
                self.look_at_cards()
            with self.lock:
                if a.stopped.is_set():
                    raise Stopped()
                refusal = self.no_room(a)
                if not refusal:
                    a.placed = True
                    return self.share_memory(a)
            if refusal.why.startswith(NO_CARD_ROOM) and time.monotonic() < until:       # its files are here by now, and a program's peak is short
                if not a.doing:
                    self.changed(a, "waiting for graphics memory")
                a.stopped.wait(3)
            else:
                raise refusal

    def no_room(self, a):
        needs, card = a.asked["needs"], a.grant.get("gpu")
        if self.awake_path() and not self.awake_on:
            return Refused(f"the machine cannot be kept on ({self.sleepy or 'nothing holds its file'}): it may be switching itself off")
        others = [x for x in self.attempts.values() if x.placed and x is not a]
        if others and (needs.get("alone") or any(x.asked["needs"].get("alone") for x in others)):
            return Refused(f"job {others[0].job} runs here, and one of the two wants the machine alone")
        if self.config.get("line"):         # it has weighed what runs beside it, with others' jobs too
            return Refused("the disk is full") if machine.disk_free(self.base) < LEAST_DISK_GB else None
        if self.part and (needs.get("alone") or needs.get("risky")):
            return Refused("the pool has only a part of this machine, where nothing runs --alone or --risky")
        if long := wire.too_long(self.part, a.asked):
            return Refused(long)
        if len(others) >= (self.part.get("jobs") or math.inf):
            return Refused(f"the pool has only a part of this machine, for {self.part['jobs']} jobs at a time")
        most = self.facts["gb"] - self.facts["reserve_gb"]
        if needs["gb"] > most:
            return Refused(f"it wants {needs['gb']:g} GB and this machine gives jobs {most:.0f}", job_fault=True)
        if a.reserve_gb < needs["gb"] and not self.facts["reserves"]:
            return Refused("it is to have less memory than it may use, and this machine can't hold it to that")
        mine, promised = a.reserve_gb, sum(x.reserve_gb for x in others)
        if promised + mine > most:
            return Refused(f"no memory: {promised:g} of the {most:.0f} GB for jobs are promised")
        left = machine.free_gb() - sum(max(0.0, x.reserve_gb - x.use["gb"]) for x in others)
        if left < mine:
            return Refused(f"no memory: what runs beside the pool's jobs leaves {max(left, 0):.1f} GB")
        if machine.disk_free(self.base) < LEAST_DISK_GB:
            return Refused("the disk is full")
        if card is not None:
            there = next((c for c in self.cards if c["index"] == card), None)
            if not there:
                return Refused(f"the graphics card {card} does not answer{': ' + self.cards_why if self.cards_why else ''}")
            same = [x for x in others if x.grant.get("gpu") == card]
            left = min(there["gb"] - there["used_gb"] - sum(max(0.0, x.reserve_gpu_gb - x.gpu_gb) for x in same),
                       self.card_gb(there) - sum(max(x.reserve_gpu_gb, x.gpu_gb) for x in same))
            # Beside what is kept for each, there stays a part of the room that any one of them needs to reach its claim, and all of it
            # where one of them would not be run again.
            left -= (wire.CARD_ROOM if all(x.grant.get("again") for x in (*same, a)) else 1) * max((x.asked["needs"].get("gpu_gb") or 0) - max(x.reserve_gpu_gb, x.gpu_gb) for x in (*same, a))
            if (needs.get("gpu_gb") or 0) > self.card_gb(there) + .1:
                return Refused(f"it wants {needs['gpu_gb']:g} GB of graphics memory and card {card} has {self.card_gb(there):g}")
            if left < a.reserve_gpu_gb - .1:        # the planner knows it rounded
                return Refused(f"{NO_CARD_ROOM}: {max(left, 0):.1f} GB are left on card {card}")
            if self.short_of_card(a, there):        # it may want its memory before the next look
                a.keep_card()
        return None

    def launch(self, a):
        if a.begun:
            return
        plan = record.read(a.at / "launch.json")
        unit = launch.unit(self.id, a.key) if plan["unit"] else None
        error = "it did not come up"
        for _ in range(3):
            failed = launch.start(a.at, unit, plan, bool(a.asked.get("background")))
            error = failed or error
            until = time.monotonic() + (1 if failed else COME_UP_S)
            while time.monotonic() < until:
                if a.begun:
                    return
                if a.stopped.is_set():
                    raise Stopped()
                time.sleep(0.005)
        raise Refused(f"its supervisor could not be started: {error}")

    def watch(self, a):
        with self.lock:
            a.state, a.placed = "running", True
            self.changed(a, "")
        self.ship(a)
        plan = record.read(a.at / "launch.json")
        with record.when_over(a.at):
            while not launch.leave_nothing(a.at, plan):       # it may still write: nobody gets its workspace, and it is not over
                if not a.doing:
                    say(f"{a.key}: something of it runs on and cannot be ended")
                    self.changed(a, "waiting for processes of it that cannot be ended")
                time.sleep(2)
            if not (a.at / "end.json").exists():
                supervise.interrupted(a.at, time.time())
        a.end = record.read(a.at / "end.json")
        with self.lock:
            wanted = list(dict.fromkeys([*(a.asked.get("out") or []), *self.keeping.get(a.key, ())]))
        if a.workspace:
            self.keep(a, wanted, [p for p in plan["outputs"] if p not in wanted])
            a.workspace.save(used=time.time())
            if self.measure(a):
                try:
                    self.growth.learn(a.asked, a.disk["fresh"], max(0.0, a.grown))
                except OSError as error:        # no reason not to be over
                    say(f"{a.key}: {error}")
        else:
            wire.write_durably(a.at / "kept.json", {"outputs": [], "not_kept": dict.fromkeys(wanted, "its workspace is gone")})
        self.clear_runtime(a)           # after the outputs: one can be a link to there
        with self.lock:
            a.state = "ended"
            self.changed(a, "")
        if a.workspace:
            self.thread(a.workspace.settle, a.job, a.attempt)

    # --- outputs --------------------------------------------------------------------------

    def keep(self, a, wanted, usual=()):
        """Copies outputs out of the attempt's workspace, which this caller holds, and commits which there are."""
        for path in [*wanted, *usual]:
            clean = below(path)
            source = a.workspace.tree / (clean or ".")
            if clean in (None, "."):
                a.not_kept[path] = "not a path below the checkout"
            elif not source.exists():
                if path not in usual:
                    a.not_kept[path] = "there was no such path when the job ended"
            else:
                self.changed(a, f"keeping {path}")
                try:
                    outputs.copy(source, a.at / "out", clean, threading.Event(), durably=True)
                    a.not_kept.pop(path, None)
                    a.outputs_gb[path] = round(outputs.size(a.at / "out" / clean) / 1e9, 3)
                    a.outputs = sorted({*a.outputs, path})
                except (OSError, subprocess.CalledProcessError, Refused) as error:
                    a.not_kept[path] = f"it could not be copied: {outputs.why_failed(error)}"
        wire.write_durably(a.at / "kept.json", {"outputs": a.outputs, "not_kept": a.not_kept, "gb": a.outputs_gb})

    def wanted(self, a):
        return [p for p in self.keeping.get(a.key, ()) if p not in a.outputs and p not in a.not_kept]

    def keep_late(self, a):
        """A consumer names an output after the job ended."""
        with a.kept_at:
            with self.lock:
                paths = self.wanted(a)
                w = next((w for w in self.spaces.all.values() if (w.state["job"], w.state["attempt"]) == (a.job, a.attempt)
                          and w.holder is None), None)
                if w and paths:
                    w.holder, a.workspace = a.key, w
            if not paths or self.attempts.get(a.key) is not a:
                return
            if w:
                try:
                    self.keep(a, paths)
                finally:
                    with self.lock:
                        w.holder = None
            else:
                a.not_kept.update(dict.fromkeys(paths, "it was not named before the job ended, and its workspace has been used since"))
                wire.write_durably(a.at / "kept.json", {"outputs": a.outputs, "not_kept": a.not_kept, "gb": a.outputs_gb})
            self.changed(a, "")

    # --- logs --------------------------------------------------------------------------------

    def ship(self, a, at=0):
        with self.lock:
            if a.acked or a.state not in ("running", "ended") or a.key in self.replays or a.shipper and a.shipper.is_alive():
                return
            if a.end:         # there may be thousands: a coordinator that restored a copy of its record has no log
                self.replays.add(a.key)
                self.due.put((a, at))
            else:
                a.shipper = self.thread(self.shipping, a, at)

    def piece(self, a, at):
        """Sends a piece of the log, from `at` on: where the next begins, or None when there is no more now. What the
        coordinator has already it says itself."""
        end = a.end          # looked at before the file: once the job has ended the whole log is there
        size = min(1 << 20, end["log_bytes"] - at) if end else 1 << 20
        data = b""
        if size > 0:
            try:
                with open(a.at / "log", "rb") as f:
                    f.seek(at)
                    data = f.read(size)
            except FileNotFoundError:
                pass
        if not data:
            return None
        try:
            return self.call(f"/v1/runner/log?job={a.job}&attempt={a.attempt}&at={at}", data, timeout=60)["at"]
        except wire.WireError as error:
            if error.code == "gap" and error.body.get("at", at) != at:
                return error.body["at"]
            raise

    def shipping(self, a, at):
        """Sends the log of a job that runs as it grows, to its end."""
        pause = 0.1
        while True:
            end = a.end
            try:
                further = self.piece(a, at)
                pause = 0.1
            except (wire.WireError, wire.Unreachable):        # away, or it does not know the attempt until a full report told it
                if a.acked:
                    return
                if end:
                    with self.lock:
                        a.shipper = None
                        self.ship(a, at)
                    return
                time.sleep(pause)
                pause = min(5, pause * 2)
                continue
            if further is not None:
                at = further
            elif end:
                self.news.set()       # the coordinator lets go of the attempt when it is told next
                return
            else:
                time.sleep(0.05)

    def replaying(self):
        """Sends the log of an ended job, one after the other."""
        a, at = self.due.get()
        try:
            while not a.acked and (further := self.piece(a, at)) is not None:
                at = further
        except (wire.WireError, wire.Unreachable):
            self.due.put((a, at))         # behind the others: it may be this one that is not taken
            time.sleep(1)
            return
        except BaseException:
            self.replays.discard(a.key)       # the next report brings it again
            raise
        self.replays.discard(a.key)
        if self.due.empty():
            self.news.set()

    def call(self, path, body, timeout):
        """Asks the coordinator. Whatever it answers, there is one."""
        try:
            answer = wire.call(self.config["coordinator"], self.config["token"], "POST", path, body, timeout=timeout)
        except wire.WireError:
            self.leaving.heard_at = time.monotonic()
            raise
        self.leaving.heard_at = time.monotonic()
        return answer

    # --- reporting ------------------------------------------------------------------------------

    def report(self, full):
        with self.lock:
            told = [(a, a.version) for a in sorted(self.attempts.values(), key=lambda a: (a.job, a.attempt))
                    if full or not a.acked or a.told != a.version]
            entries = [a.entry(full) for a, _ in told]
            if full or not self.strangers_told:
                for key, paths in self.strangers.items():
                    job, attempt = map(int, key.split("-"))
                    entries.append({"job": job, "attempt": attempt, "not_kept": dict.fromkeys(paths, FORGOTTEN)})
            pool_cores = sum(a.use["cores"] for a in self.attempts.values()
                             if a.state == "running" and not a.asked.get("background"))
            aside_cores = sum(a.use["cores"] for a in self.attempts.values() if a.state == "running" and a.asked.get("background"))
            free_gb = machine.free_gb()
            if self.part:
                free_gb = max(0, min(free_gb, self.facts["gb"] - sum(a.use["gb"] for a in self.attempts.values() if a.state == "running")))
            cards = [self.card(c) for c in self.cards]
            facts = {**self.facts, "gpus": [{"index": c["index"], "name": c["name"], "gb": self.card_gb(c)} for c in self.cards]}
            return {"incarnation": self.incarnation, "seq": self.next_seq(), "full": full, "generation": self.generation, "facts": facts,
                    "now": {**self.now, "pool_cores": round(pool_cores, 2), "aside_cores": round(aside_cores, 2), "free_gb": round(free_gb, 1),
                            "disk_free_gb": round(machine.disk_free(self.base), 1),
                            "disk_wanted_gb": round(self.disk_wanted(), 1), "disk_coming_gb": round(self.coming(), 1), "gpus": cards,
                            **({"sent_gb": sent} if self.facts.get("cloud") and (sent := machine.sent_gb()) is not None else {})},
                    "workspaces": self.spaces.listing(), "attempts": entries, "leaving": self.leaving.answer}, told

    def card_gb(self, c):
        return min(c["gb"], self.part.get("gpu_gb", math.inf))

    def card(self, c):
        """A card as the coordinator is to see it. The card's own figure is a mean of some time ago, in which a job that has ended
        since would pass for somebody else's load: where only jobs of the pool are on it, theirs is all there is."""
        on = [a for a in self.attempts.values() if a.active and a.grant.get("gpu") == c["index"]]
        pool_gb = sum(a.gpu_gb for a in on)
        use, used_gb = c["use"], c["used_gb"]
        if not c.get("others", True):
            use, used_gb = min(use, sum(a.gpu_use for a in on)), used_gb if on else 0.0
        elif "gpu_gb" in self.part:         # a part of the card, whatever the others do beside it
            use, used_gb = min(use, sum(a.gpu_use for a in on)), max(pool_gb, used_gb - (c["gb"] - self.card_gb(c)))
        return {"index": c["index"], "use": round(use, 2), "used_gb": used_gb, "pool_gb": round(pool_gb, 2)}

    def reporting(self):
        pause, down = 0.2, False
        while True:
            self.news.wait(wire.REPORT_S)
            self.news.clear()
            with self.lock:
                full, generation, strangers = self.full, self.generation, self.strangers
                body, told = self.report(full)
            try:
                answer = self.call("/v1/runner/report", body, timeout=20)
            except (wire.Unreachable, wire.WireError) as error:
                if not down:
                    say(f"reporting: {error}")
                down = True
                time.sleep(pause)
                pause = min(5, pause * 2)
                self.news.set()
                continue
            if down or not self.server:       # there is a way to the coordinator now, and it may be another than before
                self.serve()
            pause, down = 0.2, False
            with self.lock:
                if self.learn(answer["generation"]):
                    self.strangers_told = self.strangers_told or strangers is self.strangers
                    if full and self.generation == generation:
                        self.full = False
                    for a, version in told:
                        a.told = version
                    self.settle(answer)

    def settle(self, answer):
        for job, attempt in answer.get("acked", []):
            a = self.attempts.get(f"{job}-{attempt}")
            if a and not a.active and not a.acked:
                now = time.time()
                wire.write_durably(a.at / "acked", {"generation": self.generation, "at": now})
                a.acked, a.acked_at = True, now
        for gap in answer.get("gaps", []):
            a = self.attempts.get(f"{gap['job']}-{gap['attempt']}")
            if a:
                if a.acked:
                    (a.at / "acked").unlink(missing_ok=True)
                    wire.sync_dir(a.at)
                a.acked = False
                self.ship(a, gap["at"])

    def waiting(self):
        pause = 0.2
        while True:
            try:
                answer = self.call("/v1/runner/wait", {"incarnation": self.incarnation, "seen": self.seen, "wait": wire.WAIT_S},
                                   timeout=wire.WAIT_S + 15)
                self.heard(answer)
                if answer["generation"] == self.generation:
                    self.seen = answer["n"]
                pause = 0.2
            except (wire.Unreachable, wire.WireError, OSError) as error:
                if 1 < pause < 2:        # once, not at every coordinator's restart
                    say(f"waiting: {error}")
                time.sleep(pause)
                pause = min(5, pause * 2)

    # --- the machine ------------------------------------------------------------------------------

    def closed(self):
        """Why nothing starts here now, by the machine's own word, or None."""
        lock = self.queue_lock()
        if not lock and record.locked(self.base / "holding"):
            return "the lock of the queue this machine had before the pool is given back when nothing runs here"
        if lock and hold.held(self.base) != lock:
            if record.locked(self.base / "holding"):
                return "the lock of the queue this machine had before the pool is another one now, which is taken when nothing runs here"
            return "the lock of the queue this machine had before the pool is not held yet"
        if self.config.get("rule"):
            try:
                ran = subprocess.run(["bash", "-c", self.config["rule"]], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True, timeout=20)
                self.stand_still(ran.returncode == STILL)
                if ran.returncode:
                    return (ran.stdout + ran.stderr).strip()[:300] or "the machine's own rule says no"
            except (OSError, subprocess.TimeoutExpired) as error:
                return f"the machine's own rule gave no answer: {error}"
        return None

    def out_of_line(self):
        """A job whose place is over, by its limit or because somebody took it, ends: another may begin there now."""
        if self.config.get("line"):
            for a in list(self.attempts.values()):
                if a.state == "running" and not line.Place(a.at).kept and a.begun and not a.end and not (a.at / "end.json").exists():
                    record.stop(a.at, "limit")

    def standing(self):
        """Tells of each job that stands still since when and for what. One that had hardly begun gives up its place: it is over sooner elsewhere."""
        try:
            since = (self.store / "still").stat().st_mtime if self.still else None
        except FileNotFoundError:
            since = None
        for a in [a for a in list(self.attempts.values()) if a.state == "running" and not a.end]:
            said = f"{STANDS} since {time.strftime('%H:%M', time.gmtime(since))} UTC: {self.now['why']}" if since else ""
            if a.doing != said and (said or a.doing.startswith(STANDS)):
                self.changed(a, said)
            began = (record.read(a.at / "began") or {}).get("at")
            if a.stands and not since:
                a.stood += time.time() - a.stands
            a.stands = since
            if since and began and time.time() - since > STOOD_S and since - began - a.stood < HARDLY_S and a.grant.get("elsewhere"):
                record.stop(a.at, "still")

    def stand_still(self, still):
        """The jobs' supervisors have them stop where they are, or go on (supervise.py), by a file that also outlives this runner: what
        the rule said last holds until it says something else."""
        if still != self.still:
            (self.store / "still").touch() if still else (self.store / "still").unlink(missing_ok=True)
            self.still = still

    def queue_lock(self):
        """The path of the lock that is to be held here, "" for none."""
        lock = self.config.get("lock")
        return os.path.abspath(os.path.expanduser(lock)) if lock else ""

    def hand_over(self):
        """Tells the holder which lock to hold. Another one than before only while nothing runs here or is granted: until
        then each side's queue would start work beside the other's."""
        lock = self.queue_lock()
        if (hold.wanted(self.base) or "") != lock:
            with self.lock:
                if any(a.active for a in self.attempts.values()):
                    return
                wire.write_durably(self.base / "hold", lock)
        if not lock or self.holder and self.holder.poll() is None or record.locked(self.base / "holder"):
            return
        if self.systemd:          # it ended when there was nothing to hold
            subprocess.run(["systemctl", "--user", "start", hold.UNIT], env=launch.user_bus(), capture_output=True)
        else:
            nothing = subprocess.DEVNULL
            self.holder = subprocess.Popen([sys.executable, "-m", "pool.runner.hold", str(self.base)], cwd=launch.APP, stdin=nothing,
                                           stdout=nothing, stderr=nothing, start_new_session=True)

    def awake_path(self):
        path = self.config.get("awake")
        return os.path.abspath(os.path.expanduser(path)) if path and isinstance(path, str) else None

    def stay_awake(self):
        """Where the machine stays on while somebody holds a file: held from the first grant to the last end."""
        path = self.awake_path()
        with self.awake_lock:
            with self.lock:
                busy = any(a.active for a in self.attempts.values())
            if busy and not (self.awake_on and record.same(self.awake_on, path)):
                try:
                    held, self.awake_on = self.awake_on, record.shared(path)
                    self.sleepy = ""
                    if held:
                        held.close()
                except OSError as error:
                    if self.sleepy != str(error):
                        say(f"awake: {path}: {error}")
                    self.sleepy = str(error)
            elif not busy and self.awake_on:
                self.awake_on.close()
                self.awake_on = None

    def awake(self, on):
        """Runs what keeps the machine from switching itself off while jobs run here."""
        if self.awake_path():
            return self.stay_awake()
        lines = self.config.get("awake")
        with self.awake_lock:
            if not lines or on == self.awake_on:
                return
            with self.lock:
                if not on and any(a.active for a in self.attempts.values()):
                    return
            line = lines[0 if on else 1]
            try:
                ran = subprocess.run(["bash", "-c", line], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                     timeout=60)
                self.awake_on = on
                if ran.returncode:
                    say(f"awake: {line!r} ended with {ran.returncode}: {(ran.stdout + ran.stderr).strip()[:300]}")
            except (OSError, subprocess.TimeoutExpired) as error:
                say(f"awake: {line!r}: {error}")

    def claim(self):
        """Says on the machine, in the way of whoever works there by hand, that the pool has it: `claim` in the config is
        {"take": <command>, "every_s": <seconds>, "release": <command, run by uninstall>}."""
        asked = self.config.get("claim")
        while asked:
            try:
                ran = subprocess.run(["bash", "-c", asked["take"]], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True, timeout=60)
                if ran.returncode:
                    say(f"claim: ended with {ran.returncode}: {(ran.stdout + ran.stderr).strip()[:300]}")
            except (OSError, subprocess.TimeoutExpired) as error:
                say(f"claim: {error}")
            time.sleep(max(10, float(asked.get("every_s", 3600))))

    def measuring(self):
        looks = 0
        while True:
            if self.crowd:
                self.count_crowd()
            self.hand_over()
            self.share_memory()
            if self.awake_path():
                self.stay_awake()
            if looks % 3 == 0:
                ruled = self.closed()
                why = ruled or ("the disk is full" if machine.disk_free(self.base) < LEAST_DISK_GB else None)
                now = {"open": why is None, "why": why or "", "busy_cores": round(self.load.busy(), 1), "people": machine.people(), "ruled": bool(ruled)}
                if self.crowd:
                    now["load_cores"] = round(self.crowd.value, 1)
                if (now["open"], now["why"]) != (self.now["open"], self.now["why"]):
                    self.news.set()
                self.now = now
                self.standing()
                self.out_of_line()
            self.ballast()
            looks += 1
            time.sleep(wire.REPORT_S / 3)

    def share_memory(self, new=None):
        """The jobs' limits may add up to more than there is: what is kept for each is what jobs like it used. One may grow beyond that by
        its part of what is free now, also where that is kept for another of this sort who doesn't use it yet: most never do. What
        a job has not used yet that keeps its whole limit is not lent. What is then left lets a job go beyond its own claim. When the
        machine gets short of memory, one of them ends (`squeeze`). Answers with the bound `new` starts under."""
        with self.memory_lock:
            jobs = [a for a in list(self.attempts.values()) if a.placed and a is not new and not a.end] + ([new] if new else [])
            groups = {a: (record.read(a.at / "box.json") or {}).get("group") for a in jobs}         # without one its bound can't be moved
            uses, claims = {a: a.use["gb"] for a in jobs}, {a: a.asked["needs"]["gb"] for a in jobs}
            beyond = [a for a in jobs if a.state in ("preparing", "running") and a.reserve_gb < claims[a]]
            free, left = machine.free_gb(), self.part_left(uses)
            if not new and (free < self.facts["reserve_gb"] or left < 0) and self.squeeze([a for a in jobs if groups[a]], beyond):
                return None         # its memory comes back in a moment; until then the others keep their bounds, which one of them may be close to
            spare = min(free - self.facts["reserve_gb"] / 2, left)
            lent = spare - sum(max(0.0, a.reserve_gb - uses[a]) for a in jobs if a is new or a not in beyond)
            more = max(0.0, lent) / max(1, len(beyond))
            caps = {**claims, **{a: min(claims[a], max(a.reserve_gb, (a.reserve_gb if a is new else uses[a] * 1.05) + more)) for a in beyond}}
            # What is left when all of these are reached is for those that are at their claim, or soon.
            lent = max(0.0, spare - sum(max(0.0, caps[a] - uses[a]) for a in jobs))
            near = [a for a in jobs if a.state == "running" and groups[a] and caps[a] == claims[a] and uses[a] > claims[a] / 2]
            for a in near:
                caps[a] = max(claims[a], min(launch.OVER * claims[a], uses[a] + lent / len(near)))
            moves = []
            for a in jobs:
                if a is new or not groups[a]:
                    continue
                cap = int(caps[a] * procs.GB)
                try:
                    at = pathlib.Path(groups[a]) / "memory.max"
                    old = int(at.read_text())
                    killed = re.search(r"^oom_kill [1-9]", at.with_name("memory.events").read_text(), re.M)     # its end says under which bound
                    if not killed and (abs(cap - old) > .01 * old or cap == int(claims[a] * procs.GB) != old):
                        moves.append((cap - old, at, cap))
                except (OSError, ValueError):
                    pass            # it has just ended, or not begun
            for _, at, cap in sorted(moves, key=lambda move: move[0]):
                try:
                    at.write_text(str(cap))
                except OSError:
                    pass
            return caps[new] if new in beyond else None

    def part_left(self, uses):
        """What the jobs may still take where the pool has only a part of the machine."""
        return self.facts["gb"] - self.facts["reserve_gb"] - sum(uses.values()) if self.part else math.inf

    def squeeze(self, jobs, beyond):
        """One job ends: one that has gone beyond its claim, for good. Else one of `beyond`, for which less than its claim is kept, to run again
        with all of it, as `room`: a background job, else one that is beyond what was kept for it. Of several the latest to begin,
        which loses least. One at a time. Whether one is ending."""
        jobs, beyond = ([a for a in some if a.state == "running"] for some in (jobs, beyond))
        if any((a.at / "stop").exists() for a in jobs):
            return True
        uses = {a: a.use["gb"] for a in jobs}
        over = [a for a in jobs if uses[a] > a.asked["needs"]["gb"]]
        able = over or [a for a in beyond if a.asked.get("background")] or [a for a in beyond if uses[a] > a.reserve_gb]
        if not able:
            return False
        last = max(able, key=lambda a: (record.read(a.at / "began") or {}).get("at") or 0)
        say(f"{last.key} makes room: the machine is short of memory")
        record.stop(last.at, "memory" if over else "room")
        return True

    def ballast(self):
        path, free = self.store / "ballast", machine.disk_free(self.base)
        if free * 1e9 < BALLAST / 2 and path.exists():
            path.unlink()
            say("the disk is full; the runner's own reserve is let go")
        elif free > LEAST_DISK_GB and not path.exists():
            path.write_bytes(bytes(BALLAST))

    def count_crowd(self):
        own = self.systemd and machine.own_group()
        groups, unseen = [own] if own else [], 0.0
        for a in list(self.attempts.values()):
            if a.state == "running":
                group = (record.read(a.at / "box.json") or {}).get("group")
                if group:
                    groups.append(pathlib.Path(group))
                else:
                    unseen += a.use["cores"]
        self.crowd.look(groups, unseen)

    def watching_cards(self):
        while True:
            self.look_at_cards()
            time.sleep(2 if any(a.placed and a.grant.get("gpu") is not None for a in list(self.attempts.values())) else 10)

    def look_at_cards(self):
        try:
            cards, self.cards_why = gpu.cards(), ""
        except (OSError, ValueError, SyntaxError) as error:
            cards, self.cards_why = [], str(error)
        shares = gpu.shares() if any(c["programs"] for c in cards) else {}
        with self.lock:
            self.owners = {pid: o for pid, o in self.owners.items() if o[2] > time.time() - procs.RECENT_S}
            on = [a for a in self.attempts.values() if a.placed and a.grant.get("gpu") is not None]
            for a in on:
                card = next((c for c in cards if c["index"] == a.grant["gpu"]), None)
                mine = {pid: gb for pid, gb in card["programs"].items() if self.owner(pid) == a.key} if card else {}
                same = [x for x in on if x is not a and x.grant["gpu"] == a.grant["gpu"]]
                a.gpu_gb = sum(mine.values())
                a.gpu_use = min(1.0, sum(shares.get(pid, 0.0) for pid in mine)) if shares or same or not card else card["use"]
                a.gpu_peak = max(a.gpu_peak, a.gpu_gb)
                if card and a.state == "running":
                    a.settle_card()
                    now = time.monotonic()
                    past, a.gpu_seen = min(now - a.gpu_seen, 30) if a.gpu_seen else 0, now
                    a.gpu_s += past * a.gpu_use * bool(mine)
                    a.gpu_off_s += past * (not mine)
                    self.short_of_card(a, card)
                    a.keep_card()
            for card in cards:
                self.squeeze_card(card, [a for a in on if a.grant["gpu"] == card["index"]])
                card["others"] = any(self.owner(pid) is None for pid in card["programs"])
            self.cards = cards

    def short_of_card(self, a, card):
        """Whether the card has less free than the job could still take of its claim. A program that asks for memory then may get none."""
        a.gpu_short = a.gpu_short or card["gb"] - card["used_gb"] < (a.asked["needs"].get("gpu_gb") or 0) - a.gpu_gb
        return a.gpu_short

    def squeeze_card(self, card, jobs):
        """A card that is all but full while several jobs are on it: one of them ends, before a program that asks for memory gets none. It is
        one beyond its claim, for good; else, where more than one is beyond what was kept for it, one of these, to run again with all of
        its claim, as `room`. A single one goes on: it may need no more. Of several the latest to begin."""
        if len(jobs) < 2 or min(card["gb"] - card["used_gb"], self.card_gb(card) - sum(a.gpu_gb for a in jobs)) >= CARD_SPARE_GB or \
                any((a.at / "stop").exists() for a in jobs):
            return
        claims = {a: a.asked["needs"].get("gpu_gb") or 0 for a in jobs if a.state == "running"}
        over = [a for a, claim in claims.items() if a.gpu_gb > claim * 1.05 + .1]
        beyond = [a for a, claim in claims.items() if a.reserve_gpu_gb < min(a.gpu_gb, claim)]
        if over or len(beyond) > 1:
            last = max(over or beyond, key=lambda a: (record.read(a.at / "began") or {}).get("at") or 0)
            say(f"{last.key} makes room with its {last.gpu_gb:.1f} GB: card {card['index']} is short of memory")
            record.stop(last.at, "memory" if over else "room")

    def owner(self, pid):
        """The attempt a process belongs to: by the job's mark in its environment, or since the job's supervisor saw this very
        process in it. Of one that is gone only its number is left, which others get later: the last that had it counts,
        for a moment."""
        mark, now = f"DEVCLOUD_ATTEMPT={self.id}/".encode(), time.time()
        try:
            birth = procs.look(pid).birth
        except (OSError, IndexError):
            birth = None
        if birth is not None:
            try:
                said = procs.environ(pid)
                if mark in said:
                    key = said.partition(mark)[2].partition(b"/")[0].decode()
                    self.owners[pid] = key, birth, now
                    return key
            except (OSError, IndexError, ValueError):
                pass
        seen = [self.owners[pid]] if pid in self.owners else []
        for a in list(self.attempts.values()):
            if a.active and (there := (record.read(a.at / "programs.json") or {}).get(str(pid))):
                seen.append((a.key, *there))
        if birth is not None:
            return next((key for key, born, _ in seen if born == birth), None)
        key, _, last = max(seen, key=lambda s: s[2], default=(None, None, 0))
        return key if last > now - procs.RECENT_S else None

    def fault(self, number, pid, text):
        """The card's driver names the process whose work failed."""
        key = self.owner(pid) if pid else None
        if pid and not key:
            time.sleep(1.5)       # the supervisor writes down its processes once a second
            key = self.owner(pid)
        a = self.attempts.get(key)
        say(f"a fault of the card, {f'job {a.job}' if a else 'no job of the pool'}: {text}")
        if a and number not in NOT_THE_PROGRAMS and a.begun:
            record.stop(a.at, "gpu-fault")

    # --- keeping house -------------------------------------------------------------------------------

    @contextlib.contextmanager
    def sources_in_use(self):
        """The commits that attempts here and workspaces need; no attempt is taken meanwhile."""
        with self.lock:
            yield {a.asked["commit"] for a in self.attempts.values() if a.active} | {
                w.state["commit"] for w in self.spaces.all.values() if w.state["commit"]}

    def make_room(self):
        with self.room_lock:
            if not self.roomy():        # what was still to come a while ago may be there by now
                self.look_at_disk()
            self.drop_fetched(REFETCHED_S, short=True)
            for a in sorted(list(self.attempts.values()), key=lambda a: (a.job, a.attempt)):
                if self.roomy() and self.takes_jobs():
                    return
                if a.state == "ended" and time.time() - (a.end["ended"] or 0) > wire.KEEP_OUTPUT_S:
                    self.expire(a)
            for spaces_too in (True, False):
                if self.roomy() and self.takes_jobs():
                    return
                self.repos.tidy(threading.Event(), self.sources_in_use, short=True)
                while spaces_too and not (self.roomy() and self.takes_jobs()):
                    with self.lock:
                        idle = self.spaces.idle()
                        if not idle:
                            break
                        gone = self.spaces.drop(idle[0])
                    say(f"{gone.name[6:]} is deleted to make room")
                    outputs.delete(gone)
            self.drop_fetched(0, short=True)

    def disk_wanted(self):
        """What is to stay free, in GB: `disk_wanted_gb` of its config where others need the room."""
        return float(self.config.get("disk_wanted_gb") or machine.disk_wanted(self.base))

    def coming(self):
        """GB that the jobs here will probably still take."""
        return sum(a.coming for a in list(self.attempts.values()))

    def measure(self, a):
        """Looks how many GB more of the attempt there are than when it came, and answers whether that worked."""
        there = growth.taken(a.workspace.at, a.at / "out") if a.workspace and a.disk and a.disk["start"] is not None else None
        if there is not None:
            a.grown = there - a.disk["start"]
        return there is not None

    def look_at_disk(self):
        """What the jobs took so far. Answers with those that run."""
        running = [a for a in list(self.attempts.values()) if a.active and a.disk and a.workspace]
        for a in running:
            self.measure(a)
        return [a for a in running if a.state == "running"]

    def disk_full(self):
        """Whether the disk is so full that all who write to it will soon fail."""
        return machine.disk_free(self.base) < max(5, self.disk_wanted() / 6)

    def watching_disk(self):
        """Ends one job before the disk is full for all, and for whoever else works there: the one that took the most."""
        time.sleep(5)
        if not self.disk_full():
            return
        self.make_room()
        if not self.disk_full():
            return
        running = self.look_at_disk()
        if not running or any((a.at / "stop").exists() for a in running):
            return
        last = max(running, key=lambda a: a.grown)
        if last.grown > (wire.DISK_GB if len(running) == 1 else 1):
            say(f"{last.key} ends with its {last.grown:.1f} GB: the disk is all but full")
            wire.write_durably(last.at / "disk.json", {**last.disk, "took": round(last.grown, 1)})
            record.stop(last.at, "disk" if last.grown > wire.DISK_GB else "disk-room")

    def roomy(self, times=1.0):
        """Whether enough is free, with what goes in a few minutes (`clear_moved`), and also for what the jobs here will still take."""
        free = machine.disk_free(self.base) + sum(a.to_go for a in list(self.attempts.values())) / 1e9
        return free >= max(times * self.disk_wanted(), self.coming() + self.disk_wanted() / 4)

    def tight(self):
        """Whether what the jobs here will still take leaves next to nothing (`plan.py` sends none then: a quarter of what is wanted)."""
        return machine.disk_free(self.base) - self.coming() < self.disk_wanted() / 4

    def takes_jobs(self):
        """Whether so much is free by now that jobs are sent here (`plan.py`: half of what is wanted)."""
        return machine.disk_free(self.base) >= self.disk_wanted() / 2 and not self.tight()

    def send_off(self):
        """Outputs that are seldom asked for any more go to the coordinator's disk, from where whoever wants one gets it: the old
        ones before it comes to build trees, younger ones when those were not enough. Large ones that a cloud would bill for go for good."""
        for old, times, large in (OLD_OUTPUT_S, 1.5, LONG_OUTPUT_S), (OLD_OUTPUT_S / 6, 1.0, LEAST_OUTPUT_S):
            for a in sorted((a for a in list(self.attempts.values()) if a.state == "ended" and a.outputs), key=lambda a: a.end["ended"] or 0):
                if not self.roomy():
                    self.make_room()        # sending takes long, and a tree may have become free
                if self.roomy(times):
                    return
                ended = a.end["ended"] or 0
                if not old < time.time() - ended < wire.KEEP_OUTPUT_S or a.key in self.keeping:
                    continue
                if self.facts.get("cloud") and outputs.bytes_in(a.at / "out") > SMALL:
                    # Only while it is known what is wanted. The coordinator is told first, and who was sent here before still gets it.
                    if time.time() - ended > large and time.monotonic() - self.wants_at < WANTS_S:
                        say(f"{a.key}: its outputs go to make room")
                        self.expire(a, why=f"a large one, kept for {(time.time() - ended) / 3600:.0f} hours, until its machine needed the room; make it again")
                    continue
                if why := self.leaving.send_off(a):
                    say(f"{a.key}: its outputs stay here: {why}")
                    return
                self.expire(a, ended + wire.KEEP_OUTPUT_S)

    def expire(self, a, there_until=None, why=None):
        """The attempt's outputs go, and whoever asks for one is told so (or `why`), or has it from the coordinator until then: if that has
        all of them, which may have changed since they were sent."""
        with a.kept_at:
            size = outputs.bytes_in(a.at / "out") if there_until or why else 0
            with self.lock:
                if not a.outputs or a.key in self.keeping or there_until and not {*map(below, a.outputs)} <= {*self.leaving.sent(a)}:
                    return
                until = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(there_until))
                a.not_kept = {**a.not_kept, **dict.fromkeys(a.outputs, why or f"kept until {until}")}
                a.outputs, a.moved, a.to_go = [], None, size
                wire.write_durably(a.at / "kept.json", {"outputs": [], "not_kept": a.not_kept})
                self.changed(a)
            if not there_until and not why:
                self.take_away(a)

    def take_away(self, a):
        """The attempt's outputs, all at once: who is reading them then fails, and doesn't take what is left for all there was."""
        gone = self.retired_at / f"{a.key}-out-{secrets.token_hex(4)}"
        with contextlib.suppress(FileNotFoundError):
            os.rename(a.at / "out", gone)
            outputs.delete(gone)

    def clear_moved(self):
        """What the coordinator has now, or need not have, goes from here once nobody can still hold a ticket for it."""
        for a in list(self.attempts.values()):
            if a.state != "ended" or a.outputs or not a.acked or a.told != a.version or not (a.at / "out").exists():
                continue
            a.moved = a.moved or time.monotonic()
            if time.monotonic() - a.moved > wire.TICKET_S + 60 and not outputs.READERS[a.key]:
                with a.kept_at:
                    if not a.outputs:
                        self.take_away(a)
                        a.to_go = 0

    def housekeeping(self):
        self.drop_fetched(0)        # what a runner that was killed left here may be half of it
        for gone in [*self.retired_at.iterdir(), *(self.base / "ws").glob(".gone-*"), *(self.base / "repos").glob("*/.gone-*")]:
            outputs.delete(gone)
        while True:
            for work in (login_environment, self.forget, lambda: self.drop_fetched(FETCHED_S), self.make_room, self.send_off,
                         lambda: self.repos.tidy(threading.Event(), self.sources_in_use)):
                try:
                    work()
                except Exception:
                    say(traceback.format_exc())
            for _ in range(12):
                time.sleep(5)
                if not self.roomy():
                    break

    def clearing(self):
        """Beside the housekeeping, which may send outputs away for hours: what was sent goes meanwhile, and trees where that takes too long."""
        while True:
            for work in self.clear_moved, self.make_room:
                try:
                    work()
                except Exception:
                    say(traceback.format_exc())
            time.sleep(20)

    def past(self, a):
        return a.acked and not a.active and a.key not in self.keeping and time.time() - a.acked_at > wire.KEEP_ENDED_S

    def forget(self):
        """An attempt that the coordinator has had for long goes: first its outputs, and when that was told all of it at once,
        out of the attempts' directory. Deleted there piece by piece it would for a moment look like one still to be started."""
        for a in list(self.attempts.values()):
            if self.past(a) and a.outputs:
                self.expire(a)
            elif self.past(a) and a.told == a.version and a.kept_at.acquire(blocking=False):
                gone = self.retired_at / f"{a.key}-{secrets.token_hex(4)}"
                try:
                    with self.lock:
                        if not self.past(a) or a.told != a.version:
                            continue
                        os.rename(a.at, gone)
                        del self.attempts[a.key]
                        wire.sync_dir(self.attempts_at)
                finally:
                    a.kept_at.release()
                outputs.delete(gone)

    def always(self, work):
        """A thread that does `work` again and again: what fails once is said, and no thread is lost for it."""
        def on():
            while True:
                try:
                    work()
                except Exception:
                    say(traceback.format_exc())
                    time.sleep(1)
        threading.Thread(target=on, name=work.__name__, daemon=True).start()

    def thread(self, work, *given):
        t = threading.Thread(target=work, args=given, name=work.__name__, daemon=True)
        t.start()
        return t

    def serve(self):
        """Serves outputs on this machine's address towards the coordinator, as soon as there is one and where it is now."""
        host = outputs.where(self.config)
        if not host or self.server and self.server.host == host:
            return
        server = outputs.serve(host, self.config, self.attempts_at)
        if server:
            before, self.server = self.server, server
            with self.lock:
                self.facts["serve"] = server.url
                self.news.set()
            if before:
                before.shutdown()
                before.server_close()

    def run(self):
        self.look_at_cards()
        self.serve()
        self.load_attempts()
        self.hand_over()
        self.now["why"] = self.closed() or ""
        self.now["open"] = not self.now["why"]
        if self.awake_path() or not any(a.active for a in self.attempts.values()):
            self.awake(False)
        say(f"runner {self.config.get('name')} {self.incarnation}, generation {self.generation}, "
            f"{'systemd' if self.systemd else 'plain'} supervisors, outputs at {self.facts.get('serve')}")
        if self.cards or self.cards_why:
            self.always(self.watching_cards)
            if not gpu.metal() and not gpu.follow_faults(self.fault):
                say(gpu.BLIND)
        for work in (self.measuring, self.watching_disk, self.reporting, self.housekeeping, self.clearing, *[self.replaying] * REPLAYS, self.leaving.attend):
            self.always(work)
        if self.config.get("self_stop"):
            self.always(self.leaving.alone)
        if self.config.get("claim"):
            self.always(self.claim)
        self.news.set()
        self.waiting()
