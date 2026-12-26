"""Processes as the operating system shows them to an ordinary user: Linux's /proc, macOS's libproc. What a job left
running is found here where no control group holds it."""

import ctypes
import dataclasses
import functools
import os
import pathlib
import signal
import struct
import sys
import time

LINUX = sys.platform.startswith("linux")
GB = 1024 ** 3


@dataclasses.dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    group: int
    start: float     # Unix seconds; with the pid, one process and no later one of the same number
    nice: int
    uid: int
    name: str


# --- Linux ------------------------------------------------------------------

TICK = os.sysconf("SC_CLK_TCK")


@functools.cache
def _booted():
    for line in pathlib.Path("/proc/stat").read_text().splitlines():
        if line.startswith("btime "):
            return int(line.split()[1])
    return 0


def _stat(pid):
    with open(f"/proc/{pid}/stat", "rb") as f:
        text = f.read().decode(errors="replace")
    name, _, rest = text.partition("(")[2].rpartition(")")
    return name, rest.split()


def _linux_snapshot():
    found = {}
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        try:
            name, f = _stat(entry.name)
            uid = entry.stat().st_uid
        except (OSError, IndexError):
            continue
        if f[0] not in "ZX":
            pid = int(entry.name)
            found[pid] = Process(pid, int(f[1]), int(f[2]), _booted() + int(f[19]) / TICK, int(f[16]), uid, name)
    return found


def _linux_cpu(pid):
    f = _stat(pid)[1]
    return sum(map(int, f[11:15])) / TICK     # its own and that of the children it waited for


def _linux_gb(pid):
    size = 0
    for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith(("RssAnon:", "RssShmem:")):
            size += int(line.split()[1])
    return size / 1024 ** 2


def _linux_exact_gb(pid):
    for line in pathlib.Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines():
        if line.startswith("Pss:"):
            return int(line.split()[1]) / 1024 ** 2
    return _linux_gb(pid)


def _linux_environ(pid):
    return pathlib.Path(f"/proc/{pid}/environ").read_bytes()


def _linux_cwd(pid):
    return os.readlink(f"/proc/{pid}/cwd")


# --- macOS ------------------------------------------------------------------

BSD = struct.Struct("=12I16s32s5IiQQ")       # struct proc_bsdinfo


@functools.cache
def _lib():
    return ctypes.CDLL(None, use_errno=True)


@functools.cache
def _timebase():
    pair = (ctypes.c_uint32 * 2)()
    _lib().mach_timebase_info(pair)
    return pair[0] / pair[1] / 1e9


def _pidinfo(pid, flavor, size):
    data = ctypes.create_string_buffer(size)
    if _lib().proc_pidinfo(pid, flavor, ctypes.c_uint64(0), data, size) != size:
        raise ProcessLookupError(pid)
    return data.raw


def _mac_snapshot():
    room = 16384
    pids = (ctypes.c_int * room)()
    count = _lib().proc_listallpids(pids, ctypes.sizeof(pids))
    found = {}
    for pid in pids[:max(count, 0)]:
        try:
            f = BSD.unpack(_pidinfo(pid, 3, BSD.size))
        except ProcessLookupError:
            continue
        if f[1] != 5:     # a zombie
            name = (f[13].split(b"\0")[0] or f[12].split(b"\0")[0]).decode(errors="replace")
            found[pid] = Process(pid, f[4], f[15], f[20] + f[21] / 1e6, f[19], f[5], name)
    return found


def _rusage(pid):
    """struct rusage_info_v1, without its uuid."""
    data = ctypes.create_string_buffer(256)
    if _lib().proc_pid_rusage(pid, 1, data):
        raise ProcessLookupError(pid)
    return struct.unpack_from("=16Q", data.raw, 16)


def _mac_cpu(pid):
    f = _rusage(pid)
    return (f[0] + f[1] + f[10] + f[11]) * _timebase()


def _mac_gb(pid):
    return _rusage(pid)[7] / GB       # its footprint: what is compressed or swapped out counts


def _mac_environ(pid):
    """macOS leaves the environment of its own programs (/bin/sleep) out."""
    mib = (ctypes.c_int * 3)(1, 49, pid)
    size = ctypes.c_size_t(1 << 20)
    data = ctypes.create_string_buffer(1 << 20)
    if _lib().sysctl(mib, 3, data, ctypes.byref(size), None, 0):
        raise ProcessLookupError(pid)
    count, words = struct.unpack_from("=i", data.raw)[0], data.raw[4:size.value]
    words = words[words.index(b"\0"):].lstrip(b"\0").split(b"\0")      # after the program's path
    return b"\0".join(words[count:])       # the arguments come first, and may quote anything


def _mac_cwd(pid):
    return _pidinfo(pid, 9, 2352)[152:152 + 1024].split(b"\0")[0].decode(errors="replace")


snapshot, cpu_seconds, gb, exact_gb, environ, cwd = (
    (_linux_snapshot, _linux_cpu, _linux_gb, _linux_exact_gb, _linux_environ, _linux_cwd) if LINUX else
    (_mac_snapshot, _mac_cpu, _mac_gb, _mac_gb, _mac_environ, _mac_cwd))


def each(measure, pids):
    """`measure` of every process in `pids` that is still there."""
    values = {}
    for pid in pids:
        try:
            values[pid] = measure(pid)
        except (OSError, IndexError, ValueError):
            pass
    return values


class Family:
    """The processes of one job without a control group: the first one's descendants and process groups, and those that
    left both but carry the job's mark in their environment, or were orphaned with the job's workspace as their
    directory. On Linux nothing gets away while the supervisor lives, since orphans become its children."""

    def __init__(self, mark, root, since, adopter=None):
        self.mark, self.root, self.since = mark.encode(), os.path.realpath(root) + "/", since
        self.adopter = adopter        # the process that orphans come to, when it takes only this job's
        self.known, self.looked = {}, set()

    def add(self, pid):
        self.known[pid] = None

    def scan(self, again=False):
        """{pid: Process} of the job now. `again` looks once more at processes that were not the job's."""
        there = snapshot()
        family = {}
        for pid, was in self.known.items():
            now = there.get(pid)
            if now and (was is None or abs(was.start - now.start) < 1):
                family[pid] = now
        if again:
            self.looked.clear()
        me = os.getpid()
        for p in there.values():
            if p.pid not in family and p.pid != me and p.start >= self.since - 1 and (p.parent == self.adopter or self.marked(p)):
                family[p.pid] = p
        while True:
            groups = {p.group for p in family.values()}
            more = {p.pid: p for p in there.values()
                    if p.pid not in family and p.pid != me and (p.parent in family or p.group in groups)}
            if not more:
                break
            family.update(more)
        self.known = dict(family)
        return family

    def marked(self, p):
        key = (p.pid, p.start, p.parent == 1)
        if key in self.looked or p.uid != os.getuid():
            return False
        self.looked.add(key)
        try:
            if b"\0" + self.mark in b"\0" + environ(p.pid):
                return True
            return p.parent == 1 and (cwd(p.pid) + "/").startswith(self.root)
        except (OSError, IndexError):
            return False

    def signal(self, number):
        """Sends it to all of the family there is; how many there were."""
        family = self.scan(again=True)
        for pid in family:
            try:
                os.kill(pid, number)
            except (ProcessLookupError, PermissionError):
                pass
        return len(family)

    def end(self, grace=2.0, patience=10.0):
        """Nothing of the family runs when this returns True."""
        if not self.signal(signal.SIGTERM):
            return True
        begun = time.monotonic()
        while time.monotonic() - begun < patience:
            time.sleep(0.05)
            hard = time.monotonic() - begun >= grace
            if not (self.signal(signal.SIGKILL) if hard else len(self.scan(again=True))):
                return True
        return False
