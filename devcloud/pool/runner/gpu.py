"""NVIDIA cards as nvidia-smi shows them, and their faults (Xid) as the kernel's log tells them."""

import re
import shutil
import subprocess
import threading
import time
import xml.etree.ElementTree

XID = re.compile(r"\bXid \((?:PCI:)?([0-9a-fA-F:.]+)\): (\d+)(?:, (.*))?")
PID = re.compile(r"\bpid='?(\d+)")


def _number(text):
    found = re.match(r"\s*([0-9.]+)", text or "")
    return float(found[1]) if found else 0.0


def cards():
    """[{"index", "name", "gb", "use" (0 to 1), "used_gb", "programs": {pid: GB}}], or [] where there is no card.
    Raises OSError when nvidia-smi is there and does not answer."""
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
            if pid.isdigit():
                programs[int(pid)] = programs.get(int(pid), 0.0) + _number(p.findtext("used_memory")) / 1024
        memory = card.find("fb_memory_usage")
        found.append({"index": index, "name": card.findtext("product_name", "?"),
                      "gb": round(_number(memory.findtext("total")) / 1024, 1) if memory is not None else 0.0,
                      "used_gb": round(_number(memory.findtext("used")) / 1024, 2) if memory is not None else 0.0,
                      "use": _number(card.findtext("utilization/gpu_util")) / 100, "programs": programs})
    return found


def shares():
    """{pid: the part of a card's time it uses}, as far as this nvidia-smi can say."""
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
            if pid.isdigit() and use.isdigit():
                found[int(pid)] = found.get(int(pid), 0.0) + int(use) / 100
    return found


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
