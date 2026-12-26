"""Processes as the operating system shows them to an ordinary user: Linux's /proc, macOS's libproc. What a job left
running is found here where no control group holds it."""

import ctypes
import dataclasses
import errno
import functools
import os
import pathlib
import signal
import struct
import sys
import time

LINUX = sys.platform.startswith("linux")
GB = 1024 ** 3
RECENT_S = 60         # how long after its end a process's number still counts as its own: others get it later


@dataclasses.dataclass(frozen=True)
class Process:
    pid: int
    parent: int
    group: int
    birth: str       # as the system counts it; with the pid, one process and no later one of the same number
    start: float     # the same in Unix seconds, as far as the clock was not set since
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


def _linux_look(pid, zombies=True):
    name, f = _stat(pid)
    if f[0] in "ZX" and not zombies:
        raise ProcessLookupError(pid)
    return Process(int(pid), int(f[1]), int(f[2]), f[19], _booted() + int(f[19]) / TICK, int(f[16]), os.stat(f"/proc/{pid}").st_uid, name)


def _linux_snapshot():
    found = {}
    for entry in os.scandir("/proc"):
        if entry.name.isdigit():
            try:
                found[int(entry.name)] = _linux_look(entry.name, zombies=False)
            except (OSError, IndexError):
                pass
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


def _mac_look(pid):
    f = BSD.unpack(_pidinfo(pid, 3, BSD.size))
    if f[1] == 5:     # a zombie
        raise ProcessLookupError(pid)
    name = (f[13].split(b"\0")[0] or f[12].split(b"\0")[0]).decode(errors="replace")
    return Process(pid, f[4], f[15], f"{f[20]}.{f[21]:06}", f[20] + f[21] / 1e6, f[19], f[5], name)


def _mac_snapshot():
    room = 16384
    pids = (ctypes.c_int * room)()
    count = _lib().proc_listallpids(pids, ctypes.sizeof(pids))
    found = {}
    for pid in pids[:max(count, 0)]:
        try:
            found[pid] = _mac_look(pid)
        except ProcessLookupError:
            pass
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


snapshot, look, cpu_seconds, gb, exact_gb, environ = (
    (_linux_snapshot, _linux_look, _linux_cpu, _linux_gb, _linux_exact_gb, _linux_environ) if LINUX else
    (_mac_snapshot, _mac_look, _mac_cpu, _mac_gb, _mac_gb, _mac_environ))


def each(measure, pids):
    """`measure` of every process in `pids` that is still there."""
    values = {}
    for pid in pids:
        try:
            values[pid] = measure(pid)
        except (OSError, IndexError, ValueError):
            pass
    return values


# --- control groups ----------------------------------------------------------

def populated(group):
    """Whether a process is in the control group or one below it. OSError when that cannot be told."""
    try:
        return "populated 1" in (group / "cgroup.events").read_text()
    except OSError as error:
        if error.errno in (errno.ENOENT, errno.ENODEV):       # the group is gone
            return False
        raise


def group_pids(group):
    found = []
    for at in group.rglob("cgroup.procs"):
        try:
            found += map(int, at.read_text().split())
        except OSError:
            pass
    return found


def kill_group(group):
    try:
        (group / "cgroup.kill").write_text("1")
    except OSError:       # a kernel before 5.14
        for pid in group_pids(group):
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


# --- without them ---------------------------------------------------------------

def _session(pid):
    try:
        return os.getsid(pid)
    except OSError:
        return None


class Family:
    """The processes of one job without a control group. A process is the job's on proof alone: it descends from one that is,
    is in a process group of theirs, carries the job's mark in its environment, or came to the supervisor as an orphan. On
    Linux nothing gets away while the supervisor lives, since orphans become its children. On macOS one does that leaves its
    group and its parent between two looks and is a program of the system's, whose environment is not shown: it runs on, and
    may as well be somebody else's.

    `firsts`, [(pid, birth)…]: the commands that a supervisor which is gone had started, each the leader of its session."""

    def __init__(self, mark, since, adopter=None, firsts=()):
        self.mark, self.since = mark.encode(), since
        self.adopter = adopter        # the process that orphans come to, when it takes only this job's
        self.known, self.groups = dict(firsts), dict(firsts)        # pid: birth, and group: its leader's birth, None when gone
        self.sessions = set(self.known)
        self.looked = set()

    def add(self, pid):
        """A command just started by this process, which has not waited for it yet."""
        try:
            self.known[pid] = look(pid).birth
        except OSError:
            self.known[pid] = None
        self.groups[pid] = self.known[pid]

    def scan(self, again=False):
        """{pid: Process} of the job now. `again` looks once more at processes that were not the job's."""
        there, me = snapshot(), os.getpid()
        family = {pid: there[pid] for pid, birth in self.known.items() if pid in there and there[pid].birth == birth}
        members = {}
        for p in there.values():
            if p.group in self.groups and p.pid != me:
                members.setdefault(p.group, []).append(p)
        for group, birth in list(self.groups.items()):
            # the system gives no process the number of a group that is there, so a leader of another birth means that the
            # group had come to its end and its number was used again
            leader = there.get(group)
            if group not in members or leader and leader.birth != birth:
                del self.groups[group]
            else:
                family.update((p.pid, p) for p in members[group] if group not in self.sessions or leader or _session(p.pid) == group)
        self.sessions &= set(self.groups)
        if again:
            self.looked.clear()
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
        self.known = {pid: p.birth for pid, p in family.items()}
        for p in family.values():
            self.groups[p.group] = there[p.group].birth if p.group in there else None
        return family

    def marked(self, p):
        key = (p.pid, p.birth)
        if key in self.looked or p.uid != os.getuid():
            return False
        self.looked.add(key)
        try:
            return b"\0" + self.mark in b"\0" + environ(p.pid)
        except (OSError, IndexError, ValueError):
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
