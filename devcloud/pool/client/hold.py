"""`devcloud hold`: a machine to oneself, to measure on by hand. It is a job that runs alone there, waits its turn like any other,
and ends by itself once nobody has used the machine for a while; what is done meanwhile goes over ssh."""

import io
import sys

from . import run as running
from .common import NO_STATUS, REFUSED, ClientError, Left, seconds, span

# Runs on the machine. In use: a connection from outside, or work beside this job.
SCRIPT = r'''
import os, re, subprocess, sys, time
idle, now = float(sys.argv[1]), time.monotonic
def out(*command):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
def busy():
    if sys.platform == "darwin":
        import ctypes
        t, count, lib = (ctypes.c_uint32 * 4)(), ctypes.c_uint32(4), ctypes.CDLL(None)
        lib.host_statistics(lib.mach_host_self(), 3, t, ctypes.byref(count))
        return (t[0] + t[1] + t[3]) / 100
    with open("/proc/stat") as f:
        t = list(map(int, f.readline().split()[1:9]))
    return (sum(t) - t[3] - t[4]) / os.sysconf("SC_CLK_TCK")
print("held", flush=True)
last, was, at = now(), busy(), now()
while now() - last < idle:
    time.sleep(min(10, idle / 4))
    is_, t = busy(), now()
    cores, was, at = (is_ - was) / (t - at), is_, t
    if sys.platform == "darwin":        # whose screen, if it has one, uses some of it all the time
        drawn = any(int(c) > 50 for c in re.findall(r'"Device Utilization %"=(\d+)', out("ioreg", "-r", "-d", "1", "-w0", "-c", "IOAccelerator")))
    else:
        drawn = any(c.isdigit() and int(c) > 10 for c in out("nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits").split())
    if cores > .5 or drawn or re.search(r"^sshd[^:]*: [^ \[]+@", out("ps", "-eo", "args="), re.M):
        last = t
print("nobody used it any more", flush=True)
'''


def hold(args):
    from .cli import parser
    idle, most = seconds(args.idle), seconds(args.most)
    asked = parser().parse_args(["run", "--alone", "--once", "--on", args.machine, "--cores", "1", "--gb", "1", "--limit", args.most,
                                 "--name", f"hold {args.machine}", *(["--project", args.project] if args.project else [])])
    asked.os = None             # the machine's own, whichever it is
    if most < 60 or idle < 60:
        raise ClientError(REFUSED, "a minute is the least for --for and --idle")
    link, job = running.submitted(asked, ["python3", "-c", SCRIPT, str(idle)])
    number = job["id"]
    with link:
        stream = running.Follow(link, number, out=io.BytesIO())
        try:
            stream.tell(job if "state" in job else link.call("GET", f"/v1/jobs/{number}"))
            stream.whole(lambda: stream.at > 0)
        except Left:
            running.say(f"job {number} still waits for the machine, and lets go of it when nobody uses it. To end it: devcloud cancel {number}")
            raise
        if stream.end is not None:
            running.ended(link, number, stream)
            return NO_STATUS
        print(stream.machine)
        sys.stdout.flush()
        running.say(f"{stream.machine} is yours alone, until nobody has used it for {span(idle)} or for {span(most)} at most. "
            f"On it: devcloud ssh {stream.machine} [-- <command>]. When done: devcloud cancel {number}")
    return 0
