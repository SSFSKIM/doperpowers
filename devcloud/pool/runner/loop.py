"""The runner's loop. Threads: one holds `wait` open, one reports, one measures, one keeps house, and two per attempt (its life,
its log). Whatever it holds in memory it can read again from the store, so it may be killed at any moment and ends itself by exiting."""

import errno
import fcntl
import http.client
import json
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback

from .. import wire
from . import gpu, launch, machine, outputs, procs, record, supervise
from .workspace import (Refused, Repos, Stopped, Workspaces, below, bring, held_open, job_environment, login_environment,
                        pool_toml, preparation)

COME_UP_S = 10         # how long a supervisor may take to begin before another is started
INPUT_S = 120          # how long another worker may be out of reach before an input counts as not to be had
SEQ_ROOM = 1 << 20
LEAST_DISK_GB = 2.0    # with less than this nothing is started
BALLAST = 64 << 20     # let go when the disk is full, so that ends can be written and the room be made that a job took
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
        self.gpu_use, self.gpu_gb, self.gpu_peak = 0.0, 0.0, 0.0
        self.acked = (at / "acked").exists()
        self.version, self.told = 1, 0
        self.shipper = None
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
    def use(self):
        """As the supervisor last measured it."""
        return record.read(self.at / "use.json") or {"cores": 0.0, "gb": 0.0}

    def entry(self, full):
        said = {"job": self.job, "attempt": self.attempt, "state": self.state, "doing": self.doing, "began": None, "use": None,
                "why": self.why, "job_fault": self.job_fault, "end": self.end, "outputs": self.outputs, "not_kept": self.not_kept,
                "log_bytes": 0, "workspace": self.origin}
        if self.state in ("running", "ended"):
            said["began"] = (record.read(self.at / "began") or {}).get("at")
            try:
                said["log_bytes"] = self.end["log_bytes"] if self.end else (self.at / "log").stat().st_size
            except OSError:
                pass
        if self.state == "running":
            use = self.use
            said["use"] = {"cores": use["cores"], "gb": use["gb"], "gpu": round(self.gpu_use, 2), "gpu_gb": round(self.gpu_gb, 2)}
        if full:
            said["grant"] = self.grant
        return said


class Runner:
    def __init__(self, config_path):
        self.config = json.loads(pathlib.Path(config_path).read_bytes())
        self.base = pathlib.Path(config_path).resolve().parent
        self.store, self.attempts_at = self.base / "store", self.base / "store/attempts"
        self.attempts_at.mkdir(parents=True, exist_ok=True)
        self.alone = self.take_store()
        self.lock = threading.RLock()       # the attempts' states, the workspaces' holders, the generation
        self.news = threading.Event()       # something to report
        self.room_lock, self.awake_lock, self.awake_on = threading.Lock(), threading.Lock(), None
        self.id = self.once(self.store / "id", lambda: secrets.token_hex(8))
        self.incarnation = f"{machine.boot_id()}/{self.id}"
        self.generation = int(self.once(self.store / "generation", lambda: "0"))
        self.seq = self.seq_end = int(self.once(self.store / "seq", lambda: "0"))
        self.seen, self.full = -1, True
        self.systemd = self.config.get("systemd") is not False and launch.has_systemd()
        self.repos, self.spaces = Repos(self.base / "repos"), Workspaces(self.base / "ws")
        self.wanting(record.read(self.store / "wants.json") or {"reserved": [], "keep": []})     # as last heard
        self.facts = machine.facts(self.base, self.config.get("reserve_gb"))
        self.load, self.crowd = machine.Load(), machine.Crowd() if procs.LINUX else None
        self.cards, self.cards_why, self.owners = [], "", {}
        self.now = {"open": True, "why": "", "busy_cores": 0.0, "people": 0}
        self.attempts = {}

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
            kept = record.read(at / "kept.json")
            plan = record.read(at / "launch.json") or {}
            a.origin = plan.get("origin")
            if kept:
                a.end, a.outputs, a.not_kept, a.state = record.read(at / "end.json"), kept["outputs"], kept["not_kept"], "ended"
                self.ship(a)
            elif a.state != "refused":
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
        for grant in answer.get("grants", []):
            self.take(grant)
        for job, attempt in answer.get("stop", []):
            self.stop(job, attempt)
        with self.lock:
            late = [a for a in (self.attempts.get(key) for key in self.keeping)
                    if a and a.state == "ended" and self.wanted(a)]
        for a in late:
            self.thread(self.keep_late, a)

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
                    return
            self.surely(self.watch, a)
        finally:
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
        if not record.withdraw(a.at):       # a supervisor that a runner before this one had started was still on its way
            return
        with self.lock:
            if a.workspace:
                a.workspace.holder = a.workspace = None
        self.awake(True)
        grant, asked = a.grant, a.asked
        self.changed(a, "fetching the source")
        repo = None
        if asked.get("in") is None:
            repo = self.repos.ensure(asked["project"], asked["commit"], lambda have: self.source(a, have), a.stopped)
        w = self.workspace(a)
        if (w.state["job"], w.state["attempt"]) == (a.job, a.attempt):
            a.origin = w.state["origin"]
        else:
            a.origin = {"id": w.id, "fresh": w.state["job"] is None, "from": w.state["job"]}
        mine = {"job": a.job, "attempt": a.attempt, "worktree": asked["worktree"], "used": time.time(), "origin": a.origin}
        if repo:
            self.changed(a, "checking out the source")
            w.save(**mine, commit=None)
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
        self.check(a)
        if not repo:
            w.save(**mine)          # only now: a refusal leaves it as its job left it, for the next try
        wire.write_durably(a.at / "launch.json", plan)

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
                short = machine.disk_free(self.base) < machine.disk_wanted(self.base)
                w = self.spaces.choose(a.grant, a.key, time.time(), short)
                if not w and (made_room or not short):
                    w = self.spaces.make(a.grant, a.key, time.time())
                a.workspace = w
            if w:
                return w
            self.make_room()

    def input(self, a, given):
        path = below(given["path"])
        if path in (None, "."):
            raise Refused(f"the input {given['path']!r} is not a path below the checkout", job_fault=True)
        name, to = f"{given['path']} of job {given['job']}", a.workspace.tree / path
        self.changed(a, f"copying {given['path']}")
        here = self.attempts.get(f"{given['job']}-{given['attempt']}")
        if here and (here.at / "out" / path).exists():
            outputs.copy(here.at / "out" / path, to, a.stopped)
            return
        begun = time.monotonic()
        while True:
            try:
                outputs.fetch(given["url"], given["ticket"], to, a.stopped)
                return
            except Refused as error:
                raise Refused(f"the input {name} cannot be had: {error.why}", error.job_fault) from None
            except (OSError, http.client.HTTPException) as error:
                full = getattr(error, "errno", None) == errno.ENOSPC
                if full or time.monotonic() - begun > INPUT_S:
                    raise Refused(f"the input {name} cannot be had: {error}", job_fault=not full) from None
                if a.stopped.wait(2):
                    raise Stopped() from None

    def plan(self, a):
        """What the supervisor is to do, all of it: it asks nobody."""
        asked, tree = a.asked, a.workspace.tree
        said = pool_toml(tree)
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
                "env": job_environment(a.grant, mark), "mark": mark, "cores": needs["cores"], "gb": needs["gb"],
                "limit_s": asked.get("limit_s"), "nice": 19 if asked.get("background") else 0, "gpu": a.grant.get("gpu") is not None,
                "unit": self.systemd, "workspace": a.workspace.id, "origin": a.origin, "outputs": said["outputs"]}

    def check(self, a):
        """The last word on whether it starts here now."""
        closed = self.closed()
        if closed:
            raise Refused(closed)
        if a.grant.get("gpu") is not None:
            self.look_at_cards()
        with self.lock:
            if a.stopped.is_set():
                raise Stopped()
            refusal = self.no_room(a)
            if refusal:
                raise refusal
            a.placed = True

    def no_room(self, a):
        needs, card = a.asked["needs"], a.grant.get("gpu")
        others = [x for x in self.attempts.values() if x.placed and x is not a]
        if others and (needs.get("alone") or any(x.asked["needs"].get("alone") for x in others)):
            return Refused(f"job {others[0].job} runs here, and one of the two wants the machine alone")
        most = self.facts["gb"] - self.facts["reserve_gb"]
        if needs["gb"] > most:
            return Refused(f"it wants {needs['gb']:g} GB and this machine gives jobs {most:.0f}", job_fault=True)
        promised = sum(x.asked["needs"]["gb"] for x in others)
        if promised + needs["gb"] > most:
            return Refused(f"no memory: {promised:g} of the {most:.0f} GB for jobs are promised")
        left = machine.free_gb() - sum(max(0.0, x.asked["needs"]["gb"] - x.use["gb"]) for x in others)
        if left < needs["gb"]:
            return Refused(f"no memory: what runs beside the pool's jobs leaves {max(left, 0):.1f} GB")
        if machine.disk_free(self.base) < LEAST_DISK_GB:
            return Refused("the disk is full")
        if card is not None:
            there = next((c for c in self.cards if c["index"] == card), None)
            if not there:
                return Refused(f"the graphics card {card} does not answer{': ' + self.cards_why if self.cards_why else ''}")
            same = [x for x in others if x.grant.get("gpu") == card]
            if same and (needs.get("risky") or any(x.asked["needs"].get("risky") for x in same)):
                return Refused(f"job {same[0].job} is on the card, and one of the two is not to share it")
            left = there["gb"] - there["used_gb"] - sum(max(0.0, (x.asked["needs"].get("gpu_gb") or 0) - x.gpu_gb) for x in same)
            if left < (needs.get("gpu_gb") or 0):
                return Refused(f"no graphics memory: {max(left, 0):.1f} GB are left on card {card}")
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
            if not launch.leave_nothing(a.at, plan):
                say(f"{a.key}: something of it runs on and cannot be ended")
            if not (a.at / "end.json").exists():
                supervise.interrupted(a.at, time.time())
        a.end = record.read(a.at / "end.json")
        with self.lock:
            wanted = list(dict.fromkeys([*(a.asked.get("out") or []), *self.keeping.get(a.key, ())]))
        if a.workspace:
            self.keep(a, wanted, [p for p in plan["outputs"] if p not in wanted])
            a.workspace.save(used=time.time())
        else:
            wire.write_durably(a.at / "kept.json", {"outputs": [], "not_kept": dict.fromkeys(wanted, "its workspace is gone")})
        with self.lock:
            a.state = "ended"
            self.changed(a, "")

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
                    outputs.copy(source, a.at / "out" / clean, threading.Event(), durably=True)
                    a.not_kept.pop(path, None)
                    a.outputs = sorted({*a.outputs, path})
                except (OSError, subprocess.CalledProcessError) as error:
                    a.not_kept[path] = f"it could not be copied: {outputs.why_failed(error)}"
        wire.write_durably(a.at / "kept.json", {"outputs": a.outputs, "not_kept": a.not_kept})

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
            if not paths:
                return
            if w:
                try:
                    self.keep(a, paths)
                finally:
                    with self.lock:
                        w.holder = None
            else:
                a.not_kept.update(dict.fromkeys(paths, "it was not named before the job ended, and its workspace has been used since"))
                wire.write_durably(a.at / "kept.json", {"outputs": a.outputs, "not_kept": a.not_kept})
            self.changed(a, "")

    # --- logs --------------------------------------------------------------------------------

    def ship(self, a, at=0):
        with self.lock:
            if not a.acked and a.state in ("running", "ended") and not (a.shipper and a.shipper.is_alive()):
                a.shipper = self.thread(self.shipping, a, at)

    def shipping(self, a, at):
        """Sends the log from `at` on as it grows. What the coordinator has already it says itself."""
        pause = 0.1
        while True:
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
                if end:
                    self.news.set()       # the coordinator lets go of the attempt when it is told next
                    return
                time.sleep(0.05)
                continue
            try:
                at = wire.call(self.config["coordinator"], self.config["token"], "POST",
                               f"/v1/runner/log?job={a.job}&attempt={a.attempt}&at={at}", data, timeout=60)["at"]
                pause = 0.1
                continue
            except wire.WireError as error:
                if error.code == "gap" and error.body.get("at", at) != at:
                    at = error.body["at"]
                    continue
            except wire.Unreachable:
                pass
            if a.acked:
                return
            time.sleep(pause)       # away, or it does not know the attempt until a full report has told it
            pause = min(5, pause * 2)

    # --- reporting ------------------------------------------------------------------------------

    def report(self, full):
        with self.lock:
            told = [(a, a.version) for a in sorted(self.attempts.values(), key=lambda a: (a.job, a.attempt))
                    if full or not a.acked or a.told != a.version]
            entries = [a.entry(full) for a, _ in told]
            pool_cores = sum(a.use["cores"] for a in self.attempts.values()
                             if a.state == "running" and not a.asked.get("background"))
            cards = [{"index": c["index"], "use": round(c["use"], 2), "used_gb": c["used_gb"],
                      "pool_gb": round(sum(a.gpu_gb for a in self.attempts.values() if a.active and a.grant.get("gpu") == c["index"]), 2)}
                     for c in self.cards]
            facts = {**self.facts, "gpus": [{k: c[k] for k in ("index", "name", "gb")} for c in self.cards]}
            return {"incarnation": self.incarnation, "seq": self.next_seq(), "full": full, "generation": self.generation, "facts": facts,
                    "now": {**self.now, "pool_cores": round(pool_cores, 2), "free_gb": round(machine.free_gb(), 1),
                            "disk_free_gb": round(machine.disk_free(self.base)), "gpus": cards},
                    "workspaces": self.spaces.listing(), "attempts": entries}, told

    def reporting(self):
        pause, down = 0.2, False
        while True:
            self.news.wait(wire.REPORT_S)
            self.news.clear()
            with self.lock:
                full, generation = self.full, self.generation
                body, told = self.report(full)
            try:
                answer = wire.call(self.config["coordinator"], self.config["token"], "POST", "/v1/runner/report", body, timeout=20)
            except (wire.Unreachable, wire.WireError) as error:
                if not down:
                    say(f"reporting: {error}")
                down = True
                time.sleep(pause)
                pause = min(5, pause * 2)
                self.news.set()
                continue
            pause, down = 0.2, False
            with self.lock:
                if self.learn(answer["generation"]):
                    if full and self.generation == generation:
                        self.full = False
                    for a, version in told:
                        a.told = version
                    self.settle(answer)

    def settle(self, answer):
        for job, attempt in answer.get("acked", []):
            a = self.attempts.get(f"{job}-{attempt}")
            if a and not a.active and not a.acked:
                a.acked = True
                if not (a.at / "acked").exists():
                    wire.write_durably(a.at / "acked", str(time.time()))
        for gap in answer.get("gaps", []):
            a = self.attempts.get(f"{gap['job']}-{gap['attempt']}")
            if a:
                a.acked = False
                self.ship(a, gap["at"])

    def waiting(self):
        pause = 0.2
        while True:
            try:
                answer = wire.call(self.config["coordinator"], self.config["token"], "POST", "/v1/runner/wait",
                                   {"incarnation": self.incarnation, "seen": self.seen, "wait": wire.WAIT_S}, timeout=wire.WAIT_S + 15)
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
        if self.config.get("lock") and not record.locked(self.base / "holding"):
            return "the lock of the queue this machine had before the pool is not held yet"
        if self.config.get("rule"):
            try:
                ran = subprocess.run(["bash", "-c", self.config["rule"]], cwd=self.base, stdin=subprocess.DEVNULL, capture_output=True,
                                     text=True, timeout=20)
                if ran.returncode:
                    return (ran.stdout + ran.stderr).strip()[:300] or "the machine's own rule says no"
            except (OSError, subprocess.TimeoutExpired) as error:
                return f"the machine's own rule gave no answer: {error}"
        return None

    def awake(self, on):
        """Runs what keeps the machine from switching itself off while jobs run here."""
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

    def measuring(self):
        looks = 0
        while True:
            if self.crowd:
                self.count_crowd()
            if looks % 3 == 0:
                why = self.closed() or ("the disk is full" if machine.disk_free(self.base) < LEAST_DISK_GB else None)
                now = {"open": why is None, "why": why or "", "busy_cores": round(self.load.busy(), 1), "people": machine.people()}
                if self.crowd:
                    now["load_cores"] = round(self.crowd.value, 1)
                if (now["open"], now["why"]) != (self.now["open"], self.now["why"]):
                    self.news.set()
                self.now = now
            self.ballast()
            looks += 1
            time.sleep(wire.REPORT_S / 3)

    def ballast(self):
        path, free = self.store / "ballast", machine.disk_free(self.base)
        if free * 1e9 < BALLAST / 2 and path.exists():
            path.unlink()
            say("the disk is full; the runner's own reserve is let go")
        elif free > LEAST_DISK_GB and not path.exists():
            path.write_bytes(bytes(BALLAST))

    def count_crowd(self):
        groups, unseen = [], 0.0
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
            on = [a for a in self.attempts.values() if a.placed and a.grant.get("gpu") is not None]
            for a in on:
                card = next((c for c in cards if c["index"] == a.grant["gpu"]), None)
                mine = {pid: gb for pid, gb in card["programs"].items() if self.owner(pid) == a.key} if card else {}
                same = [x for x in on if x is not a and x.grant["gpu"] == a.grant["gpu"]]
                a.gpu_gb = sum(mine.values())
                a.gpu_use = min(1.0, sum(shares.get(pid, 0.0) for pid in mine)) if shares or same or not card else card["use"]
                if a.gpu_gb > a.gpu_peak:
                    a.gpu_peak = a.gpu_gb
                    record.replace(a.at / "gpu.json", {"peak_gb": round(a.gpu_peak, 2)})
                figure = a.asked["needs"].get("gpu_gb")
                if figure and same and a.gpu_gb > figure * 1.05 + 0.1:       # alone on the card it takes nothing from anybody
                    say(f"{a.key}: {a.gpu_gb:.1f} GB on the card, its figure is {figure}")
                    record.stop(a.at, "memory")
            self.cards = cards

    def owner(self, pid):
        """The attempt a process belongs to, the last known one when the process is gone."""
        mark = f"DEVCLOUD_ATTEMPT={self.id}/".encode()
        try:
            said = procs.environ(pid)
            if mark in said:
                self.owners[pid] = said.partition(mark)[2].partition(b"/")[0].decode()
                return self.owners[pid]
            self.owners.pop(pid, None)
        except (OSError, IndexError):
            pass
        for a in list(self.attempts.values()):       # it is gone, or shows no environment: the supervisor may have seen it
            if a.active and (a.at / "pids").exists() and str(pid) in (a.at / "pids").read_text().split():
                self.owners[pid] = a.key
        return self.owners.get(pid)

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

    def make_room(self):
        with self.room_lock:
            for a in sorted(list(self.attempts.values()), key=lambda a: (a.job, a.attempt)):
                if machine.disk_free(self.base) >= machine.disk_wanted(self.base):
                    return
                if a.state == "ended" and a.outputs and time.time() - (a.end["ended"] or 0) > wire.KEEP_OUTPUT_S and a.key not in self.keeping:
                    with a.kept_at:
                        a.not_kept.update(dict.fromkeys(a.outputs, "past its retention, and the disk was needed"))
                        a.outputs = []
                        wire.write_durably(a.at / "kept.json", {"outputs": [], "not_kept": a.not_kept})
                        outputs.delete(a.at / "out")
                    self.changed(a)
            while machine.disk_free(self.base) < machine.disk_wanted(self.base):
                with self.lock:
                    idle = self.spaces.idle()
                    if not idle:
                        return
                    gone = self.spaces.drop(idle[0])
                say(f"{gone.name[6:]} is deleted to make room")
                outputs.delete(gone)

    def housekeeping(self):
        for gone in (self.base / "ws").glob(".gone-*"):
            outputs.delete(gone)
        while True:
            try:
                login_environment()
                self.forget()
                self.make_room()
                self.repos.tidy(threading.Event())
            except Exception:
                say(traceback.format_exc())
            for _ in range(12):
                time.sleep(5)
                if machine.disk_free(self.base) < machine.disk_wanted(self.base):
                    break

    def forget(self):
        for a in list(self.attempts.values()):
            at = a.at / "acked"
            if a.acked and a.key not in self.keeping and at.exists() and time.time() - float(at.read_text()) > wire.KEEP_ENDED_S:
                with self.lock:
                    del self.attempts[a.key]
                outputs.delete(a.at)

    def hold(self):
        """Where no unit holds the older queue's lock, a process of its own does."""
        if self.config.get("lock") and not self.systemd and not record.locked(self.base / "holder"):
            subprocess.Popen([sys.executable, "-m", "pool.runner.hold", self.config["lock"], str(self.base)], cwd=launch.APP,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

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

    def run(self):
        self.hold()
        self.look_at_cards()
        self.facts["serve"] = outputs.serve(self.config, self.attempts_at)
        self.now["why"] = self.closed() or ""
        self.now["open"] = not self.now["why"]
        self.load_attempts()
        if not any(a.active for a in self.attempts.values()):
            self.awake(False)
        say(f"runner {self.config.get('name')} {self.incarnation}, generation {self.generation}, "
            f"{'systemd' if self.systemd else 'plain'} supervisors, outputs at {self.facts['serve']}")
        if self.cards or self.cards_why:
            self.always(self.watching_cards)
            if not gpu.follow_faults(self.fault):
                say(gpu.BLIND)
        for work in (self.measuring, self.reporting, self.housekeeping):
            self.always(work)
        self.news.set()
        self.waiting()
