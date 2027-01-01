"""NVIDIA cards as nvidia-smi shows them, and their faults (Xid) as the kernel's log tells them; on a Mac the processor's own graphics part, as
the registry of its drivers shows it."""

import plistlib
import re
import shutil
import subprocess
import threading
import time
import xml.etree.ElementTree

from . import procs

XID = re.compile(r"\bXid \((?:PCI:)?([0-9a-fA-F:.]+)\): (\d+)(?:, (.*))?")
PID = re.compile(r"\bpid='?(\d+)")
CREATOR = re.compile(r"pid (\d+),")


def metal():
    """Whether the card here is a Mac's own."""
    return not procs.LINUX and not shutil.which("nvidia-smi")


def _number(text):
    found = re.match(r"\s*([0-9.]+)", text or "")
    return float(found[1]) if found else 0.0


def cards():
    """[{"index", "name", "gb", "use" (0 to 1), "used_gb", "programs": {pid: GB}}], or [] where there is no card.
    Raises OSError when nvidia-smi is there and does not answer."""
    if metal():
        registry = _registry()
        _since(registry)
        return parse_registry(registry, procs.each(procs.gb, _users(registry)), _mac_gb())
    if not shutil.which("nvidia-smi"):
        return []
    try:
        ran = subprocess.run(["nvidia-smi", "-q", "-x"], capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        raise OSError("nvidia-smi does not answer") from None
    if ran.returncode:
        raise OSError((ran.stdout + ran.stderr).decode(errors="replace").strip()[:200] or "nvidia-smi failed")
    return parse_cards(ran.stdout)


def parse_cards(text):
    found = []
    for index, card in enumerate(xml.etree.ElementTree.fromstring(text).iter("gpu")):
        programs = {}
        for p in card.iter("process_info"):          # compute and graphics alike
            pid = p.findtext("pid", "")
            if pid.isdigit():       # one that does both has two rows with newer drivers (620), each with all that it uses
                programs[int(pid)] = max(programs.get(int(pid), 0.0), _number(p.findtext("used_memory")) / 1024)
        memory = card.find("fb_memory_usage")
        found.append({"index": index, "name": card.findtext("product_name", "?"),
                      "gb": round(_number(memory.findtext("total")) / 1024, 1) if memory is not None else 0.0,
                      "used_gb": round(_number(memory.findtext("used")) / 1024, 2) if memory is not None else 0.0,
                      "use": _number(card.findtext("utilization/gpu_util")) / 100, "programs": programs})
    return found


def shares():
    """{pid: the part of a card's time it uses}, as far as this nvidia-smi can say."""
    if metal():
        return _had             # it came with the cards
    try:
        ran = subprocess.run(["nvidia-smi", "pmon", "-c", "1", "-s", "u"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return parse_shares(ran.stdout)


def parse_shares(text):
    names, found = None, {}
    for line in text.splitlines():
        words = line.lstrip("#").split()
        if line.startswith("#"):
            names = names or words
        elif names and "pid" in names and "sm" in names and len(words) >= len(names) - 1:
            pid, use = words[names.index("pid")], words[names.index("sm")]
            if pid.isdigit() and use.isdigit():     # a program's two rows on one card tell the same; on two cards it uses both
                row = int(pid), words[0]
                found[row] = max(found.get(row, 0.0), int(use) / 100)
    total = {}
    for (pid, _), use in found.items():
        total[pid] = total.get(pid, 0.0) + use
    return total


# --- a Mac ---
#
# Its graphics part works in the machine's own memory: what a program has there is in the program's own figure already. So the "card" has
# the memory of the machine, and a program on it takes all it has.

def _registry():
    try:
        ran = subprocess.run(["ioreg", "-r", "-l", "-a", "-c", "IOAccelerator"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        if ran.returncode:
            raise OSError(ran.stderr.decode(errors="replace").strip()[:200] or "ioreg failed")
        return plistlib.loads(ran.stdout) if ran.stdout.strip() else []
    except subprocess.TimeoutExpired:
        raise OSError("ioreg does not answer") from None
    except plistlib.InvalidFileException as error:
        raise OSError(f"ioreg: {error}") from None


def _mac_gb():
    from . import machine
    return machine.total_gb()


def _clients(card):
    """(pid, seconds of the card's time so far, whether it ever gave it work) of each program's connections to it."""
    for client in card.get("IORegistryEntryChildren") or []:
        if pid := CREATOR.match(str(client.get("IOUserClientCreator"))):
            apps = client.get("AppUsage") or []
            yield int(pid[1]), sum(app.get("accumulatedGPUTime", 0) for app in apps) / 1e9, bool(apps)


def _users(registry):
    """Who works on it; many programs only have it open."""
    return {pid for card in registry for pid, _, worked in _clients(card) if worked}


def parse_registry(registry, sizes, gb):
    found = []
    for index, card in enumerate(registry):
        programs = {pid: sizes.get(pid, 0.0) for pid, _, worked in _clients(card) if worked}
        said = card.get("PerformanceStatistics") or {}
        found.append({"index": index, "name": card.get("model") or "Apple", "gb": round(gb, 1), "used_gb": round(sum(programs.values()), 2),
                      "use": said.get("Device Utilization %", 0) / 100, "programs": programs})
    return found


_last, _had = (0.0, {}), {}


def _since(registry, now=time.monotonic):
    """What each program had of the card's time since the last look. One that is new is not known yet."""
    global _last, _had
    spent = {}
    for card in registry:
        for pid, seconds, _ in _clients(card):
            spent[pid] = spent.get(pid, 0.0) + seconds
    (at, before), _last = _last, (now(), spent)
    past = max(_last[0] - at, .1)
    _had = {pid: min(1.0, max(0.0, seconds - before[pid]) / past) for pid, seconds in spent.items() if pid in before}
    return _had


def fault(line):
    """(the Xid's number, the pid it names or None, its text) of a line of the kernel's log, or None."""
    found = XID.search(line)
    if not found:
        return None
    pid = PID.search(found[3] or "")
    return int(found[2]), int(pid[1]) if pid else None, line[found.start():].strip()


def log_followers():
    """The commands that show this user the kernel's log as it grows; none where neither may."""
    found = []
    for look, follow in ((["journalctl", "-k", "-n", "1", "-q", "-o", "cat"], ["journalctl", "-k", "-f", "-n", "0", "-o", "cat"]),
                         (["dmesg"], ["dmesg", "--follow-new"])):
        try:
            if subprocess.run(look, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).stdout:
                found.append(follow)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return found


BLIND = "a fault of the card cannot be seen here, since this user may not read the kernel's log: the group `adm` may"


def follow_faults(tell):
    """Calls `tell(number, pid, text)` for every fault from now on, in a thread of its own. False where none can be seen."""
    commands = log_followers()

    def follow():
        while True:
            # its input ends with this process, and it with its input: a runner that is killed leaves none behind
            process = subprocess.Popen(["sh", "-c", '"$@" </dev/null & exec >/dev/null; read _; kill $!', "sh", *commands[0]],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
            for line in process.stdout:
                found = fault(line)
                if found:
                    tell(*found)
            process.communicate()
            time.sleep(5)
    if commands:
        threading.Thread(target=follow, name="faults", daemon=True).start()
    return bool(commands)
