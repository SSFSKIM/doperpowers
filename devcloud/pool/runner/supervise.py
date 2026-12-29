"""One attempt's supervisor: `python3 -m pool.runner.supervise <attempt's directory> [--detach]`.

It makes `began`, runs the command `launch.json` describes, holds it to its limits, commits `end.json`, and ends what the
job left running. It needs neither the runner nor the network. The job is held by a control group of its own where the
attempt has a systemd unit; elsewhere it is watched, and an overrun is ended when a look finds it."""

import ctypes
import os
import pathlib
import re
import select
import signal
import subprocess
import sys
import time

from .. import wire
from . import line, procs, record

GRACE_S = 5           # from being asked to end to being killed
PREPARE_S = 3600      # the longest a repository's prepare command may take
LOOK_BACK = 32 << 20  # bytes of a log's end
# As Vulkan, CUDA, OpenGL, PyTorch and people write it.
NO_MEMORY = re.compile(rb"out[ _]of[ _](?:[a-z]+[ _])?memory|OutOf[A-Za-z]*Memory", re.I)


class Group:
    """A control group for the job below the attempt's unit, the supervisor beside it and outside the job's limit."""

    sample_s = 1.0

    def __init__(self, gb):
        line = pathlib.Path("/proc/self/cgroup").read_text().strip()
        if "\n" in line or not line.startswith("0::"):
            raise OSError("not cgroup v2")
        unit = pathlib.Path("/sys/fs/cgroup" + line[3:])
        (unit / "supervisor").mkdir(exist_ok=True)
        (unit / "supervisor/cgroup.procs").write_text(str(os.getpid()))
        if "memory" not in (unit / "cgroup.controllers").read_text().split():
            raise OSError("this user's systemd may not limit memory")
        (unit / "cgroup.subtree_control").write_text("+memory")
        self.at = unit / "job"
        self.at.mkdir(exist_ok=True)
        self.set("memory.max", int(gb * procs.GB))
        for name, value in (("memory.swap.max", 0), ("memory.oom.group", 1)):
            if (self.at / name).exists():
                self.set(name, value)

    def set(self, name, value):
        (self.at / name).write_text(str(value))

    def table(self, name):
        return {k: int(v) for k, v in (line.split() for line in (self.at / name).read_text().splitlines())}

    def enter(self):
        (self.at / "cgroup.procs").write_text(str(os.getpid()))

    def add(self, pid):
        pass

    def pids(self):
        return procs.group_pids(self.at)

    def cpu_s(self):
        return self.table("cpu.stat")["usage_usec"] / 1e6

    def gb(self):
        """What cannot be dropped: the files it read, which the group's own figure counts, can."""
        stat = self.table("memory.stat")
        return sum(stat.get(k, 0) for k in ("anon", "shmem", "slab_unreclaimable", "kernel_stack", "pagetables")) / procs.GB

    def short(self):
        """The part of the last ten seconds in which some of its threads waited for a processor; None where the kernel doesn't tell."""
        try:
            return float((self.at / "cpu.pressure").read_text().split("avg10=")[1].split()[0]) / 100
        except (OSError, IndexError, ValueError):
            return None

    def stand(self, still):
        """Its processes stop where they are, or go on. They keep their memory."""
        self.set("cgroup.freeze", int(still))

    def bound(self):
        return int((self.at / "memory.max").read_text()) / procs.GB

    def over(self, limit):
        """Killed for its own limit, or because the machine, or the bound around everything of this user, had none left."""
        events = self.table("memory.events")
        return "" if not events.get("oom_kill") else "memory" if events.get("oom") else "machine-memory"

    def terminate(self):
        for pid in self.pids():
            try:
                os.kill(pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

    def kill(self):
        procs.kill_group(self.at)

    def end(self):
        if not procs.populated(self.at):
            return True
        self.terminate()
        begun = time.monotonic()
        while time.monotonic() - begun < 10:
            time.sleep(0.02)
            if not procs.populated(self.at):
                return True
            if time.monotonic() - begun > 2:
                self.kill()
        return False


class Watched:
    """The job's processes found by looking."""

    sample_s = 0.5

    def __init__(self, mark, at, since):
        adopter = None
        if procs.LINUX:
            adopter = os.getpid() if ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0 else None    # PR_SET_CHILD_SUBREAPER
        self.at, self.family = at, procs.Family(mark, since, adopter)
        procs.look(os.getpid())       # loads what a new process, which has only this thread, may not load any more
        self.add, self.end = self.family.add, self.family.end
        self.gone_cpu, self.last_cpu, self.size = 0.0, {}, 0.0

    def enter(self):
        try:
            record.starting(self.at, os.getpid(), procs.look(os.getpid()).birth)
        except OSError:
            pass        # a full disk is no reason not to start

    def pids(self):
        return list(self.family.scan())

    def cpu_s(self):
        """As far as looks find it: what an unwaited process used after the last look is missed."""
        now = procs.each(procs.cpu_seconds, self.family.known)
        times = os.times()
        self.last_cpu = now
        return times.children_user + times.children_system + sum(now.values())

    def gb(self):
        self.size = sum(procs.each(procs.gb, self.pids()).values())
        return self.size

    def over(self, limit):
        return "memory" if self.size > limit and sum(procs.each(procs.exact_gb, self.family.known).values()) > limit else ""

    def stand(self, still):
        self.family.signal(signal.SIGSTOP if still else signal.SIGCONT)

    def terminate(self):
        self.family.signal(signal.SIGTERM)

    def kill(self):
        self.family.signal(signal.SIGKILL)


class Supervisor:
    def __init__(self, at, began, plan):
        self.at, self.plan, self.began = at, plan, began
        self.start = time.time()
        self.peak, self.gb, self.cpu, self.recent = 0.0, 0.0, 0.0, []
        self.told = None              # why the job is being ended
        self.still = False            # it stands still
        self.waker, wakes = os.pipe()
        for fd in (self.waker, wakes):
            os.set_blocking(fd, False)
        signal.set_wakeup_fd(wakes, warn_on_full_buffer=False)
        signal.signal(signal.SIGCHLD, lambda *_: None)
        self.terminated = False
        signal.signal(signal.SIGTERM, self.on_term)
        for number in (signal.SIGHUP, signal.SIGINT):
            signal.signal(number, signal.SIG_IGN)
        self.box = None
        if plan["unit"]:
            try:
                self.box = Group(plan.get("bound_gb") or plan["gb"])
            except OSError as error:
                if plan.get("bound_gb"):    # it may have only a part of its limit here, and nothing would hold it to that
                    self.told = "room"
                print(f"no control group for the job, so it is watched: {error}", file=sys.stderr, flush=True)
        self.box = self.box or Watched(plan["mark"], at, self.start)
        record.replace(at / "box.json", {"group": str(self.box.at) if isinstance(self.box, Group) else None})
        self.log = open(at / "log", "ab", buffering=0)
        self.seen = {}
        self.awake = None
        if plan.get("awake"):         # the runner holds it too, and may be away for a moment
            try:
                self.awake = record.shared(plan["awake"])
            except OSError as error:
                print(f"{plan['awake']}: {error}", file=sys.stderr, flush=True)

    def on_term(self, *_):
        self.terminated = True

    def child(self):
        """In the new process, before the command."""
        self.box.enter()
        for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM, signal.SIGCHLD):
            signal.signal(number, signal.SIG_DFL)
        if self.plan["nice"]:
            os.nice(self.plan["nice"])
        try:      # where memory runs out for the whole machine, the job goes before its supervisor
            pathlib.Path("/proc/self/oom_score_adj").write_text("500")
        except OSError:
            pass

    def asked(self, deadline):
        """Why the job is to end now, or None."""
        if (self.at / "stop").exists():
            return (self.at / "stop").read_text()
        if self.plan.get("turn") and not line.Place(self.at).held:      # by its limit, or somebody took it: another may begin there now
            return "limit"
        if self.terminated:
            return "interrupted"      # the machine goes down
        if time.monotonic() >= deadline:
            return "limit"
        return None

    def run(self, argv, cwd, limit_s):
        """Runs one command to its end: its status as wait gives it, or None when it was not started."""
        begun = time.monotonic()
        deadline = begun + limit_s if limit_s else float("inf")
        self.told = self.told or self.asked(deadline)
        if self.told:
            return None
        try:
            main = subprocess.Popen(argv, cwd=cwd, env=self.plan["env"], stdin=subprocess.DEVNULL, stdout=self.log,
                                    stderr=self.log, start_new_session=True, preexec_fn=self.child)
        except (OSError, subprocess.SubprocessError) as error:
            self.log.write(f"devcloud: the command could not be started: {error}\n".encode())
            return 127 << 8
        self.box.add(main.pid)
        kill_at, sample_at = float("inf"), begun + 0.2
        now = begun
        while True:
            before, now = now, time.monotonic()
            if self.still:
                deadline += now - before        # its time limit waits with it
            self.stand()
            status = self.reap(main.pid)
            if status is not None:
                main.returncode = 0           # so that Popen does not wait for it again
                return status
            if now >= sample_at:
                try:
                    self.sample()
                except OSError as error:        # a full disk is no reason to leave the job alone
                    print(f"measuring: {error}", file=sys.stderr, flush=True)
                sample_at = now + max(self.box.sample_s, 25 * (time.monotonic() - now))
            if not self.told:
                if over := self.over():
                    self.told = over
                    self.box.kill()           # at once: it is others' memory
                    kill_at = now + 1
                else:
                    self.told = self.asked(deadline)
                    if self.told:
                        self.box.terminate()
                        kill_at = now + GRACE_S
            elif now >= kill_at:
                self.box.kill()
                kill_at = now + 1
            select.select([self.waker], [], [], min(0.25, max(0.01, sample_at - now)))
            try:
                os.read(self.waker, 4096)
            except BlockingIOError:
                pass

    def stand(self):
        """Whether it is to stand still is the runner's word (loop.stand_still). It is asked for here, once the command has started and
        while this process can still end it."""
        still = (self.at.parent.parent / "still").exists()
        if still == self.still:
            return
        self.still = still
        try:
            self.box.stand(still)
        except OSError as error:
            print(f"the job cannot stand still: {error}", file=sys.stderr, flush=True)

    def over(self):
        """Why its memory ended it, or nothing. `room`: not for its own limit, but for a lower bound, since the runner had no more to
        give (loop.share_memory)."""
        over = self.box.over(self.plan["gb"])
        if over == "machine-memory" and self.gb > self.plan["gb"]:
            over = "memory"         # it was itself beyond its claim
        if over == "memory":
            bound = self.box.bound() if isinstance(self.box, Group) else self.plan["gb"]
            self.peak = max(self.peak, bound)
            if bound < self.plan["gb"] - .001:          # the kernel keeps whole pages
                return "room"
        return over

    def reap(self, main):
        found = None
        while True:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
            except ChildProcessError:
                return found
            if not pid:
                return found
            if pid == main:
                found = status

    def sample(self):
        now, gb = time.monotonic(), self.box.gb()
        self.peak, self.gb = max(self.peak, gb), gb
        self.cpu = max(self.cpu, self.box.cpu_s())
        self.recent = [s for s in self.recent if s[0] > now - 5][-10:] + [(now, self.cpu)]
        (t0, c0), (t1, c1) = self.recent[0], self.recent[-1]
        cores = (c1 - c0) / (t1 - t0) if t1 > t0 else self.cpu / max(time.time() - self.start, 0.2)
        short = self.box.short() if isinstance(self.box, Group) else None
        record.replace(self.at / "use.json", {"cores": round(cores, 2), "gb": round(gb, 3), "peak_gb": round(self.peak, 3),
                                              "cpu_s": round(self.cpu, 2),
                                              **({} if short is None else {"short": short})})
        if self.plan["gpu"]:           # a fault of the card names a process that may be gone by then
            births = procs.each(lambda pid: procs.look(pid).birth, self.box.pids())
            at = time.time()
            self.seen = {pid: s for pid, s in self.seen.items() if s[1] > at - procs.RECENT_S} | {pid: [b, at] for pid, b in births.items()}
            record.replace(self.at / "programs.json", self.seen)

    def main(self):
        status, prepare = 0, self.plan["prepare"]
        if prepare:
            self.log.write(f"devcloud: preparing the workspace: {prepare['command']}\n".encode())
            status = self.run(prepare["argv"], self.plan["root"], PREPARE_S)
            if status == 0 and not self.told:
                wire.write_durably(prepare["mark"], prepare["digest"])
            elif not self.told:
                self.log.write(b"devcloud: devenv/pool.toml's prepare command failed, so the job was not started\n")
        if status == 0:
            status = self.run(self.plan["argv"], self.plan["cwd"], self.plan["limit_s"])
        while self.at.exists():       # where the whole directory was deleted there is nobody to tell
            try:
                self.commit(status)
                break
            except OSError as error:           # the end is kept here until there is room for it
                print(f"the end cannot be written: {error}", file=sys.stderr, flush=True)
                time.sleep(1)
        clean = self.box.end()
        if clean and self.at.exists():
            (self.at / "clean").touch()
        elif not clean:
            print("processes of the job outlived every signal", file=sys.stderr, flush=True)

    def commit(self, status):
        if self.plan["gpu"] and status and not self.told:
            time.sleep(0.4)      # the card's fault may still be on its way through the kernel's log and the runner
            if (self.at / "stop").exists() and (self.at / "stop").read_text() == "gpu-fault":
                self.told = "gpu-fault"
        why = self.told or "exit"
        try:
            self.cpu = max(self.cpu, self.box.cpu_s())
            over = self.over()
            why = over if over and why == "exit" and status else why
        except OSError:
            pass
        os.fsync(self.log.fileno())       # the end says how long the log is
        gone = status is None
        gpu = record.read(self.at / "gpu.json") or {}
        short = bool(status and gpu.get("short"))
        if short and why == "exit" and self.plan.get("again") and says_no_memory(self.at / "log"):
            why = "room"
        wire.write_durably(self.at / "end.json", {
            "exit": None if gone or os.WIFSIGNALED(status) else os.WEXITSTATUS(status),
            "signal": os.WTERMSIG(status) if not gone and os.WIFSIGNALED(status) else None, "why": why,
            "began": self.start, "ended": time.time(), "peak_gb": round(self.peak, 3), "cpu_s": round(self.cpu, 2),
            "gpu_gb": gpu.get("peak_gb"), "gpu_s": gpu.get("used_s"), "gpu_off_s": gpu.get("off_s"), "gpu_short": short,
            "disk_gb": (record.read(self.at / "disk.json") or {}).get("took"), "log_bytes": os.fstat(self.log.fileno()).st_size})


def says_no_memory(log):
    """Whether a program said that it got no memory. Nothing but its own words tells a failed allocation from a failed test."""
    with open(log, "rb") as file:
        file.seek(max(0, os.fstat(file.fileno()).st_size - LOOK_BACK))
        return bool(NO_MEMORY.search(file.read()))


def interrupted(at, now):
    """The end of an attempt whose supervisor is gone without one. The caller holds the lock of `began`."""
    use = record.read(at / "use.json") or {}
    began = record.read(at / "began") or {}
    log = at / "log"
    wire.write_durably(at / "end.json", {
        "exit": None, "signal": None, "why": "interrupted", "began": began.get("at"), "ended": now, "peak_gb": use.get("peak_gb"),
        "cpu_s": use.get("cpu_s"), "gpu_gb": (record.read(at / "gpu.json") or {}).get("peak_gb"),
        "log_bytes": log.stat().st_size if log.exists() else 0})


def main(argv):
    at = pathlib.Path(argv[0]).resolve()
    out = os.open(at / "supervisor.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.dup2(out, 1)
    os.dup2(out, 2)
    if "--detach" in argv[1:] and os.fork():
        os._exit(0)
    given = record.begin(at, time.time())
    if given:
        Supervisor(at, *given).main()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
