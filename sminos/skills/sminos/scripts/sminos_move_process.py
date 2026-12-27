"""sminos_move_process — which process one is, for everything a move does to one (docs/doperpowers/specs/2026-12-26-session-move-design.md, D2).

A pid alone may be another process's by the time it is used. So a move speaks of a process by its name, {"pid", "start"}, which only
`name` and `of_record` make, and only of a process they have seen: there is none for one that could not be looked at. What is asked of a
name has three answers: it runs, it is gone, and it cannot be told, which is raised (Unknown) and so is never taken for one of the others.

    name(pid)          of whatever has the pid now; None for nothing
    of_record(rec)     of the process that a record of the engine's means; None where that one is gone
    runs(p)  state(p)  whether it runs; "" where it is gone, "T" where it stands frozen, else another letter
    send(p, signal)    a signal, given only to a process that surely is that one: whether it was given
    same(now, was)     whether two of the engine's words (sminos_move_parts.engine.running) are of one process

`start` is a text, and says the same to every reader for as long as the process lives: on macOS when it began, in the kernel's own seconds since
1970, which no time zone changes; on Linux the boot and the ticks since. State and start come of one read of the kernel's, without running ps. What
cannot be looked at is looked at again for WAIT_S. The releases 1.151.0 to 1.152.0 wrote a Mac's as `ps -o lstart=` prints it, in the zone it had
then: what they left in a journal, a note or a stand-in's order is read in the zone it has now (_is_start).

Standard library only, Python 3.9, nothing of sminos: a move's far end imports it, its stand-ins send its text to the machine a command runs on
(sminos_move_follow), and the live rig's tests use it.
"""
import calendar
import ctypes
import os
import re
import struct
import sys
import time

WAIT_S = 10.0      # the reads are of the kernel's memory: one that fails for longer than a moment goes on failing, at any load
PROC = "/proc"
KINFO = 648        # sizeof(struct kinfo_proc) on 64-bit macOS: the start at 0 (seconds, then microseconds), the state at 36, the pid at 40
STATES = {1: "I", 2: "R", 3: "S", 4: "T", 5: "Z"}   # sys/proc.h, in ps's letters


class Refused(Exception):
    """A step of a move that cannot be done; its text is one plain sentence for the person."""


class Unknown(Refused):
    """It cannot be told now."""


def is_linux():
    return sys.platform.startswith("linux")


def _seen(pid):
    """(start as text, state, when it began: epoch seconds, on Linux the ticks since the boot) of what has the pid, None for nothing, and for
    what has ended and is not collected yet."""
    text, state, began = _on_linux(pid) if is_linux() else _on_macos(pid)
    return None if state in ("", "Z", "X") else (text, state, began)


GONE = ("", "", 0)


def _on_linux(pid):
    try:
        with open("%s/%d/stat" % (PROC, pid), errors="replace") as f:
            has = f.read().rpartition(")")[2].split()   # the name before it may hold spaces and parentheses
        with open(PROC + "/sys/kernel/random/boot_id") as f:
            boot = f.read().strip().replace("-", "").lower()
        state, ticks = has[0], int(has[19])
    except (FileNotFoundError, ProcessLookupError):
        if os.path.isdir("%s/%d" % (PROC, pid)):
            raise Unknown("process %d could not be looked at" % pid)
        return GONE
    except (OSError, ValueError, IndexError) as e:
        raise Unknown("process %d could not be looked at (%s)" % (pid, e))
    if not re.match("[0-9a-f]{32}$", boot):
        raise Unknown("process %d could not be looked at (the boot has no name)" % pid)
    return "%s-%d" % (boot, ticks), state, ticks


def _on_macos(pid):
    try:
        ask = ctypes.CDLL(None, use_errno=True).sysctl
        mib = (ctypes.c_int * 4)(1, 14, 1, pid)   # CTL_KERN, KERN_PROC, KERN_PROC_PID
        buf, size = ctypes.create_string_buffer(KINFO), ctypes.c_size_t(KINFO)
        failed = ask(mib, 4, buf, ctypes.byref(size), None, ctypes.c_size_t(0)) and ctypes.get_errno()
    except (OSError, AttributeError) as e:
        raise Unknown("process %d could not be looked at (%s)" % (pid, e))
    if not failed and size.value == 0:
        return GONE
    (began, micro), state = struct.unpack_from("=qi", buf, 0), STATES.get(buf.raw[36], "")
    if failed or size.value != KINFO or struct.unpack_from("=i", buf, 40)[0] != pid or began <= 0 or not state:
        raise Unknown("process %d could not be looked at (%s)" % (pid, os.strerror(failed) if failed else "the kernel's answer is of another form"))
    return "%d.%06d" % (began, micro), state, began


def asked(what, wait=WAIT_S):
    """`what()`, asked again while that cannot be told, for `wait` seconds."""
    until, pause = time.monotonic() + wait, 0.02
    while True:
        try:
            return what()
        except Unknown:
            if time.monotonic() >= until:
                raise
        time.sleep(pause)
        pause = min(pause * 2, 0.5)


def _is_start(start, seen):
    """Whether a name's `start` is that of what _seen saw."""
    return start == seen[0] or not is_linux() and " ".join(start.split()) == " ".join(time.asctime(time.localtime(seen[2])).split())


def name(pid, wait=WAIT_S):
    seen = asked(lambda: _seen(int(pid)), wait)
    return {"pid": int(pid), "start": seen[0]} if seen else None


def state(p, wait=WAIT_S):
    seen = asked(lambda: _seen(p["pid"]), wait)
    if seen is None:
        return ""
    if not p.get("start"):   # noted by an earlier release, which could not look at it
        raise Unknown("whether process %s is the one that was noted cannot be told" % p["pid"])
    return seen[1] if _is_start(p["start"], seen) else ""


def runs(p, wait=WAIT_S):
    return state(p, wait) != ""


def send(p, sig, wait=WAIT_S):
    if not runs(p, wait):
        return False
    try:
        os.kill(p["pid"], sig)
    except ProcessLookupError:
        return False
    return True


def same(now, was):
    """`was` may have been noted by 1.152.0 or before, whose name for a process was the engine's own word for its start (now's `said`)."""
    return bool(now and was) and now["pid"] == was.get("pid") and was.get("start") == now["start" if "said" in was else "said"]


def of_record(rec):
    """The engine writes when its process began (`procStart`): on macOS as ps does, in UTC; on Linux the ticks since the boot (2.1.358).
    What does not speak plainly for the process that has the pid now, nor against it, is Unknown: the same words read in the local zone, the
    same ticks where the record is of before this boot or does not say when it is of, or no word at all."""
    pid, said = rec.get("pid"), str(rec.get("procStart") or "")
    seen = _seen(int(pid)) if pid else None
    if seen is None:
        return None
    unsure = Unknown("whether process %s is the one the engine's record means cannot be told" % pid)
    if is_linux() and said.isdigit():
        if int(said) != seen[2]:
            return None
        at = rec.get("startedAt")
        if not isinstance(at, (int, float)) or at / 1000.0 < _booted():
            raise unsure
    else:
        try:
            words = time.strptime(said, "%a %b %d %H:%M:%S %Y")
        except ValueError:
            raise unsure
        began = _booted() + seen[2] // os.sysconf("SC_CLK_TCK") if is_linux() else seen[2]
        if abs(calendar.timegm(words) - began) > 2:
            if abs(time.mktime(words) - began) <= 2:
                raise unsure
            return None
    return {"pid": int(pid), "start": seen[0]}


def _booted():
    """When Linux started, by the clock as it is set now."""
    try:
        with open(PROC + "/stat") as f:
            return next(int(line.split()[1]) for line in f if line.startswith("btime "))
    except (OSError, ValueError, IndexError, StopIteration) as e:
        raise Unknown("when this machine started cannot be told (%s)" % e)
