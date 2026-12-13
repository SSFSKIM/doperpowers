import os, sys, socket, subprocess, signal, tempfile, time, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from waiter import Waiter
root = os.path.realpath(tempfile.mkdtemp(prefix="waiter-"))
w = Waiter(); w.watch_dir(root)
log = os.path.join(root, "log.jsonl"); open(log, "w").close(); w.wait(0.05)
w.watch_file(log)
def step(label, fn, wait=0.1):
    t = time.monotonic(); fn(); evs = []
    end = t + wait
    while time.monotonic() < end:
        evs += [(round((time.monotonic() - t) * 1000, 2),) + tuple(os.path.relpath(x, root) if isinstance(x, str) and x.startswith(root) else x for x in e) for e in w.wait(end - time.monotonic())]
    print(f"{label:40s} {evs}")
fh = open(log, "a", buffering=1)
step("append (kept-open fd)", lambda: fh.write("a\n"))
step("append (open/append/close)", lambda: open(log, "a").write("b\n"))
step("create new.jsonl", lambda: open(os.path.join(root, "new.jsonl"), "w").close())
def atomic():
    tmp = os.path.join(root, ".t.tmp"); open(tmp, "w").write("{}"); os.replace(tmp, os.path.join(root, "state.json"))
step("atomic write state.json", atomic)
step("unlink log.jsonl", lambda: os.unlink(log))
gp = int(subprocess.run(["/bin/sh", "-c", "sleep 30 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True).stdout)
w.watch_pid(gp)
step(f"kill non-child pid {gp}", lambda: os.kill(gp, signal.SIGTERM))
a, b = socket.socketpair(); w.add_reader(a)
t = time.monotonic(); b.send(b"x"); ev = w.wait(1); a.recv(10)
print(f"{'socket send':40s} {[(round((time.monotonic()-t)*1000, 2), e[0]) for e in ev]}")
w.remove_reader(a)
step("timer at +50ms", lambda: w.call_at(time.monotonic() + 0.05, "tick"), 0.2)
# latency, 300 trials of open/append/close
lat = []
p = os.path.join(root, "new.jsonl"); w.watch_file(p)
for i in range(300):
    t = time.monotonic(); open(p, "a").write("x\n")
    while not any(e[0] == "file" for e in w.wait(1)): pass
    lat.append((time.monotonic() - t) * 1000); time.sleep(0.003)
lat.sort(); print(f"append->event latency n=300: p50={lat[150]:.3f}ms p99={lat[297]:.3f}ms max={lat[-1]:.3f}ms")
c0 = time.process_time(); w.wait(5); print(f"idle 5s wait CPU: {(time.process_time()-c0)*1000:.2f}ms")
