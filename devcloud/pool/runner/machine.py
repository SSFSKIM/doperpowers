"""What the machine has and what of it is in use, by whomever: the facts and the present of a report."""

import ctypes
import functools
import math
import os
import pathlib
import platform
import re
import shutil
import subprocess
import time
import urllib.request

from . import procs

LINUX, GB = procs.LINUX, procs.GB


def _sysctl(name, kind=ctypes.c_uint64):
    value = kind()
    size = ctypes.c_size_t(ctypes.sizeof(value))
    if ctypes.CDLL(None).sysctlbyname(name.encode(), ctypes.byref(value), ctypes.byref(size), None, 0):
        raise OSError(name)
    return value.value


@functools.cache
def boot_id():
    if LINUX:
        return pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    return subprocess.run(["sysctl", "-n", "kern.bootsessionuuid"], check=True, capture_output=True, text=True).stdout.strip().lower()


GROUPS = pathlib.Path("/sys/fs/cgroup")


def _bound(name, at=GROUPS):
    """What a control group, the root of a container unless named, gives its programs of `name`; None: no bound."""
    try:
        first = (at / name).read_text().split()
        return None if first[0] == "max" else [int(x) for x in first]
    except (OSError, ValueError, IndexError):
        return None


def own_group():
    """The control group of the runner's service, or None where it has none to itself."""
    try:
        own = GROUPS / pathlib.Path("/proc/self/cgroup").read_text().strip().rpartition("0::/")[2]
    except OSError:
        return None
    return own if own.name.endswith(".service") else None


def _memory_bounds():
    """The control groups around this program that bound memory, a container's or one that keeps this user's sessions below
    the machine's: the jobs' groups lie in them too."""
    try:
        own = GROUPS / pathlib.Path("/proc/self/cgroup").read_text().strip().rpartition("0::/")[2]
    except OSError:
        own = GROUPS
    return {at: bound[0] for at in (own, *own.parents) if at.is_relative_to(GROUPS) and (bound := _bound("memory.max", at))}


def _meminfo():
    return {k: int(v.split()[0]) * 1024 / GB for k, v in
            (line.split(":", 1) for line in pathlib.Path("/proc/meminfo").read_text().splitlines())}


def total_gb():
    if not LINUX:
        return _sysctl("hw.memsize") / GB
    return min([_meminfo()["MemTotal"], *(bound / GB for bound in _memory_bounds().values())])


def free_gb():
    if not LINUX:
        return total_gb() * _sysctl("kern.memorystatus_level", ctypes.c_int) / 100
    free = _meminfo()["MemAvailable"]
    for at, bound in _memory_bounds().items():
        stat = {k: int(v) for k, v in (line.split() for line in (at / "memory.stat").read_text().splitlines())}
        used = _bound("memory.current", at)[0] - stat.get("inactive_file", 0) - stat.get("active_file", 0)
        free = min(free, (bound - used) / GB)
    return max(free, 0.0)


def cores():
    count = len(os.sched_getaffinity(0)) if LINUX else os.cpu_count()
    bound = _bound("cpu.max") if LINUX else None
    return min(count, max(1, round(bound[0] / bound[1]))) if bound else count


def facts(base, reserve_gb):
    total = total_gb()
    return {"os": "linux" if LINUX else "macos", "arch": {"arm64": "arm64", "aarch64": "arm64"}.get(platform.machine(), platform.machine()),
            "cores": cores(), "gb": round(total, 1), "disk_gb": round(shutil.disk_usage(base).total / 1e9),
            "reserve_gb": reserve_gb if reserve_gb is not None else round(max(2.0, total / 16), 1)}


MAKER = pathlib.Path("/sys/class/dmi/id/product_name")


def cloud():
    """Where in a cloud that bills every GB that leaves a machine this one is: {"name", "network", "zone"}; None elsewhere."""
    try:
        if not LINUX or not MAKER.read_text().startswith("Google"):
            return None
    except OSError:
        return None
    said = {}
    for key, path in (("network", "network-interfaces/0/network"), ("zone", "zone")):
        try:
            with urllib.request.urlopen(urllib.request.Request(f"http://169.254.169.254/computeMetadata/v1/instance/{path}",
                                                               headers={"Metadata-Flavor": "Google"}), timeout=5) as answer:
                said[key] = answer.read().decode()
        except (OSError, ValueError):       # it is billed all the same
            said[key] = ""
    return {"name": "google", "network": said["network"], "zone": said["zone"].rpartition("/")[2]}


def sent_gb(at=pathlib.Path("/sys/class/net")):
    """What has left the machine since it started, by the kernel's count; None where that is not told."""
    try:
        return round(sum(int((one / "statistics/tx_bytes").read_text()) for one in at.iterdir() if (one / "device").exists()) / 1e9, 3)
    except (OSError, ValueError):
        return None


class Load:
    """Processors in use since the last look, those of processes at nice 19 left out: they stand aside."""

    def __init__(self):
        self.last = self.look()

    def look(self):
        if LINUX:
            f = [int(x) / procs.TICK for x in pathlib.Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]]
            return time.monotonic(), f[0] + f[2] + sum(f[5:8]), None      # user, system, interrupts, stolen; not nice, idle, waiting
        ticks, count = (ctypes.c_uint32 * 4)(), ctypes.c_uint32(4)
        lib = ctypes.CDLL(None)
        lib.host_statistics(lib.mach_host_self(), 3, ticks, ctypes.byref(count))
        aside = [p.pid for p in procs.snapshot().values() if p.nice >= 19 and p.uid == os.getuid()]
        return time.monotonic(), (ticks[0] + ticks[1]) / 100, procs.each(procs.cpu_seconds, aside)

    def busy(self):
        t0, used0, aside0 = self.last
        self.last = t1, used1, aside1 = self.look()
        used = used1 - used0
        if aside0 is not None:
            used -= sum(max(0.0, s - aside0.get(pid, s)) for pid, s in aside1.items())
        return max(0.0, used / max(t1 - t0, 0.1))


class Crowd:
    """How many processors' worth of threads outside the pool want to run, averaged over some 30 s: more than the machine
    has when it is overrun. Linux: the kernel's count of runnable threads at a moment, less the jobs' and nice 19's."""

    def __init__(self):
        self.value, self.at = None, None

    def look(self, groups, others_cores):
        """`groups`: the control groups of the jobs, and of the runner, whose copying is for them; `others_cores`: what jobs without one use."""
        running = next(int(line.split()[1]) for line in pathlib.Path("/proc/stat").read_text().splitlines()
                       if line.startswith("procs_running")) - 1 - others_cores      # less this look itself
        jobs = set()
        for group in groups:
            for tid in _words(group / "cgroup.threads"):
                jobs.add(tid)
                running -= _running(tid)
        for p in procs.snapshot().values():
            if p.nice >= 19 and str(p.pid) not in jobs:
                running -= sum(_running(tid) for tid in _threads(p.pid))
        now, running = time.monotonic(), max(0.0, running)
        self.value = running if self.value is None else (
            self.value + (running - self.value) * (1 - math.exp((self.at - now) / 30)))
        self.at = now


def _words(path):
    try:
        return path.read_text().split()
    except OSError:
        return []


def _threads(pid):
    try:
        return os.listdir(f"/proc/{pid}/task")
    except OSError:
        return []


def _running(tid):
    try:
        with open(f"/proc/{tid}/stat", "rb") as f:
            return f.read().rpartition(b")")[2].split()[0] == b"R"
    except (OSError, IndexError):
        return False


def people():
    """Connections from outside: one process of sshd per connection has given up being root, or names a terminal."""
    count = 0
    for p in procs.snapshot().values():
        if p.name.startswith("sshd"):
            if LINUX:
                try:
                    line = pathlib.Path(f"/proc/{p.pid}/cmdline").read_bytes().decode(errors="replace")
                except OSError:
                    continue
                count += bool(re.match(r"sshd[^:]*: [^ \[]+@", line))
            else:
                count += p.uid >= 500
    return count


def disk_free(base):
    return shutil.disk_usage(base).free / 1e9


def disk_wanted(base):
    """Below this much free, room is made: a tenth of the disk, or 30 GB where that is less. (On a large disk that others
    fill, a tenth would never be reached and every build tree would go in vain.)"""
    return min(shutil.disk_usage(base).total / 1e10, 30.0)
