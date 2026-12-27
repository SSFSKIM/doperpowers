#!/usr/bin/env python3
"""A stand-in: the background Bash of an agent that follows, after its session's move, a command of the agent's that still
runs on the machine the session left (docs/doperpowers/specs/2026-12-26-session-move-design.md, D3 and D9). While it runs, the agent
that waited for the command waits on, by the engine's own rules; it ends when the command ends, and so wakes that agent.

    sminos_move_follow.py <order>.json

The order, written by sminos_move_gate.write:
  {"kind": "command", "task", "machine", "reach": [argv] | null, "output", "copy": path | null, "pid", "start",
   "description", "changed": [argv] | null}
    `start`: sminos_move_rest.started's on the command's machine.
    `reach`: what runs, on the command's machine, the shell command appended to it (ssh); null: this machine.
    `copy`: where the log is kept here too, the path the agent knows it by. `changed`: prints the files the command's
    machine has that this one does not, a line each, asked once it ended. `end`: what is followed there is a stand-in itself, of a
    command on a third machine, and leaves in this file, there, how that one ended.
  {"kind": "report", "task", "op", "agent", "description"}
    waits for an agent whose report the engine cannot bring to its parent (hooks/mods/move-gate.tsx, takeReport); nobody waits
    any more once the engine it runs under is gone, or the gate another move's.

Nothing is said until the session's agents are all started again (`live` in the gate's folder): a stand-in that ended before
would wake an agent whose turn is still to be ended. What ended is left in `ends/<task>.json`, from which the engine's
notification of this process is put in the words of the command it stands for. Standard library only, and nothing of sminos.

The other machine may sleep or be offline for hours: it is asked again, from where the log had come to, at growing pauses up to
five minutes, and the log here says that it cannot be reached and since when. Nothing of that is taken for the command's end.
After a day (LOST_S, of this machine's waking time) with no answer the stand-in gives up and says just that: what became of the
command is not known, and this same command line goes on following it. An agent then decides, rather than wait for ever unseen.
"""
import base64
import json
import os
import select
import shlex
import subprocess
import sys
import tempfile
import time

QUIET_S = 45           # the other end says something every BEAT_S: past this the link is dead
BEAT_S = 10
RETRY_S = (2, 5, 10, 20, 40, 60, 120, 300)
LOST_S = 24 * 3600
SHOWN = 4000           # of the log's end, in the words the agent is woken with
CHANGED_MAX = 60
ORPHAN_S = 20          # how often it is looked whether the engine is still there

# What runs beside the command: the log from an offset, a line of JSON a piece, until the process is gone.
FAR = r'''
import base64, json, os, re, subprocess, sys, time
path, at, pid, start = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
def when(text):
    try: return time.mktime(time.strptime(text, "%a %b %d %H:%M:%S %Y"))
    except ValueError: return None
def runs():
    if not pid.isdigit() or pid == "0": return False
    if re.match("[0-9a-f]{32}-[0-9]+$", start):   # Linux: the boot, and the ticks since; what cannot be read is asked again
        with open("/proc/sys/kernel/random/boot_id") as f: boot = f.read().strip().replace("-", "").lower()
        try:
            with open("/proc/%s/stat" % pid, errors="replace") as f: has = f.read().rpartition(")")[2].split()
        except (FileNotFoundError, ProcessLookupError): return False
        return has[0] not in ("Z", "X") and start == boot + "-" + has[19]
    r = subprocess.run(["ps", "-o", "lstart=,stat=", "-p", pid], capture_output=True, text=True, env={"PATH": os.environ.get("PATH", "/bin:/usr/bin"), "LC_ALL": "C", **({"TZ": os.environ["TZ"]} if "TZ" in os.environ else {})})
    f = r.stdout.split()
    if len(f) < 6 or f[5].startswith("Z"): return False
    a, b = when(" ".join(f[:5])), when(start)
    return a is not None and b is not None and abs(a - b) <= 2
def say(**o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
last = 0
while True:
    alive = runs()
    try:
        with open(path, "rb") as f:
            if os.fstat(f.fileno()).st_size < at: at = 0
            f.seek(at)
            while True:
                b = f.read(65536)
                if not b: break
                at += len(b); say(o=base64.b64encode(b).decode(), at=at)
    except FileNotFoundError:
        if not alive: say(gone=True)
    if not alive:
        say(end=True); break
    if time.time() - last > BEAT:
        last = time.time(); say(h=1)
    time.sleep(1)
'''.replace("BEAT", str(BEAT_S))


def follow(order, write, say=lambda text: None, sleep=time.sleep, clock=time.monotonic, keep=lambda data, at: None):
    """The log written as it grows (`keep`: with where in it each piece begins), until the command has ended: (whether it has, its last SHOWN bytes). Not ended: the machine
    gave no answer for LOST_S."""
    at, tries, tail, heard, is_said = 0, 0, b"", clock(), False
    while True:
        args = [str(order["output"]), str(at), str(order["pid"]), str(order["start"])]
        if order.get("reach"):
            quoted = " ".join(shlex.quote(a) for a in args)
            argv = [*order["reach"], "python3 -u -c \"$(cat)\" " + quoted]
        else:
            argv = [sys.executable, "-u", "-c", FAR, *args]
        try:
            p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            p = None
        if p is not None:
            try:
                if order.get("reach"):
                    p.stdin.write(FAR.encode())
                p.stdin.close()
            except OSError:
                pass
            buf = b""
            while True:
                ready, _, _ = select.select([p.stdout], [], [], QUIET_S)
                piece = os.read(p.stdout.fileno(), 1 << 16) if ready else b""
                if not piece:
                    break
                buf += piece
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    try:
                        said = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(said, dict):
                        continue
                    tries, heard = 0, clock()
                    if is_said:
                        is_said = False
                        say("%s answers again." % order["machine"])
                    if "o" in said:
                        data, at = base64.b64decode(said["o"]), said["at"]
                        tail = (tail + data)[-SHOWN:]
                        write(data)
                        keep(data, at - len(data))
                    if said.get("end"):
                        _close(p)
                        return True, tail
            _close(p)
        if clock() - heard > LOST_S:
            return False, tail
        if tries == 2 and not is_said:
            is_said = True
            say("%s cannot be reached since %s; the command may still run there. It is tried again until it answers."
                % (order["machine"], time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - (clock() - heard)))))
        sleep(RETRY_S[min(tries, len(RETRY_S) - 1)])
        tries += 1


def _op(gate):
    """The move whose gate it is, None where there is none."""
    try:
        with open(os.path.join(gate, "gate.json")) as f:
            return json.load(f).get("op")
    except (OSError, ValueError, AttributeError):
        return None


def _close(p):
    p.kill()
    p.wait()
    p.stdout.close()


def _write(path, value):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(value, f, ensure_ascii=False)
    os.replace(tmp, path)


def changed(order):
    """What the command wrote on its machine since the copy, in a sentence; "" where nothing says so."""
    if not order.get("changed"):
        return ""
    try:
        r = subprocess.run(order["changed"], capture_output=True, text=True, errors="replace", timeout=600)
    except (OSError, subprocess.SubprocessError) as e:
        return "Which files it wrote on %s could not be read (%s)." % (order["machine"], type(e).__name__)
    if r.returncode != 0:
        return "Which files it wrote on %s could not be read." % order["machine"]
    files = [f for f in r.stdout.splitlines() if f.strip()]
    if not files:
        return "No file of the session's folders changed on %s since they were copied." % order["machine"]
    more = "\n(and %d more)" % (len(files) - CHANGED_MAX) if len(files) > CHANGED_MAX else ""
    return "Files on %s that changed since they were copied, not here:\n%s%s" % (order["machine"], "\n".join(files[:CHANGED_MAX]), more)


def _above():
    """The shell this runs in, and what that runs in: the engine, until it is gone."""
    shell = os.getppid()
    return shell, subprocess.run(["ps", "-o", "ppid=", "-p", str(shell)], capture_output=True, text=True).stdout.strip()


def relayed(order, sleep=time.sleep):
    """How the command ended, as the stand-in on the other machine left it; None where it left nothing."""
    for pause in (2, 10, 30, 0):
        try:
            r = subprocess.run([*(order.get("reach") or ["/bin/sh", "-c"]), "cat " + shlex.quote(order["end"])], stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, errors="replace", timeout=60)
            said = json.loads(r.stdout) if r.returncode == 0 else None
            if isinstance(said, dict) and said.get("summary"):
                return said
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        sleep(pause)
    return None


def main(argv):
    path = os.path.abspath(argv[1])
    above, looked = _above(), time.monotonic()

    def is_left():
        nonlocal looked
        if time.monotonic() - looked < ORPHAN_S:
            return False
        looked = time.monotonic()
        return _above() != above
    gate = os.path.dirname(os.path.dirname(path))
    with open(path) as f:
        order = json.load(f)
    while not os.path.exists(os.path.join(gate, "live")):
        if not os.path.isdir(gate) or is_left():
            return 1
        time.sleep(0.5)
    end = os.path.join(gate, "ends", "%s.json" % order["task"])
    if order["kind"] == "report":
        report = os.path.join(gate, "reports", "%s.json" % order["agent"])
        print("Waiting for the report of agent %s (%s)." % (order["agent"], order.get("description") or ""), flush=True)
        while not os.path.exists(report):
            if is_left() or _op(gate) != order.get("op"):
                return 1
            time.sleep(1)
        with open(report) as f:
            said = json.load(f)
        _write(end, said)
        print(said.get("result") or "", flush=True)
        return 0
    where = order["machine"]
    print("[sminos] This follows a command that runs on %s: %s\n" % (where, order.get("command") or order.get("description") or ""), flush=True)
    copy = None
    if order.get("copy"):
        try:
            os.makedirs(os.path.dirname(order["copy"]), exist_ok=True)
            copy = os.fdopen(os.open(order["copy"], os.O_RDWR | os.O_CREAT, 0o600), "r+b", buffering=0)
        except OSError:
            copy = None

    def write(data):
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()

    def keep(data, at):
        """The log that came with the session is only ever written on: what is there and the same is passed over, and where the
        two part it stays as it is, the whole being in this one's own output."""
        nonlocal copy
        if copy is None:
            return
        try:
            size = os.fstat(copy.fileno()).st_size
            copy.seek(at)
            have = copy.read(min(len(data), max(0, size - at)))
            if at <= size and data.startswith(have) and copy.write(data[len(have):]) == len(data) - len(have):
                return
        except OSError:
            pass
        copy.close()
        copy = None

    def say(text):
        print("\n[sminos] %s\n" % text, flush=True)
    name = order.get("description") or order.get("command") or order["task"]
    has_ended, tail = follow(order, write, say, keep=keep)
    if not has_ended:
        summary = 'Background command "%s" can no longer be followed: %s did not answer for a day. Whether it still runs there, or how it ended, is not known' \
            % (name, where)
        _write(end, {"task": order["task"], "status": "failed", "summary": summary,
                     "result": "It has not been seen to end. To go on following it, run this again in the background:\n%s" % " ".join(shlex.quote(a) for a in [sys.executable, *argv])})
        say(summary + ".")
        return 1
    if order.get("end"):
        said = relayed(order) or {
            "status": "failed", "summary": 'Background command "%s" can no longer be followed: what followed it on %s ended and did not say how' % (name, where),
            "result": "Whether it still runs, or how it ended, is not known."}
        _write(end, {**said, "task": order["task"]})
        print("\n[sminos] %s\n%s" % (said["summary"], said.get("result") or ""), flush=True)
        return 0
    text = tail.decode(errors="replace").strip()
    result = "\n\n".join(t for t in (("The end of its output:\n%s" % text) if text else "It printed nothing." if order["output"] else "Its output went to a place of its own.", changed(order)) if t)
    _write(end, {"task": order["task"], "status": "completed", "result": result,
                 "summary": 'Background command "%s" ended%s; whether it finished or was cut off, and its exit code, is not known, the process that started it being gone'
                            % (name, " on " + where if order.get("reach") else "")})
    print("\n[sminos] It ended on %s." % where, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
