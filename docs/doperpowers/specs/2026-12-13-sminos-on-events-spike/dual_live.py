"""Read-only: same live transcript appends seen by kqueue (per-file fd) and FSEvents; how much later does FSEvents deliver?"""
import os, sys, time, select, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fsev
dur = float(sys.argv[1]) if len(sys.argv) > 1 else 30
root = os.path.realpath(os.path.expanduser("~/.claude/projects"))
now = time.time(); files = []
for d, _, fs in os.walk(root):
    for f in fs:
        p = os.path.join(d, f)
        try:
            if f.endswith(".jsonl") and now - os.stat(p).st_mtime < 900: files.append(p)
        except OSError: pass
kq = select.kqueue(); fdpath = {}
for p in files:
    fd = os.open(p, os.O_EVTONLY); fdpath[fd] = p
    kq.control([select.kevent(fd, select.KQ_FILTER_VNODE, select.KQ_EV_ADD | select.KQ_EV_CLEAR, select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND)], 0)
kev = {}   # path -> [t,...]
def kloop():
    end = time.monotonic() + dur + 5
    while time.monotonic() < end:
        for e in kq.control(None, 64, 0.5):
            kev.setdefault(fdpath[e.ident], []).append(time.monotonic())
threading.Thread(target=kloop, daemon=True).start()
w = fsev.FSEventsWatcher([root], latency=0.0)
time.sleep(dur); time.sleep(5)
fe = {}
for t, p, f, _ in w.events():
    if f & fsev.Modified: fe.setdefault(p, []).append(t)
deltas = []; unmatched = 0
for p, ks in kev.items():
    for k in ks:
        nxt = [t for t in fe.get(p, []) if t >= k]
        if nxt: deltas.append((nxt[0] - k) * 1000)
        else: unmatched += 1
deltas.sort(); print("kqueue writes with no later FSEvents event:", unmatched)
print(f"{len(files)} recently active transcripts under kqueue; {sum(map(len, kev.values()))} kqueue events; matched {len(deltas)} FSEvents Modified events")
if deltas:
    q = lambda x: deltas[min(len(deltas)-1, int(len(deltas)*x))]
    print(f"FSEvents delivery after kqueue saw the write: p50={q(.5):.1f}ms p90={q(.9):.1f}ms p99={q(.99):.1f}ms max={deltas[-1]:.1f}ms")
print("fseventsd %CPU:", os.popen(f"ps -o pcpu= -p {os.popen('pgrep -x fseventsd').read().strip()}").read().strip())
w.close()
