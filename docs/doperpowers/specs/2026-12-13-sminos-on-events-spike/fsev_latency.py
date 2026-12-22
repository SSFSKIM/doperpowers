"""Write->callback latency of FSEvents. Usage: fsev_latency.py LATENCY [nodefer|defer] [trials] [churn-procs] [churn-where:out|in]
Each trial: open/append/close one line to a file, then block in select() on the watcher's pipe
until the event for that path arrives. Churn processes create/append/delete files continuously,
outside the watched root (out) or in a sibling subdirectory inside it (in)."""
import os, sys, tempfile, time, select, statistics, subprocess, signal
sys.path.insert(0, os.path.dirname(__file__))
import fsev
lat = float(sys.argv[1]); mode = sys.argv[2] if len(sys.argv) > 2 else "nodefer"
trials = int(sys.argv[3]) if len(sys.argv) > 3 else 100
nchurn = int(sys.argv[4]) if len(sys.argv) > 4 else 0
where = sys.argv[5] if len(sys.argv) > 5 else "out"
root = os.path.realpath(tempfile.mkdtemp(prefix="fsev-lat-"))
os.mkdir(os.path.join(root, "w"))
churn = []
CHURN = r'''
import os, sys, time
d = sys.argv[1]; os.makedirs(d, exist_ok=True); i = 0
while True:
    p = os.path.join(d, f"c{i % 500}.jsonl")
    with open(p, "a") as f: f.write("x" * 200 + "\n")
    if i % 7 == 0:
        try: os.unlink(p)
        except FileNotFoundError: pass
    i += 1
'''
for k in range(nchurn):
    d = os.path.join(root, "churn", str(k)) if where == "in" else tempfile.mkdtemp(prefix="fsev-churn-")
    churn.append(subprocess.Popen([sys.executable, "-c", CHURN, d]))
flags = fsev.FileEvents | (fsev.NoDefer if mode == "nodefer" else 0)
w = fsev.FSEventsWatcher([root], latency=lat, flags=flags)
time.sleep(1.0); w.events()
res = []; others = 0; drops = 0; late = 0
for i in range(trials):
    p = os.path.join(root, "w", f"t{i % 10}.jsonl")
    t = time.monotonic()
    with open(p, "a") as f: f.write('{"i":%d}\n' % i)
    got = None
    deadline = t + 3
    while got is None and time.monotonic() < deadline:
        select.select([w], [], [], max(0, deadline - time.monotonic()))
        for tr, pp, ff, _ in w.events():
            if ff & 7: drops += 1
            if pp == p and got is None: got = tr
            else: others += 1
    if got is None: late += 1
    else: res.append((got - t) * 1000)
    time.sleep(0.02 + (i % 5) * 0.013)  # irregular spacing
for c in churn: c.kill()
res.sort()
q = lambda x: res[min(len(res) - 1, int(len(res) * x))]
print(f"latency={lat} {mode} churn={nchurn}/{where}: n={len(res)} missed={late} p50={q(.5):.1f}ms p90={q(.9):.1f}ms p99={q(.99):.1f}ms max={res[-1]:.1f}ms min={res[0]:.1f}ms other_events={others} drop_flags={drops} callbacks={w.batches}")
w.close()
import shutil; shutil.rmtree(root, ignore_errors=True)
